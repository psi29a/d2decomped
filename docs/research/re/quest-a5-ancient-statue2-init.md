# QUESTS: Act 5 Ancient Statue 2 object init (`FUN_0058d110`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0058d110` (53 bytes; cited in
`docs/research/re/quests-act5.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0058d110` | `quest_a5_ancient_statue2_init` | 53 bytes (`0x0058d110..0x0058d144`), `__thiscall(ECX=init_ctx)`, tail-jumps to `FUN_0058d0c0`. Calls `FUN_00543640([ctx], 0x23)` to fetch quest `0x23` (`qdata = [eax+0x18]`), writes `[ctx+4] ? [[ctx+4]+0xc] : 0xffffffff` to `[qdata+0x14]`, and tail-jumps to `FUN_0058d0c0` with `EAX = init_ctx`. Verified by `tools/emu/quest_a5_ancient_statue2_init.py --mutation-check` | not ported |

## `FUN_0058d110` (`quest_a5_ancient_statue2_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0058d110..0x0058d121` | `FUN_00543640([ctx], 0x23); edx = [eax+0x18]` | fetch Act 5 Q35 quest data |
| `0x0058d122..0x0058d144` | `[edx+0x14] = [ctx+4] ? [[ctx+4]+0xc] : -1; jmp 0x58d0c0(EAX=ctx)` | store statue slot-0 GUID and set anim mode |

## Verification

```sh
cd tools/emu
.venv/bin/python quest_a5_ancient_statue2_init.py --exe /path/to/game.exe --mutation-check
```
