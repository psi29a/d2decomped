# SOURCE: Hit-test control-panel skill button ((W/2+163, W/2+197) x (H-42, H-8)) (`FUN_004a6690`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004a6690` (74 bytes; cited in docs/research/re/char-panel.md:392).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004a6690` | `char_panel_skill_btn_hit` | 74 bytes (0x004a6690..0x004a66d9), no args (ret). Calls FUN_00468730 (mouse X) and FUN_00468740 (mouse Y), returns 1 iff trunc_div2([0x71146c]) + 0xa3 < mx < trunc_div2([0x71146c]) + 0xc5 and [0x711470] - 0x2a < my < [0x711470] - 8, else 0. Verified by `tools/emu/char_panel_skill_btn_hit.py --mutation-check` | not ported |

## Verification

```sh
cd tools/emu
.venv/bin/python char_panel_skill_btn_hit.py --exe /path/to/game.exe --mutation-check
```
