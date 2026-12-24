# Client Units: Set unit overlay bytes (`FUN_00474390`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00474390` (57 bytes; cited in
`docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00474390` | `unit_overlay_bytes_set` | 57 bytes (`0x00474390..0x004743c8`), fastcall (`ECX` object, `DL` byte0, stack `byte1`, `byte2`), `RET 8`. On null `ECX`, reports fatal assertion line `0x167` via `assert_caller_address` (`0x00408090`) and `FUN_00408a60` and exits `-1` (`FUN_00681e09`). Otherwise stores `DL`, `byte1`, `byte2` at `[ECX + 0x25]`, `[ECX + 0x26]`, `[ECX + 0x27]`. Verified by `tools/emu/unit_overlay_bytes_set.py --mutation-check` | not ported |

## `FUN_00474390` (`unit_overlay_bytes_set`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00474390..0x00474396` | `test ecx, ecx; jne 0x4743b6` | null-pointer check on target struct |
| `0x00474397..0x004743b5` | `assert_caller_address`; `FUN_00408a60(0x6cc837, site, 0x167)`; `exit(-1)` | fatal assertion path |
| `0x004743b6..0x004743c8` | `[ecx+0x25]=dl`, `[ecx+0x26]=arg0`, `[ecx+0x27]=arg1`; `ret 8` | store three state/overlay bytes |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_overlay_bytes_set.py --exe /path/to/game.exe --mutation-check
```
