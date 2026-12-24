# Bnclient: write cached file with timestamp (`FUN_0051e440`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0051e440` (79 bytes; cited in
`docs/research/re/bnclient.md`, `docs/research/re/names.tsv`, and
`docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051e440` | `bnclient_write_cached_file` | 79 bytes (`0x0051e440..0x0051e48e`), custom `void(ECX=path, EDI=filetime, stack0=data, stack1=len)`, `RET 8`. Creates/truncates `path` via `FUN_00406960`; if handle != -1, writes `(data, len)` via `FUN_004069d0`, calls `KERNEL32!SetFileTime(h, ft, ft, ft)`, and closes handle via `FUN_004069a0`. Verified by `tools/emu/bnclient_write_cached_file.py --mutation-check` | not ported |

## `FUN_0051e440` (`bnclient_write_cached_file`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0051e440..0x0051e462` | `call 0x406960; cmp esi, -1; je done` | create/truncate file for writing |
| `0x0051e463..0x0051e476` | `call 0x4069d0` | write buffer |
| `0x0051e477..0x0051e48e` | `call [0x6cc3a8] (SetFileTime); call 0x4069a0; ret 8` | stamp timestamps and close handle |

## Verification

```sh
cd tools/emu
.venv/bin/python bnclient_write_cached_file.py --exe /path/to/game.exe --mutation-check
```
