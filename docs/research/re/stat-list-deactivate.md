# stat_list_deactivate: one branch of the item-stat toggle

The tracing agent chose the name below. The callees were already named
(`stat_array_of`, `item_stat_cost_row`, `stat_delta_up_lists`), and
[stats.md](stats.md) documents the flag family this function manipulates
(0x80000000 expanded, 0x40000000 "switched off", 0x2000 list kinds). The oracle:

```sh
cd tools/emu
.venv/bin/python stat_list_deactivate.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00627a40` | `stat_list_deactivate` | Stack A and B (RET 8, returns 0 or 1). L = [B+0x5c]: when L is null, or its +4 is not A, the function re-runs the item-stat toggle `FUN_00627910(A, B, 0)` and returns 0. On the main path K = [A+0x5c] must exist with flag bit 0x80000000 at +0x10 and L's flags must not carry 0x40000000; both guards return 0 otherwise. It sets that bit on L, walks the pair `stat_array_of` returns for L ({array, count-short} at +0x48 when expanded, else +0x24) and per entry takes key = the dword at the entry, stat id = bits 16..31 of the key, its ItemStatCost row from `FUN_0045c4f0` and — when the row's +4 carries the mask byte held at `0x6ce270` — pushes the negated entry value up K's lists with `FUN_00626920(list K, key, −value on the stack, ctx B)`. Returns 1 after the walk; a negative sign-extended count walks nothing | no counterpart found in the tree |

## Callers

One call fragment: `FUN_00627910` at 0x627978 (XrefsTo, measured 2026-12-14),
on its path where the toggled list belongs to the first argument and the flag
bit 0x40000000 is clear. [weapon-switch.md](weapon-switch.md) cites this
function as one of the two branches `FUN_00627910` dispatches on; the sibling
`FUN_00627860` clears the bit instead and re-calls the toggle with enable 1.

## Notes

- The mask byte at `0x6ce270` is read inside the loop, so the case controls it
  by writing that global before each run; `stat_array_of` was left running as
  real code (17 bytes, one flag test) rather than hooked.
- Block guards mirror [stats.md](stats.md)'s `FUN_00626e10` enable path: a list
  with the switched-off bit already set is skipped, and K must be expanded for
  the walk target to exist.

## The disassembly

The body spans `0x627a40`..`0x627aed` (176 octets per functions.tsv, RET 0x8 at
both exits); the guards are at `0x627a43`..`0x627a7d`, the flag set and loop at
`0x627a8b`..`0x627ae4`. Re-check: disassemble `0x627a40`..`0x627aed`.