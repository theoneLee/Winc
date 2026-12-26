# Winc verification findings

Tested [upstream dev, version 0.3.1030 at 496b60c](https://github.com/DEEIX-AI/Winc/tree/496b60cb0963c519f48979f7a5e87a1f7cbd7cd2).
Four editor defects were added in the second pass. Seven distinct behaviors
have Rust reproductions in total. The fork stores every verification artifact
and candidate under this directory. No issue or PR was opened upstream.

These are suggested priorities for investigation. P1 means a normal editing
action can change text outside the intended scope or lose recoverable state.
P2 means a narrower correctness defect or a potentially serious API failure
whose UI path still needs confirmation. P3 means an unnecessary side effect
without observed text loss. No P0 incident was observed.

| Priority | Finding | Reproduction boundary | Suggested next step |
|---|---|---|---|
| P1 | 4. A whole-line selection crosses its new boundary | Editor commands, single and grouped selections | First new upstream issue |
| P1 | 1. Staging or unstaging absorbs an adjacent index-only edit | Application staging path with real Git indexes | [Separate Rust fix branch](https://github.com/theoneLee/Winc/tree/fix/git-preserve-adjacent-staged-edits) |
| P1 | 2. A preview can lose its first transaction | History API under the 64 MiB budget | Review peak memory before submitting |
| P2 | 5. Multi-cursor paste repeats all lines when one separator is CR | Inline and whole-line paste commands | Normalize before counting |
| P2 | 3. Unstaging changes untouched CRLF lines | Application staging path with real Git indexes | Preserve untouched bytes |
| P2 | 6. A stale save marks a different restored draft clean | Public document APIs, no confirmed GUI sequence | Establish interactive reachability first |
| P3 | 7. An empty clean untitled buffer produces an empty backup | Document, backup write and readback | Keep the preview exception |

The priorities reflect potential impact and the reproduction boundary. The
finite input sets below are adversarial examples. Their failure fractions
cannot estimate user incidence.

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

## 4. Keep whole-line selections at the new line boundary

**Suggested issue title** — Moving or copying a line with mixed line endings can select a character from the next line

1. Start with `A\r\nB\nC`. Select the first line including its terminator, from
   scalar offsets 0 to 3.
2. Run `MoveLines { down: true }`. The document now reads `B\r\nA\nC`.
3. Type `X`. The result is `B\r\nX`. The expected result is `B\r\nXC`.

The moved selection is `3..6` instead of `3..5`. The extra character is the
`C` on the following line. Movement alone leaves the text in the expected
order. A subsequent replacement consumes that extra character and can be
undone. Reversing the widths puts the endpoint between CR and LF.

[move_lines and copy_lines](../../crates/winc-core/src/editing/edit.rs) translate
both endpoints using the same distance or keep the selection unchanged for a
copy above. A boundary that included the original terminator must follow the
new one. In the [reduced model](editor_witnesses.rs.in) the endpoint error away
from EOF is exactly the old width minus the new width. The [Rust matrix](tests/lines.rs)
covers all pairs of LF, CRLF and CR, two directions of selection, three bodies
and four commands. Of 54 cases per command, 24 failed for each move direction,
24 for copy above and zero for copy below. An additional grouped case moves
`A\nB\r\nC\nD` down with a point at 0 and a backward selection from 5 to 2.
Its second selection reaches `D`. The [candidate](candidates/line-boundary.patch)
maps the final boundary separately and passes that result to grouped members.
The test also checks text, selection, subsequent replacement, undo and redo.

## 5. Distribute lines separated by a lone carriage return

**Suggested issue title** — Multi-cursor paste repeats the entire clipboard when it contains a lone CR

Start with `a\nb\nc` and put one cursor at the end of each line. Paste
`1\n2\r3`. All three cursors receive `1\n2\n3`. The expected text is
`a1\nb2\nc3`. Whole-line insertion has the same problem when passed those
three lines with a trailing LF.

[pieces](../../crates/winc-editor/src/editing/cursors.rs) looks only for LF.
[Normalization](../../crates/winc-editor/src/editing/command.rs) already handles
CR, but runs after choosing whether to distribute the text. On inputs with
nonempty pieces, each internal lone CR reduces the raw line count by one.
The [test](tests/paste.rs) exercises all nine pairs of separators in both modes.
Five of nine fail per mode. [Normalizing before splitting](candidates/paste-cr.patch)
fixes all ten failures. Clipboard systems that convert CR to LF before delivery
can hide this issue. Tests call editor commands directly.

## 6. Separate history identities across draft restores

**Suggested issue title** — Completing an older save marks a different restored draft as saved

The [test](tests/drafts.rs) opens a local file, restores `first`, starts a
handed save to a temporary copy, restores `second`, writes the captured copy
to the actual target and delivers success. The file contains `first` and the
editor contains `second`, yet `is_dirty()` returns false. A control checks an
ordinary in-flight edit followed by undo and redo. Returning to the saved
version in that case correctly clears the marker.

[History::clear](../../crates/winc-core/src/editing/edit/history.rs) assigns
version zero to both baselines. Although [finish_save](../../crates/winc-editor/src/document/disk/save_job.rs)
sees a different document revision, its saved version still equals the new
draft's version. [Verus witnesses](save_witness.rs.in) check this sequence
and the [fresh version candidate](candidates/draft-version.patch). The candidate
uses a new history version on clear and assumes the u64 increment fits, as
with transaction allocation. A stale completion can no longer clean a different
baseline. This does not address the ordering of competing disk writes.

[Backup recovery](../../crates/winc-editor/src/backup.rs) calls `restore_draft`.
The test models successful delegated writing with an ordinary file copy.
It does not establish that the GUI allows two restores around a pending save.
The risk is a missed save prompt. No loss on close was observed.

## 7. Avoid backing up clean empty untitled documents

**Suggested issue title** — Clearing an untitled document leaves an unnecessary empty backup

Create an empty untitled document, type `a`, then backspace. The editor's
[dirty check](../../crates/winc-editor/src/document.rs) treats the empty
document as clean. [was_dirty](../../crates/winc-editor/src/document/provisional.rs)
consults only history, so [Backups::wanted](../../crates/winc-editor/src/backup.rs)
still selects the document. The [test](tests/backup.rs) writes and reads an
actual empty backup. No user data was lost. The [candidate](candidates/empty-backup.patch)
uses the document dirty rule outside previews. During a preview it checks the
pre-preview text for an originally empty untitled document. That unusual path
may require reconstructing a snapshot. A control ensures a preview temporarily
deleting the only character still backs up the original.

## Reproduction and verification

Tested on Linux x86_64 using Git 2.56.1, Winc's Rust 1.99.1 and Verus
0.2026.12.20.7c69201 with Rust 1.100.1. See [setup and proof boundaries](README.md).

```sh
python3 verification/verus/runner.py
python3 verification/verus/runner.py --findings
python3 verification/verus/regressions.py --editor --app --matrix
python3 verification/verus/regressions.py --editor --app --matrix --fixed
```

The original-source command expects specific failures and rejects a different
result. The candidate command applies patches to a disposable copy. Green
witnesses establish observed behavior, including failures.

| Check | Observed result |
|---|---|
| Verus | 111 regular verification items, 125 with witnesses and candidate checks. All passed. Counts include helpers and generated methods. Three deliberately broken guards were rejected at the expected postconditions. |
| Rust probes | 12 expected failures across 22 tests on upstream. All 22 pass with the seven candidates. The four editor candidates also passed their respective regressions when applied individually. |
| [Cursor merge](tests/merge.rs) | 12,288 triples with a designated primary. Coverage, direction, ordering and idempotence held. |
| [Revision history](tests/revisions.rs) | Checked retained suffixes including gaps and eviction, plus 26,880 compositions of two byte spans. |
| [Position encoding](tests/positions.rs) | 1,555 documents, 22,395 sites across UTF-8, UTF-16 and UTF-32. Included CRLF interiors, split surrogates and very large columns. |
| [Replay](tests/shadow.rs) | 25,000 fixed-seed multi-cursor sequences. On upstream, 124,322 incremental batches and 9,835 snapshots matched a second Rope. With candidates, 124,512 batches and 9,637 snapshots matched. Selection differences change subsequent operations. |
| [LSP queues](tests/links.rs) | Both plugin thresholds, immediate repeated drains, isolation from a language server, stale diagnostics and detach were checked. |
| [Semantic tokens](tests/semantic.rs) | 35,020 two-edit inputs agreed with reverse splicing. The reference rejected 33,228 malformed inputs including arithmetic boundary cases. |
| Library tests with candidates | 62 core, 33 LSP and 276 editor tests passed. Three editor tests were ignored. One editor fixture could not bind a Unix socket (EPERM) on both upstream and candidates. Workspace formatting passed. |

No new LSP protocol failure was reproduced. A projected send increments the
protocol version until `i32::MAX`. It then saturates, so a strict increment
is only provable below that limit. This is a boundary observation, excluded
from the defect count. No live server or GUI session was used in the replay.
The library and focused integration checks do not cover the entire workspace.

For upstream, prepare each fix on its own clean branch from dev with the
corresponding Rust test and follow the [contribution guide](../../.github/CONTRIBUTING.md).
Keep the verification machinery on the fork.
