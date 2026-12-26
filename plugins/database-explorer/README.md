# Winc Database Explorer

A lightweight read-only MySQL/PostgreSQL explorer for Winc's native Code Plugin
API. The helper is a single Go binary, not a webview or an editor fork. Winc owns
the native controls and launches the helper on demand via JSON-RPC.

## Status and installation

Requires a Winc **0.4.0 development build** with Code Plugins and native tree
nodes (API inspected at dev commit `1489cf833e239260e067d0db2b9ca01f63f588ae`).
The earlier official 0.3.1030 release does not support this plugin.

1. Install Go 1.25 or later. Build: `go build -trimpath -o winc-db .` (on Windows,
   use `-o winc-db.exe`). Put the binary in a directory on your Winc process PATH,
   then launch/reload Winc.
2. Enable Plugins in Winc Settings → Modules. Use Add Plugin → Load Development
   Plugin, select this directory and approve only the named helper process.
3. In Settings → Plugins → Database Explorer, set engine, host, port, database,
   user and password. Zero port selects 5432/3306 as appropriate. Use a
   dedicated **read-only database account**. The password is stored by Winc as
   a secret setting and retrieved only when you click Connect.
4. Open Database Explorer from the tab bar or command palette. Connect, expand
   the schema tree and click a table. Browse rows in Data, inspect column types in Structure, apply
   a literal contains filter to a selected column, or execute SQL in the separate SQL console.

TLS certificate/hostname verification is the default. The explicitly selected
plaintext mode is limited to loopback development. Use your OS trust store for
trusted server certificates. SSH tunnels and multiple profiles are not yet
implemented; if using an independently managed tunnel, consider TLS and the
appropriate server hostname separately.

## Behavior and limits

- One connection profile, at most two pooled connections, one active operation.
- Connect/query timeout 15 seconds; Cancel stops the local operation; server
  cancellation is best-effort depending on driver. Disconnect or closing the
  page drops the pool.
- SQL uses a database read-only transaction and rolls back afterward. The
  leading-keyword guard is only a UX safeguard, not a SQL parser or sandbox.
  Use an account restricted to SELECT and safe functions; database functions
  may have side effects. Multi-statement execution is not enabled.
- Browser identifiers are quoted per dialect; filters bind values as parameters.
  LIKE metacharacters are escaped for literal matching. Sorting uses discovered
  primary-key columns; views/tables without a primary key have no guaranteed
  page order, and concurrent changes can shift offset pages.
- Results are capped at 100 rows, 256 columns, 10,000 cells and a byte budget.
  Cell text is limited to 120 Unicode characters; binary values are abbreviated and NULL is displayed explicitly.
  The SQL console shows a bounded first result, not a full export.
- The current native Table node is display-only. No data edits, DDL, execution
  history persistence, multi-profile manager, SSH integration or bulk export.

## Verification

```sh
go test -race ./...
go vet ./...
go build -trimpath -o winc-db .
```

Tests cover framing, stale secret replies, validation, SQL quoting, read-only
guard, UI row/cell bounds, and the MySQL dialect's query/parameter contract with
a mock driver. The opt-in real PostgreSQL 17 fixture uses only loopback:
`WINC_DB_TEST_PG=1 go test -v ./...` with the fixture described in
[TESTING.md](TESTING.md). The real helper stdio protocol probe also passes against PostgreSQL; the native Winc renderer fixture exercises captured real query results. No interactive desktop GUI or real MySQL server test is claimed yet.

The Code Plugin API is in development; the native tree requires capability
revision 44 or higher. Report compatibility regressions with the Winc commit
and platform.

For an Apple Silicon development-folder bundle, run
`python3 scripts/package_macos.py`. This cross-builds the helper and creates a
ZIP with a local-binary manifest, executable permission and third-party
notices. Extract and load the development folder; no PATH changes are needed.
It is not a signed/notarized release and macOS execution has not been verified.
