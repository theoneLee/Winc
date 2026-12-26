#[test]
fn verus_revisions_check_retained_suffix_and_gaps() {
    use super::{EDIT_LOG, EditLog};
    let mut log = EditLog::default();
    for rev in 1..=2 * EDIT_LOG as u64 {
        if rev != 5 {
            log.push(rev, 0, 0);
        }
        for since in 0..=rev + 1 {
            let suffix = log
                .since(since, rev)
                .map(|iter| iter.map(|e| e.revision).collect::<Vec<_>>());
            let expected =
                (since <= rev && rev - since <= EDIT_LOG as u64 && !(since < 5 && rev >= 5))
                    .then(|| (since + 1..=rev).collect::<Vec<_>>());
            assert_eq!(suffix, expected, "revision {since}..{rev}");
        }
    }
}

#[test]
fn verus_revisions_composed_span_preserves_all_untouched_bytes() {
    use super::ByteEdit;
    let mut cases = 0usize;
    for n in 0..=6 {
        let input: Vec<u8> = (0..n as u8).collect();
        for a in 0..=n {
            for b in a..=n {
                for inserted in 0..=3 {
                    let first = ByteEdit {
                        old: a..b,
                        new: a..a + inserted,
                    };
                    let mut middle = input.clone();
                    middle.splice(a..b, vec![250; inserted]);
                    for c in 0..=middle.len() {
                        for d in c..=middle.len() {
                            for more in 0..=3 {
                                let second = ByteEdit {
                                    old: c..d,
                                    new: c..c + more,
                                };
                                let mut output = middle.clone();
                                output.splice(c..d, vec![251; more]);
                                let span = first.then(&second).unwrap();
                                assert_eq!(span.old.start, span.new.start);
                                assert_eq!(&input[..span.old.start], &output[..span.new.start]);
                                assert_eq!(&input[span.old.end..], &output[span.new.end..]);
                                cases += 1;
                            }
                        }
                    }
                }
            }
        }
    }
    println!("matrix {cases} composed spans");
}
