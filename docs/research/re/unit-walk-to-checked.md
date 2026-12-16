# Walking to a unit, checked

`FUN_00548f80` (`0x548f80..0x549072`, 245 bytes, `ret 0x4`, PLAYER/PlrMsg.cpp)
resolves an id and a type into a unit, checks two things about it, and moves
the unit the command belongs to onto its position. net-packets.md:1312 calls
it the range check inside `click_check`; network.md:108 and :112 cite it for
the NPC action and the object action.

    ECX        the game
    EDX        the type asked for
    EAX        the id
    [ebp+0x8]  the range
    EDI        the unit the command is for (the packet handlers carry their
               own EDX through, `FUN_0054be70` and `FUN_0054c4b0` alike)

Five callers: `FUN_00549520`, `click_check` (`0x549875`, range 0x32),
`FUN_0054bca0` (the NPC action, type 1, range 0x32), `FUN_0054bf10` (the
object action, type 2, range 10) and `FUN_0054c4b0` (merc interact/move,
range 0x32).

## The reading

1. `FUN_00552f60(game, type, id)` (collision.md:780) finds the unit. A miss
   answers 1.
2. An asked type of 4 asks `inv_contains_item(player, unit, 0)` — the unit's
   own inventory — and answers 0 when the item is there.
3. The act of the command's unit and of the found one, each through `unit_room`
   then `room_level_id` then `level_act_index`, must agree; a difference
   answers 2.
4. The found unit's own type word (+0) picks the position:

       2, 4, 5      the record at +0x2c: x at +0xc, y at +0x10
       the others   its path, through path_get_x and path_get_y, 0 when null

   The tests are signed: `== 2`, then `<= 3`, then `<= 5`, so 3 falls to the
   path and anything above 5 does too.
5. `FUN_00548ef0(player, range, x, y)` runs the move and its answer passes
   through. The move itself is untraced (act1-end.md:873).

| Answer | When |
|---|---|
| 1 | the id finds nothing |
| 0 | a type-4 target sits in the command's unit's inventory |
| 2 | the two units are in different acts |
| else | what `FUN_00548ef0` answered |

## The oracle

`tools/emu/unit_walk_to_checked.py` hooks the find, the inventory check, the
three room steps, the two path getters and the move, logging each call with
its arguments. It plants the game, the command's unit, the found record and
its coordinate record, answers keyed by the argument each hook sees, runs the
function, and compares the call log with the answer. The 17 planted defects
cover the miss answer, the inventory gate and its type, the act comparison
and the order of its two chains, the two coordinate fields, the type branch,
the null path, and each argument of the move.

    cd tools/emu && .venv/bin/python unit_walk_to_checked.py --exe /path/to/game.exe --mutation-check

No counterpart in d2d: the client's walk commands are not ported.