# Item property func 2 plain stat with AC rule (`FUN_0065eba0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0065eba0` (100 bytes;
cited in `docs/research/re/drops.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0065eba0` | `item_prop_func2_plain_ac` | 100 bytes (`0x0065eba0..0x0065ec03`), `__fastcall (EDX=ctx, 9 stack args)`, `RET 0x24`, three callees (`FUN_0065ccc0`, `FUN_0065e9e0`, `FUN_0065ea50`). Returns `0` when `mod == 0`. When `item != 0` and `[item] == 4`, calls `FUN_0065ccc0(sext16(stat_id))` regardless of `ECX`. Draws `val = FUN_0065e9e0(ECX=item, EDX=[mod+8], [mod+0xc])`, then tail-stores via `FUN_0065ea50(ECX=item, EDX=a7, ctx, mod, a2, stat_id, 0, val, a6)` and returns its result. Verified by `tools/emu/item_prop_func2_plain_ac.py --mutation-check` | not ported |

## `FUN_0065eba0` (`item_prop_func2_plain_ac`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0065eba0..0x0065ebb7` | if `mod == 0`: return `0` (`RET 0x24`) | null-mod early exit |
| `0x0065ebb8..0x0065ebd1` | if `item != 0 && [item] == 4`: `FUN_0065ccc0(sext16(stat_id))` | apply AC stat rule on any type-4 item |
| `0x0065ebd2..0x0065ec03` | `FUN_0065e9e0(item, [mod+8], [mod+0xc])`, `FUN_0065ea50(..., 0, val, a6)`, `ret 0x24` | draw stat value and commit with param `0` |

## Verification

```sh
cd tools/emu
.venv/bin/python item_prop_func2_plain_ac.py --exe /path/to/game.exe --mutation-check
```
