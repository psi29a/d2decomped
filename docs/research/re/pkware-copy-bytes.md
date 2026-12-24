# STORM: PKWARE dword-then-byte copy (`FUN_006b0830`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b0830` (55 bytes; cited in
`docs/research/re/storm-file.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0830` | `pkware_copy_bytes` | 55 bytes (`0x006b0830..0x006b0866`), `__cdecl void(void *dst, const void *src, u32 count)`, bare `RET`, no callees. Copies `count >> 2` 32-bit dwords from `src` to `dst`, followed by the remaining `count & 3` bytes. Verified by `tools/emu/pkware_copy_bytes.py --mutation-check` | replaced (StormLib) |

## `FUN_006b0830` (`pkware_copy_bytes`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b0830..0x006b0854` | copy `count >> 2` dwords from `src` to `dst` | bulk 4-byte copy loop |
| `0x006b0855..0x006b0866` | copy `count & 3` bytes; `ret` | trailing 0..3 byte copy |

## Verification

```sh
cd tools/emu
.venv/bin/python pkware_copy_bytes.py --exe /path/to/game.exe --mutation-check
```
