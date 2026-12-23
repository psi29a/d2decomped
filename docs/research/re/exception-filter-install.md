# Runtime support: Install or restore unhandled exception filter (`FUN_00403f60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00403f60` (64 bytes; cited in
`docs/research/re/runtime-support.md` and `docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00403f60` | `exception_filter_install` | 64 bytes (`0x00403f60..0x00403f9f`), `__fastcall void(ECX=handler, EDX=ctx, unused)`, `RET 4`, one Win32 IAT call (`KERNEL32!SetUnhandledExceptionFilter`). Records `handler` at `DAT_00992b10` and `ctx` at `DAT_00992b14`; when `handler != 0`, installs `FUN_00403e90` via `SetUnhandledExceptionFilter` and saves the previous filter in `DAT_00992b18`; when `handler == 0` and `DAT_00992b18 != 0`, restores `DAT_00992b18` and clears it to `0`. Verified by `tools/emu/exception_filter_install.py --mutation-check` | not ported |

## `FUN_00403f60` (`exception_filter_install`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00403f60..0x00403f6f` | `[0x992b10]=ecx; [0x992b14]=edx; test ecx, ecx; jne install` | record callback/context and branch on non-null handler |
| `0x00403f70..0x00403f8c` | `if ([0x992b18]) { SetUnhandledExceptionFilter([0x992b18]); [0x992b18]=0; }` | restore previous filter when uninstalling |
| `0x00403f8d..0x00403f9f` | `[0x992b18]=SetUnhandledExceptionFilter(0x403e90); ret 4` | install top-level exception filter |

## Verification

```sh
cd tools/emu
.venv/bin/python exception_filter_install.py --exe /path/to/game.exe --mutation-check
```
