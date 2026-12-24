# NET: Server C->S `0x4d` NPC sound-bit clear handler (`FUN_0054c690`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0054c690` (57 bytes; cited in
`docs/research/re/unit-sounds.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0054c690` | `pkt_c2s_4d_npc_sound_clear` | 57 bytes (`0x0054c690..0x0054c6c8`), `__stdcall int(pkt, length)`, `RET 8`, one callee (`FUN_005724c0`). Returns `3` if `length != 3`. Reads `u16 class_id` at `[pkt+1]` and compares signed against `[DAT_00744304 + 0xa80]`; returns `2` if `class_id >= limit`. Otherwise calls `FUN_005724c0(class_id)` and returns `0`. Verified by `tools/emu/pkt_c2s_4d_npc_sound_clear.py --mutation-check` | not ported |

## `FUN_0054c690` (`pkt_c2s_4d_npc_sound_clear`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0054c690..0x0054c69c` | `eax = 3; cmp [ebp+0xc], eax; jne ret` | require 3-byte packet, else return `3` |
| `0x0054c69d..0x0054c6bc` | `eax = u16 [pkt+1]`; signed `cmp eax, [tbl+0xa80]`; `jge` return `2` | bounds-check monster class id |
| `0x0054c6bd..0x0054c6c8` | `FUN_005724c0(eax)`; return `0` | clear NPC sound bit and return `0` |

## Verification

```sh
cd tools/emu
.venv/bin/python pkt_c2s_4d_npc_sound_clear.py --exe /path/to/game.exe --mutation-check
```
