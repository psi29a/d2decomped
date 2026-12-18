# FUN_005017d0 — `text_width_sum`

frontend-text-box.md lists it as "measures text by summing glyph-record byte +3;
ignores linefeed"; src-editbox-caret.md measures the caret's base width through it
(the editbox calls it on `"_"` and again per run), and cursor-units.md notes the
tail-jumping wrapper `FUN_00501820`: that wrapper computes `wide_length`
(`FUN_00526800`, units before the 0) and passes the result as the count, so it
measures the whole string.

## The disassembly (0x5017d0..0x501816, ECX text, EDX count, plain RET)

| Address   | Instruction                              | Reading                                                |
|-----------|------------------------------------------|--------------------------------------------------------|
| 0x5017d3  | `PUSH ECX/EBX/ESI/EDI`                   | the five saved registers; `[EBP-4]` keeps the count    |
| 0x5017db  | `CMP word ptr [ECX],BX` → `JZ`           | a text whose first word is 0 answers 0 at once         |
| 0x5017e5  | `CMP EDI,[EBP-4]` → `JGE`                | the count of units walked so far against the limit     |
| 0x5017ea  | `MOVZX EAX,word ptr [ESI]`               | the next wide unit                                     |
| 0x5017f1  | `CMP AX,0xa` → `JZ 0x501802`             | a linefeed skips the measurement                       |
| 0x5017f6  | `CALL dword ptr [0x841da0]`              | the font's glyph finder (frontier-ring.md: `d2d_set_font` installs `font_glyph_find` there) |
| 0x5017fc  | `MOVZX EAX,[EAX+3]` / `ADD EBX,EAX`      | byte +3 of the returned record is the advance width    |
| 0x501802  | `ADD ESI,2` / `ADD EDI,1`                | one unit consumed — a linefeed included                |
| 0x501808  | `CMP word ptr [ESI],0` → `JNZ`           | the scan stops at the NUL word                         |
| 0x501810  | `MOV EAX,EBX` … `RET`                    | the sum; ECX..EDI restored                             |

The count gate runs before each unit and the pointer advances after it, so a
linefeed burns one of the EDX slots while contributing nothing to the sum. The
wrapper's length-as-limit therefore measures the string as-is; callers that want
a cut pass a smaller count (`text_fit_chars`, src-frontier.md).

## The oracle

`tools/emu/text_width_sum.py` points `DAT_0x841da0` at a stub it writes itself —
a trampoline with a fixed immediate, loading the current fake record pointer from
a data cell so a cached translation block cannot go stale — and each case hands
that record a scripted width byte at +3. Fixed cases cover text with a linefeed
mid-run, a count cutting after a linefeed, a zero count, an empty text and a
linefeed-only text; random cases mix printable units, linefeeds, varied limits and
widths. Six planted defects — the linefeed measured, the first linefeed ending the
scan, the count compared one too late, the width read from +2, a linefeed not
consuming its slot and the entry NUL gate dropped — each diverge on a fixed case
at both `--count 60` and `--count 1`. Checks game.exe only.