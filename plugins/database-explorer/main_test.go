package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"strings"
	"testing"
)

func TestFrameRoundTrip(t *testing.T) {
	var b bytes.Buffer
	m := message{JSONRPC: "2.0", Method: "winc/input", Params: node{"id": "sql", "value": "SELECT '汉'"}}
	if e := writeMessage(&b, m); e != nil {
		t.Fatal(e)
	}
	got, e := readMessage(bufio.NewReader(&b))
	if e != nil || got.Method != m.Method || str(got.Params, "value") != "SELECT '汉'" {
		t.Fatalf("%+v %v", got, e)
	}
	for _, s := range []string{"Content-Length: 999999999\r\n\r\n", "Content-Length: 1\r\nContent-Length: 1\r\n\r\n{}", "Wrong: 1\r\n\r\n{}"} {
		if _, e = readMessage(bufio.NewReader(strings.NewReader(s))); e == nil {
			t.Fatalf("accepted %q", s)
		}
	}
}
func TestPageProtocol(t *testing.T) {
	var sent []message
	a := newApp(func(m message) { sent = append(sent, m) })
	a.handle(message{Method: "winc/initialize", Params: node{"settings": node{"engine": "postgres", "host": "127.0.0.1", "database": "postgres", "user": "reader", "tls": "local-plaintext"}}})
	a.handle(message{Method: "winc/pageOpened", Params: node{"page": "database", "tab": float64(42)}})
	if len(sent) != 1 || sent[0].Method != "winc/render" {
		t.Fatal(sent)
	}
	a.handle(message{Method: "winc/click", Params: node{"page": "database", "tab": float64(42), "id": "connect"}})
	last := sent[len(sent)-1]
	if last.Method != "winc/getSecret" || str(last.Params, "key") != "password" {
		t.Fatal(last)
	}
	a.handle(message{Method: "winc/click", Params: node{"page": "database", "tab": float64(42), "id": "cancel"}})
	a.handle(message{ID: last.ID, Result: node{"value": "NOT_FOR_RENDER"}})
	for _, m := range sent {
		j, _ := json.Marshal(m)
		if bytes.Contains(j, []byte("NOT_FOR_RENDER")) {
			t.Fatal("secret rendered")
		}
	}
	if a.busy || a.conn != nil {
		t.Fatal("cancel did not fence stale secret")
	}
	a.handle(message{Method: "winc/pageClosed", Params: node{"page": "database", "tab": float64(42)}})
	if a.open {
		t.Fatal("page remained open")
	}
}
