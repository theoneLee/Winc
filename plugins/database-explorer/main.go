package main

import (
	"bufio"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"sort"
	"strconv"
	"strings"
	"time"
)

type node = map[string]any
type message struct {
	JSONRPC string          `json:"jsonrpc"`
	ID      json.RawMessage `json:"id,omitempty"`
	Method  string          `json:"method,omitempty"`
	Params  map[string]any  `json:"params,omitempty"`
	Result  map[string]any  `json:"result,omitempty"`
	Error   json.RawMessage `json:"error,omitempty"`
}

const maxMessage = 4 * 1024 * 1024

func readMessage(r *bufio.Reader) (message, error) {
	var m message
	n := -1
	headers := 0
	for {
		line, e := r.ReadString('\n')
		if e != nil {
			return m, e
		}
		headers += len(line)
		if headers > 8192 {
			return m, errors.New("oversized header")
		}
		line = strings.TrimSpace(line)
		if line == "" {
			break
		}
		k, v, ok := strings.Cut(line, ":")
		if !ok {
			return m, errors.New("bad header")
		}
		if strings.EqualFold(k, "Content-Length") {
			if n != -1 {
				return m, errors.New("duplicate length")
			}
			n, e = strconv.Atoi(strings.TrimSpace(v))
			if e != nil || n < 1 || n > maxMessage {
				return m, errors.New("invalid length")
			}
		}
	}
	if n < 0 {
		return m, errors.New("missing length")
	}
	body := make([]byte, n)
	if _, e := io.ReadFull(r, body); e != nil {
		return m, e
	}
	err := json.Unmarshal(body, &m)
	return m, err
}
func writeMessage(w io.Writer, m message) error {
	data, e := json.Marshal(m)
	if e != nil {
		return e
	}
	if len(data) > maxMessage {
		return errors.New("message too large")
	}
	_, e = fmt.Fprintf(w, "Content-Length: %d\r\n\r\n", len(data))
	if e != nil {
		return e
	}
	_, e = w.Write(data)
	return e
}
func str(m map[string]any, k string) string  { s, _ := m[k].(string); return s }
func integer(m map[string]any, k string) int { n, _ := m[k].(float64); return int(n) }
func settings(m map[string]any) config {
	c := config{Engine: str(m, "engine"), Host: str(m, "host"), Database: str(m, "database"), User: str(m, "user"), TLS: str(m, "tls"), Port: integer(m, "port")}
	if c.Engine == "" {
		c.Engine = "postgres"
	}
	if c.Host == "" {
		c.Host = "127.0.0.1"
	}
	if c.Database == "" {
		c.Database = "postgres"
	}
	if c.TLS == "" {
		c.TLS = "verify-full"
	}
	return c
}

type outcome struct {
	generation        int
	kind              string
	connection        *database
	tables            []tableRef
	columns           []column
	keys              []string
	result            result
	offset            int
	history           []int
	filter, filterCol string
	err               error
}
type app struct {
	send                                 func(message)
	results                              chan outcome
	open                                 bool
	tab                                  int
	cfg                                  config
	conn                                 *database
	tables                               []tableRef
	tableMap                             map[string]tableRef
	cols                                 []column
	keys                                 []string
	current                              *tableRef
	selected                             string
	queryText, filter, filterCol, status string
	offset                               int
	last                                 result
	dataResult, sqlResult                result
	appliedFilter, appliedFilterCol      string
	history                              []int
	activeTab                            int
	mode                                 string
	busy                                 bool
	generation                           int
	awaitingSecret                       int
	cancel                               context.CancelFunc
}

func newApp(send func(message)) *app {
	return &app{send: send, results: make(chan outcome, 1), cfg: settings(nil), queryText: "SELECT 1;", status: "Configure a read-only database account in Settings → Plugins → Database Explorer.", tableMap: map[string]tableRef{}}
}
func (a *app) notify(method string, p map[string]any) {
	a.send(message{JSONRPC: "2.0", Method: method, Params: p})
}
func (a *app) stop() {
	a.generation++
	if a.cancel != nil {
		a.cancel()
		a.cancel = nil
	}
	a.busy = false
	a.awaitingSecret = 0
}
func (a *app) disconnect() {
	a.stop()
	a.conn.close()
	a.conn = nil
	a.tables = nil
	a.tableMap = map[string]tableRef{}
	a.current = nil
	a.selected = ""
	a.cols = nil
	a.keys = nil
	a.last = result{}
	a.dataResult = result{}
	a.sqlResult = result{}
	a.history = nil
	a.appliedFilter = ""
	a.appliedFilterCol = ""
	a.activeTab = 0
	a.mode = ""
	a.offset = 0
	a.filter = ""
	a.filterCol = ""
}
func (a *app) start(kind string, f func(context.Context) outcome) {
	a.stop()
	a.busy = true
	g := a.generation
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	a.cancel = cancel
	a.status = kind + "…"
	a.render()
	go func() { defer cancel(); o := f(ctx); o.kind = kind; o.generation = g; a.results <- o }()
}
func (a *app) consume(o outcome) {
	if o.generation != a.generation || !a.open {
		o.connection.close()
		return
	}
	a.busy = false
	a.cancel = nil
	if o.err != nil {
		a.status = shorten(o.err.Error(), 500)
		a.render()
		return
	}
	switch o.kind {
	case "Connecting":
		a.conn = o.connection
		a.tables = o.tables
		a.status = fmt.Sprintf("Connected to %s · %d tables/views", a.cfg.Database, len(a.tables))
		if len(a.tables) > maxTables {
			a.tables = a.tables[:maxTables]
			a.status += " (first 1000 shown)"
		}
	case "Loading tables":
		a.tables = o.tables
		if len(a.tables) > maxTables {
			a.tables = a.tables[:maxTables]
		}
		a.status = fmt.Sprintf("%d tables/views shown", len(a.tables))
	case "Opening table":
		a.cols = o.columns
		a.keys = o.keys
		a.filterCol = ""
		if len(a.cols) > 0 {
			a.filterCol = a.cols[0].Name
		}
		a.mode = "browse"
		a.last = o.result
		a.dataResult = o.result
		a.appliedFilter = a.filter
		a.appliedFilterCol = a.filterCol
		a.status = a.resultStatus()
	case "Browsing":
		a.offset = o.offset
		a.history = o.history
		a.appliedFilter = o.filter
		a.appliedFilterCol = o.filterCol
		a.dataResult = o.result
		a.last = o.result
		a.mode = "browse"
		a.status = a.resultStatus()
	case "Querying":
		a.sqlResult = o.result
		a.last = o.result
		a.mode = "query"
		a.status = a.resultStatus()
	}
	a.render()
}
func (a *app) resultStatus() string {
	s := fmt.Sprintf("%d rows · %d ms", len(a.last.Rows), a.last.Elapsed.Milliseconds())
	if a.last.More {
		s += " · More rows available / result capped"
	}
	if a.last.Shortened {
		s += " · Long or binary values abbreviated"
	}
	if a.mode == "browse" && len(a.keys) == 0 {
		s += " · No primary key; page ordering is not guaranteed"
	}
	return s
}
func (a *app) beginConnect() {
	if _, e := a.cfg.endpoint(); e != nil {
		a.status = e.Error()
		a.render()
		return
	}
	a.disconnect()
	a.busy = true
	a.awaitingSecret = a.generation
	a.status = "Reading password from Winc credential store…"
	a.render()
	a.send(message{JSONRPC: "2.0", ID: json.RawMessage(strconv.Itoa(a.awaitingSecret)), Method: "winc/getSecret", Params: node{"key": "password"}})
}
func (a *app) onSecret(m message) {
	id, e := strconv.Atoi(string(m.ID))
	if e != nil || id != a.awaitingSecret || id == 0 {
		return
	}
	a.awaitingSecret = 0
	if len(m.Error) > 0 && string(m.Error) != "null" {
		a.busy = false
		a.status = "Could not read password. Configure the Winc credential store."
		a.render()
		return
	}
	password := str(m.Result, "value")
	cfg := a.cfg
	a.start("Connecting", func(ctx context.Context) outcome {
		d, e := connect(ctx, cfg, password)
		if e != nil {
			return outcome{err: e}
		}
		ts, e := d.tables(ctx)
		if e != nil {
			d.close()
			return outcome{err: errors.New("Connected, but failed to read database tables; check permissions")}
		}
		return outcome{connection: d, tables: ts}
	})
}
func (a *app) selectTable(t tableRef, id string) {
	d := a.conn
	if d == nil {
		return
	}
	a.current = &t
	a.selected = id
	a.cols = nil
	a.keys = nil
	a.offset = 0
	a.filter = ""
	a.filterCol = ""
	a.last = result{}
	a.dataResult = result{}
	a.history = nil
	a.appliedFilter = ""
	a.appliedFilterCol = ""
	a.activeTab = 0
	a.mode = ""
	a.start("Opening table", func(ctx context.Context) outcome {
		c, e := d.columns(ctx, t)
		if e != nil {
			return outcome{err: e}
		}
		k, e := d.primaryKey(ctx, t)
		if e != nil {
			return outcome{err: e}
		}
		r, e := d.browse(ctx, t, c, k, "", "", 0)
		return outcome{columns: c, keys: k, result: r, err: e}
	})
}
func (a *app) browse(offset int, history []int) {
	if a.conn == nil || a.current == nil || len(a.cols) == 0 {
		return
	}
	d, t, cols, keys, fc, f := a.conn, *a.current, a.cols, a.keys, a.filterCol, a.filter
	a.start("Browsing", func(ctx context.Context) outcome {
		r, e := d.browse(ctx, t, cols, keys, fc, f, offset)
		return outcome{result: r, offset: offset, history: history, filter: f, filterCol: fc, err: e}
	})
}
func (a *app) runQuery() {
	if a.conn == nil {
		return
	}
	d, q := a.conn, a.queryText
	a.start("Querying", func(ctx context.Context) outcome { r, e := d.query(ctx, q); return outcome{result: r, err: e} })
}
func (a *app) handle(m message) bool {
	if m.Method == "" && len(m.ID) > 0 {
		a.onSecret(m)
		return true
	}
	p := m.Params
	switch m.Method {
	case "winc/initialize", "winc/settingsChanged":
		s, ok := p["settings"].(map[string]any)
		if ok {
			c := settings(s)
			if c != a.cfg {
				a.disconnect()
				a.cfg = c
				a.status = "Settings updated. Connect to the database."
			}
			a.render()
		}
	case "winc/pageOpened":
		if str(p, "page") == "database" {
			a.open = true
			a.tab = integer(p, "tab")
			a.render()
		}
	case "winc/pageClosed":
		if str(p, "page") == "database" && integer(p, "tab") == a.tab {
			a.open = false
			a.disconnect()
		}
	case "winc/input":
		if !a.open || integer(p, "tab") != a.tab {
			return true
		}
		switch str(p, "id") {
		case "sql":
			a.queryText = str(p, "value")
		case "filter":
			a.filter = str(p, "value")
		}
	case "winc/change":
		if !a.open || integer(p, "tab") != a.tab {
			return true
		}
		if str(p, "id") == "work-tabs" && str(p, "property") == "selected" {
			if i, ok := p["value"].(float64); ok && i >= 0 && i <= 2 && i == float64(int(i)) {
				a.activeTab = int(i)
			}
		}
		if str(p, "id") == "filter-column" && str(p, "property") == "value" {
			if i, ok := p["value"].(float64); ok && i == float64(int(i)) && i >= 0 && int(i) < len(a.cols) {
				a.filterCol = a.cols[int(i)].Name
			}
		}
	case "winc/click", "winc/submit":
		if !a.open || integer(p, "tab") != a.tab {
			return true
		}
		id := str(p, "id")
		if id == "cancel" {
			a.stop()
			a.status = "Cancelled"
			a.render()
			return true
		}
		if id == "disconnect" {
			a.disconnect()
			a.status = "Disconnected"
			a.render()
			return true
		}
		if a.busy {
			return true
		}
		switch id {
		case "connect":
			a.beginConnect()
		case "refresh":
			if a.conn != nil {
				d := a.conn
				a.start("Loading tables", func(ctx context.Context) outcome { ts, e := d.tables(ctx); return outcome{tables: ts, err: e} })
			}
		case "tree":
			if t, ok := a.tableMap[str(p, "item")]; ok {
				a.selectTable(t, str(p, "item"))
			}
		case "filter", "apply-filter":
			a.browse(0, nil)
		case "clear-filter":
			a.filter = ""
			a.notify("winc/setInput", node{"page": "database", "tab": a.tab, "id": "filter", "value": ""})
			a.browse(0, nil)
		case "prev":
			if a.canPage() && len(a.history) > 0 {
				next := append([]int(nil), a.history[:len(a.history)-1]...)
				a.browse(a.history[len(a.history)-1], next)
			}
		case "next":
			if a.canPage() && a.dataResult.More && len(a.dataResult.Rows) > 0 {
				a.browse(a.offset+len(a.dataResult.Rows), append(append([]int(nil), a.history...), a.offset))
			}
		case "query", "sql":
			if m.Method == "winc/submit" {
				a.queryText = str(p, "value")
			}
			a.runQuery()
		case "table-view":
			a.browse(0, nil)
		}
	case "winc/exit":
		a.disconnect()
		return false
	}
	return true
}
func (a *app) canPage() bool {
	return !a.busy && a.filter == a.appliedFilter && a.filterCol == a.appliedFilterCol
}
func textNode(s string) node { return node{"type": "text", "text": s} }
func heading(s string) node  { return node{"type": "heading", "text": s} }
func button(id, label string, disabled bool) node {
	return node{"type": "button", "id": id, "text": label, "disabled": disabled}
}
func row(children ...node) node { return node{"type": "box", "direction": "row", "children": children} }
func tableNode(r result) node {
	return node{"type": "table", "head": [][]string{r.Columns}, "body": r.Rows}
}
func (a *app) render() {
	if !a.open {
		return
	}
	n := []node{heading("Database Explorer"), textNode(fmt.Sprintf("%s · %s · %s", a.cfg.Engine, a.cfg.Host, a.cfg.Database)), textNode(a.status)}
	n = append(n, row(button("connect", "Connect", a.busy || a.conn != nil), button("disconnect", "Disconnect", a.conn == nil && !a.busy), button("cancel", "Cancel", !a.busy), button("refresh", "Refresh tables", a.conn == nil || a.busy)))
	if a.conn != nil {
		group := map[string][]node{}
		a.tableMap = map[string]tableRef{}
		for _, t := range a.tables {
			id := fmt.Sprintf("table-%x", sha256.Sum256([]byte(t.Schema+"\x00"+t.Name)))
			a.tableMap[id] = t
			group[t.Schema] = append(group[t.Schema], node{"id": id, "text": t.Name, "icon": "winc:layers"})
		}
		schemas := make([]string, 0, len(group))
		for k := range group {
			schemas = append(schemas, k)
		}
		sort.Strings(schemas)
		tree := []node{}
		for _, k := range schemas {
			tree = append(tree, node{"id": fmt.Sprintf("schema-%x", sha256.Sum256([]byte(k))), "text": k, "icon": "winc:folder", "expanded": len(schemas) == 1, "items": group[k]})
		}
		treeNode := node{"type": "tree", "id": "tree", "items": tree}
		if a.selected != "" {
			treeNode["selected"] = a.selected
		}
		n = append(n, heading("Tables and views"), node{"type": "box", "id": "table-tree-scroll", "maxHeight": 160, "children": []node{treeNode}}, node{"type": "separator"})
		data := []node{textNode("Select a table or view above.")}
		structure := []node{textNode("Select a table or view above.")}
		if a.current != nil {
			title := a.current.Schema + "." + a.current.Name
			data = []node{heading(title)}
			structure = []node{heading(title)}
			if len(a.cols) > 0 {
				cols := [][]string{}
				options := []string{}
				for _, c := range a.cols {
					cols = append(cols, []string{c.Name, c.Type})
					options = append(options, c.Name)
				}
				structure = append(structure, node{"type": "table", "caption": "Columns", "head": [][]string{{"Name", "Type"}}, "body": cols})
				filterIndex := 0
				for i, c := range options {
					if c == a.filterCol {
						filterIndex = i
						break
					}
				}
				data = append(data, node{"type": "select", "id": "filter-column", "label": "Filter column", "value": filterIndex, "options": options, "disabled": a.busy}, node{"type": "input", "id": "filter", "label": "Contains", "value": a.filter, "placeholder": "Literal substring", "disabled": a.busy}, row(button("apply-filter", "Filter", a.busy), button("clear-filter", "Clear", a.busy), button("table-view", "Reload", a.busy)))
				if len(a.dataResult.Columns) > 0 {
					data = append(data, row(button("prev", "Previous", !a.canPage() || len(a.history) == 0), button("next", "Next", !a.canPage() || !a.dataResult.More || len(a.dataResult.Rows) == 0), textNode(fmt.Sprintf("Offset %d · %d rows", a.offset, len(a.dataResult.Rows)))), tableNode(a.dataResult))
				}
			}
		}
		sql := []node{heading("SQL console"), node{"type": "code", "id": "sql", "language": "sql", "editable": true, "text": a.queryText}, row(button("query", "Run read-only SQL", a.busy))}
		if len(a.sqlResult.Columns) > 0 {
			sql = append(sql, heading("Results"), tableNode(a.sqlResult))
		}
		n = append(n, node{"type": "tabs", "id": "work-tabs", "titles": []string{"Data", "Structure", "SQL"}, "selected": a.activeTab, "children": []node{{"type": "box", "children": data}, {"type": "box", "children": structure}, {"type": "box", "children": sql}}})

	}
	a.notify("winc/render", node{"page": "database", "tab": a.tab, "nodes": n})
}
func main() {
	incoming := make(chan message)
	done := make(chan struct{})
	go func() {
		defer close(done)
		r := bufio.NewReader(os.Stdin)
		for {
			m, e := readMessage(r)
			if e != nil {
				return
			}
			incoming <- m
		}
	}()
	a := newApp(func(m message) {
		if e := writeMessage(os.Stdout, m); e != nil {
			os.Exit(1)
		}
	})
	defer a.disconnect()
	for {
		select {
		case m := <-incoming:
			if !a.handle(m) {
				return
			}
		case o := <-a.results:
			a.consume(o)
		case <-done:
			return
		}
	}
}
