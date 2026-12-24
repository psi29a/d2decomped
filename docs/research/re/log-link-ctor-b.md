# LogManager: two-dword link constructor B (`FUN_0040fe10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0040fe10` (75 bytes; cited in
`docs/research/re/log-manager.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040fe10` | `log_link_ctor_b` | 75 bytes (`0x0040fe10..0x0040fe5a`), `__thiscall void*(ECX=self)`, `RET`. Installs an MSVC SEH frame (`0x006c9d70`), zeroes `[self+0]` and `[self+4]`, restores `fs:[0]`, and returns `self`. Verified by `tools/emu/log_link_ctor_b.py --mutation-check` | not ported |

## `FUN_0040fe10` (`log_link_ctor_b`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0040fe10..0x0040fe32` | SEH prologue (`0x006c9d70`, cookie `0x00749de0`) | install exception registration on `fs:[0]` |
| `0x0040fe33..0x0040fe44` | `mov eax, ecx; mov [eax], 0; mov [eax+4], 0` | clear the two link pointers |
| `0x0040fe45..0x0040fe5a` | restore `fs:[0]`; `ret` | unwind SEH frame and return `this` |

## Verification

```sh
cd tools/emu
.venv/bin/python log_link_ctor_b.py --exe /path/to/game.exe --mutation-check
```
