# Direct3D: 64x256 opaque 16-bit texture copy (`FUN_006b9eb0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b9eb0` (76 bytes; cited in
`docs/research/re/video-drivers.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b9eb0` | `d3d_tex_copy_64x256_opaque` | 76 bytes (`0x006b9eb0..0x006b9efb`), custom `void(EAX=dst, ECX=src, stack0=dst_pitch)`, `RET 4`. Copies 64 rows (`0x40`) of 256 16-bit pixels (`0x100` words) from `src` (source row pitch `0x400` bytes) to `dst` (destination row pitch `dst_pitch` bytes), setting bit 15 (`px \| 0x8000`) on each pixel. Verified by `tools/emu/d3d_tex_copy_64x256_opaque.py --mutation-check` | replaced (own renderer) |

## `FUN_006b9eb0` (`d3d_tex_copy_64x256_opaque`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b9eb0..0x006b9ec1` | `edi = dst; esi = src; rows = 0x40` | initialize destination, source, and 64-row counter |
| `0x006b9ec2..0x006b9ee3` | 256x `bx = [eax] \| 0x8000; [ecx+eax] = bx; eax += 2` | copy one 256-pixel row with alpha bit 15 forced on |
| `0x006b9ee4..0x006b9efb` | `edi += dst_pitch; esi += 0x400; rows -= 1; ret 4` | advance row pointers and loop |

## Verification

```sh
cd tools/emu
.venv/bin/python d3d_tex_copy_64x256_opaque.py --exe /path/to/game.exe --mutation-check
```
