# PLAYER: C->S 0x47 merc-to-xy handler — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0054c520` (102 bytes, `PLAYER/PLAYER/PlrMsg.cpp`;
cited in `player-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0054c520` | `c2s_merc_to_xy` | 102 bytes (`0x0054c520..0x0054c585`), fastcall (`ECX=game`, `EDX=player`, stack `pkt, length`, `RET 8`), two callees (`FUN_00548ef0`, `FUN_0054c430`). Rejects with `3` when `length != 13`. Unpacks `merc_id = u32 [pkt+1]`, `x = u16 [pkt+5]`, `y = u16 [pkt+9]`, and checks reach via `unit_reach_check(EAX=player, EBX=0x32, x, y)`; returns its non-zero status on failure. Otherwise calls `FUN_0054c430(EAX=merc_id, EBX=player, EDI=game, x, y, 0xd)` and returns `0`. Verified by `tools/emu/c2s_merc_to_xy.py --mutation-check` | not ported |

## `FUN_0054c520` (`c2s_merc_to_xy`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0054c520..0x0054c53c` | `CMP [EBP+0xc],0xd` / `JE` / `MOV EAX,3` / `RET 8` | reject packets whose length is not 13 |
| `0x0054c53d..0x0054c562` | load `u32 [pkt+1]`, `u16 [pkt+5]`, `u16 [pkt+9]` / `MOV EBX,0x32` / `CALL 0x548ef0` / `JNE` | check reach radius `0x32`; propagate error if non-zero |
| `0x0054c563..0x0054c585` | load `EBX=player`, `EDI=game`, `EAX=merc_id` / push `0xd, y, x` / `CALL 0x54c430` / `XOR EAX,EAX` / `RET 8` | issue merc move command `0xd` and return 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python c2s_merc_to_xy.py --exe /path/to/game.exe --mutation-check
```
