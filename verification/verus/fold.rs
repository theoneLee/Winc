
verus! {
type Tagged = (Selection, bool);

spec fn flags(s: Seq<Tagged>) -> nat
    decreases s.len(),
{
    if s.len() == 0 { 0 } else {
        flags(s.drop_last()) + (if s.last().1 { 1nat } else { 0nat })
    }
}

// Query coverage of a character (closed=false) or a cursor site (closed=true).
spec fn contains(s: Seq<Tagged>, x: int, closed: bool) -> bool
    decreases s.len(),
{
    s.len() > 0 && (contains(s.drop_last(), x, closed)
        || covers(s.last().0, x) || (closed && x == hi(s.last().0)))
}

spec fn separate(a: Selection, b: Selection) -> bool {
    hi(a) < lo(b) || (hi(a) == lo(b) && lo(a) < hi(a) && lo(b) < hi(b))
}

spec fn normalized(s: Seq<Tagged>) -> bool
    decreases s.len(),
{
    s.len() <= 1 || (separate(s[s.len() - 2].0, s.last().0) && normalized(s.drop_last()))
}

proof fn appended(s: Seq<Tagged>, t: Tagged, x: int, closed: bool)
    ensures
        flags(s.push(t)) == flags(s) + (if t.1 { 1nat } else { 0nat }),
        contains(s.push(t), x, closed) == (contains(s, x, closed) || covers(t.0, x)
            || (closed && x == hi(t.0))),
        normalized(s) && (s.len() == 0 || separate(s.last().0, t.0)) ==> normalized(s.push(t)),
{
    assert(s.push(t).drop_last() =~= s);
}

// Equivalent stack fold after sorting. Vec::last_mut is expressed using a
// pop and pushes. The decision and hull construction are the extracted pair.
fn fold(order: &[Tagged], primary: usize, Ghost(x): Ghost<int>, Ghost(closed): Ghost<bool>)
    -> (out: Vec<Tagged>)
    requires
        primary < order@.len(),
        forall|j: int| 0 <= j < order@.len() ==> #[trigger] order@[j].1 == (j == primary),
        forall|j: int| 0 < j < order@.len() ==> lo(order@[j - 1].0) <= lo(#[trigger] order@[j].0),
    ensures
        1 <= out@.len() <= order@.len(),
        normalized(out@), flags(out@) == 1,
        contains(out@, x, closed) == contains(order@, x, closed),
{
    let mut i = 0usize;
    let mut acc: Vec<Tagged> = Vec::new();
    while i < order.len()
        invariant
            primary < order@.len(),
            forall|j: int| 0 <= j < order@.len() ==> #[trigger] order@[j].1 == (j == primary),
            forall|j: int| 0 < j < order@.len() ==> lo(order@[j - 1].0) <= lo(#[trigger] order@[j].0),
            i <= order@.len(),
            acc@.len() <= i, (i == 0) == (acc@.len() == 0),
            i > 0 ==> lo(acc@.last().0) <= lo(order@[i - 1].0),
            normalized(acc@), flags(acc@) == (if i > primary { 1nat } else { 0nat }),
            contains(acc@, x, closed) == contains(order@.subrange(0, i as int), x, closed),
        decreases order.len() - i,
    {
        let next = order[i];
        proof {
            let input = order@.subrange(0, i as int);
            appended(input, next, x, closed);
            assert(input.push(next) =~= order@.subrange(0, i + 1));
        }
        let ghost prev = acc@;
        match acc.pop() {
            None => {
                proof { appended(acc@, next, x, closed); }
                acc.push(next);
            },
            Some(last) => {
                assert(acc@ == prev.drop_last());
                assert(acc@.push(last) =~= prev);
                assert(normalized(acc@));
                if acc.len() > 0 {
                    assert(separate(acc@.last().0, last.0));
                }
                match pair(last.0, last.1, next.0, next.1) {
                    Some(t) => {
                        proof { appended(acc@, t, x, closed); }
                        acc.push(t);
                    },
                    None => {
                        acc.push(last);
                        proof { appended(acc@, next, x, closed); }
                        acc.push(next);
                    },
                }
            },
        }
        i += 1;
    }
    assert(order@.subrange(0, i as int) =~= order@);
    acc
}
}
