"""Extract position arithmetic. Container effects and string lengths are projected."""
from runner import HERE, ROOT, annotate, replace_once
from transitions import between


def instrument(src):
    path = src / "text/lines.rs"
    lines = replace_once(path.read_text(), "use super::Advance;", "use super::Advance;\nuse vstd::prelude::*;")
    lines = replace_once(lines, "pub enum LineEnding {", "#[verus_verify]\npub enum LineEnding {")
    lines = annotate(lines, "fn pick_ending(", """r => ensures
        (r == LineEnding::Lf) == (lf >= crlf && lf >= cr),
        (r == LineEnding::CrLf) == (crlf > lf && crlf >= cr),
        (r == LineEnding::Cr) == (cr > lf && cr > crlf),""")
    path.write_text(lines)

    path = src / "editing/selection.rs"
    selection = path.read_text()
    for anchor in ["(s, i == primary)", "order.sort_by_key(|(s, _)| (s.from(), s.to()));",
                   "for (next, is_primary) in order {", "merged.iter().position(|&(_, p)| p).unwrap_or(0)"]:
        if selection.count(anchor) != 1:
            raise ValueError("Review selection ordering and primary tags")
    pair = between(selection, "            continue;\n        };", "\n    }\n\n    let primary")
    pair = pair.replace("*last", "last")
    pair = replace_once(pair, "last_primary |= is_primary;", "last_primary = last_primary || is_primary;\n            Some((last, last_primary))")
    pair = replace_once(pair, "merged.push((next, is_primary));", "None")

    edit = (src / "editing/edit.rs").read_text()
    shift = between(edit, "pub fn shift_selection(", "\n}")
    scalar = between(shift, "let inserted = change.inserted.chars().count();", "\n        }")
    scalar = replace_once(scalar, "continue;", "return pos;").replace("change.start", "start")
    bias = "let anchor_is_from" + between(shift, "let anchor_is_from", "\n\n    Selection::new")
    ends = shift[shift.index("    Selection::new("):].replace("map(selection.", "map(n, start, removed, inserted, selection.")

    cursors = ROOT / "crates/winc-editor/src/editing/cursors"
    limit = cursors.with_suffix(".rs").read_text()
    cap = between(limit, "if self.cursor_memory.capped {", "\n        }")
    cap = replace_once(cap, """selections = selections.split_off(start);
            selections.truncate(MAX_CURSORS);
            goals = goals.split_off(start);
            goals.truncate(MAX_CURSORS);""", """let count = (n - start).min(MAX_CURSORS);""")
    bound = between(limit, "pub const MAX_CURSORS: usize = ", ";")
    positions = (cursors / "positions.rs").read_text()
    suffix = between(positions, "let removed = change.removed.chars().count() as isize;", "\n        }")
    suffix = suffix.replace("change.start", "start").replace("change.inserted.chars().count()", "inserted")

    drag = between(edit, "pub fn drop_text(", "\n}")
    bounds = "let inside =" + between(drag, "let inside =", "\n    let dragged")
    bounds = bounds.replace("text.end_pos()", "n").replace("(from..=to).contains(&at)", "from <= at && at <= to")
    target = "let start =" + between(drag, "let start =", "\n        let remove")

    spec = (HERE / "geometry.rs.in").read_text()
    for key, body in [("PAIR", pair), ("SCALAR", scalar), ("BIAS", bias), ("ENDS", ends),
                      ("CAP", cap), ("LIMIT", bound), ("SUFFIX", suffix),
                      ("BOUNDS", bounds), ("TARGET", target)]:
        spec = replace_once(spec, "@" + key + "@", body)
    path.write_text(selection + spec + (HERE / "fold.rs").read_text())


def witnesses(src, out):
    """Check source anchors before proving the reduced line-coordinate decisions."""
    edit = (src / "editing/edit.rs").read_text()
    cursors = (ROOT / "crates/winc-editor/src/editing/cursors.rs").read_text()
    normalize = (ROOT / "crates/winc-editor/src/editing/command.rs").read_text()
    for fragment in (
        "pos.saturating_add_signed(shift).min(text.end_pos())",
        "Selection::new(moved(selection.anchor), moved(selection.head))",
        "format!(\"{neighbor}{separator}{block}\")",
        "format!(\"{block}{separator}{neighbor}\")",
        "(text.line_start(first), inserted, selection)",
        "let after = Selection::new(selection.anchor + offset, selection.head + offset);",
    ):
        if edit.count(fragment) != 1:
            raise ValueError(f"Review line endpoint {fragment!r}")
    if edit.count("let shift = neighbor.chars().count() + separator.chars().count();") != 2:
        raise ValueError("Review line movement")
    for fragment in (r"text.split_inclusive('\n')", r"text.split('\n')", "pieces.len() == count && count > 1"):
        if cursors.count(fragment) != 1:
            raise ValueError(f"Review clipboard split {fragment!r}")
    if r'''s.replace("\r\n", "\n").replace('\r', "\n")''' not in normalize:
        raise ValueError("Review newline normalization")
    doc = (ROOT / "crates/winc-editor/src/document.rs").read_text()
    dirty = between(doc, "pub fn is_dirty(&self) -> bool {", "\n    }")
    dirty = dirty.replace("self.history.is_dirty()", "history_dirty")
    dirty = dirty.replace("self.path.is_none()", "untitled").replace("self.empty_origin", "empty_origin")
    dirty = dirty.replace("self.text.end_pos()", "n")
    backup = (ROOT / "crates/winc-editor/src/backup.rs").read_text()
    wanted = between(backup, "pub fn wanted(doc: &Document) -> bool {", "\n    }")
    wanted = replace_once(wanted, "doc.text_editable() && doc.title.is_none() && doc.text().rope().is_some()", "eligible")
    provisional = (ROOT / "crates/winc-editor/src/document/provisional.rs").read_text()
    if between(provisional, "pub fn was_dirty(&self) -> bool {", "\n    }").strip() != "self.history.was_dirty()":
        raise ValueError("Review backup dirty predicate")
    code = (HERE / "editor_witnesses.rs.in").read_text()
    code = replace_once(code, "@DIRTY@", dirty)
    code = replace_once(code, "@WANTED@", wanted.replace("doc.was_dirty()", "history_dirty"))
    out.write_text(code)
