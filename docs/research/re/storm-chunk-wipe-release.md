# Storm chunk wipe and release (`FUN_00411c20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00411c20` (67 bytes; cited in `docs/research/re/chat-ignorelist.md`, `tools/emu/storm_chunk_record.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00411c20` | `storm_chunk_wipe_release` | 67 bytes (`0x00411c20..0x00411c60`), custom register (`EAX` = chunk header pointer, `[ESP+4]` = user pointer), `RET 4`. When `DAT_007788cc != 0` and `(header->flags & 4) == 0`, fills `header->size - 2*(flags & 1) - header->pad - 8` bytes at `user_ptr` with `0xdd` via `FUN_0041d2c0`; then releases the chunk via `FUN_00411aa0(EDI=header)`. Verified by `tools/emu/storm_chunk_wipe_release.py --mutation-check` | replaced (allocator) |

## `FUN_00411c20` (`storm_chunk_wipe_release`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00411c20..0x00411c36` | `cmp [0x7788cc], 0`; `je`; `test byte [edi+3], 4`; `jne` | skip wipe if debug wipe disabled or chunk flag bit 2 set |
| `0x00411c37..0x00411c58` | compute `word[edi] - 2*(flags&1) - byte[edi+2] - 8`; `call 0x41d2c0(user_ptr, len, 0xdd)` | poison payload with `0xdd` |
| `0x00411c59..0x00411c60` | `call 0x411aa0`; `pop edi`; `pop ebp`; `ret 4` | release chunk header (`EDI`) and return |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_chunk_wipe_release.py --exe /path/to/game.exe --mutation-check
```
