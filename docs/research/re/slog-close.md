# STORM: SLog handle close (`FUN_0041fd00`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041fd00` (58 bytes; cited in
`docs/research/re/src-slog-close-free.md` and `docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041fd00` | `slog_close` | 58 bytes (`0x0041fd00..0x0041fd39`), `__stdcall void(handle)`, `RET 4`, three internal callees (`FUN_0041fa80`, `FUN_0041fa40`, `FUN_0041fc80`) plus Win32 `CloseHandle` (`0x006cc134`). Looks up the log node via `FUN_0041fa80(EDI=handle, &bucket, 0)`. If non-null, flushes it with `FUN_0041fa40(ESI=node)`, calls `CloseHandle([node+8])`, and unlinks/frees it via `FUN_0041fc80(ESI=bucket, EDX=node)`. Verified by `tools/emu/slog_close.py --mutation-check` | not ported |

## `FUN_0041fd00` (`slog_close`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041fd00..0x0041fd17` | `FUN_0041fa80(EDI=handle, &[ebp+8], 0)`; return if null | look up log record and bucket index |
| `0x0041fd18..0x0041fd29` | `FUN_0041fa40(ESI=node)`; `CloseHandle([node+8])` | flush pending log bytes and close Win32 file handle |
| `0x0041fd2a..0x0041fd39` | `FUN_0041fc80(ESI=[ebp+8], EDX=node)`; `ret 4` | unlink node from bucket and free |

## Verification

```sh
cd tools/emu
.venv/bin/python slog_close.py --exe /path/to/game.exe --mutation-check
```
