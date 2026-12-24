# VIDEO: Direct3D driver open slot (`FUN_006b55e0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `006b55e0` (77 bytes; cited in
`docs/research/re/video-drivers.md`, `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b55e0` | `d3d_driver_open` | 77 bytes (`0x006b55e0..0x006b562c`), fastcall (`ECX`, `EDX`). Returns `1` immediately when `DAT_00970e40` (cutscene flag) is nonzero. Otherwise calls `FUN_006b4fd0` (with `ESI = ECX`, `EAX = EDX`); returns `0` if that fails. On success calls `FUN_006b3800()`, then invokes COM vtable slot `+0x2c` on `DAT_00970e68` with `(obj, 0, 1)` when `[[DAT_007c9148]+0x10]` is nonzero or `(obj, 0, 9)` when zero, and returns `1`. Verified by `tools/emu/d3d_driver_open.py --mutation-check` | replaced |

## `FUN_006b55e0` (`d3d_driver_open`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x006b55e0..0x006b55ea` | if `[0x970e40] != 0` return `1` | cutscene window open short-circuit |
| `0x006b55eb..0x006b55f8` | `FUN_006b4fd0(esi=ecx, eax=edx)`; if 0 return `0` | open Direct3D device |
| `0x006b55f9..0x006b562c` | `FUN_006b3800()`; call `vtable[+0x2c](obj, 0, flag ? 1 : 9)`; return `1` | clear surface and set cooperative/display mode |

## Verification

```sh
cd tools/emu
.venv/bin/python d3d_driver_open.py --exe /path/to/game.exe --mutation-check
```
