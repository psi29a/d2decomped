# SRC: Close primary MPQ archives (`FUN_004fae00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004fae00` (177 bytes, `SRC/SRC/?`;
cited in `docs/research/re/close-expansion-mpqs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004fae00` | `close_mpq_archives` | 177 bytes (`0x004fae00..0x004faeb0`), `void(void)`, tail-jumps to `close_expansion_mpqs` (`0x4fad70`). Checks eight global MPQ archive handles in order (`0x7d561c`, `0x7d5624`, `0x7d5608`, `0x7d560c`, `0x7d5620`, `0x7d5634`, `0x7d5604`, `0x7d5630`): for each non-zero handle, calls `FUN_005173ac(ECX=handle)` and clears the slot to zero, then tail-jumps to `close_expansion_mpqs`. Verified by `tools/emu/close_mpq_archives.py --mutation-check` | not ported |

## `FUN_004fae00` (`close_mpq_archives`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004fae00..0x004faeab` | check eight primary handle globals (`0x7d561c`..`0x7d5630`), call `0x5173ac(ECX=handle)` and zero slot if non-zero | close primary MPQ handles |
| `0x004faeac..0x004faeb0` | `JMP 0x4fad70` (`close_expansion_mpqs`) | close expansion MPQ handles via tail call |

## Verification

```sh
cd tools/emu
.venv/bin/python close_mpq_archives.py --exe /path/to/game.exe --mutation-check
```
