# FRONTEND: Email registration REGISTER button state (`FUN_00436cf0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00436cf0` (75 bytes; cited in
`docs/research/re/frontend-mainmenus.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00436cf0` | `email_reg_update_button` | 75 bytes (`0x00436cf0..0x00436d3a`), no arguments. Reads text from editboxes `DAT_007799cc` and `DAT_007799d0` via `editbox_text` (`FUN_004fdd90`), measures each with `wide_length` (`FUN_00526800`), computes `(len1 > 0) \| (len2 > 0)` (signed), and tail-jumps to `FUN_004f96f0(DAT_007799d4, enabled)`. Verified by `tools/emu/email_reg_update_button.py --mutation-check` | not ported |

## `FUN_00436cf0` (`email_reg_update_button`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00436cf0..0x00436d0c` | `editbox_text([0x7799cc])`, `editbox_text([0x7799d0])` | fetch both email editbox buffers |
| `0x00436d0e..0x00436d32` | `wide_length(t1) > 0` OR `wide_length(t2) > 0` | signed positive check on either box |
| `0x00436d33..0x00436d3a` | `jmp FUN_004f96f0([0x7799d4], enabled)` | update REGISTER button enabled state |

## Verification

```sh
cd tools/emu
.venv/bin/python email_reg_update_button.py --exe /path/to/game.exe --mutation-check
```
