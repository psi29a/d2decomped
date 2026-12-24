# Quests (a5q1): Larzuk talk-close tail (`FUN_00586d88`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22:
`00586d88` (81 bytes; cited in docs/research/re/quests.md, docs/research/re/stubs.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00586d88` | `siege_quest_talk_close_tail` | 81 bytes (0x00586d88..0x00586dd8), mid-prologue entry after 0x586d80: requires non-null Larzuk NPC (u16[eax+4]==0x1ff), then for data[+8]==1 and data[+0x16]==1 clears quest[+0x14], calls FUN_00544300(quest, edx=1 or 4, 0, 0x586c80, 1), and clears the flag. Verified by `tools/emu/siege_quest_talk_close_tail.py --mutation-check` | not ported |

## `FUN_00586d88` (`siege_quest_talk_close_tail`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00586d88..0x00586d93` | `je ret; cmp word [eax+4], 0x1ff; jne ret` | require non-null Larzuk NPC |
| `0x00586d95..0x00586db2` | `cmp byte [edi+8], 1 -> call 0x544300(edx=1)` | handle flag +8 and clear |
| `0x00586db5..0x00586dd8` | `cmp byte [edi+0x16], 1 -> call 0x544300(edx=4)` | handle flag +0x16 and clear |

## Verification

```sh
cd tools/emu
.venv/bin/python siege_quest_talk_close_tail.py --exe /path/to/game.exe --mutation-check
```
