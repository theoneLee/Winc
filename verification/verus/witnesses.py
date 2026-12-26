"""Verify the local decisions behind the regression tests, including bad outcomes."""
import subprocess
from runner import ROOT, HERE, replace_once, verify
from staging import TOUCHES

CORE = ROOT / "crates/winc-core/src"
HISTORY = "crates/winc-core/src/editing/edit/history.rs"


def first_drop(text, fixed):
    # Stop at the very first loop test. Byte totals and stack lengths are inputs,
    # so there is no dependency on the transaction payload or allocator.
    start = text.index("pub(super) fn trim(&mut self, limit: usize) {")
    stop = text.index(" {\n            self.undo_bytes -= self.undo[dropped].bytes;", start)
    guard = text[start:stop].split("{", 1)[1]
    guard = replace_once(guard, "while self.undo_bytes", "self.undo_bytes")
    if fixed:
        guard = replace_once(guard, "return;", "return false;")
    check = text.index("pub fn in_provisional(")
    preview = text[check:text.index("\n    }", check) + 6].replace("pub fn", "fn", 1)
    # For the original code prove eviction for *all* over-budget previews with
    # at least two transactions. The patch must rule it out for every preview.
    requirement = ("self.provisional.is_some() ==> !evict" if fixed else
                   "self.provisional.is_some() && self.undo_bytes > limit && self.undo@.len() >= 2 ==> evict")
    return """use vstd::prelude::*;
verus! {
struct History { undo: Vec<u8>, undo_bytes: usize, provisional: Option<()> }
impl History {
    PREVIEW
    fn starts_eviction(&self, limit: usize) -> (evict: bool)
        ensures
            self.provisional.is_none() ==> (evict == (self.undo_bytes > limit && self.undo@.len() >= 2)),
            PROPERTY,
    { GUARD
    }
}
}
""".replace("PREVIEW", preview.replace("-> bool {", "-> (r: bool) ensures r == self.provisional.is_some() {")).replace(
        "PROPERTY", requirement).replace("GUARD", guard)


def whole_selection():
    text = (CORE / "diff/staging.rs").read_text()
    start = text.index("fn touches(")
    overlap = text[start:text.index("\n}", start) + 2]
    overlap = replace_once(overlap, "a.is_empty() || b.is_empty()", "a.start >= a.end || b.start >= b.end")
    functions = []
    for name, pick in [("stage", "Apply"), ("unstage", "Skip")]:
        start = text.index(f"pub fn {name}(")
        body = text[start:text.index("\n}", start)]
        # line = None, Pick::Apply copies work when staging and Pick::Skip
        # restores HEAD when unstaging. Specialize only that arm of each match.
        anchor = "let pick = |h: &LineHunk| match line {\n        None if "
        before, arm = body.split(anchor)
        if "return " in before:
            raise ValueError(f"Review early exits in {name}")
        guard, _ = arm.split(f" => Pick::{pick},\n", 1)
        functions.append("""
fn NAME_selects_neighbor() -> (whole: bool)
    ensures whole
{
    let h = LineHunk { old: 0usize..2, new: 0usize..2 };
    let hunk = LineHunk { old: 1usize..2, new: 1usize..2 };
    GUARD
}
""".replace("NAME", name).replace("GUARD", guard))
    return """use vstd::prelude::*;
use std::ops::Range;
""" + TOUCHES + "\n" + overlap + """
verus! {
struct LineHunk { old: Range<usize>, new: Range<usize> }
""" + "".join(functions) + "}\n"


def check(tmp):
    print("Verifying observed behavior (baseline) and the preview policy (candidate)", flush=True)
    git = tmp / "whole_selection.rs"
    git.write_text(whole_selection())
    verify(git)
    history = tmp / HISTORY
    history.parent.mkdir(parents=True)
    history.write_text((ROOT / HISTORY).read_text())
    for fixed in (False, True):
        if fixed:
            subprocess.run(["git", "apply", f"--include={HISTORY}", HERE / "candidates/preview.patch"],
                           cwd=tmp, check=True)
        output = tmp / ("preview_fixed.rs" if fixed else "preview_baseline.rs")
        output.write_text(first_drop(history.read_text(), fixed))
        verify(output)
