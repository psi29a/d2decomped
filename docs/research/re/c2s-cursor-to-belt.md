# PLAYER: C->S 0x23 cursor-to-belt handler — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0054b3e0` (102 bytes, `PLAYER/PLAYER/PlrMsg.cpp`;
cited in `player-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0054b3e0` | `c2s_cursor_to_belt` | 102 bytes (`0x0054b3e0..0x0054b445`), fastcall (`ECX=game`, `EDX=player`, stack `pkt, length`, `RET 8`), two callees (`FUN_005490e0`, `FUN_0055e9b0`). Rejects with `3` when `length != 9`. Validates `u32 [pkt+1]` via `c2s_check_cursor_item(player, id)`, propagating any non-zero status. Otherwise sets `out = 0` and calls `FUN_0055e9b0(game, player, id, u32 [pkt+5], 0, &out)`, returning `3` when the move returns `0` with `out != 0`, else `0`. Verified by `tools/emu/c2s_cursor_to_belt.py --mutation-check` | not ported |

## `FUN_0054b3e0` (`c2s_cursor_to_belt`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0054b3e0..0x0054b3f9` | `CMP [EBP+0xc],9` / `JE` / `MOV EAX,3` / `RET 8` | reject packets whose length is not 9 |
| `0x0054b3fa..0x0054b411` | load `u32 [pkt+1]`, `u32 [pkt+5]` / `CALL 0x5490e0(player, id)` / `JNE` | check cursor item; return error if non-zero |
| `0x0054b412..0x0054b445` | zero `out` / `CALL 0x55e9b0(game, player, id, slot, 0, &out)` / check `ret==0 && out!=0` | move item to belt slot; return 3 on flagged failure else 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python c2s_cursor_to_belt.py --exe /path/to/game.exe --mutation-check
```
