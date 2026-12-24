# sbig_is_one_fast: the is-one gate of a small-big number

The tracing agent chose the name below, after the `sbig_is_zero_fast` row for
the sibling core (`FUN_00422780`, names.tsv); the callees were already named
(`sbig_normalize`). The oracle:

```sh
cd tools/emu && .venv/bin/python sbig_is_one_fast.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00422750` | `sbig_is_one_fast` | The number in ESI (its callers load it there), no stack words, plain RET: calls `sbig_normalize` (`FUN_00422140`) on it, then answers 1 exactly when count (`+4`) − base (`+0x10`) is 1 (the comparison runs mod 2^32), the unsigned `base < count` holds and the word at data (`+8`) + base·4 equals that same 1; otherwise 0. It is the fastcall internal behind `sbig_is_one` (`FUN_00423910`, source-sbig-api.md) | no counterpart found in the tree (Storm numbers are game-side only) |

## Callers

XrefsTo measured 2026-12-21 found six sites: the `sbig_is_one` wrapper
(`FUN_00423910`, which loads its stack argument into ESI and forwards), three
inside `FUN_00425350` (`sbig_pow_mod`) at 0x42542d, 0x4254d7 and 0x42550f and
two inside `FUN_004255e0` at 0x425697 and 0x4256ba — the modular-arithmetic
peel-off loops that compare against one.

## Notes

- The `base < count` gate is only reachable when count − base wraps to 1: with
  no wrap, count − base == 1 already implies it. The single such state is
  count 0 with base 0xFFFFFFFF; the oracle fixes exactly that case (with the
  word below the buffer set to 1, where the real code still answers 0 because
  the gate runs before the data read).
- `sbig_normalize` stops at the first non-zero trailing entry and converges
  count toward base (names.tsv row `00422140`); the oracle hooks it as a no-op
  so the gates are exercised on struct states the case sets directly.

## The disassembly

The body spans `0x422750`..`0x422777` (40 octets per functions.tsv): the
normalize call at 0x422750..0x422752, the count/base load and subtraction with
the equality gate at 0x422757..0x422764, the unsigned gate and the data word
comparison at 0x422766..0x422770, and the two return paths at 0x422772 and
0x422775. Re-check: disassemble `0x422750`..`0x422778`.

## The oracle

`tools/emu/sbig_is_one_fast.py` runs the core on freshly built number structs
(six fixed states plus random count/base pairs against a zeroed buffer) with
`sbig_normalize` hooked, and checks the answer together with the single
normalize call on the number. `--mutation-check` plants seven model defects
and requires each to be caught: `delta_any`, `drop_base_gate`, `index_count`,
`drop_data_gate`, `ret_zero_on_hit`, `delta_negated`,
`normalize_not_called`.