#[test]
fn verus_paste_distributes_logical_lines() {
    let mut failures = [0; 2];
    for a in ["\n", "\r\n", "\r"] {
        for b in ["\n", "\r\n", "\r"] {
            for whole in [false, true] {
                let mut doc = Document::from_text(DocumentId(1), "a\nb\nc");
                let (command, expected, points) = if whole {
                    (
                        Command::InsertLinesAbove(format!("1{a}2{b}3\n")),
                        "1\na\n2\nb\n3\nc",
                        [0, 2, 4],
                    )
                } else {
                    (
                        Command::Paste(format!("1{a}2{b}3")),
                        "a1\nb2\nc3",
                        [1, 3, 5],
                    )
                };
                doc.set_selections(points.map(Selection::point).to_vec(), 1);
                let before = doc.selections();
                doc.execute(command, 10, 4);
                let after = doc.text().rope().unwrap().to_string();
                if after != expected {
                    if failures[usize::from(whole)] == 0 {
                        println!("matrix whole={whole} {a:?} {b:?} resulted in {after:?}");
                    }
                    failures[usize::from(whole)] += 1;
                }
                doc.execute(Command::Undo, 10, 4);
                assert_eq!(doc.text().rope().unwrap(), "a\nb\nc");
                assert_eq!(doc.selections(), before);
                doc.execute(Command::Redo, 10, 4);
                assert_eq!(doc.text().rope().unwrap(), after.as_str());
            }
        }
    }
    println!("matrix 18 paste cases, failures [inline, whole] = {failures:?}");
    assert_eq!(
        failures, [0; 2],
        "paste mismatch: lone CR in multi-cursor input"
    );
}
