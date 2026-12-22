# Crash report: append BlizzardError to root path (`FUN_004040b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004040b0` (80 bytes; cited in
`docs/research/re/bugs.md`, `docs/research/re/crash-report.md`, and
`docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004040b0` | `crash_path_append_blizzerr` | 80 bytes (`0x004040b0..0x004040ff`), custom `uint8_t(EDX=path_buf)`. Computes `len = strlen(path_buf)`. Returns `0` if `len == 0x400`. Otherwise, if `len > 0` and `path_buf[len-1]` is neither `'/'` nor `'\\'`, writes `'\\'` at `path_buf[len]`. Calls `FUN_00404110(ECX=0x400, EDX=path_buf, EDI=0x6ff940)` and returns `1` iff return value `< 0x400`. Verified by `tools/emu/crash_path_append_blizzerr.py --mutation-check` | not ported |

## `FUN_004040b0` (`crash_path_append_blizzerr`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004040b0..0x004040d0` | `strlen(edx)`; if `len == 0x400` return `0` | compute length and guard buffer capacity |
| `0x004040d1..0x004040e4` | append `'\\'` when non-empty and no trailing slash | ensure trailing separator |
| `0x004040e5..0x004040ff` | `call 0x404110; cmp eax, 0x400; sbb/neg; ret` | append `BlizzardError` and return `eax < 0x400` |

## Verification

```sh
cd tools/emu
.venv/bin/python crash_path_append_blizzerr.py --exe /path/to/game.exe --mutation-check
```
