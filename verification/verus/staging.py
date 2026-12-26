"""Prove range decisions made during whole-file and line staging."""
from runner import replace_once

TOUCHES = """#[verus_spec(r =>
    requires a.start <= a.end, b.start <= b.end,
    ensures
        r == (if a.start == a.end {
            b.start <= a.start <= b.end
        } else if b.start == b.end {
            a.start <= b.start <= a.end
        } else {
            (if a.start > b.start { a.start } else { b.start })
                < (if a.end < b.end { a.end } else { b.end })
        })
)]"""

# Anchor each side at the end of the last hunk already processed. Empty prefixes
# start at zero. Unchanged gaps on both sides must have identical lengths.
MODEL = """
verus! {
spec fn source(h: LineHunk, f: bool) -> Range<usize> {
    if f { h.old } else { h.new }
}

spec fn edge(hs: Seq<LineHunk>, i: int, f: bool) -> int {
    if i == 0 { 0 } else { source(hs[i - 1], f).end as int }
}

spec fn aligned(hs: Seq<LineHunk>, f: bool, i: int) -> bool {
    let a = source(hs[i], f);
    let b = source(hs[i], !f);
    &&& edge(hs, i, f) <= a.start <= a.end <= usize::MAX / 2
    &&& edge(hs, i, !f) <= b.start <= b.end <= usize::MAX / 2
    &&& a.start - edge(hs, i, f) == b.start - edge(hs, i, !f)
}

#[verifier::opaque]
spec fn unchanged(hs: Seq<LineHunk>, f: bool, line: usize, at: usize, i: int) -> bool {
    &&& 0 <= i <= hs.len()
    &&& edge(hs, i, f) <= line
    &&& at as int == line - edge(hs, i, f) + edge(hs, i, !f)
    &&& i == hs.len() || line < source(hs[i], f).start
}

spec fn maps_to(hs: Seq<LineHunk>, f: bool, line: usize, at: usize) -> bool {
    exists |k: int| #[trigger] unchanged(hs, f, line, at, k)
}

proof fn mapped(hs: Seq<LineHunk>, f: bool, line: usize, at: usize, i: int)
    requires unchanged(hs, f, line, at, i)
    ensures maps_to(hs, f, line, at)
{}
"""

CONTRACT = """-> (result: Option<usize>)
    requires
        line <= usize::MAX / 2,
        forall |j: int| 0 <= j < hunks@.len() ==> #[trigger] aligned(hunks@, forward, j),
    ensures
        result.is_none() ==> exists |j: int| #![trigger source(hunks@[j], forward)] 0 <= j < hunks@.len() &&
                source(hunks@[j], forward).start <= line < source(hunks@[j], forward).end,
        result.is_some() ==> maps_to(hunks@, forward, line, result.unwrap()),
{"""

LOOP = """let mut i: usize = 0;
    while i < hunks.len()
        invariant
            i <= hunks.len(),
            line <= usize::MAX / 2,
            forall |j: int| 0 <= j < hunks@.len() ==> #[trigger] aligned(hunks@, forward, j),
            edge(hunks@, i as int, forward) <= line,
            at as int == line - edge(hunks@, i as int, forward) + edge(hunks@, i as int, !forward),
        decreases hunks.len() - i,
    {
        assert(aligned(hunks@, forward, i as int));
        let h = &hunks[i];"""


def instrument(src):
    path = src / "diff.rs"
    text = replace_once(path.read_text(), "pub struct LineHunk {",
                        "#[vstd::prelude::verus_verify]\npub struct LineHunk {")
    path.write_text(text)
    path = src / "diff/staging.rs"
    text = replace_once(path.read_text(), "\nuse super::*;", "\nuse super::*;\nuse vstd::prelude::*;")
    text = replace_once(text, "a.is_empty() || b.is_empty()", "a.start >= a.end || b.start >= b.end")
    text = replace_once(text, "fn touches(", TOUCHES + "\nfn touches(")
    # Keep all decisions and both index updates from the original implementation.
    # Desugar the slice loop to expose its cursor and the two Range lengths to Verus.
    start = text.index("fn carried(")
    end = text.index("\n}", start) + 2
    fn = text[start:end]
    fn = replace_once(fn, "-> Option<usize> {", CONTRACT)
    fn = replace_once(fn, "for h in hunks {", LOOP)
    fn = replace_once(fn, "break;", "proof { reveal(unchanged); mapped(hunks@, forward, line, at, i as int); } return Some(at);")
    fn = replace_once(fn, "return None;", """assert(source(hunks@[i as int], forward).start <= line
                < source(hunks@[i as int], forward).end);
            return None;""")
    fn = replace_once(fn, "at = at + to.len() - from.len();", """at = at + (to.end - to.start) - (from.end - from.start);
        i += 1;""")
    fn = replace_once(fn, "Some(at)\n}", """proof { reveal(unchanged); mapped(hunks@, forward, line, at, i as int); }
    Some(at)
}""")
    comment = text.rindex("\n\n", 0, start) + 2
    path.write_text(text[:comment] + MODEL + text[comment:start] + fn + "\n}\n" + text[end:])
