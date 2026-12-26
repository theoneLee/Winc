#[test]
fn verus_semantic_deltas_match_reversed_splices() {
    use winc_lsp::SemanticEdit;
    let mut cases = 0usize;
    let mut rejected = 0usize;
    for n in 0..=5 {
        let initial: Vec<u32> = (0..n as u32).collect();
        let ends: Vec<usize> = (0..=n + 1).chain([usize::MAX]).collect();
        for &a in &ends {
            for &b in &ends {
                for &x in &ends {
                    for &y in &ends {
                        for insert in 0..4 {
                            let mut edits = vec![
                                SemanticEdit {
                                    start: a,
                                    delete: x,
                                    data: if insert & 1 != 0 { vec![9] } else { vec![] },
                                },
                                SemanticEdit {
                                    start: b,
                                    delete: y,
                                    data: if insert & 2 != 0 { vec![7, 8] } else { vec![] },
                                },
                            ];
                            let result = delta_data(&initial, edits.clone());
                            // Construct the reference output right-to-left, in the
                            // coordinates of the original array. Equal offsets stay stable.
                            if a > b {
                                edits.swap(0, 1);
                            }
                            let mut upper = n;
                            let mut oracle = initial.clone();
                            let mut valid = true;
                            for edit in edits.iter().rev() {
                                if edit.start > upper || edit.delete > upper - edit.start {
                                    valid = false;
                                    break;
                                }
                                oracle.splice(
                                    edit.start..edit.start + edit.delete,
                                    edit.data.iter().copied(),
                                );
                                upper = edit.start;
                            }
                            cases += 1;
                            rejected += usize::from(!valid);
                            assert_eq!(
                                result,
                                valid.then_some(oracle),
                                "n={n} {a} {b} {x} {y} {insert}"
                            );
                        }
                    }
                }
            }
        }
    }
    println!("matrix {cases} semantic deltas, {rejected} rejected by the reference");
}
