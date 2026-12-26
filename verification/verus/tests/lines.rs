// Each endpoint is a Unicode scalar offset. The expected range always
// terminates at the start of the following line, including its full separator.
#[test]
fn verus_line_commands_keep_whole_line_selection() {
    let mut failures = [0; 4];
    let mut cases = 0;
    for old in ["\n", "\r\n", "\r"] {
        for new in [LineEnding::Lf, LineEnding::CrLf, LineEnding::Cr] {
            let sep = new.as_str();
            for block in ["A", "中🙂", "a\nb"] {
                for reversed in [false, true] {
                    for op in 0..4 {
                        let (source, prefix, suffix, dest, cmd) = match op {
                            0 => (
                                format!("{block}{old}B{sep}C"),
                                format!("B{old}"),
                                "C".into(),
                                sep,
                                Command::MoveLines { down: true },
                            ),
                            1 => (
                                format!("B{sep}{block}{old}C"),
                                String::new(),
                                format!("B{old}C"),
                                sep,
                                Command::MoveLines { down: false },
                            ),
                            2 => (
                                format!("{block}{old}C"),
                                String::new(),
                                format!("{block}{old}C"),
                                sep,
                                Command::CopyLines { down: false },
                            ),
                            _ => (
                                format!("{block}{old}C"),
                                format!("{block}{sep}"),
                                "C".into(),
                                old,
                                Command::CopyLines { down: true },
                            ),
                        };
                        let selection = |start: usize, end: usize| {
                            if reversed {
                                Selection::new(end, start)
                            } else {
                                Selection::new(start, end)
                            }
                        };
                        let from = if op == 1 { 1 + sep.chars().count() } else { 0 };
                        let before =
                            selection(from, from + block.chars().count() + old.chars().count());
                        let mut doc = Document::from_text(DocumentId(1), &source);
                        doc.line_ending = new;
                        doc.set_selections(vec![before], 0);
                        doc.execute(cmd, 10, 4);
                        let text = format!("{prefix}{block}{dest}{suffix}");
                        assert_eq!(doc.text().rope().unwrap(), text.as_str());
                        let start = prefix.chars().count();
                        let wanted =
                            selection(start, start + block.chars().count() + dest.chars().count());
                        let after = doc.selection;
                        doc.execute(Command::Insert("X".into()), 10, 4);
                        let replaced = doc.text().rope().unwrap().to_string();
                        doc.execute(Command::Undo, 10, 4);
                        assert_eq!(doc.text().rope().unwrap(), text.as_str());
                        doc.execute(Command::Undo, 10, 4);
                        assert_eq!(doc.text().rope().unwrap(), source.as_str());
                        assert_eq!(doc.selection, before);
                        doc.execute(Command::Redo, 10, 4);
                        assert_eq!(doc.selection, after);
                        assert_eq!(doc.text().rope().unwrap(), text.as_str());
                        if after != wanted || replaced != format!("{prefix}X{suffix}") {
                            if failures[op] == 0 {
                                println!(
                                    "matrix op {op} {source:?}, got {after:?}, want {wanted:?}, replaced {replaced:?}"
                                );
                            }
                            failures[op] += 1;
                        }
                        cases += 1;
                    }
                }
            }
        }
    }
    assert_eq!(cases, 216);
    println!(
        "matrix {cases} line commands, failures [move down, move up, copy up, copy down] = {failures:?}"
    );
    assert_eq!(
        failures, [0; 4],
        "selection mismatch: changed terminator width"
    );
}

#[test]
fn verus_line_group_tracks_the_end_of_the_last_member() {
    let mut doc = Document::from_text(DocumentId(1), "A\nB\r\nC\nD");
    doc.set_selections(vec![Selection::point(0), Selection::new(5, 2)], 1);
    doc.execute(Command::MoveLines { down: true }, 10, 4);
    assert_eq!(doc.text().rope().unwrap(), "C\r\nA\nB\nD");
    assert_eq!(
        doc.selections(),
        (vec![Selection::point(3), Selection::new(7, 5)], 1),
        "group mismatch: moved selection reaches D"
    );
}
