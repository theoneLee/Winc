package main

import (
	"context"
	"github.com/DATA-DOG/go-sqlmock"
	"os"
	"strings"
	"testing"
	"time"
)

func TestEndpoint(t *testing.T) {
	c := config{Engine: "postgres", Host: "127.0.0.1", Database: "test", User: "reader", TLS: "local-plaintext"}
	if got, e := c.endpoint(); e != nil || got != "127.0.0.1:5432" {
		t.Fatalf("%s %v", got, e)
	}
	c.Host = "example.org"
	if _, e := c.endpoint(); e == nil {
		t.Fatal("remote plaintext accepted")
	}
	c.TLS = "verify-full"
	if _, e := c.endpoint(); e != nil {
		t.Fatal(e)
	}
	c.Port = 65536
	if _, e := c.endpoint(); e == nil {
		t.Fatal("invalid port accepted")
	}
}
func TestQuoteAndReadOnly(t *testing.T) {
	if g := quote("postgres", `x";drop`); g != `"x"";drop"` {
		t.Fatal(g)
	}
	if g := quote("mysql", "a`b"); g != "`a``b`" {
		t.Fatal(g)
	}
	for _, q := range []string{"DELETE FROM t", "UPDATE t SET a=2", "", "BEGIN", "SET x=1", "DROP TABLE t"} {
		if readOnlySQL(q) {
			t.Errorf("accepted %q", q)
		}
	}
	for _, q := range []string{"SELECT 1", "WITH x AS (SELECT 1) SELECT * FROM x", "EXPLAIN SELECT 1", "SHOW TABLES"} {
		if !readOnlySQL(q) {
			t.Errorf("rejected %q", q)
		}
	}
}
func TestBoundedCells(t *testing.T) {
	for _, tt := range []struct {
		v     any
		want  string
		short bool
	}{{nil, "NULL", false}, {[]byte{0xff}, "<binary: 1 bytes>", true}, {"a\x00b", "a�b", false}, {strings.Repeat("界", maxCellRunes+1), strings.Repeat("界", maxCellRunes-1) + "…", true}} {
		v, s := display(tt.v)
		if v != tt.want || s != tt.short {
			t.Fatalf("unexpected %q %v", v, s)
		}
	}
	if effectiveRows(256) != 39 {
		t.Fatal("table cell bound")
	}
}
func TestMySQLBrowseSQL(t *testing.T) {
	db, m, e := sqlmock.New(sqlmock.QueryMatcherOption(sqlmock.QueryMatcherEqual))
	if e != nil {
		t.Fatal(e)
	}
	defer db.Close()
	d := &database{db: db, cfg: config{Engine: "mysql"}}
	m.ExpectBegin()
	m.ExpectQuery("SELECT * FROM `d``b`.`ta` WHERE CAST(`name` AS CHAR) LIKE ? ESCAPE '!' ORDER BY `id` LIMIT 101 OFFSET 0").WithArgs("%a!%!_!!%").WillReturnRows(sqlmock.NewRows([]string{"id", "name"}).AddRow(1, "a%_!"))
	m.ExpectRollback()
	r, e := d.browse(context.Background(), tableRef{"d`b", "ta"}, []column{{"id", "int"}, {"name", "text"}}, []string{"id"}, "name", "a%_!", 0)
	if e != nil || len(r.Rows) != 1 {
		t.Fatalf("%+v %v", r, e)
	}
	if e = m.ExpectationsWereMet(); e != nil {
		t.Fatal(e)
	}
}
func TestReadOnlyTxAndRowCap(t *testing.T) {
	db, m, e := sqlmock.New()
	if e != nil {
		t.Fatal(e)
	}
	defer db.Close()
	d := &database{db: db, cfg: config{Engine: "mysql"}}
	rows := sqlmock.NewRows([]string{"id", "name"})
	for i := 0; i < 102; i++ {
		rows.AddRow(i, "row")
	}
	m.ExpectBegin()
	m.ExpectQuery("SELECT").WillReturnRows(rows)
	m.ExpectRollback()
	r, e := d.query(context.Background(), "SELECT id, name FROM items")
	if e != nil || len(r.Rows) != 100 || !r.More {
		t.Fatalf("rows %d more %v err %v", len(r.Rows), r.More, e)
	}
	if e = m.ExpectationsWereMet(); e != nil {
		t.Fatal(e)
	}
}
func TestRealPostgres(t *testing.T) {
	if os.Getenv("WINC_DB_TEST_PG") != "1" {
		t.Skip("set WINC_DB_TEST_PG=1 with isolated test fixture")
	}
	c := config{Engine: "postgres", Host: "127.0.0.1", Database: "postgres", User: "winc_reader", Port: 15432, TLS: "local-plaintext"}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	d, e := connect(ctx, c, "local-test-only")
	if e != nil {
		t.Fatal(e)
	}
	defer d.close()
	ts, e := d.tables(ctx)
	if e != nil {
		t.Fatal(e)
	}
	table := tableRef{"lab", "items"}
	found := false
	for _, v := range ts {
		if v == table {
			found = true
		}
	}
	if !found {
		t.Fatalf("missing fixture: %v", ts)
	}
	cols, e := d.columns(ctx, table)
	if e != nil || len(cols) != 3 {
		t.Fatalf("%v %v", cols, e)
	}
	keys, e := d.primaryKey(ctx, table)
	if e != nil || len(keys) != 1 || keys[0] != "id" {
		t.Fatalf("%v %v", keys, e)
	}
	r, e := d.browse(ctx, table, cols, keys, "", "", 0)
	if e != nil || len(r.Rows) != 100 || !r.More || !r.Shortened || r.Rows[2][2] != "NULL" {
		t.Fatalf("first page %d %v %v", len(r.Rows), r.More, e)
	}
	r, e = d.browse(ctx, table, cols, keys, "", "", 100)
	if e != nil || len(r.Rows) != 100 || r.Rows[0][0] != "101" {
		t.Fatalf("second page %+v %v", r, e)
	}
	r, e = d.browse(ctx, table, cols, keys, "", "", 200)
	if e != nil || len(r.Rows) != 5 || r.More {
		t.Fatalf("last page %+v %v", r, e)
	}
	r, e = d.browse(ctx, table, cols, keys, "name", "%_", 0)
	if e != nil || len(r.Rows) != 1 || r.Rows[0][0] != "42" {
		t.Fatalf("literal filter %+v %v", r, e)
	}
	odd := tableRef{"lab", `odd"name`}
	oc, e := d.columns(ctx, odd)
	if e != nil {
		t.Fatal(e)
	}
	r, e = d.browse(ctx, odd, oc, nil, "", "", 0)
	if e != nil || len(r.Rows) != 1 {
		t.Fatalf("quoted identifier %+v %v", r, e)
	}
	if _, e = d.query(ctx, "WITH changed AS (DELETE FROM lab.items RETURNING id) SELECT * FROM changed"); e == nil {
		t.Fatal("write succeeded")
	}
	if _, e = d.query(ctx, "SELECT 1; DELETE FROM lab.items"); e == nil {
		t.Fatal("multi-statement accepted")
	}
	r, e = d.query(ctx, "SELECT count(*) FROM lab.items")
	if e != nil || r.Rows[0][0] != "205" {
		t.Fatalf("data changed %+v %v", r, e)
	}
	shortCtx, stop := context.WithTimeout(context.Background(), 100*time.Millisecond)
	defer stop()
	if _, e = d.query(shortCtx, "SELECT pg_sleep(3)"); e == nil {
		t.Fatal("query not canceled")
	}
	r, e = d.query(ctx, "SELECT 1")
	if e != nil || r.Rows[0][0] != "1" {
		t.Fatalf("recovery %v %v", r, e)
	}
	// The transaction also prevents a write by a privileged disposable test role.
	c.User = "testadmin"
	admin, e := connect(ctx, c, "")
	if e != nil {
		t.Fatal(e)
	}
	defer admin.close()
	if _, e = admin.query(ctx, "WITH changed AS (DELETE FROM lab.items RETURNING id) SELECT * FROM changed"); e == nil {
		t.Fatal("read-only transaction failed")
	}
}

// Use a disposable MySQL 8+/MariaDB fixture described in TESTING.md.
// Unlike the mock-driver unit test, this goes through the real wire protocol.
func TestRealMySQL(t *testing.T) {
	if os.Getenv("WINC_DB_TEST_MYSQL") != "1" {
		t.Skip("set WINC_DB_TEST_MYSQL=1 with isolated test fixture")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	c := config{Engine: "mysql", Host: "127.0.0.1", Port: 13306, Database: "winc_lab", User: "winc_reader", TLS: "local-plaintext"}
	d, e := connect(ctx, c, "local-test-only")
	if e != nil {
		t.Fatal(e)
	}
	defer d.close()
	ts, e := d.tables(ctx)
	if e != nil {
		t.Fatal(e)
	}
	table := tableRef{"winc_lab", "items"}
	found := false
	for _, v := range ts {
		if v == table {
			found = true
		}
	}
	if !found {
		t.Fatalf("missing fixture: %v", ts)
	}
	cols, e := d.columns(ctx, table)
	if e != nil || len(cols) != 3 {
		t.Fatalf("%v %v", cols, e)
	}
	keys, e := d.primaryKey(ctx, table)
	if e != nil || len(keys) != 1 || keys[0] != "id" {
		t.Fatalf("%v %v", keys, e)
	}
	r, e := d.browse(ctx, table, cols, keys, "", "", 0)
	if e != nil || len(r.Rows) != 100 || !r.More {
		t.Fatalf("first page %d %v %v", len(r.Rows), r.More, e)
	}
	r, e = d.browse(ctx, table, cols, keys, "", "", 200)
	if e != nil || len(r.Rows) != 5 || r.More {
		t.Fatalf("last page %+v %v", r, e)
	}
	r, e = d.browse(ctx, table, cols, keys, "name", "%_", 0)
	if e != nil || len(r.Rows) != 1 || r.Rows[0][0] != "42" {
		t.Fatalf("literal filter %+v %v", r, e)
	}
	if _, e = d.query(ctx, "SELECT 1; DELETE FROM items"); e == nil {
		t.Fatal("multi-statement accepted")
	}
	r, e = d.query(ctx, "SELECT count(*) FROM items")
	if e != nil || r.Rows[0][0] != "205" {
		t.Fatalf("data changed %+v %v", r, e)
	}
	shortCtx, stop := context.WithTimeout(context.Background(), 100*time.Millisecond)
	defer stop()
	if _, e = d.query(shortCtx, "SELECT SLEEP(3)"); e == nil {
		t.Fatal("query not canceled")
	}
	r, e = d.query(ctx, "SELECT 1")
	if e != nil || r.Rows[0][0] != "1" {
		t.Fatalf("recovery %v %v", r, e)
	}
}
