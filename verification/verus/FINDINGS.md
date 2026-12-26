# Three upstream bug candidates

All results are for [Winc 0.3.1030, dev at 496b60c](https://github.com/DEEIX-AI/Winc/tree/496b60cb0963c519f48979f7a5e87a1f7cbd7cd2).
The fork changes only the verification directory. These are proposed patches,
each with a standalone Rust regression test. No upstream issue or pull request
has been opened as part of this experiment.

## 1. Preserve adjacent staged edits when toggling a replacement

**Area** — Git. A whole-hunk action can discard an index-only change on the
neighboring line. Reproduced via [write_part](../../crates/winc-app/src/app/git/commit/staging.rs)
with separate real repositories. Git read back the following blobs. The working
file was unchanged in each case.

| Operation on line 2 | HEAD | Initial index | Working file | Actual index | Expected index |
|---|---|---|---|---|---|
| Stage | `a b c d` | `A b c d` | `a B c d` | `a B c d` | `A B c d` |
| Unstage | `a b c d` | `A B c d` | `a B c d` | `a b c d` | `A b c d` |

Each space in the table separates LF-terminated lines. HEAD and the working file
agree on line 1. The visible change covers only line 2. The comparison with the
index groups both lines into one replacement. In [stage and unstage](../../crates/winc-core/src/diff/staging.rs)
the overlap check selects all of it. Verus proves both whole-change decisions
for these concrete ranges. The Rust tests confirm that the resulting selection
reaches the actual index.

[adjacent.patch](candidates/adjacent.patch) maps an intact source span into the
index and splices only the selected replacement when a larger change contains
it. This can require an additional diff. It leaves the existing behavior for
ambiguous overlaps, partially staged selections, pure additions, pure deletions
and single-line mode. It does not settle how to split every three-way conflict.

The [finite sweep](tests/replacements.rs) enumerates all disjoint replacements
in the domain defined in the [run instructions](README.md). Of 3,132 cases,
1,980 failed in each direction on the baseline and zero failed after applying
the candidates. These deliberately target adjacency and do not estimate user
incidence.

## 2. Preserve the full provisional history until the preview ends

**Area** — Editor. Begin a preview on a clean document containing `seed`.
Record two separate replacements, `seed → alpha → beta`, crossing the undo
budget on the second one. The [test](tests/preview.rs) reserves 64 MiB of
String capacity to trigger Winc's real byte accounting without processing a
large file. The before-preview snapshot and the canceled document both read
`alpha`. The document ends at version 1 and is dirty. The expected result is
`seed`, version 0, clean.

[History::record](../../crates/winc-core/src/editing/edit/history.rs) trims the
undo stack, discarding the first inverse edit. Verus proves that eviction starts
even during a preview whenever the byte count exceeds the limit and the stack
has at least two transactions. [Inline rename](../../crates/winc-app/src/app/lsp/rename.rs)
uses this history for its original text and cancellation. The reproduction is
at the history API boundary. No live language server or interactive rename was
used to trigger it.

[preview.patch](candidates/preview.patch) defers trimming during the preview
and reapplies the budget when the changes are kept. **Memory can temporarily
exceed the budget.** The patch's small unit test also protects undo history
that predates the preview. A separate test checks the keep path with the real
budget.

## 3. Preserve line endings outside an unstaged hunk

**Area** — Git. Set `core.autocrlf=false`. Start with HEAD `a\nb\nc\nd\n`
and the same index and working file `a\r\nB\r\nc\r\nD\r\n`. Unstage the first
replacement. Both whole and split views give `a\nb\nc\nD\r\n`. The expected
index is `a\r\nb\nc\r\nD\r\n`. Lines 1 and 3 are outside the selected change.

[line-endings.patch](candidates/line-endings.patch) takes unchanged lines from
the index when rebuilding during unstage, as [drop_changes](../../crates/winc-core/src/diff.rs)
already does. The selected old line still comes from HEAD. The evidence here
is byte-for-byte index testing with the [application harness](tests/git_index.rs).

## Reproduction and verification

The test platform was Linux x86_64 with Git 2.56.1. The application used the
repository's Rust 1.99.1 toolchain. The separate proof run used Verus
0.2026.12.20.7c69201 with Rust 1.100.1. See the [setup and scope](README.md).

```sh
python3 verification/verus/runner.py --findings
python3 verification/verus/regressions.py --matrix
python3 verification/verus/regressions.py --matrix --fixed
python3 verification/verus/regressions.py --app
python3 verification/verus/regressions.py --app --fixed
```

| Check | Observed result |
|---|---|
| Ordinary Verus run | 48 core and 7 LSP verification items passed. The deliberately weakened LSP guard was rejected. |
| Extra Verus witnesses | 3 Git decisions and helpers, 2 preview baseline items, 2 preview candidate items passed. |
| Targeted regressions | 6 of 7 failed as expected on the baseline. All 7 passed with the three candidates. |
| Each candidate applied alone | 60 of 60 core tests passed for each. Clippy with warnings denied passed for winc-core. |
| All three candidates applied | 62 core and 33 LSP library tests passed. The app's Git and LSP filters passed 180 tests with 11 ignored. Workspace formatting passed. |
| Editor library on both revisions | 276 passed, 3 ignored. One test failed at UnixListener::bind with EPERM in the sandbox. |

Run app tests in the normal system temporary directory. When a custom test
directory was nested under a repository marker, two navigation fixtures picked
the ancestor as the C project's root and timed out. A path containing `..` also
affected the Python workspace fixture. The default directory and a clean,
canonical directory under /tmp both passed the Git and LSP filters.

Verus counts include helpers and generated methods. The LSP projection checks
local decisions over arbitrary field values. No independent LSP protocol bug
was reproduced. This experiment did not run a full workspace test suite.

For an upstream submission, use a separate issue for each behavior and a clean
branch from dev with only that patch, following the [contribution guide](../../.github/CONTRIBUTING.md).
