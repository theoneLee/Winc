"""Link::edit -> drain_lsp_changes -> send_changes and diagnostics admission."""
from runner import HERE, ROOT, replace_once
from transitions import between


def project(target):
    crates = ROOT / "crates"
    editor = (crates / "winc-editor/src/document/lsp.rs").read_text()
    app = (crates / "winc-app/src/app/lsp.rs").read_text()
    edit = between(editor, "fn edit(&mut self, text: Option<&Rope>, start: usize, removed: usize, inserted: &str) {", "\n    }")
    # The range computation is separate from the queue. Its result stands for
    # a uniquely labeled event, or None for an unrepresentable endpoint.
    edit = replace_once(edit, """let range = text.and_then(|text| {
                let from = self.encoding.position(text, start)?;
                let to = if removed == 0 {
                    from
                } else {
                    self.encoding.position(text, start + removed)?
                };
                Some(winc_lsp::Range {
                    start: from,
                    end: to,
                })
            });""", "")
    edit = replace_once(edit, """self.pending.push(Change {
                    range,
                    text: inserted.to_owned(),
                });""", "self.pending.push(range);")
    edit = edit.replace("Document::PLUGIN_", "PLUGIN_").replace("inserted.len()", "bytes")
    for variant in ("Full", "Incremental"):
        edit = replace_once(edit, f"self.sync == SyncKind::{variant}", f"matches!(self.sync, SyncKind::{variant})")
    drain = between(editor, "let link = self.lsp.as_mut()?.link_mut(server)?;\n        link.pending_bytes = 0;", "\n    }")
    drain = "link.pending_bytes = 0;" + drain
    drain = replace_once(drain, "std::mem::take(&mut link.full)",
                         "{ let full = link.full; link.full = false; full }")
    drain = replace_once(drain, "self.text.rope().cloned().map(DocumentChanges::Full)", "Some(Batch::Full)")
    drain = replace_once(drain, """Some(DocumentChanges::Incremental(std::mem::take(
                &mut link.pending,
            )))""", """let mut pending = Vec::new();
            std::mem::swap(&mut pending, &mut link.pending);
            Some(Batch::Incremental(pending))""")
    send = between(app, "fn send_changes(client: &Client, doc: &mut Document, sent: &mut Sent) {", "\n}")
    send = replace_once(send, "if let Some(changes) = doc.drain_lsp_changes(sent.server)", "if batch")
    send = replace_once(send, """if matches!(&changes, winc_lsp::DocumentChanges::Full(_))
            && (sent.counts, sent.pulled) != ((0, 0), (0, 0))
            && doc.lsp_diagnostics(0..usize::MAX).next().is_none()
        {
            (sent.counts, sent.pulled) = ((0, 0), (0, 0));
        }""", "")
    send = replace_once(send, "client.did_change(sent.uri.clone(), sent.version, changes);", "")
    send = send.replace("doc.revision", "revision")
    send = replace_once(send, "sent.version.saturating_add(1)",
                        "if sent.version == i32::MAX { i32::MAX } else { sent.version + 1 }")

    install = between(editor, "fn install_diagnostics(", "let items = items.into_iter().filter_map")
    install = install[install.index("if revision"):]
    install = install.replace("self.revision", "current")
    install = replace_once(install, "let (Some(lsp), Some(text)) = (&mut self.lsp, self.text.rope()) else",
                           "if !(attached && rope)")
    install = replace_once(install, "let Some(encoding) = lsp.link_mut(server).map(|link| link.encoding) else",
                           "if !registered")

    code = (HERE / "protocol.rs.in").read_text()
    for const, ty in [("PLUGIN", "u64"), ("PLUGIN_CHANGE_BYTES", "usize"), ("PLUGIN_CHANGES", "usize")]:
        value = between(editor, f"const {const}: {ty} = ", ";")
        code = replace_once(code, f"@{const}@", value)
    for key, part in [("EDIT", edit), ("DRAIN", drain), ("SEND", send), ("ADMIT", install)]:
        code = replace_once(code, f"@{key}@", part)
    target.write_text(code)
