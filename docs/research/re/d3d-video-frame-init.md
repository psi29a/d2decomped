# Direct3D video frame initializer (`FUN_006b9a10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b9a10` (64 bytes; cited in `docs/research/re/replaced.tsv` and `docs/research/re/video-drivers.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b9a10` | `d3d_video_frame_init` | 64 bytes (`0x006b9a10..0x006b9a4f`), no arguments, plain `RET`. Writes `0xffffffff` to the four video vertex color slots (`0x00989760`, `0x00989780`, `0x009897a0`, `0x009897c0`), allocates a `0x10000`-byte frame buffer via `FUN_0040b380(ecx=0x10000, edx=0x006fc358, 0x38, 0)`, stores the pointer in `DAT_009897d0`, and zeroes the buffer via `FUN_00681ef0(ptr, 0, 0x10000)`. Verified by `tools/emu/d3d_video_frame_init.py --mutation-check` | replaced (d2d renderer) |

## `FUN_006b9a10` (`d3d_video_frame_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b9a10..0x006b9a34` | `or eax, -1`; store to `[0x989760..0x9897c0]` stride `0x20` | set four video vertex colors to `0xffffffff` |
| `0x006b9a35..0x006b9a46` | `call FUN_0040b380(0x10000, 0x6fc358, 0x38, 0)`; `mov [0x9897d0], eax` | allocate `0x10000`-byte frame buffer and publish pointer |
| `0x006b9a47..0x006b9a4f` | `call FUN_00681ef0(eax, 0, 0x10000); add esp, 0xc; ret` | zero-fill the allocated frame buffer |

## Verification

```sh
cd tools/emu
.venv/bin/python d3d_video_frame_init.py --exe /path/to/game.exe --mutation-check
```
