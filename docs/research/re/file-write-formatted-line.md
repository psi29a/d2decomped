# Archive dump: Formatted file line writer (`FUN_0045b960`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045b960` (61 bytes; cited in
`docs/research/re/archive-mem-dump.md` and `docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045b960` | `file_write_formatted_line` | 61 bytes (`0x0045b960..0x0045b99c`), `__cdecl BOOL(HANDLE handle, const char *fmt, ...)`, `RET`, two Win32 IAT calls (`USER32!wvsprintfA`, `KERNEL32!WriteFile`). Formats variadic arguments from `[ebp+0x10]` into a 256-byte stack buffer (`[ebp-0x104]`), initializes `[ebp-4]` with the returned byte count, writes that buffer to `handle` via `WriteFile` with `lpOverlapped = 0`, and returns `WriteFile`'s result. Verified by `tools/emu/file_write_formatted_line.py --mutation-check` | not ported |

## `FUN_0045b960` (`file_write_formatted_line`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045b960..0x0045b97d` | `sub esp, 0x104; wvsprintfA(buf, fmt, &va)` | format variadic string into stack buffer |
| `0x0045b97e..0x0045b998` | `[ebp-4]=eax; WriteFile(handle, buf, eax, &[ebp-4], 0)` | write formatted bytes to file handle |
| `0x0045b999..0x0045b99c` | `mov esp, ebp; pop ebp; ret` | cdecl return with WriteFile result in EAX |

## Verification

```sh
cd tools/emu
.venv/bin/python file_write_formatted_line.py --exe /path/to/game.exe --mutation-check
```
