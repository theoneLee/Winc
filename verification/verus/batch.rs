// Character-level model of Change::apply/revert and Transaction::apply/revert.
// Coordinates refer to the state immediately before each edit. No assumption
// that successive edits use disjoint or sorted ranges.
use vstd::prelude::*;
verus! {
struct Edit {
    at: int,
    removed: Seq<char>,
    inserted: Seq<char>,
}

spec fn replace(s: Seq<char>, at: int, n: int, new: Seq<char>) -> Seq<char> {
    s.subrange(0, at) + new + s.subrange(at + n, s.len() as int)
}

spec fn fits(s: Seq<char>, e: Edit) -> bool {
    0 <= e.at && e.at + e.removed.len() <= s.len()
        && s.subrange(e.at, e.at + e.removed.len()) == e.removed
}

spec fn apply(s: Seq<char>, e: Edit) -> Seq<char> {
    replace(s, e.at, e.removed.len() as int, e.inserted)
}

spec fn revert(s: Seq<char>, e: Edit) -> Seq<char> {
    replace(s, e.at, e.inserted.len() as int, e.removed)
}

proof fn inverse(s: Seq<char>, e: Edit)
    requires fits(s, e),
    ensures
        apply(s, e).len() == s.len() - e.removed.len() + e.inserted.len(),
        apply(s, e).subrange(e.at, e.at + e.inserted.len()) == e.inserted,
        revert(apply(s, e), e) == s,
{
    let written = apply(s, e);
    assert(written.subrange(e.at, e.at + e.inserted.len()) =~= e.inserted);
    let restored = revert(written, e);
    assert forall|i: int| 0 <= i < s.len() implies #[trigger] restored[i] == s[i] by {
        if i < e.at {
            assert(written[i] == s[i]);
        } else if i < e.at + e.removed.len() {
            assert(e.removed[i - e.at] == s[i]);
        } else {
            assert(written[i - e.removed.len() + e.inserted.len()] == s[i]);
        }
    }
    assert(restored =~= s);
}

spec fn forward(s: Seq<char>, edits: Seq<Edit>) -> Seq<char>
    decreases edits.len(),
{
    if edits.len() == 0 { s }
    else { apply(forward(s, edits.drop_last()), edits.last()) }
}

spec fn valid(s: Seq<char>, edits: Seq<Edit>) -> bool
    decreases edits.len(),
{
    edits.len() == 0 || (valid(s, edits.drop_last())
        && fits(forward(s, edits.drop_last()), edits.last()))
}

spec fn reverse(s: Seq<char>, edits: Seq<Edit>) -> Seq<char>
    decreases edits.len(),
{
    if edits.len() == 0 { s }
    else { reverse(revert(s, edits.last()), edits.drop_last()) }
}

proof fn round_trip(s: Seq<char>, edits: Seq<Edit>)
    requires valid(s, edits),
    ensures
        reverse(forward(s, edits), edits) == s,
        forward(reverse(forward(s, edits), edits), edits) == forward(s, edits),
    decreases edits.len(),
{
    if edits.len() > 0 {
        inverse(forward(s, edits.drop_last()), edits.last());
        round_trip(s, edits.drop_last());
    }
}
}
