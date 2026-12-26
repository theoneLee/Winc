"""Slice the LSP gates out of winc-app. No UI, process or async runtime in the proof."""
from textwrap import dedent
from runner import ROOT, replace_once

APP = ROOT / "crates/winc-app/src/app"


def section(text, start, end):
    if text.count(start) != 1:
        raise ValueError(f"Review LSP anchor: {start!r}")
    i = text.index(start)
    return text[i:text.index(end, i) + len(end)]


def project(target):
    session = (APP / "lsp.rs").read_text()
    receive = (APP / "lsp/receive.rs").read_text()
    workspace = (APP / "lsp/workspace.rs").read_text()
    sent = section(session, "struct Sent {", "\n}")
    for field in ("synced: bool,", "version: i32,", "revision: u64,"):
        if sent.count("\n    " + field) != 1:
            raise ValueError(f"Review Sent.{field}")
    version = section(session, "fn version_stale(", "\n    }")
    version = replace_once(version, "version.is_some_and(|version| version != self.version)",
                           "matches!(version, Some(v) if v != self.version)")
    unsent = section(session, "fn has_unsent_edits(", "\n    }")
    regressed = section(receive, "fn regressed(", "\n}")
    diagnostics = section(receive, "if regressed(sent.diagnostic_version, diagnostics.version)",
                          "sent.diagnostic_version = Some(version);\n    }")
    diagnostics = replace_once(diagnostics, """let Some(doc) = editor.document_mut(id) else {
        return (None, true);
    };""", "if !present { return false; }")
    diagnostics = replace_once(diagnostics,
        "doc.set_lsp_diagnostics(sent.server, sent.revision, diagnostics.items.clone())", "applied")
    if diagnostics.count("return (None, false);") != 2:
        raise ValueError("Review diagnostic rejection paths")
    diagnostics = diagnostics.replace("return (None, false);", "return false;")
    prepare = dedent(section(workspace, "                let stale = match sent {",
                             "if stale || edited {\n                    return None;\n                }"))
    # The value from the lookup is an arbitrary optional revision. The predicate
    # below must protect the document for every possible lookup result.
    prepare = replace_once(prepare, """(synced.iter().find(|(id, _)| *id == doc.id))
            .map_or(doc.is_dirty(), |&(_, revision)| revision != doc.revision)""",
                           "match synced { None => doc.is_dirty(), Some(rev) => rev != doc.revision }")
    prepare = replace_once(prepare, "return None;", "return false;")
    commit = section(workspace, "doc.revision == job.revision", "&& !doc.in_provisional()")
    commit = replace_once(commit, "doc.readonly_reason().is_none()", "!doc.readonly")
    commit = replace_once(commit, "doc.in_provisional()", "doc.provisional")
    code = (ROOT / "verification/verus/lsp.rs.in").read_text()
    for name, body in {"VERSION": version, "UNSENT": unsent, "REGRESSED": regressed,
                       "DELIVERY": diagnostics, "PREPARE": prepare, "COMMIT": commit}.items():
        code = replace_once(code, f"// @{name}@", body)
    target.write_text(code)
