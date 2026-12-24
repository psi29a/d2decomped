# PLAYER: C->S 0x1b cursor-to-body-slot handler — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0054ae30` (131 bytes, `PLAYER/PLAYER/PlrMsg.cpp`;
cited in `network.md` and `player-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0054ae30` | `c2s_equip_other_off` | 131 bytes (`0x0054ae30..0x0054aeb2`), fastcall (`ECX=game`, `EDX=player`, stack `pkt, length`, `RET 8`), two callees (`FUN_005490e0`, `FUN_00563d20`). Rejects with `3` when `length != 9`. Validates `u32 [pkt+1]` via `c2s_check_cursor_item(player, id)`, propagating any non-zero status. Rejects with `2` when `u8 [pkt+5]` is outside `1..10`. Otherwise sets `out = 0` and calls `FUN_00563d20(game, player, id, slot, 0, &out)`, returning `3` when the equip returns `0` with `out != 0`, else `0`. Verified by `tools/emu/c2s_equip_other_off.py --mutation-check` | not ported |

## `FUN_0054ae30` (`c2s_equip_other_off`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0054ae30..0x0054ae49` | `CMP [EBP+0xc],9` / `JE` / `MOV EAX,3` / `RET 8` | reject packets whose length is not 9 |
| `0x0054ae4a..0x0054ae61` | load `u32 [pkt+1]`, `u8 [pkt+5]` / `CALL 0x5490e0(player, id)` / `JNE` | check cursor item; return error if non-zero |
| `0x0054ae62..0x0054ae79` | `ADD EAX,-1` / `CMP EAX,9` / `JBE` / `MOV EAX,2` / `RET 8` | require body slot in `1..10` |
| `0x0054ae7a..0x0054aeb2` | zero `out` / `CALL 0x563d20(game, player, id, slot, 0, &out)` / check `ret==0 && out!=0` | equip item and return 3 on flagged failure else 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python c2s_equip_other_off.py --exe /path/to/game.exe --mutation-check
```
