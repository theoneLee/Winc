"""Project the document revision suffix check and byte-edit span composition."""
from runner import HERE, ROOT, replace_once
from transitions import between


def project(target):
    src = (ROOT / "crates/winc-editor/src/document/edits.rs").read_text()
    check = between(src, "fn since(&self, revision: u64, current: u64)", "\n    }")
    if ".rev()\n            .take_while(|e| e.revision > revision)\n            .count();" not in check:
        raise ValueError("Review the reverse suffix scan")
    gate = between(check, ".count();", "\n            .then(").strip()
    if ".then(|| self.0.iter().skip(self.0.len() - count))" not in check:
        raise ValueError("Review suffix indexing")
    body = between(src, "pub(crate) fn then(&self, next: &ByteEdit) -> Option<ByteEdit> {", "\n    }")
    back = between(body, "let back = |at: usize, inside: usize| {", "\n        };")
    body = replace_once(body, "let back = |at: usize, inside: usize| {" + back + "\n        };", "")
    back = back.replace("self.new.start", "a.start").replace("self.new.end", "a.new")
    back = replace_once(back, "at.checked_add_signed(-grown)", "Some(translate(at, -grown))")
    for source, dest in [("self.", "a."), ("next.", "b.")]:
        body = body.replace(source, dest)
    body = body.replace(".old.start", ".start").replace(".new.end", ".new").replace(".old.end", ".old")
    body = body.replace("back(b.", "back(a, grown, b.").replace(")?);", ").unwrap());")
    body = replace_once(body, """let new_end = end
            .checked_add_signed(grown)?
            .checked_add_signed(next_grown)?;""",
                        "let new_end = translate(translate(end, grown), next_grown);")
    body = replace_once(body, """Some(ByteEdit {
            old: start..end,
            new: start..new_end,
        })""", "Span { start, old: end, new: new_end }")
    code = (HERE / "revisions.rs.in").read_text()
    for name, part in [("GATE", gate), ("BACK", back), ("BODY", body)]:
        code = replace_once(code, "@" + name + "@", part)
    target.write_text(code)
