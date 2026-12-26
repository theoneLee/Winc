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

## What is checked

- Selection constructors, endpoints, motion, ranges and clamping.
- History version lookup, dirty state, save completion, clearing history and group
  state transitions. An old completed save must leave a newer revision dirty.
- Starting a provisional edit preserves the document version, puts redo history
  aside, seals the previous unit and leaves a nested start unchanged. Editing
  flags and the pre-preview dirty check use the saved snapshot.

The command runs Verus with `--no-cheating`. The external type declaration for
Instant treats timestamps as opaque. No clock operations or Winc functions are
assumed. In the temporary copy, History option combinators are expanded as
matches and taking the redo vector is expanded as a swap with an empty vector.
Read the named contracts for coverage. Derived methods can
increase Verus's count. Untagged code, scheduling, file durability, and the
correctness of external libraries are outside these guarantees.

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

As a negative control the runner removes the dirty-document guard when no server
record exists. The run only succeeds if Verus rejects this mutation at the
expected postcondition.

## Reproducing the failures

Run `python3 verification/verus/regressions.py` to exercise history under the
real undo budget. Add `--app` for Git integration (requires Git, the usual
winc-app build prerequisites and more build time). This uses the checkout's Rust
toolchain. It copies tracked files and appends test modules to the copy. The
default mode requires the known assertions to fail, reports the observed values
and treats unrelated errors or changed results as failures of the experiment.

`python3 verification/verus/regressions.py --fixed` applies the patches under
`candidates/` to the copy and requires all three history checks to pass.
Add `--app` as well to require all four index checks to pass after patching.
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

The three [candidate patches](candidates/) each include a Rust regression test.
Apply one to a clean branch from the matching upstream dev commit with
`git apply /path/to/the-fix.patch`. Run `cargo test --locked -p winc-core --lib`.
Do not include this directory in the upstream change. After a sync, rerun the
proofs and the unpatched reproductions before refreshing any candidate.

```sh
git fetch upstream dev
git switch verify/verus-core
git merge upstream/dev
python3 verification/verus/runner.py
python3 verification/verus/regressions.py --app --matrix
python3 verification/verus/regressions.py --app --matrix --fixed
```
