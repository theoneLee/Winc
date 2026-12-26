"""Project semantic-token delta validation and count materialized u32 values."""
from runner import HERE, ROOT, replace_once
from transitions import between


def project(target):
    source = (ROOT / "crates/winc-app/src/app/lsp/semantic.rs").read_text()
    raw = between(source, "edits.sort_by_key(|edit| edit.start);\n    let mut check = 0_usize;", "\n    Some(data)")
    validation = "let mut check = 0_usize;" + raw[:raw.index("    for edit in &edits {")]
    body = between(raw, "    for edit in &edits {", "\n    }")
    length = between(raw, "    let len = ", "\n    let mut data = Vec::with_capacity(len);")
    # Verus does not need the ordering/sorting implementation. Include rejected
    # permutations in the domain and check both loops over the same sequence.
    for expression in ["edit.start.checked_add(edit.delete)", "inserted.checked_add(edit.data.len())"]:
        body = replace_once(body, expression + "?",
                            "match " + expression + " { Some(v) => v, None => return None }")
    body = body.replace("previous.len()", "n")
    length = replace_once(length, "(previous.len() - deleted).checked_add(inserted)?;",
                          "match (n - deleted).checked_add(inserted) { Some(v) => v, None => return None };")
    fill = between(raw, "    for edit in edits {", "\n    }")
    fill = replace_once(fill, "data.extend_from_slice(&previous[from..edit.start]);",
                        "assert(from <= edit.start <= n);\n        proof { written = written + edit.start - from; }")
    fill = replace_once(fill, "data.extend(edit.data);",
                        "proof { written = written + edit.data@.len(); }")
    if not raw.endswith("    data.extend_from_slice(&previous[from..]);"):
        raise ValueError("Review semantic delta tail")
    spec = (HERE / "deltas.rs.in").read_text()
    for key, text in [("INIT", validation), ("CHECK", body), ("LEN", length), ("FILL", fill)]:
        spec = replace_once(spec, "@" + key + "@", text)
    target.write_text(spec)
