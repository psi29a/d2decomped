# QUESTS: Act 2 Seven Tombs stairs warp gate (`FUN_0059da10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0059da10` (58 bytes; cited in
`docs/research/re/quests-act2.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0059da10` | `q14_operate_stairs_to_tombs` | 58 bytes (`0x0059da10..0x0059da49`), `__thiscall int(ECX=op_arg)`, `RET`, two callees (`FUN_00543640`, `FUN_0059d9d0`). Queries quest record `0x0d` via `FUN_00543640([op_arg], 0xd)`. Blocks warp if the record is non-null, `byte [quest+9] == 1`, and `byte [[quest+0x18]+0xb] == 0`. Otherwise, when `unit = [op_arg+4]` is non-null and `[unit+0x10] == 2` (walk mode), calls `FUN_0059d9d0(op_arg)`. Returns `0` on each path. Verified by `tools/emu/q14_operate_stairs_to_tombs.py --mutation-check` | not ported |

## `FUN_0059da10` (`q14_operate_stairs_to_tombs`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0059da10..0x0059da31` | `FUN_00543640([esi], 0xd)`; if non-null and `[q+9]==1` and `[qdata+0xb]==0` return `0` | gate stairs on Seven Tombs quest open flag |
| `0x0059da32..0x0059da49` | require `[esi+4] != NULL` and `[unit+0x10] == 2`; `FUN_0059d9d0(esi)`; return `0` | run warp only for walking unit |

## Verification

```sh
cd tools/emu
.venv/bin/python q14_operate_stairs_to_tombs.py --exe /path/to/game.exe --mutation-check
```
