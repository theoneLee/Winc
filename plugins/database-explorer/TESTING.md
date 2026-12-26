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
