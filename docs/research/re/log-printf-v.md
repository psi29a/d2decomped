# Runtime: variadic log printf wrapper (`FUN_004106b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004106b0` (72 bytes; cited in `docs/research/re/exceptions.md` and `docs/research/re/runtime-support.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004106b0` | `log_printf_v` | 72 bytes (0x004106b0..0x004106f7), __cdecl void(tag, fmt, ...), RET. Asserts fmt!=NULL (line 0x14f), defaults tag to 0x6cc837 (empty string) if NULL, and calls FUN_00410340(ECX=tag, EDX=1, 0, fmt, &va_args). Verified by tools/emu/log_printf_v.py --mutation-check | not ported |

## `FUN_004106b0` (`log_printf_v`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004106b0..0x004106d8` | `if (!fmt) assert(0x14f)` | require non-null format string |
| `0x004106d9..0x004106e4` | `ecx = tag ? tag : 0x6cc837` | default null tag to empty string |
| `0x004106e5..0x004106f7` | `FUN_00410340(ecx, 1, 0, fmt, &va)` | forward variadic log entry |

## Verification

```sh
cd tools/emu
.venv/bin/python log_printf_v.py --exe /path/to/game.exe --mutation-check
```
