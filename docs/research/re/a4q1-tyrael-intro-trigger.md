# QUESTS: Act 4 Q1 Tyrael intro trigger (`FUN_005b36d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005b36d0` (102 bytes, `QUESTS/Quests/a4q1.cpp`;
cited in `docs/research/re/quests-act4.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005b36d0` | `a4q1_tyrael_intro_trigger` | 102 bytes (`0x005b36d0..0x005b3735`), `__fastcall (ECX=quest, EDX=ev)`, plain `RET`, three callees (`player_data`, `FUN_0065c310`, `FUN_00543790`). Requires `npc = [ev+8]` non-null with `[npc+4] == 0x16f` (Tyrael). Loads `pdata = player_data([ev+0xc])`, indexes `qflags = [pdata + byte([game+0x6d])*4 + 0x10]`, and tests `FUN_0065c310(qflags, 0x18, 0)`. When that returns `0`, re-reads `[ev+8]` and calls `FUN_00543790(ECX=quest, EDX=[ev+0x14], npc ? [npc+4] : -1, 0)`. Verified by `tools/emu/a4q1_tyrael_intro_trigger.py --mutation-check` | not ported |

## `FUN_005b36d0` (`a4q1_tyrael_intro_trigger`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005b36d0..0x005b36e5` | check `[ev+8] != 0` and `[[ev+8]+4] == 0x16f` | filter to Tyrael NPC |
| `0x005b36e6..0x005b3708` | `player_data([ev+0xc])`, `FUN_0065c310(qflags[diff], 0x18, 0)`; exit if nonzero | check Act 4 Q1 word `0x18` bit `0` |
| `0x005b3709..0x005b3735` | re-read `[ev+8]`; `FUN_00543790(quest, [ev+0x14], class_or_neg1, 0)` | dispatch intro speech block `0` |

## Verification

```sh
cd tools/emu
.venv/bin/python a4q1_tyrael_intro_trigger.py --exe /path/to/game.exe --mutation-check
```
