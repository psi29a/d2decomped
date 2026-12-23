# VIDEO: GDI resolution width selector (`FUN_006c82d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006c82d0` (49 bytes; cited in
`docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006c82d0` | `gdi_resolution_width_set` | 49 bytes (`0x006c82d0..0x006c8300`), fastcall `ECX` mode index, plain `RET`: clears `DAT_0098a168 = 0`, sets `DAT_0098a16c` to `0x280` (640) for mode 0, `0x540` (1344) for mode 3, or `0x320` (800) otherwise, and returns 0. Verified by `tools/emu/gdi_resolution_width_set.py --mutation-check` | not ported |

## `FUN_006c82d0` (`gdi_resolution_width_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006c82d0..0x006c82da` | `xor eax, eax; cmp ecx, eax; mov [0x98a168], eax; je 0x6c82f6` | clear flag and dispatch mode 0 |
| `0x006c82db..0x006c82ea` | `cmp ecx, 3; je 0x6c82eb; mov [0x98a16c], 0x320; ret` | default width 800 (`0x320`) |
| `0x006c82eb..0x006c8300` | mode 3: `mov [0x98a16c], 0x540; ret`; mode 0: `mov [0x98a16c], 0x280; ret` | wide (1344) and 640 widths |

## Verification

```sh
cd tools/emu
.venv/bin/python gdi_resolution_width_set.py --exe /path/to/game.exe --mutation-check
```
