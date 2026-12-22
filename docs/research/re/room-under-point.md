# room_under_point: the lookup that resolves a point to its room

The tracing agent chose the name below from what the body does; [collision.md](collision.md)'s batch-12 section already describes this lookup under "Finding the room under a point, near list first", and the name follows that reading. The oracle:

```sh
cd tools/emu && .venv/bin/python room_under_point.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00465420` | `room_under_point` | Fastcall ECX an x, EDX a y over a 0x204-byte frame and a plain `RET`: the (0, 0) pair answers 0 with no lookup. With the client control unit `DAT_0x7a6a70` set, `unit_room` (`FUN_00620bb0`, ret 4) takes it and `FUN_00463740` (collision.md:1054's near search: ECX the room, EDX the x, the y on the stack, ret 4) looks the point up in that unit's near list; a nonzero answer comes back at once. A missing control unit or an empty near list falls through to `FUN_00619da0` with (DAT_0x7a0634 the client act, x, y — three stack words, ret 0xc), and a nonzero answer comes back too. With neither answer the formatter `FUN_00413a40` (bare `RET`, the caller pops) runs on the frame buffer at EBP-0x204 with size 0x200, the format at 0x6d6a60 ("Unable to find room for unit...  hControlUnit:%8x  hUnitRoom:%8x  ghAct:%8x  nX:%d  nY:%d") and the values control unit, the room found so far or 0, the act, x and y; then the internal-error trio reports line 0x13c through `FUN_00408090`/`FUN_00408a60` and the process exits -1 | not compared: collision.md records no d2d counterpart of this lookup order |

## Callers

XrefsTo measured 2026-12-21 found six `UNCONDITIONAL_CALL` sites, the six
collision.md's batch-12 section lists: `FUN_00465fd0` (the unit-creation
helper) at 0x466027, `FUN_00466360` (the monster-colour/creation step) at
0x466467, `FUN_004654c0` (the unit's hard teleport, automap.md:95) at
0x4654e6, `FUN_00466200` (the 0x59 assign-player handler, net-packets.md:122)
at 0x466267, `FUN_004c2540` at 0x4c257d and `FUN_004c26f0` at 0x4c27dc.

## Notes

- The control-unit and act words are the two the rest of the client uses:
  collision.md line 1111 reads `DAT_0x7a6a70` as the control unit, and
  gdi-driver.md:124 ties `DAT_0x7a0634` to the client act record. The two
  words have no other writer visible from this function; XrefsTo on each
  address was not part of this item.
- A one-sided zero is not the null pair: `(0, y)` and `(x, 0)` both keep
  looking up, which is why the gate tests ECX and EDX separately.

## The disassembly

The body spans `0x465420`..`0x4654bc`: prologue and the (0, 0) gate at
`0x465420`..`0x46544a`, the control-unit near search at
`0x46544b`..`0x465463`, the act-level search at `0x465465`..`0x465474`, the
fatal formatter, error trio and exit at `0x465476`..`0x4654bb`. Re-check:
disassemble `0x465420`..`0x4654bd`.

## The oracle

`tools/emu/room_under_point.py` hooks the four lookups and formatter plus the
error trio with scripted per-case values (the near search's fastcall
registers are recorded too) and presets the two global words. It checks the
call trace with arguments, the returned EAX — or, past a double miss, the
fatal trace ending at exit(-1), caught as a FatalAbort — and the preserved
EBX/ESI/EDI on the returning paths: 6 fixed cases (the null pair, one zero
side, no control unit, near hit, near miss with an act hit, and the fatal
double miss) plus 1000 random ones. `--mutation-check` plants seven model
defects and requires each to be caught: `null_gate_off`,
`near_hit_not_returned`, `act_args_swapped`, `room_arg_zero`,
`fmt_size_wrong`, `line_wrong`, `exit_code_wrong`. The fatal path leaves the
registers where the lookup had them — exit does not restore them — which is
what the oracle expects on a halted case.