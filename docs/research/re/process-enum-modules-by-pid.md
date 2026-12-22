# Crash report: query process module by PID (`FUN_00407a20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00407a20` (81 bytes; cited in
`docs/research/re/crash-report.md` and `docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00407a20` | `process_enum_modules_by_pid` | 81 bytes (`0x00407a20..0x00407a70`), custom `uint8_t(ECX=pid, EDX=out_buf, stack0=size)`, `RET 4`. Calls `OpenProcess(0x410, 0, pid)`; if non-null, calls PSAPI thunk `FUN_006b13c2(h, 0, out_buf, size)`. Calls `CloseHandle(h)` on both success and failure paths (including null) and returns `1` iff both succeed, else `0`. Verified by `tools/emu/process_enum_modules_by_pid.py --mutation-check` | not ported |

## `FUN_00407a20` (`process_enum_modules_by_pid`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00407a20..0x00407a3b` | `OpenProcess(0x410, 0, pid)`; if null jump to fail | open target process |
| `0x00407a3c..0x00407a4c` | `call 0x6b13c2(h, 0, out_buf, size)`; if 0 jump to fail | query process module |
| `0x00407a4d..0x00407a70` | `CloseHandle(h)`, return `1` (ok) or `0` (fail) | close handle and return |

## Verification

```sh
cd tools/emu
.venv/bin/python process_enum_modules_by_pid.py --exe /path/to/game.exe --mutation-check
```
