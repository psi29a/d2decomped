# VIDEO: Decode four base-255 bytes (`FUN_006bbf60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006bbf60` (54 bytes; cited in
`docs/research/re/video-drivers.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006bbf60` | `base255_bytes_decode` | 54 bytes (`0x006bbf60..0x006bbf95`), `__stdcall u32(const u8 *p)`, `RET 4`, no callees. Zero-extends `p[0..3]` and computes `((((p[3] * 255 + p[2]) * 255 + p[1]) * 255 + p[0]) - 0xfe0200) & 0xffffffff` (where `0xfe0200 = 255^3 + 255^2 + 255 + 1`, so each byte encodes a digit plus 1). Verified by `tools/emu/base255_bytes_decode.py --mutation-check` | not ported (orphan) |

## `FUN_006bbf60` (`base255_bytes_decode`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006bbf60..0x006bbf8a` | Horner multiply `p[3..1]` by `0xff` | accumulate base-255 digits |
| `0x006bbf8b..0x006bbf95` | `lea eax, [ecx + eax - 0xfe0200]; pop ebp; ret 4` | add p[0], subtract +1 digit bias, return |

## Verification

```sh
cd tools/emu
.venv/bin/python base255_bytes_decode.py --exe /path/to/game.exe --mutation-check
```
