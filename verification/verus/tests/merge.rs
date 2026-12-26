#[test]
fn verus_merge_preserves_coverage_and_the_primary() {
    use winc_core::selection::merge;
    let selections: Vec<_> = (0..16).map(|i| Selection::new(i / 4, i % 4)).collect();
    let mut cases = 0;
    for &a in &selections {
        for &b in &selections {
            for &c in &selections {
                let input = [a, b, c];
                for (primary, original) in input.iter().enumerate() {
                    let (out, main) = merge(input.to_vec(), primary);
                    assert!(out[main].from() <= original.from() && original.to() <= out[main].to());
                    if !original.is_empty() {
                        assert_eq!(
                            out[main].anchor < out[main].head,
                            original.anchor < original.head
                        );
                    }
                    for p in out.windows(2) {
                        assert!(
                            p[0].to() < p[1].from()
                                || (p[0].to() == p[1].from()
                                    && !p[0].is_empty()
                                    && !p[1].is_empty())
                        );
                    }
                    for x in 0..=3 {
                        let covers = |s: &Selection| s.from() <= x && x < s.to();
                        let touches = |s: &Selection| covers(s) || x == s.to();
                        assert_eq!(input.iter().any(covers), out.iter().any(covers));
                        assert_eq!(input.iter().any(touches), out.iter().any(touches));
                    }
                    assert_eq!(merge(out.clone(), main), (out, main));
                    cases += 1;
                }
            }
        }
    }
    println!("matrix {cases} ordered triples with primary selections");
}
