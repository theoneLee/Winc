#[test]
fn verus_backup_empty_untitled_is_clean() {
    use crate::backup::Backups;
    let mut doc = Document::empty(DocumentId(1));
    doc.execute(Command::Insert("a".into()), 10, 4);
    assert!(Backups::wanted(&doc));
    doc.execute(Command::Backspace { word: false }, 10, 4);
    assert_eq!(doc.text().rope().unwrap(), "");
    assert!(!doc.is_dirty());
    let dir = scratch("empty-backup");
    let backups = Backups::new(&dir, None);
    let empty = backups.snapshot(&doc, "empty", 0);
    if let Some(snapshot) = &empty {
        snapshot.write().unwrap();
        let entries = backups.read_all();
        assert_eq!(entries.len(), 1);
        assert_eq!(entries[0].text().unwrap(), "");
    }
    fs::remove_dir_all(dir).unwrap();
    assert!(empty.is_none(), "backup mismatch: clean empty untitled");
}

#[test]
fn verus_backup_uses_pre_preview_text() {
    use crate::backup::Backups;
    let mut doc = Document::empty(DocumentId(1));
    doc.execute(Command::Insert("x".into()), 10, 4);
    doc.begin_provisional();
    doc.execute_provisional(
        Command::Backspace { word: false },
        10,
        4,
        Default::default(),
    );
    assert!(!doc.is_dirty());
    assert!(Backups::wanted(&doc));
    assert_eq!(doc.rope_before_provisional().unwrap(), "x");
}
