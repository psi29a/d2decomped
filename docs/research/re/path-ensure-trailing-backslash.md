# RUNTIME: Ensure trailing backslash on path buffer (`FUN_00406b20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00406b20` (60 bytes; cited in
`docs/research/re/runtime-support.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00406b20` | `path_ensure_trailing_backslash` | 60 bytes (`0x00406b20..0x00406b5b`), `__fastcall int(ECX=buf, EDX=size)`, `RET`, one callee (`FUN_00413750`). Returns `0` if `buf == 0` or `size == 0`. Measures `n = FUN_00413750(buf)`; returns `1` immediately if `n > 0` and `buf[n - 1] == '\\'`. Returns `0` if `n + 1 == size`; otherwise writes `'\\'` at `buf[n]`, NUL at `buf[n + 1]`, and returns `1`. Verified by `tools/emu/path_ensure_trailing_backslash.py --mutation-check` | replaced (`replaced.tsv`) |

## `FUN_00406b20` (`path_ensure_trailing_backslash`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00406b20..0x00406b2d` | `test esi, esi; je; test edi, edi; je` | reject null buffer or zero size with `0` |
| `0x00406b2e..0x00406b3e` | `FUN_00413750(buf)`; if `n > 0 && buf[n-1] == '\\'` return `1` | already backslash-terminated |
| `0x00406b3f..0x00406b5b` | if `n + 1 == size` return `0`; else write `'\\'`, `0`, return `1` | append backslash + NUL when room permits |

## Verification

```sh
cd tools/emu
.venv/bin/python path_ensure_trailing_backslash.py --exe /path/to/game.exe --mutation-check
```
