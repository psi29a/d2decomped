# Battle.net Chat: Strip `*account` suffix (`FUN_00446840`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00446840` (62 bytes; cited in
`docs/research/re/chatdlg.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00446840` | `chat_strip_account_suffix` | 62 bytes (`0x00446840..0x0044687d`), fastcall (`ECX` src, `EDX` dst), plain `RET`, three callees (`str_find_char` at `0x00413490`, `FUN_006829c0` cdecl `memcpy`, `FUN_004135d0` string copy). If `src[0] == '*'` or `'*'` is not found, copies `src` to `dst` via `FUN_004135d0(dst, src, 0x7fffffff)`. Otherwise copies the prefix before `'*'` with `FUN_006829c0` and writes a terminating NUL byte. Verified by `tools/emu/chat_strip_account_suffix.py --mutation-check` | not ported |

## `FUN_00446840` (`chat_strip_account_suffix`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00446840..0x0044684a` | `cmp byte ptr [esi], 0x2a; je 0x44686f` | keep leading-`'*'` account names intact |
| `0x0044684b..0x0044686e` | `str_find_char(src, '*')`; if found, `memcpy(dst, src, len); dst[len]=0` | strip `*account` suffix |
| `0x0044686f..0x0044687d` | `FUN_004135d0(dst, src, 0x7fffffff); ret` | whole string copy fallback |

## Verification

```sh
cd tools/emu
.venv/bin/python chat_strip_account_suffix.py --exe /path/to/game.exe --mutation-check
```
