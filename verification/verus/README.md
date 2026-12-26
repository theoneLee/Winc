# Winc verification experiments

Run `python3 verification/verus/runner.py` from a checkout with Python 3.10+,
Rust 1.100.1 installed by rustup, and the [Verus 0.2026.12.20.7c69201
release](https://github.com/verus-lang/verus/releases/tag/release%2F0.2026.12.20.7c69201)
on PATH. The bundled Z3 and vstd are sufficient. The first run needs the Cargo dependencies.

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

The command runs Verus with `--no-cheating`. The external type declaration for
Instant treats timestamps as opaque. No clock operations or Winc functions are
assumed. History::version uses a checked rewrite from Option::map_or to match in
the temporary copy. Read the named contracts for coverage. Derived methods can
increase Verus's count. Untagged code, scheduling, file durability, and the
correctness of external libraries are outside these guarantees.
