// Appended to document/lsp/tests.rs. Fixed seed, no external language server.
#[test]
fn verus_shadow_edit_undo_redo() {
    let samples = [
        "ab cd \nefgh",
        "a😀b\n中\tc\r\nd",
        "abc  def     ghi\n\n\n\n ",
        "abc\ndef\nghi\njkl\nmno",
        "\na\r\nb\nc\r\nd\n",
        "\r\n\r\n\r\n",
        "0 \r1\n2\r\n3",
    ];
    let mut seed = 53u64;
    let mut rng = |n: usize| {
        seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1);
        (seed >> 32) as usize % n
    };
    let mut batches = 0;
    let mut full = 0;
    for case in 0..25_000 {
        let encoding = [
            PositionEncoding::Utf16,
            PositionEncoding::Utf32,
            PositionEncoding::Utf8,
        ][case % 3];
        let initial = samples[rng(samples.len())];
        let mut doc = document(initial);
        let mut shadow = doc
            .attach_lsp(SERVER, encoding, SyncKind::Incremental)
            .unwrap();
        let n = initial.chars().count() + 1;
        let count = 2 + rng(6);
        let mut cursors = Vec::new();
        for _ in 0..count {
            let a = rng(n);
            cursors.push(Selection::new(a, if rng(3) == 0 { rng(n) } else { a }));
        }
        doc.set_selections(cursors, rng(count));
        let before = doc.selections();
        let keys: Vec<_> = (0..1 + rng(4)).map(|_| rng(15)).collect();
        let mut sync = |doc: &mut Document| {
            match doc.drain_lsp_changes(SERVER) {
                Some(DocumentChanges::Full(text)) => {
                    full += 1;
                    shadow = text;
                }
                Some(DocumentChanges::Incremental(changes)) => {
                    batches += 1;
                    for change in &changes {
                        let range = encoding.char_range(&shadow, change.range).unwrap();
                        shadow.replace(range.start, range.len(), &change.text);
                    }
                }
                None => {}
            }
            assert_eq!(
                doc.text().rope(),
                Some(&shadow),
                "shadow {case} {initial:?} {before:?} {keys:?}"
            );
            assert!(doc.drain_lsp_changes(SERVER).is_none());
        };
        for &key in &keys {
            let cmd = match key {
                0 | 1 => Command::Insert("z".into()),
                2 => Command::Insert("🙂".into()),
                3 | 4 => Command::Backspace { word: key == 3 },
                5 | 6 => Command::Delete { word: key == 5 },
                7 => Command::DeleteLine,
                8 => Command::JoinLines,
                9 => Command::Insert(" ".into()),
                10 => Command::Insert("2\n".into()),
                11 | 12 => Command::MoveLines { down: key == 11 },
                _ => Command::CopyLines { down: key == 13 },
            };
            doc.execute(cmd, 10, 4);
        }
        sync(&mut doc);
        let edited = doc.text().rope().unwrap().clone();
        for _ in &keys {
            doc.execute(Command::Undo, 10, 4);
            sync(&mut doc);
        }
        assert_eq!(
            doc.text().rope().unwrap(),
            initial,
            "undo {case} {initial:?} {before:?} {keys:?}"
        );
        for _ in &keys {
            doc.execute(Command::Redo, 10, 4);
            sync(&mut doc);
        }
        assert_eq!(
            doc.text().rope(),
            Some(&edited),
            "redo {case} {initial:?} {before:?} {keys:?}"
        );
    }
    println!("matrix 25000 edit sequences, {batches} incremental batches, {full} full snapshots");
    assert!(batches > 0 && full > 0);
}
