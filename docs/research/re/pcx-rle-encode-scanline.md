# Storm BMP/PCX: RLE scanline encoder (`FUN_006c5b10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006c5b10` (80 bytes; cited in
`docs/research/re/storm-bmp.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c5b10` | `pcx_rle_encode_scanline` | 80 bytes (`0x006c5b10..0x006c5b5f`), custom leaf `void(EAX=count, EDI=uint8_t **src, EDX=uint8_t **dst)`. Encodes `count > 0` bytes from `*src` into `*dst` using PCX RLE (runs up to `0x3f`; emits `0xc0 | run` before the byte whenever `run > 1` or `byte >= 0xc0`), advancing both `*src` and `*dst`. Verified by `tools/emu/pcx_rle_encode_scanline.py --mutation-check` | not ported |

## `FUN_006c5b10` (`pcx_rle_encode_scanline`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c5b10..0x006c5b3d` | scan identical bytes up to run length `0x3f` | count RLE run and advance `*src` |
| `0x006c5b3e..0x006c5b51` | if `run > 1` or `bl >= 0xc0`, emit `0xc0 | run` | emit PCX repeat prefix |
| `0x006c5b52..0x006c5b5f` | emit `bl`, advance `*dst`, loop while `esi != 0` | emit literal/run byte |

## Verification

```sh
cd tools/emu
.venv/bin/python pcx_rle_encode_scanline.py --exe /path/to/game.exe --mutation-check
```
