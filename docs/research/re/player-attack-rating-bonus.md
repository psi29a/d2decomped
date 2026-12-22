# COMBAT: Player CharStats attack-rating bonus (`FUN_004a7300`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004a7300` (50 bytes; cited in
`tools/emu/hit_chance.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004a7300` | `player_attack_rating_bonus` | 50 bytes (`0x004a7300..0x004a7331`), `EAX` base rating, `ECX` unit pointer, plain `RET`: if `ecx != 0`, `[ecx] == 0` (player), and signed `0 <= [ecx+4] < [sgptDataTables+0xbc8]`, indexes `CharStats` table at `[sgptDataTables+0xbc4] + class*0xc4` and adds `[row+0x3c]` to `EAX`. Verified by `tools/emu/player_attack_rating_bonus.py --mutation-check` | not ported |

## `FUN_004a7300` (`player_attack_rating_bonus`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004a7300..0x004a730f` | `test ecx, ecx; je ret; cmp [ecx], 0; jne ret; mov ecx, [ecx+4]; test ecx, ecx; jl ret` | require non-null player unit with non-negative class id |
| `0x004a7310..0x004a732d` | bounds check against `[[DAT_00744304]+0xbc8]`, `imul ecx, 0xc4; add ecx, [edx+0xbc4]; test ecx, ecx; je ret` | locate `CharStats` row |
| `0x004a732e..0x004a7331` | `add eax, [ecx+0x3c]; ret` | add class attack-rating bonus to `EAX` |

## Verification

```sh
cd tools/emu
.venv/bin/python player_attack_rating_bonus.py --exe /path/to/game.exe --mutation-check
```
