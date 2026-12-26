#[test]
fn verus_links_fallback_is_exact_and_draining_is_idempotent() {
    for bytes in [false, true] {
        let mut doc = document("seed");
        doc.attach_plugin(1).unwrap();
        doc.attach_lsp(SERVER, PositionEncoding::Utf16, SyncKind::Incremental)
            .unwrap();
        let stale = doc.revision;
        let count = if bytes { 1 } else { Document::PLUGIN_CHANGES };
        let text = if bytes {
            "ab中🙂12x345\n".repeat(Document::PLUGIN_CHANGE_BYTES / 16)
        } else {
            "a".to_owned()
        };
        if bytes {
            assert_eq!(text.len(), Document::PLUGIN_CHANGE_BYTES);
        }
        for _ in 0..count {
            doc.execute(Command::Insert(text.clone()), 10, 4);
        }
        assert!(
            matches!(doc.plugin_changes(1), Some(DocumentChanges::Incremental(v)) if v.len() == count)
        );
        doc.execute(Command::Insert("x".into()), 10, 4);
        assert!(
            matches!(doc.drain_plugin_changes(1), Some(DocumentChanges::Full(v)) if Some(&v) == doc.text().rope())
        );
        assert!(doc.drain_plugin_changes(1).is_none());
        assert!(
            matches!(doc.drain_lsp_changes(SERVER), Some(DocumentChanges::Incremental(v)) if v.len() == count + 1)
        );
        assert!(doc.drain_lsp_changes(SERVER).is_none());
        assert!(!doc.set_lsp_diagnostics(SERVER, stale, vec![]));
        assert!(doc.set_lsp_diagnostics(SERVER, doc.revision, vec![]));
        doc.detach_lsp(SERVER);
        assert!(!doc.set_lsp_diagnostics(SERVER, doc.revision, vec![]));
    }
}
