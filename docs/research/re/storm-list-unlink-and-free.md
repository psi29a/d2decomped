# Storm intrusive list unlink and free (`FUN_0052e600`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0052e600` (68 bytes; cited in `docs/research/re/net-join.md`, `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052e600` | `storm_list_unlink_and_free` | 68 bytes (`0x0052e600..0x0052e643`), `__thiscall` (`ECX` = list, `item`), `RET 4`. Reads the next link from `[item + [list] + 4]` (or `[list + 8]` if `item == 0`), clamps non-positive values to `0`, unlinks `item` via `FUN_0044f820(ECX=item)`, frees `item` via `FUN_00412650(item, 0x70f56c, -2, 0)`, and returns the next pointer. Verified by `tools/emu/storm_list_unlink_and_free.py --mutation-check` | not ported |

## `FUN_0052e600` (`storm_list_unlink_and_free`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0052e600..0x0052e625` | select `item + [list]` or `list + 4`, read `[link+4]`, clamp `<= 0` to `0` into `edi` | save next valid item pointer |
| `0x0052e626..0x0052e643` | `FUN_0044f820(item)`; `FUN_00412650(item, 0x70f56c, -2, 0)`; return `edi`; `ret 4` | unlink, free, and return next |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_list_unlink_and_free.py --exe /path/to/game.exe --mutation-check
```
