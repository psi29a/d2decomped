# Item property func 3 first-or-draw stat (`FUN_0065ec10`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0065ec10` (112 bytes;
cited in `docs/research/re/drops.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0065ec10` | `item_prop_func3_first_or_draw` | 112 bytes (`0x0065ec10..0x0065ec7f`), `__fastcall (ECX=flag, EDX=ctx, 9 stack args)`, `RET 0x24`, three callees (`FUN_0065ccc0`, `FUN_0065e9e0`, `FUN_0065ea50`). Returns `0` when `mod == 0`. When `item != 0`, `[item] == 4`, and `ECX == 1`, calls `FUN_0065ccc0(sext16(stat_id))`. Uses `first = [ebp+0x1c]` directly when nonzero, otherwise draws `val = FUN_0065e9e0(ECX=item, EDX=[mod+8], [mod+0xc])`. Stores via `FUN_0065ea50(ECX=item, EDX=a7, ctx, mod, a2, stat_id, 0, val, a6)` and returns its result. Verified by `tools/emu/item_prop_func3_first_or_draw.py --mutation-check` | not ported |

## `FUN_0065ec10` (`item_prop_func3_first_or_draw`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0065ec10..0x0065ec27` | if `mod == 0`: return `0` (`RET 0x24`) | null-mod early exit |
| `0x0065ec28..0x0065ec46` | if `item != 0 && [item] == 4 && ECX == 1`: `FUN_0065ccc0(sext16(stat_id))` | apply AC stat rule when item is type 4 and `ECX == 1` |
| `0x0065ec47..0x0065ec7f` | if `[ebp+0x1c] == 0`: draw via `FUN_0065e9e0`; store via `FUN_0065ea50(..., 0, val, a6)` | reuse `first` if nonzero, else roll and store with param `0` |

## Verification

```sh
cd tools/emu
.venv/bin/python item_prop_func3_first_or_draw.py --exe /path/to/game.exe --mutation-check
```
