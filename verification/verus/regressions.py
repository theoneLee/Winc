"""Exercise the actual Winc functions in a private copy, without modifying the checkout."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from runner import HERE, ROOT

CORE = "crates/winc-core/src/editing/edit/tests.rs"
APP = "crates/winc-app/src/app/git/commit/staging.rs"
PREVIEW = ["preview cancel mismatch", "preview snapshot mismatch"]
INDEX = [f"index mismatch: {case}" for case in
         ("stage_neighbor", "unstage_neighbor", "whole_eol", "split_eol")]


def copy_checkout(tree):
    # Read the current checkout, including local edits to tracked files.
    names = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    for name in names.split(b"\0"):
        if not name or name.startswith(b"verification/verus/"):
            continue
        path = Path(os.fsdecode(name))
        (tree / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / path, tree / path, follow_symlinks=False)


def check(tree, package, selector, passed, failures, target="--lib"):
    args = ["cargo", "test", "--locked", "-p", package, target, selector, "--", "--nocapture"]
    print(" ".join(args), flush=True)
    result = subprocess.run(args, cwd=tree, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log = result.stdout
    summary = f"{passed} passed; {len(failures)} failed;"
    if (result.returncode != (101 if failures else 0) or summary not in log
            or any(log.count(reason) != 1 for reason in failures)):
        raise SystemExit(f"{log}\nUnexpected result. Check build errors or changed behavior.")
    for line in log.splitlines():
        if "mismatch" in line or line.startswith(("  left:", " right:", "matrix ", "test result:")):
            print(line)
    if failures:
        print(f"Reproduced {len(failures)} expected failures in {package}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--editor", action="store_true", help="also check editor state transitions")
    parser.add_argument("--app", action="store_true", help="also compile winc-app and use real Git indexes")
    parser.add_argument("--matrix", action="store_true", help="enumerate disjoint Git replacements")
    parser.add_argument("--fixed", action="store_true", help="apply candidate patches to the copy and require passing tests")
    args = parser.parse_args()
    os.environ.pop("RUSTUP_TOOLCHAIN", None)  # use the checkout's rust-toolchain.toml
    os.environ.setdefault("CARGO_PROFILE_TEST_DEBUG", "0")
    os.environ.setdefault("CARGO_PROFILE_DEV_DEBUG", "0")
    os.environ.setdefault("CARGO_TARGET_DIR", str(ROOT / "target/verus-regressions"))
    with tempfile.TemporaryDirectory(prefix="winc-check-") as tmp:
        tree = Path(tmp) / "src"
        copy_checkout(tree)
        if args.fixed:
            for patch in sorted((HERE / "candidates").glob("*.patch")):
                print(f"Applying {patch.name}", flush=True)
                subprocess.run(["git", "apply", patch], cwd=tree, check=True)
        for path, test in [(CORE, "preview.rs"), (APP, "git_index.rs")]:
            with (tree / path).open("a") as out:
                out.write("\n" + (HERE / "tests" / test).read_text())
        check(tree, "winc-core", "verus_preview", 3 if args.fixed else 1, [] if args.fixed else PREVIEW)
        if args.editor:
            modules = {
                "document/tests.rs": ["drafts", "lines", "backup", "paste", "merge"],
                "document/lsp/tests.rs": ["shadow", "links", "positions"],
                "document/edits/tests.rs": ["revisions"],
            }
            for module, tests in modules.items():
                with (tree / "crates/winc-editor/src" / module).open("a") as out:
                    for test in tests:
                        out.write("\n" + (HERE / "tests" / f"{test}.rs").read_text())
            failures = [
                "dirty mismatch: reused draft version", "backup mismatch: clean empty untitled",
                "group mismatch: moved selection reaches D",
                "selection mismatch: changed terminator width", "paste mismatch: lone CR in multi-cursor input",
            ]
            check(tree, "winc-editor", "verus_", 13 if args.fixed else 8, [] if args.fixed else failures)
        if args.matrix:
            matrix = tree / "crates/winc-core/tests/verus_matrix.rs"
            matrix.parent.mkdir(exist_ok=True)
            shutil.copy(HERE / "tests/replacements.rs", matrix)
            check(tree, "winc-core", "verus_matrix", int(args.fixed),
                  [] if args.fixed else ["isolation mismatch"], target="--test")
        if args.app:
            os.environ.update(WINC_PROBE_DIR=tmp, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
            with (tree / "crates/winc-app/src/app/lsp/semantic.rs").open("a") as out:
                out.write("\n" + (HERE / "tests/semantic.rs").read_text())
            check(tree, "winc-app", "verus_semantic", 1, [])
            check(tree, "winc-app", "verus_index", 4 if args.fixed else 0, [] if args.fixed else INDEX)


if __name__ == "__main__":
    main()
