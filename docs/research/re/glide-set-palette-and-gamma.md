# Glide: set palette and gamma tables (`FUN_0050bef0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050bef0` (71 bytes; cited in `docs/research/re/video-drivers.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050bef0` | `glide_set_palette_and_gamma` | 71 bytes (0x0050bef0..0x0050bf36), __fastcall void(ECX=pal_src, EDX=gamma_src, arg_a, arg_b), RET 8. Stores arg_a/arg_b to 0x8800d0/0x8800d4, copies 0x1000 bytes from pal_src to 0x87f0d0 and 0x4800 bytes from gamma_src to *[0x880454], then calls FUN_0050be20. Verified by tools/emu/glide_set_palette_and_gamma.py --mutation-check | not ported |

## `FUN_0050bef0` (`glide_set_palette_and_gamma`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050bef0..0x0050bf16` | `[0x8800d0]=a; [0x8800d4]=b; memcpy(0x87f0d0, ecx, 0x1000)` | store args and copy 4 KB palette |
| `0x0050bf17..0x0050bf2c` | `memcpy(*[0x880454], edx, 0x4800); add esp, 0x18` | copy 18 KB gamma table |
| `0x0050bf2d..0x0050bf36` | `FUN_0050be20(); ret 8` | apply updated palette/gamma |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_set_palette_and_gamma.py --exe /path/to/game.exe --mutation-check
```
