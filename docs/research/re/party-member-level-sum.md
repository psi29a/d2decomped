# Party: member level sum (`FUN_00540890`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00540890` (73 bytes; cited in
`docs/design/net-host.md` and `docs/research/re/party.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00540890` | `party_member_level_sum` | 73 bytes (`0x00540890..0x005408d8`), `__fastcall uint32(ECX=game, EDX=unit)`, `RET`. Calls `FUN_00554630(unit)` to fetch the party ID. When `AX == 0xFFFF` (not in a party), returns `FUN_00625480(unit, 0x0c, 0)` (unit's own level stat). Otherwise zeroes a local accumulator, invokes `FUN_005405a0(game, unit, 0x005404c0, &acc)`, and returns `acc`. Verified by `tools/emu/party_member_level_sum.py --mutation-check` | not ported |

## `FUN_00540890` (`party_member_level_sum`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00540890..0x005408ac` | `FUN_00554630(unit)`, `cmp ax, 0xffff` | check whether unit belongs to a party |
| `0x005408ae..0x005408bd` | `FUN_00625480(unit, 0xc, 0); ret` | solo fallback: return unit's level stat |
| `0x005408be..0x005408d8` | `FUN_005405a0(game, unit, 0x5404c0, &acc); mov eax, acc; ret` | iterate party members with level-summing callback |

## Verification

```sh
cd tools/emu
.venv/bin/python party_member_level_sum.py --exe /path/to/game.exe --mutation-check
```
