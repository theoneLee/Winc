"""Attach specs without changing the tracked Rust files."""
from runner import annotate, replace_once

OBSERVERS = """
verus! {
    impl History {
        pub closed spec fn saved(&self) -> Option<u64> { self.saved_version }
        pub closed spec fn locked_unit(&self) -> bool { self.sealed }
        pub closed spec fn stacks(&self) -> (Seq<Transaction>, Seq<Transaction>) {
            (self.undo@, self.redo@)
        }
        pub closed spec fn current(&self) -> u64 {
            if self.undo@.len() == 0 { self.base_version } else { self.undo@.last().version }
        }
        pub closed spec fn grouping(&self) -> (u32, bool) { (self.groups, self.grouped) }
    }
}
"""

HISTORY = {
    "version": "r => ensures r == self.current()",
    "has_changes": "r => ensures r == (self.stacks().0.len() > 0 || self.stacks().1.len() > 0)",
    "is_dirty": "r => ensures r == (self.saved() != Some(self.current()))",
    "mark_saved": """ensures
        final(self).saved() == Some(old(self).current()),
        final(self).locked_unit(),
        final(self).current() == old(self).current(),
        final(self).stacks() == old(self).stacks(),""",
    "mark_unsaved": """ensures
        final(self).saved() == None,
        final(self).locked_unit(),
        final(self).stacks() == old(self).stacks(),
        final(self).current() == old(self).current(),""",
    "seal": """r => ensures
        r == old(self).current(),
        final(self).current() == r,
        final(self).saved() == old(self).saved(),
        final(self).locked_unit(),""",
    "mark_saved_version": """ensures
        final(self).saved() == Some(version),
        final(self).current() == old(self).current(),
        final(self).stacks() == old(self).stacks(),
        version != old(self).current() ==> final(self).saved() != Some(final(self).current()),""",
    "clear": """ensures
        final(self).saved() == Some(0),
        final(self).current() == 0,
        final(self).stacks().0.len() == 0,
        final(self).stacks().1.len() == 0,
        final(self).locked_unit(),""",
    "is_grouped": "r => ensures r == (self.grouping().0 > 0 && self.grouping().1)",
    "begin_group": """ensures
        final(self).grouping().0 == (if old(self).grouping().0 < u32::MAX {
            old(self).grouping().0 as int + 1 } else { u32::MAX as int }),
        final(self).grouping().1 == (old(self).grouping().0 > 0 && old(self).grouping().1),
        final(self).stacks() == old(self).stacks(),""",
    "end_group": """ensures
        final(self).grouping().0 == (if old(self).grouping().0 == 0 {
            0int } else { old(self).grouping().0 as int - 1 }),
        final(self).locked_unit() == (old(self).locked_unit() ||
            (old(self).grouping().0 == 1 && old(self).grouping().1)),
        final(self).stacks() == old(self).stacks(),""",
}

SELECTION = {
    "point": "r => ensures r.anchor == pos && r.head == pos",
    "new": "r => ensures r.anchor == anchor && r.head == head",
    "from": "r => ensures r == (if self.anchor <= self.head { self.anchor } else { self.head })",
    "to": "r => ensures r == (if self.anchor >= self.head { self.anchor } else { self.head })",
    "range": """r => ensures r.start <= r.end,
        (r.start == self.anchor && r.end == self.head)
        || (r.start == self.head && r.end == self.anchor)""",
    "is_empty": "r => ensures r == (self.anchor == self.head)",
    "moved_to": "r => ensures r.head == pos, r.anchor == (if extend { self.anchor } else { pos })",
    "clamped": """r => ensures
        r.anchor == (if self.anchor <= len { self.anchor } else { len }),
        r.head == (if self.head <= len { self.head } else { len })""",
}


def mark_type(text, declaration):
    return replace_once(text, declaration, "#[verus_verify]\n" + declaration)


def instrument(src):
    edit = src / "editing"
    path = edit / "selection.rs"
    text = replace_once(path.read_text(), "use std::ops::Range;", "use std::ops::Range;\nuse vstd::prelude::*;")
    text = mark_type(mark_type(text, "pub struct Selection {"), "impl Selection {")
    for name, spec in SELECTION.items():
        text = annotate(text, f"pub fn {name}(", spec)
    path.write_text(text)

    path = edit / "edit.rs"
    text = replace_once(path.read_text(), "use ropey::RopeSlice;", """use ropey::RopeSlice;
use vstd::prelude::*;
verus! {
    // Transaction carries an opaque timestamp. No clock operations are assumed.
    #[verus::trusted]
    #[verifier::external_type_specification]
    #[verifier::external_body]
    pub struct ExInstant(std::time::Instant);
}""")
    for item in ("pub struct Transaction {", "pub enum EditKind {", "pub struct Change {"):
        text = mark_type(text, item)
    path.write_text(text)

    path = edit / "edit/history.rs"
    text = replace_once(path.read_text(), "impl History {", OBSERVERS + "impl History {")
    for item in ("pub struct History {", "struct Provisional {"):
        text = mark_type(text, item)
    # vstd lacks Option::map_or for this closure. Refuse any change to that exact expression.
    text = replace_once(text, "self.undo.last().map_or(self.base_version, |t| t.version)",
                        "match self.undo.last() { Some(t) => t.version, None => self.base_version }")
    for name, spec in HISTORY.items():
        text = annotate(text, f"pub fn {name}(", spec)
    path.write_text(text)
    print(f"Instrumented {len(SELECTION)} Selection and {len(HISTORY)} History methods", flush=True)
