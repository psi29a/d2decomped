# QUESTS: Act 5 Ancient Statue 3 object init (`FUN_0058d150`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0058d150` (53 bytes; cited in
`docs/research/re/quests-act5.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0058d150` | `quest_a5_ancient_statue3_init` | 53 bytes (`0x0058d150..0x0058d184`), `__thiscall(ECX=init_ctx)`, tail-jumps to `FUN_0058d0c0`. Calls `FUN_00543640([ctx], 0x23)` to fetch quest `0x23` (`qdata = [eax+0x18]`), writes `[ctx+4] ? [[ctx+4]+0xc] : 0xffffffff` to `[qdata+0x18]`, and tail-jumps to `FUN_0058d0c0` with `EAX = init_ctx`. Verified by `tools/emu/quest_a5_ancient_statue3_init.py --mutation-check` | not ported |

## `FUN_0058d150` (`quest_a5_ancient_statue3_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0058d150..0x0058d161` | `FUN_00543640([ctx], 0x23); edx = [eax+0x18]` | fetch Act 5 Q35 quest data |
| `0x0058d162..0x0058d184` | `[edx+0x18] = [ctx+4] ? [[ctx+4]+0xc] : -1; jmp 0x58d0c0(EAX=ctx)` | store statue slot-1 GUID and set anim mode |

## Verification

```sh
cd tools/emu
.venv/bin/python quest_a5_ancient_statue3_init.py --exe /path/to/game.exe --mutation-check
```
