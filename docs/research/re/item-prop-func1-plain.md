# Item property func 1 plain stat (`FUN_0065eb30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0065eb30` (105 bytes;
cited in `docs/research/re/drops.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0065eb30` | `item_prop_func1_plain` | 105 bytes (`0x0065eb30..0x0065eb98`), `__fastcall (ECX=flag, EDX=ctx, 9 stack args)`, `RET 0x24`, three callees (`FUN_0065ccc0`, `FUN_0065e9e0`, `FUN_0065ea50`). Returns `0` when `mod == 0`. When `item != 0`, `[item] == 4`, and `ECX == 1`, calls `FUN_0065ccc0(sext16(stat_id))`. Draws `val = FUN_0065e9e0(ECX=item, EDX=[mod+8], [mod+0xc])`, then stores via `FUN_0065ea50(ECX=item, EDX=a7, ctx, mod, a2, stat_id, 0, val, a6)` and returns its result. Verified by `tools/emu/item_prop_func1_plain.py --mutation-check` | not ported |

## `FUN_0065eb30` (`item_prop_func1_plain`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0065eb30..0x0065eb47` | if `mod == 0`: return `0` (`RET 0x24`) | null-mod early exit |
| `0x0065eb48..0x0065eb66` | if `item != 0 && [item] == 4 && ECX == 1`: `FUN_0065ccc0(sext16(stat_id))` | apply AC stat rule when item is type 4 and `ECX == 1` |
| `0x0065eb67..0x0065eb98` | `FUN_0065e9e0(item, [mod+8], [mod+0xc])`, `FUN_0065ea50(..., 0, val, a6)`, `ret 0x24` | draw stat value and commit with param `0` |

## Verification

```sh
cd tools/emu
.venv/bin/python item_prop_func1_plain.py --exe /path/to/game.exe --mutation-check
```
