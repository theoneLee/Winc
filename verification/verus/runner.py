"""Run fork-only contracts on fresh copies of the checked-out Winc sources."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUST = "1.100.1"
VERUS = "0.2026.12.20.7c69201"


def replace_once(text, needle, replacement):
    count = text.count(needle)
    if count != 1:
        raise ValueError(f"Expected one occurrence of {needle!r}, got {count}. Review upstream changes.")
    return text.replace(needle, replacement, 1)


def annotate(text, signature, spec):
    return replace_once(text, signature, f"#[verus_spec({spec})]\n    {signature}")


def dependencies():
    """Build the unmodified crate, consuming Cargo's artifact paths instead of globbing target."""
    output = subprocess.check_output(
        ["cargo", "build", "--locked", "-p", "winc-core", "--lib", "--message-format=json",
         "--target-dir", ROOT / "target/verus-deps"],
        cwd=ROOT, text=True,
    )
    args, crates = [], {}
    for artifact in map(json.loads, output.splitlines()):
        if artifact["reason"] != "compiler-artifact":
            continue
        for filename in artifact["filenames"]:
            if filename.endswith(".rlib"):
                args.extend(["-L", f"dependency={Path(filename).parent}"])
                crates[artifact["target"]["name"]] = filename
    return args, crates


def verify(source, flags=()):
    print(f"Verus: {source.name}", flush=True)
    result = subprocess.run(
        ["verus", "--no-cheating", "--crate-type=lib", "--edition=2024", *flags, source],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    print(result.stdout, end="", flush=True)
    if result.returncode:
        raise SystemExit(f"Verification failed for {source.name}")
    if not re.search(r"\b[1-9]\d* verified, 0 errors\b", result.stdout):
        raise RuntimeError("No successful proof results; check annotations and Verus version")


def expect_rejection(path, diagnostic):
    """A compile error or solver timeout is not evidence of a caught regression."""
    result = subprocess.run(
        ["verus", "--no-cheating", "--crate-type=lib", "--edition=2024", path],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    if (not result.returncode or "postcondition not satisfied" not in result.stdout
            or diagnostic not in result.stdout or "1 errors" not in result.stdout):
        raise SystemExit(f"Expected a rejected contract for {path.name}\n{result.stdout}")
    print(f"Negative control: {path.name} rejected as expected", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--findings", action="store_true", help="also prove version-specific regression witnesses")
    args = parser.parse_args()
    os.environ["RUSTUP_TOOLCHAIN"] = RUST
    version = subprocess.check_output(["verus", "--version"], text=True)
    if VERUS not in version:
        raise SystemExit(f"Expected Verus {VERUS}. Found {version}")
    print("Winc", subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
          "Verus", VERUS, flush=True)
    import history
    import geometry
    import transitions
    import staging
    import lsp
    import protocol
    import positions
    import deltas
    import revisions
    search, deps = dependencies()
    with tempfile.TemporaryDirectory(prefix="winc-proofs-") as tmp:
        src = Path(tmp) / "src"
        shutil.copytree(ROOT / "crates/winc-core/src", src)
        history.instrument(src)
        geometry.instrument(src)
        transitions.instrument(src, args.findings)
        staging.instrument(src)
        flags = [*search, "--crate-name", "winc_core"]
        for dep in ("ropey", "winc_emoji", "unicode_segmentation", "unicode_width"):
            flags.extend(["--extern", f"{dep}={deps[dep]}"])
        verify(src / "lib.rs", flags)
        transitions.check_batch(src)
        verify(HERE / "batch.rs")
        gates = Path(tmp) / "lsp.rs"
        lsp.project(gates)
        verify(gates)
        mutant = Path(tmp) / "untracked_dirty.rs"
        mutant.write_text(replace_once(gates.read_text(), "item.version.is_some() || doc.is_dirty()",
                                       "item.version.is_some()"))
        expect_rejection(mutant, "ok ==> current(sent, doc, item.version)")
        for module in (protocol, positions, deltas, revisions):
            generated = Path(tmp) / (module.__name__ + ".rs")
            module.project(generated)
            verify(generated)
        link = (Path(tmp) / "protocol.rs").read_text()
        mutant = Path(tmp) / "late_plugin_fallback.rs"
        mutant.write_text(replace_once(link, "self.pending.len() >= PLUGIN_CHANGES",
                                       "self.pending.len() > PLUGIN_CHANGES"))
        expect_rejection(mutant, "final(self).valid()")
        mutant = Path(tmp) / "stale_diagnostics.rs"
        mutant.write_text(replace_once(link, "if revision != current {", "if revision > current {"))
        expect_rejection(mutant, "ok == (revision == current && attached && rope && registered)")
        if args.findings:
            import witnesses
            editor = Path(tmp) / "editor_witnesses.rs"
            geometry.witnesses(src, editor)
            verify(editor)
            witnesses.check(Path(tmp))


if __name__ == "__main__":
    main()
