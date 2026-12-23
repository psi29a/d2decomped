# Missiles: unit txt record HitClass getter (`FUN_0064a5a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0064a5a0` (69 bytes; cited in `tools/emu/fan_owner_events.py` and `tools/emu/missile_block.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0064a5a0` | `missile_unit_get_hit_class` | 69 bytes (0x0064a5a0..0x0064a5e4), __stdcall uint32(unit), RET 4, leaf function. Returns 0 if unit==NULL, unit->type!=3, unit->txt_id<0, unit->txt_id>=[DAT_00744304+0xb6c], or record pointer is 0; otherwise returns zero-extended byte at record+0x94, the Missiles.txt `HitClass` (stride 0x1a4). Verified by tools/emu/missile_unit_get_hit_class.py --mutation-check with an allocated record base (the zero-record-pointer path is not exercised) | not ported |

## `FUN_0064a5a0` (`missile_unit_get_hit_class`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0064a5a0..0x0064a5ae` | `test eax, eax; je 0; cmp [eax], 3; jne 0` | require non-null missile unit (type == 3) |
| `0x0064a5af..0x0064a5c3` | `txt_id = [unit+4]; signed check [0, [sgpt+0xb6c])` | range-check missile txt record index |
| `0x0064a5c4..0x0064a5e4` | `rec = [sgpt+0xb64] + txt_id * 0x1a4; movzx eax, [rec+0x94]` | return uint8 Missiles.txt `HitClass` at +0x94 or 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python missile_unit_get_hit_class.py --exe /path/to/game.exe --mutation-check
```
