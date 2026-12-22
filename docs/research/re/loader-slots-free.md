# loader_slots_free: tearing the two loader-slot buffers down

The tracing agent chose the name below, after the `loader_slot_file_load` and
`loader_slot_strings` rows (names.tsv) that fill the same words; loader-slot-strings.md
documents the pair. The oracle:

```sh
cd tools/emu && .venv/bin/python loader_slots_free.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005239c0` | `loader_slots_free` | Argument-free, plain RET: reads the first loader-slot buffer word at DAT_0x882744; when it is non-null, frees it through the SFile free (`FUN_00416710`, one stack argument) and stores 0 back. Repeats for the second slot at DAT_0x882750. EAX ends as the last free call's answer when the second slot was live, and 0 otherwise | no counterpart found in the tree (the loader slots are game-side only, loader-slot-strings.md) |

## Callers

XrefsTo measured 2026-12-21 found two sites: `FUN_0051e270`
(`slot_string_pair_check`, names.tsv) at 0x51e32a and `FUN_00521dc0` (unnamed;
it copies the second loader string out with `FUN_004135d0` and then calls this)
at 0x521f1f — both teardown paths that run once a registered pair has been
consumed. unnamed-frontier.md already records that `FUN_005234d0` and this
function write the two words.

## Notes

- The free asserts against a null argument in the real code (`FUN_00416710`
  pushes 0x57 and calls the error report on it), and both call sites only reach
  it through non-null checks, so the oracle passes no null there.

## The disassembly

The body spans `0x5239c0`..`0x5239f3` (51 octets per functions.tsv): the first
slot's load, gate and free at 0x5239c0..0x5239cf, the second slot's at
0x5239d9..0x5239e8, and the plain RET at 0x5239f2. Re-check: disassemble
`0x5239c0`..`0x5239f4`.

## The oracle

`tools/emu/loader_slots_free.py` sets the two global words to scripted pointer
values (four fixed states: both live, first only, second only, both null, plus
random heap-pointer pairs) with the SFile free hooked, and checks which
pointers reach the free in order, that both words end at 0, and that EAX
follows the second slot's liveness. `--mutation-check` plants five model
defects and requires each to be caught: `second_not_freed`, `no_clear_first`,
`free_null_slots`, `ret_zero`, `ret_first_ret`.
