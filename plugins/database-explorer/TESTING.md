# Reproducing integration tests

Use disposable local database instances. Never run fixture setup in a real
production database. The PostgreSQL fixture expects a loopback server at port
15432, database postgres, administrative user testadmin and a freshly
constructed database. The test fixture password below has no real-world value.

```sql
CREATE USER winc_reader WITH PASSWORD 'local-test-only';
CREATE SCHEMA lab;
CREATE TABLE lab.items(id int PRIMARY KEY, name text, note text);
INSERT INTO lab.items
SELECT n, CASE WHEN n=42 THEN 'hello%_world' ELSE 'item-'||n END,
  CASE WHEN n=3 THEN NULL WHEN n=4 THEN repeat('x',600) ELSE 'note' END
FROM generate_series(1,205) n;
CREATE TABLE lab."odd""name" ("key" int PRIMARY KEY, "text" text);
INSERT INTO lab."odd""name" VALUES(1,'safe');
GRANT USAGE ON SCHEMA lab TO winc_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA lab TO winc_reader;
```

Run `WINC_DB_TEST_PG=1 go test -v -count=1 ./...`. It checks actual
read-only accounts, table enumeration, primary key detection, three pages,
literal filter escaping, quoted identifiers, write rejection even with
an administrative fixture role, multi-statement restriction, cancellation,
and a successful query following cancellation.

MySQL mock-driver checks are not equivalent to a real MySQL server.
A MariaDB server package was initialized in the Dot test environment but its
normal runtime UNIX socket could not be created there; the server test did not
run. A real MySQL-compatible test instance and real Winc GUI remain follow-up
acceptance gates.

## MySQL-compatible real server (pending on the Dot)

For an isolated MySQL/MariaDB instance bound to loopback port 13306, use:

```sql
CREATE DATABASE winc_lab;
CREATE USER 'winc_reader'@'127.0.0.1' IDENTIFIED BY 'local-test-only';
GRANT SELECT ON winc_lab.* TO 'winc_reader'@'127.0.0.1';
USE winc_lab;
CREATE TABLE items(id INT PRIMARY KEY, name VARCHAR(255), note TEXT);
```

Populate ids 1 through 205 in an administrative fixture session, with id 42
named `hello%_world`, all other names arbitrary. Run
`WINC_DB_TEST_MYSQL=1 go test -v -count=1 ./...`. This gate is intentionally
skipped without an explicit opt-in and is not counted as passed.

## Native rendering and process integration

Run the disposable PostgreSQL fixture, build the helper, then invoke:

```sh
python3 tests/protocol_probe.py ./winc-db /tmp/winc-db-captures
```

The script drives the actual helper over Content-Length framed JSON-RPC and
verifies the real database results through Winc-compatible messages, including
secret retrieval, native tree, page navigation, filter, SQL and cancellation.
It writes actual render messages, not fabricated data.

For Winc dev commit 1489cf8, append `tests/native_render_fixture.rs` to the local
checkout's `crates/winc-app/src/app/snapshot/settings/plugins/code_nodes.rs`
(test-only, do not commit this to Winc). Set `WINC_DB_CAPTURE_DIR` to the capture
folder, `WINC_DB_PLUGIN_MANIFEST` to this plugin manifest and `WINC_SNAPSHOT_DIR`
to the screenshot directory. Run:

```sh
cargo test --locked -p winc-app render_database_explorer_capture -- --ignored --nocapture
```

This exercises Winc's actual parser and native offscreen renderer against the
real helper output; the host peer in the probe is simulated, and a desktop
GUI interaction is still a separate acceptance gate.
