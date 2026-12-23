# Critters: nearest live player scan (`FUN_0046c720`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0046c720` (75 bytes; cited in
`docs/research/re/critters.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0046c720` | `critter_nearest_live_player` | 75 bytes (`0x0046c720..0x0046c76a`), custom `Unit*(EDI=best_dist_ptr, stack0=unit)`, `RET 4`. Scans the 8 player pointers at `0x007a7470..0x007a748c`, skipping null slots and players whose mode (`[p+0x10]`) is `0` or `0x0c`. For each live player calls `FUN_006416d0(unit, p)`; whenever the signed distance is strictly `< *best_dist_ptr`, updates `*best_dist_ptr` and records `p`. Returns the closest player or `0`. Verified by `tools/emu/critter_nearest_live_player.py --mutation-check` | not ported |

## `FUN_0046c720` (`critter_nearest_live_player`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0046c720..0x0046c733` | `ebx = 0; esi = 0x7a7470; count = 8` | initialize best pointer and 8-slot cursor |
| `0x0046c734..0x0046c745` | skip if `p == 0`, `[p+0x10] == 0`, or `[p+0x10] == 0xc` | filter out empty/dead/invalid player slots |
| `0x0046c746..0x0046c76a` | `d = FUN_006416d0(unit, p); if d < *edi: best = p; *edi = d` | update closest player and return `best` |

## Verification

```sh
cd tools/emu
.venv/bin/python critter_nearest_live_player.py --exe /path/to/game.exe --mutation-check
```
