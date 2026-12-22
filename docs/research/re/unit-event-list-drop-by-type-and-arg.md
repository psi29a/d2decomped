# UNIT: Release matching unit event nodes by type and `+0x2c` (`FUN_00540ea0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00540ea0` (58 bytes; cited in
`docs/research/re/collision.md`, `docs/research/re/combat.md`, and
`docs/research/re/event-node-release.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00540ea0` | `unit_event_list_drop_by_type_and_arg` | 58 bytes (`0x00540ea0..0x00540ed9`), `__fastcall void(ECX=ctx, EDX=unit, event_type, match_2c)`, `RET 8`, two callees (`FUN_00553980`, `event_node_release` at `0x00540cd0`). Fetches list head via `FUN_00553980(unit)`. Walks `next = [node+0x24]` (saved before release) and calls `event_node_release(ESI=node, EDI=ctx)` for every node where `byte [node] == event_type` and `[node+0x2c] == match_2c`. Verified by `tools/emu/unit_event_list_drop_by_type_and_arg.py --mutation-check` | not ported |

## `FUN_00540ea0` (`unit_event_list_drop_by_type_and_arg`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00540ea0..0x00540eb0` | `edi = ecx`; `eax = FUN_00553980(edx)`; return if null | fetch unit event list head |
| `0x00540eb1..0x00540ed9` | save `ebx = [eax+0x24]`; match `u8 [eax]` and `[eax+0x2c]`; `event_node_release(ESI=eax, EDI=ctx)` | release all matching nodes along `+0x24` chain |

## Verification

```sh
cd tools/emu
.venv/bin/python unit_event_list_drop_by_type_and_arg.py --exe /path/to/game.exe --mutation-check
```
