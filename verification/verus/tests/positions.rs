#[test]
fn verus_encoding_round_trip_every_small_document() {
    let alphabet = ['a', '中', '🙂', '\u{301}', '\r', '\n'];
    let mut cases = 0;
    let mut sites = 0;
    for size in 0..=4 {
        for mut number in 0..alphabet.len().pow(size) {
            let chars: Vec<_> = (0..size)
                .map(|_| {
                    let c = alphabet[number % alphabet.len()];
                    number /= alphabet.len();
                    c
                })
                .collect();
            let text = Rope::from_str(&chars.iter().collect::<String>());
            cases += 1;
            for enc in [
                PositionEncoding::Utf8,
                PositionEncoding::Utf16,
                PositionEncoding::Utf32,
            ] {
                let mut point = Position {
                    line: 0,
                    character: 0,
                };
                for i in 0..=chars.len() {
                    sites += 1;
                    if i > 0 && chars[i - 1] == '\r' && chars.get(i) == Some(&'\n') {
                        assert_eq!(enc.position(&text, i), None);
                        continue;
                    }
                    assert_eq!(enc.position(&text, i), Some(point));
                    assert_eq!(enc.offset(&text, point), Some(i));
                    if i == chars.len() || matches!(chars[i], '\r' | '\n') {
                        assert_eq!(
                            enc.offset(
                                &text,
                                Position {
                                    line: point.line,
                                    character: usize::MAX
                                }
                            ),
                            Some(i)
                        );
                        point.line += 1;
                        point.character = 0;
                    } else {
                        let width = match enc {
                            PositionEncoding::Utf8 => chars[i].len_utf8(),
                            PositionEncoding::Utf16 => chars[i].len_utf16(),
                            PositionEncoding::Utf32 => 1,
                        };
                        for part in 1..width {
                            let middle = Position {
                                line: point.line,
                                character: point.character + part,
                            };
                            assert_eq!(
                                enc.offset(&text, middle),
                                (enc == PositionEncoding::Utf8).then_some(i)
                            );
                        }
                        point.character += width;
                    }
                }
                assert_eq!(enc.position(&text, usize::MAX), None);
                assert_eq!(
                    enc.offset(
                        &text,
                        Position {
                            line: usize::MAX,
                            character: usize::MAX
                        }
                    ),
                    Some(chars.len())
                );
            }
        }
    }
    println!("matrix {cases} small documents, {sites} encoded sites");
}
