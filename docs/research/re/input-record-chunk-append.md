# Input record chunk allocator (`FUN_00451400`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00451400` (67 bytes; cited in `docs/research/re/frontier-ring.md`, `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00451400` | `input_record_chunk_append` | 67 bytes (`0x00451400..0x00451442`), no arguments, plain `RET`. Allocates a `0x1f4c`-byte input record chunk via `FUN_0040b380` (`Record.cpp`, line `0x35`), zeroes `+0x1f40` (count), `+0x1f44` (cursor), and `+0x1f48` (next), links `[DAT_0070f7a0 + 0x1f48]` to it, updates `DAT_0070f7a0`, and returns the new chunk in `EAX`. Verified by `tools/emu/input_record_chunk_append.py --mutation-check` | replaced (frontend) |

## `FUN_00451400` (`input_record_chunk_append`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00451400..0x00451412` | `push 0`; `push 0x35`; `mov edx, 0x6d5f04`; `mov ecx, 0x1f4c`; `call 0x40b380` | allocate `0x1f4c`-byte chunk (500 × 16-byte records + 3 header dwords) |
| `0x00451413..0x00451442` | zero `[eax+0x1f40/+0x1f44/+0x1f48]`, link `[prev+0x1f48] = eax`, `[0x70f7a0] = eax`; `ret` | initialize and append chunk to tail |

## Verification

```sh
cd tools/emu
.venv/bin/python input_record_chunk_append.py --exe /path/to/game.exe --mutation-check
```
