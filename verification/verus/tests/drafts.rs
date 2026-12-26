// Added only to a temporary copy of document/tests.rs.
#[test]
fn verus_draft_saved_before_restore_must_not_clean_new_text() {
    let dir = scratch("draft-version-reuse");
    let path = dir.join("document.txt");
    fs::write(&path, "baseline").unwrap();
    let mut doc = Document::open(DocumentId(1), path.clone()).unwrap();
    let copy = dir.join("snapshot");
    doc.restore_draft("first", Selection::point(0), false)
        .unwrap();
    let pending = doc.begin_handed_save(&copy).unwrap();

    doc.restore_draft("second", Selection::point(0), false)
        .unwrap();
    assert!(doc.is_dirty());
    fs::copy(&copy, pending.target()).unwrap();
    doc.finish_save(pending.finish(Ok(()))).unwrap();
    assert_eq!(fs::read_to_string(path).unwrap(), "first");
    assert_eq!(doc.text().rope().unwrap().to_string(), "second");
    fs::remove_dir_all(dir).unwrap();
    assert!(doc.is_dirty(), "dirty mismatch: reused draft version");
}

#[test]
fn verus_draft_ordinary_save_can_undo_to_saved_version() {
    let dir = scratch("draft-ordinary");
    let path = dir.join("document.txt");
    fs::write(&path, "baseline").unwrap();
    let mut doc = Document::open(DocumentId(1), path).unwrap();
    let copy = dir.join("snapshot");
    doc.execute(Command::Insert("A".into()), 10, 4);
    let pending = doc.begin_handed_save(&copy).unwrap();
    doc.execute(Command::Insert("B".into()), 10, 4);
    fs::copy(&copy, pending.target()).unwrap();
    doc.finish_save(pending.finish(Ok(()))).unwrap();
    assert!(doc.is_dirty());
    doc.execute(Command::Undo, 10, 4);
    assert!(!doc.is_dirty());
    doc.execute(Command::Redo, 10, 4);
    assert!(doc.is_dirty());
    fs::remove_dir_all(dir).unwrap();
}
