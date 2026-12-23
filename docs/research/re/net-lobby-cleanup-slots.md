# Network lobby cleanup and slot release (`FUN_00468170`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00468170` (65 bytes; cited in `docs/research/re/net-join.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00468170` | `net_lobby_cleanup_slots` | 65 bytes (`0x00468170..0x004681b0`), no arguments, plain `RET`. Fetches the window handle via `window_handle_get` (`FUN_004f59a0`), calls `FUN_00451e10(ecx=hwnd, edx=0x00711fec, stack=3)`, clears `DAT_007a6b08 = 0`, and iterates the 7 dword slots at `0x007a6ac0..0x007a6ad8`, calling `FUN_00478a00(ecx=slot)` and zeroing each non-zero entry. Verified by `tools/emu/net_lobby_cleanup_slots.py --mutation-check` | not ported |

## `FUN_00468170` (`net_lobby_cleanup_slots`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00468170..0x00468183` | `push 3; call FUN_004f59a0; mov edx, 0x711fec; mov ecx, eax; call FUN_00451e10` | unregister window handler with tag `0x711fec` and arg `3` |
| `0x00468184..0x0046818d` | `mov dword [0x7a6b08], 0` | clear global lobby state flag |
| `0x0046818e..0x004681b0` | loop `esi = 0x7a6ac0..0x7a6ad8`: if `[esi] != 0`, `FUN_00478a00([esi])` and zero `[esi]` | release and clear 7 lobby object slots |

## Verification

```sh
cd tools/emu
.venv/bin/python net_lobby_cleanup_slots.py --exe /path/to/game.exe --mutation-check
```
