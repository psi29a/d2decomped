# CLIENT: silent stash close (S->C 0x77 action 0x11) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00489f50` (91 bytes; cited in `menu.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00489f50` | `stash_close_silent` | 91 bytes (`0x00489f50..0x00489faa`), zero-arg `RET`, two callees (`FUN_00455f20`, `FUN_00478a00`). When `[0x7bcbf0]` is `0xc` or `0xd`, clears `[0x7bcbf0] = 0` and calls `FUN_00455f20(ECX=0x19, EDX=1, 0)` without sending a C->S packet. Then, for each of `[0x7bcc2c]` and `[0x7bcc3c]`, if non-null calls `FUN_00478a00(ECX=ptr)` and clears the global to `0`. Verified by `tools/emu/stash_close_silent.py --mutation-check` | not ported |

## `FUN_00489f50` (`stash_close_silent`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00489f50..0x00489f77` | `MOV EAX,[0x7bcbf0]` / `CMP 0xc/0xd` / `MOV [0x7bcbf0],0` / `CALL 0x455f20(0x19, 1, 0)` | close stash panel when state is `0xc` or `0xd` |
| `0x00489f78..0x00489f90` | `MOV ECX,[0x7bcc2c]` / `TEST ECX,ECX` / `CALL 0x478a00` / `MOV [0x7bcc2c],0` | free first stash art buffer when loaded |
| `0x00489f91..0x00489faa` | `MOV ECX,[0x7bcc3c]` / `TEST ECX,ECX` / `CALL 0x478a00` / `MOV [0x7bcc3c],0` / `RET` | free second stash art buffer when loaded |

## Verification

```sh
cd tools/emu
.venv/bin/python stash_close_silent.py --exe /path/to/game.exe --mutation-check
```
