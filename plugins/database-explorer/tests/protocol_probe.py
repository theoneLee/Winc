#!/usr/bin/env python3
"""Real helper + PostgreSQL E2E with a simulated Winc protocol peer.

Captures the helper's actual native UI trees for a separate Winc renderer
fixture. This is not a desktop GUI test. Requires disposable fixture per TESTING.
"""
import json
import pathlib
import queue
import subprocess
import sys
import threading

binary, output = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2])
output.mkdir(parents=True, exist_ok=True)
p = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
incoming = queue.Queue()

def receive():
    while True:
        h = p.stdout.readline()
        if not h:
            return
        assert h.startswith(b"Content-Length: ")
        n = int(h.split(b":")[1])
        assert 0 < n <= 4 * 1024 * 1024
        assert p.stdout.readline() == b"\r\n"
        incoming.put(json.loads(p.stdout.read(n)))

threading.Thread(target=receive, daemon=True).start()

def send(method=None, params=None, **kwargs):
    m = {"jsonrpc": "2.0", **kwargs}
    if method:
        m.update(method=method, params=params or {})
    body = json.dumps(m).encode()
    p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    p.stdin.flush()

def event(method, **params):
    send(method, {"page": "database", "tab": 42, **params})

def until(predicate):
    for _ in range(60):
        m = incoming.get(timeout=20)
        assert "local-test-only" not in json.dumps(m), "leaked password"
        if predicate(m):
            return m
    raise AssertionError("No matching protocol reply")

def nodes(n):
    yield n
    for child in n.get("children", []):
        yield from nodes(child)

def flatten(m):
    return [x for n in m["params"]["nodes"] for x in nodes(n)]

def lookup(m, id):
    return next((n for n in flatten(m) if n.get("id") == id), None)

def render_when(predicate):
    return until(lambda m: m.get("method") == "winc/render" and predicate(m))

def tables(m):
    return [n for n in flatten(m) if n.get("type") == "table"]

def capture(name, m):
    (output / (name + ".json")).write_text(json.dumps(m, ensure_ascii=False))

try:
    send("winc/initialize", {"settings": {"engine": "postgres", "host": "127.0.0.1",
        "port": 15432, "database": "postgres", "user": "winc_reader", "tls": "local-plaintext"}})
    event("winc/pageOpened")
    m = render_when(lambda m: lookup(m, "connect") is not None)
    capture("initial", m)
    event("winc/click", id="connect")
    secret = until(lambda m: m.get("method") == "winc/getSecret")
    assert secret["params"] == {"key":"password"}
    send(id=secret["id"], result={"value":"local-test-only"})
    m = render_when(lambda m: lookup(m, "tree") is not None)
    capture("connected", m)
    schema = next(x for x in lookup(m, "tree")["items"] if x["text"] == "lab")
    item = next(x for x in schema["items"] if x["text"] == "items")
    event("winc/click", id="tree", item=item["id"])
    m = render_when(lambda m: any(len(t.get("body", [])) == 100 for t in tables(m)))
    capture("table", m)
    assert any(t.get("head") == [["Name", "Type"]] for t in tables(m))
    event("winc/click", id="next")
    m = render_when(lambda m: any(t.get("body", [[""]])[0][0] == "101" for t in tables(m)))
    event("winc/click", id="prev")
    m = render_when(lambda m: any(t.get("body", [[""]])[0][0] == "1" for t in tables(m)))
    event("winc/change", id="filter-column", property="value", value=1)
    event("winc/input", id="filter", value="%_")
    event("winc/click", id="apply-filter")
    m = render_when(lambda m: any(t.get("body") == [["42","hello%_world","note"]] for t in tables(m)))
    capture("filter", m)
    event("winc/click", id="clear-filter")
    cleared = until(lambda m: m.get("method") == "winc/setInput")
    assert cleared["params"]["id"] == "filter" and cleared["params"]["value"] == ""
    render_when(lambda m: any(len(t.get("body", [])) == 100 for t in tables(m)))
    event("winc/input", id="filter", value="%_")
    event("winc/click", id="apply-filter")
    render_when(lambda m: any(t.get("body") == [["42","hello%_world","note"]] for t in tables(m)))
    event("winc/change", id="work-tabs", property="selected", value=2)
    event("winc/input", id="sql", value="SELECT count(*) AS total FROM lab.items")
    event("winc/click", id="query")
    m = render_when(lambda m: any(t.get("body") == [["205"]] for t in tables(m)))
    assert lookup(m, "work-tabs")["selected"] == 2
    capture("query", m)
    event("winc/input", id="sql", value="SELECT pg_sleep(3)")
    event("winc/click", id="query")
    render_when(lambda m: any("Querying" in n.get("text", "") for n in flatten(m)))
    event("winc/click", id="cancel")
    render_when(lambda m: any(n.get("text") == "Cancelled" for n in flatten(m)))
    event("winc/pageClosed")
    send("winc/exit")
    assert p.wait(timeout=5) == 0
    print("PASS: actual helper stdio, credential request, real PostgreSQL table/view UI tree, next/prev, filter, SQL, cancel and close")
finally:
    if p.poll() is None:
        p.terminate()
        p.wait(timeout=5)
