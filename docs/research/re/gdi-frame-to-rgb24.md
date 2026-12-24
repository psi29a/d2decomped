# SRC: GDI 8-bit framebuffer to 24-bit RGB copy — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006c7ef0` (146 bytes; cited in `video-drivers.md` as
the GDI driver's slot `+0x28` frame-copy implementation).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c7ef0` | `gdi_frame_to_rgb24` | 146 bytes (`0x006c7ef0..0x006c7f81`), plain `RET`, no calls. Takes destination buffer pointer in `ECX`. Reads signed height `DAT_007c913c`, signed width `DAT_007c9138`, and source base `DAT_007c9154`. For positive dimensions, expands each 8-bit index through the 4-byte palette table at `0x00989c40` into three bytes in `(+2, +1, +0)` RGB order, advancing destination by `3 * width` and source by `width` per row. Returns `1` in `EAX`. Verified by `tools/emu/gdi_frame_to_rgb24.py --mutation-check` | not ported |

## `FUN_006c7ef0` (`gdi_frame_to_rgb24`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c7ef0..0x006c7f0f` | `CMP DWORD PTR [0x7c913c],0` / `MOV ESI,[0x7c9154]` / `JLE 0x6c7f78` | skip work when height is zero or negative |
| `0x006c7f10..0x006c7f56` | `TEST EDX,EDX` / `JLE 0x6c7f57` / inner loop reading `[EDX*4+0x989c42]`, `[EDX+1]`, `[EDX]` | expand one row of indexed bytes into 24-bit RGB |
| `0x006c7f57..0x006c7f77` | `LEA EAX,[EDX+ECX]` / `LEA ECX,[EAX+EDX*2]` / `ADD ESI,EDX` / `CMP EAX,[0x7c913c]` / `JL 0x6c7f18` | advance destination by `3 * width` and source by `width` |
| `0x006c7f78..0x006c7f81` | `MOV EAX,1` / `POP ESI` / `MOV ESP,EBP` / `POP EBP` / `RET` | return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python gdi_frame_to_rgb24.py --exe /path/to/game.exe --mutation-check
```
