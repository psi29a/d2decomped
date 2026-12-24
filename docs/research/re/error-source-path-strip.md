# RUNTIME: ErrorManager source path prefix stripper (`FUN_00408000`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00408000` (79 bytes; cited in
`docs/research/re/runtime-support.md`, `docs/research/re/replaced.tsv`, `docs/research/re/frontier-ring.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00408000` | `error_source_path_strip` | 79 bytes (`0x00408000..0x0040804e`), fastcall (`ECX = path`). Lazily initializes `DAT_0074f0d4` when zero to `max(0, strlen(0x6cd068) - strlen(0x6cd04c))` using `FUN_00413750`. Then measures `strlen(path)`: if strictly greater (unsigned) than `DAT_0074f0d4`, returns `path + DAT_0074f0d4`, else returns `path`. Verified by `tools/emu/error_source_path_strip.py --mutation-check` | replaced |

## `FUN_00408000` (`error_source_path_strip`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00408000..0x00408037` | if `[0x74f0d4] == 0`: `[0x74f0d4] = max(0, strlen(0x6cd068) - strlen(0x6cd04c))` | lazy prefix-length calibration |
| `0x00408038..0x0040804e` | if `strlen(path) > [0x74f0d4]` (unsigned): return `path + [0x74f0d4]`; else `path` | strip prefix if path is longer |

## Verification

```sh
cd tools/emu
.venv/bin/python error_source_path_strip.py --exe /path/to/game.exe --mutation-check
```
