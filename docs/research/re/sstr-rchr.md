# Storm Strings: Find last character (`FUN_004134d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004134d0` (62 bytes; cited in
`docs/research/re/chat-ignorelist.md` and `docs/research/re/exe-folder-fill.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004134d0` | `sstr_rchr` | 62 bytes (`0x004134d0..0x0041350d`), stdcall (`str`, `ch`), `RET 8`, one callee (`FUN_0041c340` error setter). On null `str`, sets error `0x57` (`ERROR_INVALID_PARAMETER`) and returns `0`. Otherwise scans bytes until NUL and returns a pointer to the last byte matching `ch & 0xff` (does not matching the terminating NUL), or `0`. Verified by `tools/emu/sstr_rchr.py --mutation-check` | not ported |

## `FUN_004134d0` (`sstr_rchr`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004134d0..0x004134ea` | null check; `FUN_0041c340(0x57); xor eax, eax; ret 8` | invalid-parameter error on null string |
| `0x004134eb..0x00413506` | byte loop comparing `dl == al` while `dl != 0`, updating `esi = ecx` | track last match before NUL |
| `0x00413507..0x0041350d` | `mov eax, esi; pop esi; pop ebp; ret 8` | return last match pointer or `0` |

## Verification

```sh
cd tools/emu
.venv/bin/python sstr_rchr.py --exe /path/to/game.exe --mutation-check
```
