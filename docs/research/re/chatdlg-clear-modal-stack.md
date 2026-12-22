# ChatDlg: clear modal control stack (`FUN_0043ea20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043ea20` (71 bytes; cited in `docs/research/re/chatdlg.md` and `docs/research/re/create_game_activate.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043ea20` | `chatdlg_clear_modal_stack` | 71 bytes (0x0043ea20..0x0043ea66), void(), RET. Frees each of the signed [0x77bbe8] control slots at 0x77ada8+i*4 via FUN_004f95c0, clears [0x77bbe8]=0, calls FUN_004fa450([0x77b080]), and clears [0x77bbf0]=0. Verified by tools/emu/chatdlg_clear_modal_stack.py --mutation-check | not ported |

## `FUN_0043ea20` (`chatdlg_clear_modal_stack`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043ea20..0x0043ea45` | `for (i=0; i < s32([0x77bbe8]); i++) FUN_004f95c0(0x77ada8 + i*4)` | destroy stacked modal controls |
| `0x0043ea46..0x0043ea5a` | `[0x77bbe8] = 0; FUN_004fa450([0x77b080])` | reset stack count and restore focus |
| `0x0043ea5b..0x0043ea66` | `[0x77bbf0] = 0; ret` | clear modal timeout tick |

## Verification

```sh
cd tools/emu
.venv/bin/python chatdlg_clear_modal_stack.py --exe /path/to/game.exe --mutation-check
```
