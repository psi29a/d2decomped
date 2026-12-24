# GAME: Roster list teardown (`FUN_004794b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004794b0` (228 bytes, `GAME/GAME/Roster.cpp`; cited in
`collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004794b0` | `roster_free_all` | 228 bytes (`0x004794b0..0x00479593`), zero arguments, plain `RET`, two callees (`FUN_004dc2b0`, `FUN_0040b3c0`). Walks the primary list at `[0x7bb5c0]` (next link `[node+0x80]`): calls `FUN_004dc2b0([node+0x34])`, clears `[node+0x34]`, frees the `[node+0x38]` chain (next link `[sub+4]`) via `FUN_0040b3c0(sub, 0x6d7268, 0x110, 0)`, clears `[node+0x38]`, and frees the node via `FUN_0040b3c0(node, 0x6d7268, 0x14d, 0)`. Clears `[0x7bb5c0]`, repeats the same teardown for `[0x7bb5c4]` using line `0x159`, and clears `[0x7bb5c4]`. Verified by `tools/emu/roster_free_all.py --mutation-check` | not ported |

## `FUN_004794b0` (`roster_free_all`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004794b0..0x00479516` | walk `[0x7bb5c0]` via `+0x80`; `CALL 0x4dc2b0([edi+0x34])`, free `[edi+0x38]` chain (line `0x110`), free `edi` (line `0x14d`) | release primary roster list |
| `0x00479517..0x00479586` | store `0` to `[0x7bb5c0]`; walk `[0x7bb5c4]` via `+0x80` with node free line `0x159` | release secondary roster list |
| `0x00479587..0x00479593` | store `0` to `[0x7bb5c4]`, restore callee-saved regs, `RET` | clear second head and return |

## Verification

```sh
cd tools/emu
.venv/bin/python roster_free_all.py --exe /path/to/game.exe --mutation-check
```
