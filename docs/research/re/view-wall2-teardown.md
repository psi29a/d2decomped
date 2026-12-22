# GAME: Wall2.cpp view teardown (`FUN_004dcf30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004dcf30` (53 bytes; cited in `docs/research/re/client-leave-game-teardown.md`,
`docs/research/re/frontier-ring.md`, and `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004dcf30` | `view_wall2_teardown` | 53 bytes (`0x004dcf30..0x004dcf64`), `__thiscall void(ECX=view)`, `RET`. If `ptr = [view+0xeaa8]` is non-null, frees it via `FUN_0040b3c0(ECX=ptr, EDX=0x6db9bc, 0x55, 0)` (`RET 8`, `".\GAME\Wall2.cpp"` line `0x55`). Zeroes `[view+0xeaa8]`, `[view+0xeab0]`, `[view+0xea9c]`, and `[view+0x38]`. Verified by `tools/emu/view_wall2_teardown.py --mutation-check` | not ported |

## `FUN_004dcf30` (`view_wall2_teardown`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004dcf30..0x004dcf4c` | if `[view+0xeaa8] != 0`: `FUN_0040b3c0(ptr, ".\GAME\Wall2.cpp", 0x55, 0)` | free wall buffer when allocated |
| `0x004dcf4d..0x004dcf64` | zero `+0xeaa8`, `+0xeab0`, `+0xea9c`, `+0x38` | clear wall view fields |

## Verification

```sh
cd tools/emu
.venv/bin/python view_wall2_teardown.py --exe /path/to/game.exe --mutation-check
```
