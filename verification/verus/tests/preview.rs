// Appended to winc-core's editing/edit/tests.rs in a throwaway copy.
fn over_budget_preview() -> (History, Rope) {
    let mut history = History::default();
    let mut rope = Rope::from_str("seed");
    history.begin_provisional();
    for (before, after, capacity) in [("seed", "alpha", 5), ("alpha", "beta", 64 << 20)] {
        // The real history budget is based on String capacity, not its length.
        let mut inserted = String::with_capacity(capacity);
        inserted.push_str(after);
        let tx = Transaction::new(
            vec![Change {
                start: 0,
                removed: before.into(),
                inserted,
            }],
            Selection::point(0),
            Selection::point(0),
            EditKind::Other,
        );
        tx.apply(&mut rope);
        history.push(tx);
    }
    assert_eq!(rope.to_string(), "beta");
    (history, rope)
}

#[test]
fn verus_preview_cancel() {
    let (mut history, mut rope) = over_budget_preview();
    assert_eq!(history.end_provisional(&mut rope), Some(0));
    let actual = (rope.to_string(), history.version(), history.is_dirty());
    assert_eq!(actual, ("seed".into(), 0, false), "preview cancel mismatch");
}

#[test]
fn verus_preview_snapshot() {
    let (history, rope) = over_budget_preview();
    let mut snapshot = rope.clone();
    history.revert_provisional_in(&mut snapshot);
    assert_eq!(snapshot.to_string(), "seed", "preview snapshot mismatch");
    assert_eq!(rope.to_string(), "beta");
    assert!(!history.was_dirty());
}

#[test]
fn verus_preview_keep_enforces_limit() {
    let (mut history, mut rope) = over_budget_preview();
    history.keep_provisional();
    assert!(!history.in_provisional());
    assert_eq!(history.undo.len(), 1);
    history.undo(&mut rope).unwrap();
    assert_eq!(rope.to_string(), "alpha");
    assert!(history.undo(&mut rope).is_none());
}
