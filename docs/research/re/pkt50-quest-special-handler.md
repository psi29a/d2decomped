# Packet 0x50 quest-special handler (`FUN_0045e370`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045e370` (49 bytes; cited in `docs/research/re/quests-act1.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045e370` | `pkt50_quest_special_handler` | 49 bytes (`0x0045e370..0x0045e3a0`), `__fastcall` (`ECX` = packet pointer), plain `RET`, one callee (`FUN_004b9210`). Copies 15 bytes (`[ECX+0..14]`) into a stack buffer (`[EBP-0x10..EBP-0x02]`), calls `FUN_004b9210(ECX=&copy)`, and returns `EAX`. Verified by `tools/emu/pkt50_quest_special_handler.py --mutation-check` | not ported |

## `FUN_0045e370` (`pkt50_quest_special_handler`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045e370..0x0045e397` | `sub esp, 0x10`; copy 3 dwords + 1 word + 1 byte from `[ECX+0..14]` to `[ebp-0x10..ebp-2]` | copy 15-byte packet to stack |
| `0x0045e398..0x0045e3a0` | `call 0x4b9210` with `ECX = &copy`; epilogue `ret` | forward copy to `FUN_004b9210` |

## Verification

```sh
cd tools/emu
.venv/bin/python pkt50_quest_special_handler.py --exe /path/to/game.exe --mutation-check
```
