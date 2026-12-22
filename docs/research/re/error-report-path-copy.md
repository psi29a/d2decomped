# RUNTIME: Bounded error-report path copy (`FUN_00401740`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00401740` (79 bytes; cited in
`docs/research/re/exe-folder-fill.md`, `docs/research/re/runtime-support.md`, `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00401740` | `error_report_path_copy` | 79 bytes (`0x00401740..0x0040178e`), pure leaf fastcall (`ECX = src`). Copies up to `0x3ff` (1023) bytes from `src` into `DAT_0098a280`, null-terminates, scans the remainder of `src` to compute full `strlen(src)`, and clears `DAT_0098a280[0] = 0` whenever `strlen(src) >= 0x400`. Verified by `tools/emu/error_report_path_copy.py --mutation-check` | replaced |

## `FUN_00401740` (`error_report_path_copy`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00401740..0x00401764` | copy up to `0x3ff` bytes from `ecx` to `0x98a280`, stopping at NUL | bounded copy loop |
| `0x00401765..0x00401778` | if `0x3ff` bytes copied: write NUL at `+0x3ff` and scan `src` to NUL | compute full source length |
| `0x00401779..0x0040178e` | if `strlen(src) >= 0x400`: `byte [0x98a280] = 0`; `ret` | reject oversized path |

## Verification

```sh
cd tools/emu
.venv/bin/python error_report_path_copy.py --exe /path/to/game.exe --mutation-check
```
