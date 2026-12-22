# Storm handler list removal by key (`FUN_0041d110`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0041d110` (68 bytes; cited in `docs/research/re/source-handler-list.md`, `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d110` | `handler_list_remove_by_key` | 68 bytes (`0x0041d110..0x0041d151`), `__stdcall` (`key`), `RET 4`. Acquires the handler list lock (`FUN_0041c1a0`), walks the Storm handler list from `DAT_00708428` while `node > 0` (signed), deleting each node whose `[node+8] == key` via `FUN_0041ca10(ECX=0x708420, node)` (advancing with its return value) or advancing via `[node+4]`, then releases the lock (`FUN_0041c1e0`). Verified by `tools/emu/handler_list_remove_by_key.py --mutation-check` | not ported |

## `FUN_0041d110` (`handler_list_remove_by_key`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0041d110..0x0041d12c` | `call 0x41c1a0`; load `[0x708428]`, clamp `<= 0` to `0`, skip loop if `<= 0` | lock list and check non-empty head |
| `0x0041d12d..0x0041d14a` | loop while `eax > 0`: if `[eax+8] == key` call `FUN_0041ca10(0x708420, eax)` else `eax = [eax+4]` | delete all matching handler records |
| `0x0041d14b..0x0041d151` | `call 0x41c1e0`; `pop ebp`; `ret 4` | release lock and return |

## Verification

```sh
cd tools/emu
.venv/bin/python handler_list_remove_by_key.py --exe /path/to/game.exe --mutation-check
```
