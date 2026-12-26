package main

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"net"
	"net/url"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"

	mysql "github.com/go-sql-driver/mysql"
	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/stdlib"
)

const (
	pageSize       = 100
	maxTables      = 1000
	maxColumns     = 256
	maxCells       = 10000
	maxResultBytes = 400000
	maxCellRunes   = 120
)

type config struct {
	Engine, Host, Database, User, TLS string
	Port                              int
}

func (c config) endpoint() (string, error) {
	if c.Host == "" || c.User == "" || c.Database == "" {
		return "", errors.New("Set host, database and read-only user in plugin settings")
	}
	if strings.ContainsAny(c.Host, "/\\\x00\r\n") {
		return "", errors.New("Invalid host")
	}
	p := c.Port
	if p == 0 {
		if c.Engine == "postgres" {
			p = 5432
		} else if c.Engine == "mysql" {
			p = 3306
		} else {
			return "", errors.New("Unknown engine")
		}
	}
	if p < 1 || p > 65535 {
		return "", errors.New("Invalid port")
	}
	if c.TLS != "verify-full" && c.TLS != "local-plaintext" {
		return "", errors.New("Invalid TLS mode")
	}
	if c.TLS == "local-plaintext" && c.Host != "localhost" && (net.ParseIP(c.Host) == nil || !net.ParseIP(c.Host).IsLoopback()) {
		return "", errors.New("Plaintext is allowed for loopback development only")
	}
	return net.JoinHostPort(c.Host, strconv.Itoa(p)), nil
}

type tableRef struct{ Schema, Name string }
type column struct{ Name, Type string }
type result struct {
	Columns   []string
	Rows      [][]string
	More      bool
	Shortened bool
	Elapsed   time.Duration
}
type database struct {
	db  *sql.DB
	cfg config
}

func connect(ctx context.Context, c config, password string) (*database, error) {
	address, err := c.endpoint()
	if err != nil {
		return nil, err
	}
	var db *sql.DB
	switch c.Engine {
	case "mysql":
		cfg := mysql.NewConfig()
		cfg.User = c.User
		cfg.Passwd = password
		cfg.Net = "tcp"
		cfg.Addr = address
		cfg.DBName = c.Database
		cfg.Timeout = 5 * time.Second
		cfg.ReadTimeout = 15 * time.Second
		cfg.WriteTimeout = 15 * time.Second
		cfg.MultiStatements = false
		if c.TLS == "verify-full" {
			cfg.TLSConfig = "true"
		} else {
			cfg.TLSConfig = "false"
		}
		connector, e := mysql.NewConnector(cfg)
		if e != nil {
			return nil, errors.New("Invalid MySQL configuration")
		}
		db = sql.OpenDB(connector)
	case "postgres":
		u := url.URL{Scheme: "postgres", Host: address, Path: "/" + c.Database, User: url.UserPassword(c.User, password)}
		q := u.Query()
		q.Set("connect_timeout", "5")
		q.Set("sslmode", "verify-full")
		if c.TLS == "local-plaintext" {
			q.Set("sslmode", "disable")
		}
		u.RawQuery = q.Encode()
		cfg, e := pgx.ParseConfig(u.String())
		if e != nil {
			return nil, errors.New("Invalid PostgreSQL configuration")
		}
		cfg.DefaultQueryExecMode = pgx.QueryExecModeExec // Extended query protocol: single statement.
		db = stdlib.OpenDB(*cfg)
	default:
		return nil, errors.New("Unsupported database engine")
	}
	db.SetMaxOpenConns(2)
	db.SetMaxIdleConns(1)
	db.SetConnMaxIdleTime(2 * time.Minute)
	if err = db.PingContext(ctx); err != nil {
		db.Close()
		return nil, errors.New("Connection failed; check host, credentials, database and TLS settings")
	}
	return &database{db: db, cfg: c}, nil
}
func (d *database) close() {
	if d != nil {
		d.db.Close()
	}
}
func (d *database) placeholder(n int) string {
	if d.cfg.Engine == "postgres" {
		return fmt.Sprintf("$%d", n)
	}
	return "?"
}
func quote(engine, identifier string) string {
	q := "\""
	if engine == "mysql" {
		q = "`"
	}
	return q + strings.ReplaceAll(identifier, q, q+q) + q
}
func (d *database) tables(ctx context.Context) ([]tableRef, error) {
	q := "SELECT table_schema, table_name FROM information_schema.tables WHERE table_type IN ('BASE TABLE','VIEW') AND table_schema NOT IN ('pg_catalog','information_schema') ORDER BY table_schema,table_name LIMIT 1001"
	args := []any{}
	if d.cfg.Engine == "mysql" {
		q = "SELECT table_schema, table_name FROM information_schema.tables WHERE table_schema = ? AND table_type IN ('BASE TABLE','VIEW') ORDER BY table_schema,table_name LIMIT 1001"
		args = append(args, d.cfg.Database)
	}
	rows, err := d.db.QueryContext(ctx, q, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	ts := []tableRef{}
	for rows.Next() {
		var t tableRef
		if err = rows.Scan(&t.Schema, &t.Name); err != nil {
			return nil, err
		}
		ts = append(ts, t)
	}
	return ts, rows.Err()
}
func (d *database) columns(ctx context.Context, t tableRef) ([]column, error) {
	q := "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = " + d.placeholder(1) + " AND table_name = " + d.placeholder(2) + " ORDER BY ordinal_position"
	rows, err := d.db.QueryContext(ctx, q, t.Schema, t.Name)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	cs := []column{}
	for rows.Next() {
		var c column
		if err = rows.Scan(&c.Name, &c.Type); err != nil {
			return nil, err
		}
		cs = append(cs, c)
	}
	return cs, rows.Err()
}
func (d *database) primaryKey(ctx context.Context, t tableRef) ([]string, error) {
	q := "SELECT k.column_name FROM information_schema.table_constraints c JOIN information_schema.key_column_usage k ON c.constraint_name=k.constraint_name AND c.table_schema=k.table_schema AND c.table_name=k.table_name WHERE c.constraint_type='PRIMARY KEY' AND c.table_schema=" + d.placeholder(1) + " AND c.table_name=" + d.placeholder(2) + " ORDER BY k.ordinal_position"
	if d.cfg.Engine == "postgres" {
		// information_schema.table_constraints excludes SELECT-only users.
		// pg_catalog lets a reader discover primary-key ordering.
		q = "SELECT a.attname FROM pg_catalog.pg_index i JOIN pg_catalog.pg_class c ON c.oid=i.indrelid JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace JOIN LATERAL unnest(i.indkey) WITH ORDINALITY k(attnum,ord) ON k.ord<=i.indnkeyatts JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum=k.attnum WHERE i.indisprimary AND n.nspname=$1 AND c.relname=$2 ORDER BY k.ord"
	}
	rows, err := d.db.QueryContext(ctx, q, t.Schema, t.Name)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	keys := []string{}
	for rows.Next() {
		var key string
		if err = rows.Scan(&key); err != nil {
			return nil, err
		}
		keys = append(keys, key)
	}
	return keys, rows.Err()
}
func (d *database) browse(ctx context.Context, t tableRef, cols []column, keys []string, filterCol, filter string, offset int) (result, error) {
	if offset < 0 || offset > 1000000 {
		return result{}, errors.New("Page offset outside supported range")
	}
	if len(cols) == 0 {
		return result{}, errors.New("No accessible columns")
	}
	if len(cols) > maxColumns {
		return result{}, errors.New("Table has too many columns for this viewer; use a SELECT with fewer columns")
	}
	var args []any
	q := "SELECT * FROM " + quote(d.cfg.Engine, t.Schema) + "." + quote(d.cfg.Engine, t.Name)
	if filter != "" {
		valid := false
		for _, c := range cols {
			if c.Name == filterCol {
				valid = true
				break
			}
		}
		if !valid {
			return result{}, errors.New("Choose a valid filter column")
		}
		cast := "TEXT"
		if d.cfg.Engine == "mysql" {
			cast = "CHAR"
		}
		q += " WHERE CAST(" + quote(d.cfg.Engine, filterCol) + " AS " + cast + ") LIKE " + d.placeholder(1) + " ESCAPE '!'"
		escaped := strings.NewReplacer("!", "!!", "%", "!%", "_", "!_").Replace(filter)
		args = append(args, "%"+escaped+"%")
	}
	if len(keys) > 0 {
		parts := make([]string, len(keys))
		for i, k := range keys {
			parts[i] = quote(d.cfg.Engine, k)
		}
		q += " ORDER BY " + strings.Join(parts, ",")
	}
	q += " LIMIT " + strconv.Itoa(effectiveRows(len(cols))+1) + " OFFSET " + strconv.Itoa(offset)
	return d.query(ctx, q, args...)
}
func effectiveRows(n int) int {
	if n < 1 {
		return pageSize
	}
	return min(pageSize, maxCells/n)
}
func readOnlySQL(q string) bool {
	q = strings.TrimSpace(q)
	if q == "" {
		return false
	}
	// A first-keyword guard is only a UX safeguard; read-only transactions and
	// least-privilege credentials enforce the database-side boundary.
	word := strings.Fields(q)[0]
	switch strings.ToUpper(word) {
	case "SELECT", "WITH", "EXPLAIN", "SHOW", "VALUES", "TABLE":
		return true
	}
	return false
}
func (d *database) query(ctx context.Context, q string, args ...any) (out result, err error) {
	if !readOnlySQL(q) {
		return out, errors.New("Only read-only SELECT/WITH/EXPLAIN/SHOW/VALUES/TABLE queries are supported")
	}
	started := time.Now()
	defer func() { out.Elapsed = time.Since(started) }()
	tx, err := d.db.BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return out, err
	}
	defer tx.Rollback()
	rows, err := tx.QueryContext(ctx, q, args...)
	if err != nil {
		return out, err
	}
	defer rows.Close()
	out.Columns, err = rows.Columns()
	if err != nil {
		return out, err
	}
	if len(out.Columns) > maxColumns || len(out.Columns) == 0 {
		return out, errors.New("Unsupported result column count")
	}
	// Bound data retained/rendered. Even 400 KB of control characters expands
	// to less than the 4 MiB Winc message budget after JSON escaping.
	budget := maxResultBytes
	for i, s := range out.Columns {
		out.Columns[i] = shorten(s, 120)
		budget -= len(out.Columns[i])
	}
	values := make([]any, len(out.Columns))
	dest := make([]any, len(values))
	for i := range dest {
		dest[i] = &values[i]
	}
	for rows.Next() {
		if len(out.Rows) >= effectiveRows(len(values)) {
			out.More = true
			break
		}
		if err = rows.Scan(dest...); err != nil {
			return out, err
		}
		row := make([]string, len(values))
		size := 0
		for i, v := range values {
			s, short := display(v)
			out.Shortened = out.Shortened || short
			row[i] = s
			size += len(s)
		}
		if size > budget {
			out.More = true
			out.Shortened = true
			break
		}
		budget -= size
		out.Rows = append(out.Rows, row)
	}
	if err = rows.Err(); err != nil {
		return out, err
	}
	return out, nil
}
func shorten(s string, n int) string {
	if utf8.RuneCountInString(s) <= n {
		return s
	}
	r := []rune(s)
	return string(r[:n-1]) + "…"
}
func display(v any) (string, bool) {
	if v == nil {
		return "NULL", false
	}
	var s string
	switch x := v.(type) {
	case []byte:
		if !utf8.Valid(x) {
			return fmt.Sprintf("<binary: %d bytes>", len(x)), true
		}
		s = string(x)
	case time.Time:
		s = x.Format(time.RFC3339Nano)
	default:
		s = fmt.Sprint(v)
	}
	// Embedded control characters except ordinary whitespace are not rendered.
	s = strings.Map(func(r rune) rune {
		if r == '\n' {
			return '↵'
		}
		if r == '\t' {
			return '⇥'
		}
		if r < 32 {
			return '�'
		}
		return r
	}, s)
	return shorten(s, maxCellRunes), utf8.RuneCountInString(s) > maxCellRunes
}
