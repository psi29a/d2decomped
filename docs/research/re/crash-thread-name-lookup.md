# Crash-report thread name lookup (`FUN_00401640`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00401640` (50 bytes; cited in `docs/research/re/crash-report.md`, `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00401640` | `crash_thread_name_lookup` | 50 bytes (`0x00401640..0x00401671`), custom convention (`EAX` = output buffer, stack `tid`), `RET 4`, one callee (`FUN_006859d2`). Compares `tid` against `DAT_00992b1c`: on match, calls `FUN_006859d2(out_buf, 0x80, 0x006ff988, -1)` (`"Main Thread"`); on mismatch, writes NUL at `[out_buf]`. Returns `AL = 1` on both paths. Verified by `tools/emu/crash_thread_name_lookup.py --mutation-check` | not ported |

## `FUN_00401640` (`crash_thread_name_lookup`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00401640..0x0040164d` | compare `DAT_00992b1c` with `[ebp+8]`; `jne` empty | check if thread id is main thread |
| `0x0040164e..0x00401668` | `FUN_006859d2(eax, 0x80, 0x6ff988, -1)`; `al = 1; ret 4` | copy `"Main Thread"` into output buffer |
| `0x00401669..0x00401671` | `byte [eax] = 0; al = 1; ret 4` | write empty string on mismatch |

## Verification

```sh
cd tools/emu
.venv/bin/python crash_thread_name_lookup.py --exe /path/to/game.exe --mutation-check
```
