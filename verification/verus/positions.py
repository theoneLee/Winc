"""Scalar boundaries for PositionEncoding with Rope queries exposed as inputs."""
from runner import ROOT, HERE, replace_once
from transitions import between


def project(target):
    text = (ROOT / "crates/winc-lsp/src/position.rs").read_text()
    position = between(text, "pub fn position(self, text: &Rope, offset: usize) -> Option<Position> {",
                       "\n        let line = text.char_to_line(offset);")
    position = position.replace("text.len_chars()", "n").replace("return None;", "return false;")
    position = replace_once(position, r"text.get_char(offset) == Some('\n')", "lf_here")
    position = replace_once(position, r"text.get_char(offset - 1) == Some('\r')", "cr_before")
    clip = between(text, "let line = text.get_line(pos.line)?;", "\n        match self {")
    clip = clip.replace("line.len_chars()", "len")
    clip = replace_once(clip, r"text.get_char(end - 1) == Some('\n')", "ends_lf")
    clip = replace_once(clip, r"text.get_char(end - 1) == Some('\r')", "ends_cr_after_lf_removed")
    utf16 = between(text, "let base = text.char_to_utf16_cu(start);", "\n            }")
    utf16 = utf16.replace("text.char_to_utf16_cu(end)", "stop").replace("pos.character", "col")
    utf16 = replace_once(utf16, "let offset = text.utf16_cu_to_char(units);", "")
    utf16 = replace_once(utf16, "(text.char_to_utf16_cu(offset) == units).then_some(offset)",
                         "if roundtrip == units { Some(units) } else { None }")
    utf8 = between(text, "let base = text.char_to_byte(start);", "\n            }").strip()
    utf8 = replace_once(utf8, "Some(text.byte_to_char(base + pos.character.min(text.char_to_byte(end) - base)))",
                        "base + col.min(stop - base)")
    utf32 = between(text, "Self::Utf32 => Some(", "),").replace("pos.character", "col")
    output = (HERE / "positions.rs.in").read_text()
    for key, code in [("POSITION", position), ("CLIP", clip), ("UTF16", utf16), ("UTF8", utf8), ("UTF32", utf32)]:
        output = replace_once(output, "@" + key + "@", code)
    target.write_text(output)
