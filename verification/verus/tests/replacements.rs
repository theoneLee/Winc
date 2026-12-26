//! Finite enumeration of disjoint edits with distinct line contents.
use winc_core::diff::{line_hunks_with, stage, unstage};

#[test]
fn disjoint_replacements() {
    let (mut cases, mut stage_errors, mut unstage_errors) = (0, 0, 0);
    for n in 1..=6 {
        let head: Vec<_> = (0..n).map(|i| format!("h{i}\n")).collect();
        for start in 0..n {
            for end in start + 1..=n {
                for mask in 0..1usize << n {
                    let staged = |i: usize| mask & (1 << i) != 0;
                    if (start..end).any(staged) {
                        continue;
                    }
                    let index: Vec<_> = (0..n)
                        .map(|i| {
                            if staged(i) {
                                format!("s{i}\n")
                            } else {
                                head[i].clone()
                            }
                        })
                        .collect();
                    for count in 1..=3 {
                        let replacement: String = (0..count).map(|i| format!("r{i}\n")).collect();
                        let apply = |base: &[String]| {
                            base[..start].concat() + &replacement + &base[end..].concat()
                        };
                        let (work, after) = (apply(&head), apply(&index));
                        let (head, before) = (head.concat(), index.concat());
                        for indent in [false, true] {
                            let hunks = line_hunks_with(&head, &work, indent);
                            assert_eq!(hunks.len(), 1);
                            let h = &hunks[0];
                            assert_eq!(h.old, start..end);
                            assert_eq!(h.new, start..start + count);
                            cases += 1;
                            if stage(&head, &before, &work, indent, h, None) != after {
                                stage_errors += 1;
                            }
                            if unstage(&head, &after, &work, indent, h, None) != before {
                                unstage_errors += 1;
                            }
                        }
                    }
                }
            }
        }
    }
    assert_eq!(cases, 3132);
    println!("matrix {cases} cases, {stage_errors} stage errors, {unstage_errors} unstage errors");
    assert_eq!((stage_errors, unstage_errors), (0, 0), "isolation mismatch");
}
