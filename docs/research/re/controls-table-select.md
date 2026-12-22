# UI: Controls table selector (`FUN_004a43e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004a43e0` (220 bytes, `UI/UI/?`; cited in
`docs/research/re/controls-list-down-key-move.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004a43e0` | `controls_table_select` | 220 bytes (`0x004a43e0..0x004a44bb`), `void(void)`, plain `RET`, one callee (`is_expansion`). Calls `is_expansion()` and populates the active keybinding list table pointer (`DAT_00724264`), row count (`DAT_007c0274`), scroll span (`DAT_007c027c`), and thumb step (`DAT_007c0278`): expansion writes `(0x724468, 0x3e, 0x2f, 5)` and classic writes `(0x724268, 0x33, 0x24, 6)`. Verified by `tools/emu/controls_table_select.py --mutation-check` | not ported |

## `FUN_004a43e0` (`controls_table_select`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004a43e0..0x004a43f3` | `CALL is_expansion`; branch on return value | select expansion vs classic table |
| `0x004a43f4..0x004a4457` | compute scroll constants for 62 rows; write `0x724468`, `0x3e`, `0x2f`, `5`; `RET` | configure expansion controls table |
| `0x004a4458..0x004a44bb` | compute scroll constants for 51 rows; write `0x724268`, `0x33`, `0x24`, `6`; `RET` | configure classic controls table |

## Verification

```sh
cd tools/emu
.venv/bin/python controls_table_select.py --exe /path/to/game.exe --mutation-check
```
