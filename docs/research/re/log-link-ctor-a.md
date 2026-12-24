# LogManager: two-dword link constructor A (`FUN_0040fcb0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0040fcb0` (75 bytes; cited in
`docs/research/re/log-manager.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040fcb0` | `log_link_ctor_a` | 75 bytes (`0x0040fcb0..0x0040fcfa`), `__thiscall void*(ECX=self)`, `RET`. Installs an MSVC SEH frame (`0x006c9cd8`), zeroes `[self+0]` and `[self+4]`, restores `fs:[0]`, and returns `self`. Verified by `tools/emu/log_link_ctor_a.py --mutation-check` | not ported |

## `FUN_0040fcb0` (`log_link_ctor_a`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0040fcb0..0x0040fcd2` | SEH prologue (`0x006c9cd8`, cookie `0x00749de0`) | install exception registration on `fs:[0]` |
| `0x0040fcd3..0x0040fce4` | `mov eax, ecx; mov [eax], 0; mov [eax+4], 0` | clear the two link pointers |
| `0x0040fce5..0x0040fcfa` | restore `fs:[0]`; `ret` | unwind SEH frame and return `this` |

## Verification

```sh
cd tools/emu
.venv/bin/python log_link_ctor_a.py --exe /path/to/game.exe --mutation-check
```
