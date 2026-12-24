# PLAYER: Player intro bitreader pair allocator (`FUN_00572560`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00572560` (179 bytes, `PLAYER/PLAYER/PlrIntro.cpp`;
cited in `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00572560` | `plr_intro_alloc` | 179 bytes (`0x00572560..0x00572612`), `__fastcall void*(void *ctx)`, plain `RET`, two callees (`alloc_checked`, `bitreader_init`). Uses the pool at `[ctx+0x1c]` with `PlrIntro.cpp` (`0x6e1548`) to allocate an 8-byte pair struct (line `0xc4`), then two pairs of (`0x14`-byte bitreader, 8-byte backing buffer) (lines `0xc5`/`0xc6` and `0xcb`/`0xcc`), zeroing each 8-byte buffer, calling `bitreader_init(reader, buf, 8)`, storing the two reader pointers at `[pair+0]` and `[pair+4]`, and returning `pair`. Verified by `tools/emu/plr_intro_alloc.py --mutation-check` | not ported |

## `FUN_00572560` (`plr_intro_alloc`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00572560..0x0057257d` | `alloc_checked([ctx+0x1c], 8, 0x6e1548, 0xc4, 0)` | allocate 8-byte outer pair |
| `0x0057257e..0x005725cc` | allocate `0x14` (line `0xc5`) and `8` (line `0xc6`), zero 8 bytes, `bitreader_init(r0, b0, 8)`, store at `[pair+0]` | initialize first bitreader |
| `0x005725cd..0x00572612` | allocate `0x14` (line `0xcb`) and `8` (line `0xcc`), zero 8 bytes, `bitreader_init(r1, b1, 8)`, store at `[pair+4]`, return `pair` | initialize second bitreader |

## Verification

```sh
cd tools/emu
.venv/bin/python plr_intro_alloc.py --exe /path/to/game.exe --mutation-check
```
