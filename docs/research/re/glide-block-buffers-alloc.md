# Glide block buffer allocator (`FUN_0050f870`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0050f870` (66 bytes; cited in `docs/research/re/video-drivers.md`, `docs/research/re/glide-bink-frame.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0050f870` | `glide_block_buffers_alloc` | 66 bytes (`0x0050f870..0x0050f8b1`), no arguments, plain `RET`. Allocates `0x400` and `0x8000` bytes via `FUN_0040b380` (`.\Src\glBlocks.cpp`, lines `0x33` and `0x34`), stores the pointers in `DAT_00880bfc`/`DAT_00880c00`, and copies them to texture records `DAT_0072f6b8`/`DAT_0072f6cc`. Verified by `tools/emu/glide_block_buffers_alloc.py --mutation-check` | replaced (renderer) |

## `FUN_0050f870` (`glide_block_buffers_alloc`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0050f870..0x0050f882` | `push 0`; `push 0x33`; `mov edx, 0x6dd5e8`; `mov ecx, 0x400`; `call 0x40b380` | allocate `0x400`-byte buffer (`.\Src\glBlocks.cpp:51`) |
| `0x0050f883..0x0050f89a` | `mov [0x880bfc], eax`; `push 0`; `push 0x34`; `mov ecx, 0x8000`; `call 0x40b380` | save first pointer; allocate `0x8000`-byte buffer (`.\Src\glBlocks.cpp:52`) |
| `0x0050f89b..0x0050f8b1` | store into `[0x880c00]`, `[0x72f6b8]`, `[0x72f6cc]`; `ret` | populate globals and texture record pointers |

## Verification

```sh
cd tools/emu
.venv/bin/python glide_block_buffers_alloc.py --exe /path/to/game.exe --mutation-check
```
