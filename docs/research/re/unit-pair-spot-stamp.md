# FUN_005fd850 — `unit_pair_spot_stamp`

A fastcall on EDX (unit) plus two stack words the body does not read, with no caller found in
the binary. It resolves the unit's room through `d2d_unit_room`, bails when that is null, picks
the unit's x/y with the same type window as T312 and T330 (static path fields +0xc/+0x10 for
types 2/4/5, else `d2d_path_get_x/y` or 0 with no path), then runs up to ten rounds that advance
the pair at unit +0x20/+0x24 through a multiply by 0x6ac690c5 plus an addend, reduce two derived
words with the 0xCCCCCCCD divide-by-ten sequence and form positions `(remainder + base - 0x14)`.
Each round tests the spot through `FUN_0064d870` (a collision-pattern query, collision.md); a zero
low-word answer ends the loop in success, when the last positions go through `FUN_00648ad0`, which
stamps words at path +0x10/+0x12 and clears its +0x58. Two accessors run once before the rounds:
`FUN_00649180` (the unit width get, path.md) and `FUN_00648c10` (the collision flag), both fed from
`[unit+0x2c]`, so a null path passes 0 to the latter.

## The disassembly (0x5fd850..0x5fd9b4, RET 0x8)

| Address  | Instruction                                            | Role                                                        |
|----------|--------------------------------------------------------|-------------------------------------------------------------|
| 0x5fd85e | `call d2d_unit_room` with one push                     | a null answer bails with 0 at 0x5fd873                      |
| 0x5fd88f | `call d2d_path_get_x`; 0x5fd8a1 reads path +0xc       | x from the helper or the static field; no path gives 0      |
| 0x5fd8c0 | `call d2d_path_get_y`; 0x5fd8cf reads path +0x10      | y likewise                                                  |
| 0x5fd8e2 | `call FUN_00649180`                                   | the width get, ret 4; its answer is a spot-test argument    |
| 0x5fd8ee | `call FUN_00648c10`                                   | the collision flag of `[unit+0x2c]`, also a test argument   |
| 0x5fd907 | `mul` by 0x6ac690c5, add, adc                         | the pair advances once per round, stored back at +0x20/+0x24 |
| 0x5fd916 | `mov eax,0xcccccccd; mul`                             | the divide-by-ten sequence of both blocks                   |
| 0x5fd930 | `lea ebx,[edx+eax-0x14]`; 0x5fd965 same for y         | the positions the round tests                               |
| 0x5fd974 | `call FUN_0064d870`                                   | five stack args (room, x, y, width word, flag), ret 0x14    |
| 0x5fd9a4 | `call FUN_00648ad0`                                   | on success: target `[unit+0x2c]` with the two positions     |

The loop counter sits at [ebp-0xc] and caps the rounds at ten; the static branch reads path +0xc
with no null check, so the case list keeps a valid path for types 2/4/5. The five pushes before
the spot test put room at arg0 because MSVC pushes right-to-left in that direction — the last word
pushed lands closest to the top of the stack and reads first in the callee frame.

## The oracle

`tools/emu/unit_pair_spot_stamp.py` builds fake unit/path structs and hooks the seven callees with
scripted answers: `d2d_unit_room`, `d2d_path_get_x/y` (nstack 1 — the real bodies raise on a null
path), the two accessors (nstack 1 each, rets read from their heads), `FUN_0064d870` (nstack 5) and
`FUN_00648ad0` (nstack 3; its stub performs the same word writes the real callee does so the stamped
words stay observable). It compares the event sequence, the final pair, the stamped words at
path +0x10/+0x12 and the return value over 46 cases: three outcomes for the spot test (round one,
round three, ten failures) × seven types × path presence × two counter pairs (one carrying through
the adds), plus a null-room bail. The mutants `pair-stores-dropped`, `type-window-off`,
`bases-swapped`, `spot-args-swapped` and `tail-args-swapped` are each caught at the default count
and at `--count 1`: case 0 is a static-type immediate-success case whose arithmetic distinguishes
each pair.