# GAME: Pet/unit hostility predicate (`FUN_00478e70`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00478e70` (101 bytes, `GAME/GAME/?`; cited in
`docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00478e70` | `pet_is_hostile_to_unit` | 101 bytes (`0x00478e70..0x00478ed4`), fastcall (`ECX=viewer`, `EDX=target`), plain `RET`, two callees (`FUN_00650d70`, tail-call `FUN_0047a070`). Walks pet list `DAT_007bb5bc` (`+0x30`) for `[node+0x8] == [target+0xc]`. Returns 1 if either unit is null. When a pet node matches: returns 0 if `[node+0xc] == [viewer+0xc]`, else tail-calls `FUN_0047a070(ECX=[viewer+0xc], EDX=[node+0xc])`. When no pet node matches: if both units have type 1 and `FUN_00650d70(viewer, target)` is nonzero returns 0, else returns 1. Verified by `tools/emu/pet_is_hostile_to_unit.py --mutation-check` | not ported |

## `FUN_00478e70` (`pet_is_hostile_to_unit`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00478e70..0x00478e95` | extract `[target+0xc]` (or -1 if null); scan `DAT_007bb5bc` via `+0x30` for `[node+0x8]` | look up target in client pet list |
| `0x00478e96..0x00478ebe` | null guards -> 1; no pet node: require both `[unit+0] == 1` and `CALL 0x650d70(viewer, target)` -> 0 else 1 | monster-vs-monster alignment check |
| `0x00478ebf..0x00478ed4` | pet node matched: same owner id -> 0, else `JMP 0x47a070(viewer_id, owner_id)` | compare pet owner hostility |

## Verification

```sh
cd tools/emu
.venv/bin/python pet_is_hostile_to_unit.py --exe /path/to/game.exe --mutation-check
```
