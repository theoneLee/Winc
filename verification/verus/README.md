# Winc verification experiments

[Findings, reproductions and proposed fixes](FINDINGS.md)

Run `python3 verification/verus/runner.py` from a checkout with Python 3.10+,
Rust 1.100.1 installed by rustup, and the [Verus 0.2026.12.20.7c69201
release](https://github.com/verus-lang/verus/releases/tag/release/0.2026.12.20.7c69201)
on PATH. The bundled Z3 and vstd are sufficient. The first run needs the Cargo dependencies.

```sh
rustup toolchain install 1.100.1 --profile minimal
# Put the unpacked Verus release on PATH, then run from the Winc root.
python3 verification/verus/runner.py
```

## Keeping upstream easy to sync

Keep this directory on the fork's verification branch. Merge upstream/dev as usual
and rerun the command. The runner uses the current source tree and locked dependencies.
It builds the unchanged winc-core in target/verus-deps and instruments temporary copies.
Missing or ambiguous anchors stop the run. Review any changed anchors and the
corresponding business rules before updating the adapters. Ordinary Winc builds do
not depend on Verus.

## Proof coverage

The normal run checks invariants. The optional `--findings` run also verifies
witnesses of undesirable behavior and some candidate policies. A green witness
means the bad outcome follows from the stated conditions. Run the actual Rust
regressions as a separate check.

| Area | What the contract checks | Scope |
|---|---|---|
| Boundaries | Preferred line ending, drag and drop offsets, cursor cap, CRLF, clipping and code-unit bounds | [Scalar rules](geometry.py) and [position conversions](positions.py). Inputs to string and Rope queries are projected. |
| Cursor and selection | Direction, clamping, coverage, non-overlap, preservation of one primary and edit affinity | [Selection](history.py), [pair and mapping](geometry.rs.in) and [fold](fold.rs). The fold starts after sorting with one tagged primary. |
| Document versions | Save completion on a matching path, dirty markers, continuous revision suffix and combined byte spans | [Save transitions](transitions.rs.in) and [revision checks](revisions.rs.in). Log entries must increase strictly, consecutive documents must fit isize. |
| Undo and redo | Stack transfer and byte accounting, version allocation, redo invalidation, preview floor, keep and cancel | [History](history.py) and [transitions](transitions.py). The cancellation proof covers the prefix still present when cancel begins. |
| LSP | Delivery gates, dirty and stale revisions, rename, pending changes, full fallback, draining, semantic delta safety | [Session rules](lsp.rs.in), [queues](protocol.rs.in) and [semantic deltas](deltas.rs.in). Transport, server behavior and allocation remain outside the proof. |
| Multi-cursor and complex edits | Ordered merge, suffix translation, reversal of arbitrary finite batches including overlapping edits | [Fold](fold.rs), [suffix rule](geometry.rs.in), [sequence model](batch.rs) and [actual replay](tests/shadow.rs). The batch model requires that each removal matches the text at that step. |

### How the proofs relate to the checkout

- Direct contracts sit on temporary copies of eight Selection methods, seventeen
  History methods and `pick_ending`. Git primitives use simple desugarings.
  The runner uses `--no-cheating`. The sole external type declaration treats
  Instant as opaque. No Winc function is supplied as an axiom.
- Projections retain the relevant source expressions and remove dependencies
  on the GUI, clocks, Rope, I/O and allocation. The adapters check source
  anchors. Review the adapters after an upstream change even if anchors match.
  Examples include expanding `pop_if` into a guard and pop, representing a
  pending payload by an event ID, and using a checked index loop for iterators.
- The stack proof requires valid byte accounting and sufficient capacity for
  addition. Version allocation assumes the next u64 increment fits. The save
  proof precisely distinguishes an older document revision from a different
  undo version. An older revision alone does not imply a different version.
  [Two draft histories](save_witness.rs.in) demonstrate why that distinction
  matters. The fresh baseline contract uses the actual patched clear body.
- The [batch proof](batch.rs) is an independent Seq<char> model. It uses induction
  over the number of edits. Application order and reversed field mappings are
  checked against the source. The proof does not verify Rope internals or the
  construction of each transaction. The editor witnesses use reduced endpoint
  and line-count formulas with source guards. Compare with the Rust tests.
- In the selection fold, the projected pair uses the live branch and direction
  calculations. Pop and push replace an in-place update. The invariant covers
  arbitrary character and cursor positions, including standalone points.
  The optimized suffix rule proves the inductive step for a cursor beyond
  every affected region, provided all intermediate lengths fit isize. The
  difference array and the fallback for unordered selections are tested by replay.

## Git hunk mapping

The staging adapter verifies `touches` for ordered ranges, including empty insertion
points, and `carried` in either direction. A queried line inside a changed range
has no correspondence. Otherwise the mapped line keeps its offset in the gap
between changes. This requires ordered hunks with equal unchanged gaps and bounds
the query and both sides' endpoints by half of usize::MAX to rule out overflow.
The temporary source expands Range methods to arithmetic, uses an indexed loop
and returns the current result at the original break. These checks cover the
mapping primitives. Selecting and applying a whole change involves further logic.

## LSP checks

`lsp.py` extracts the predicates from `winc-app` each time. The template models
only fields that affect these decisions. It checks protocol version mismatch,
unsent local edits, out-of-order diagnostics, unversioned rename after a document
change and the per-document commit check (unchanged revision, writable, outside
a preview). The lookup of the revision at rename time is an arbitrary Option.
The projection expands is_some_and and map_or into matches, exposes document
properties as inputs, and maps the early None to false. These are local decisions
for one open document. Session dispatch, snapshot construction, cross-window
checks and edit application are out of scope. For a matching URI the diagnostic
transition also verifies that rejection and unversioned delivery preserve the
last version, and the stored version never decreases. Document lookup and
installation results are arbitrary inputs.

[Queue proofs](protocol.py) use an attached link with a Rope snapshot and
a well-formed pending queue. Every edit either leaves the queue unchanged,
appends one event in order, or schedules a full snapshot and clears the
incremental backlog. A second immediate drain returns no changes. The signed
saturating increment is expanded into a branch at i32::MAX. The UTF-16 check
rejects a mismatched code-unit round trip. Rust tests validate Rope's answers.
[Semantic token checks](deltas.py) run both loops after sorting, replacing
payload writes with a mathematical count. They prove slice bounds, rejection
of overlapping deletions and agreement between computed and written lengths
on success. They make no claim about the ordering implementation or allocation.

The runner also mutates the code in three temporary copies. It removes the
dirty-document guard, delays full fallback at the plugin queue limit, and
allows stale diagnostic revisions. Each mutation must fail the intended
postcondition. Compiler errors and timeouts do not count as rejections.

## Reproducing the failures

Run `python3 verification/verus/regressions.py` to exercise history under the
real undo budget. Add `--editor` for editor state, cursor, backup and LSP
replay checks. Add `--app` for semantic deltas and Git integration (requires Git, the usual
winc-app build prerequisites and more build time). This uses the checkout's Rust
toolchain. It copies tracked files and appends test modules to the copy. The
default mode requires the known assertions to fail, reports the observed values
and treats unrelated errors or changed results as failures of the experiment.

`python3 verification/verus/regressions.py --fixed` applies the patches under
`candidates/` to the copy and requires all three history checks to pass.
With `--editor` the runner expects five specific failures among thirteen tests
on the original and thirteen passes with candidates. The `--app` switch adds
one semantic-token test and four real-index checks.
Add `--matrix` to either mode to check disjoint replacements with distinct
line contents. Each case checks both staging and unstaging. The input set
varies the file length (one to six lines), contiguous nonempty selection, new
line count (one to three), subset of unrelated staged lines and the indentation
heuristic. It excludes repeated lines, pure insertions, deletions and changes
inside the selection.

The 64 MiB test uses reserved string capacity because Winc charges capacity
against the undo budget. No large file, LSP process or GUI is needed.

## Why the regressions occur

Run `python3 verification/verus/runner.py --findings` for extra proofs tied to
the baseline. A successful witness proves a specific behavior, which may be
undesirable. The script specializes the whole-hunk match arms to the two ranges
seen in the Git tests. Both arms choose a whole two-line change for the one-line
selection. It also checks the first loop test of History::trim. With two or more
entries and a byte total above the limit, eviction starts even during a preview.
For the candidate it proves that no eviction starts during a preview and that
the non-preview condition is unchanged. Actual edit reversal and Git writes are
tested in Rust. The witness proofs cover the decisions leading to them.

## Preparing a fix for upstream

The Git and preview [patches](candidates/) include a Rust regression test.
For the four editor patches use the corresponding Rust tests linked in
[the report](FINDINGS.md). The runner appends these only to temporary test
modules. Keep the relevant small standalone regression with its fix.
Apply one to a clean branch from the matching upstream dev commit with
`git apply /path/to/the-fix.patch`. Run the affected library tests with the repository's toolchain.
Do not include this directory in the upstream change. After a sync, rerun the
proofs and the unpatched reproductions before refreshing any candidate.

```sh
git fetch upstream dev
git switch verify/verus-core
git merge upstream/dev
python3 verification/verus/runner.py
python3 verification/verus/regressions.py --editor --app --matrix
python3 verification/verus/regressions.py --editor --app --matrix --fixed
```
