# The hireable class icons game.exe loads (`FUN_00492c20`)

Read from game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`) with Ghidra
headless on 2026-12-25: `Disasm 0x492c20 0x492ec9`, `DecompileAt 0x492c20`,
`DumpBytes 0x6d9d94..0x6d9e70`, `XrefsTo 0x492c20`, `XrefsTo 0x7beeb0`, and
`Disasm 0x493bb0 0x493c30` with the jump table at `0x493cc4`. The check is
`tools/emu/ui_hireables_icons.py`, a model of the function against game.exe's own
code:

```sh
cd tools/emu && .venv/bin/python ui_hireables_icons.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00492c20` | hireable class icon load | Six hundred sixty-five bytes, no arguments. Fills the seven DC6 handle slots at `0x7beeb0..0x7beec8`, then the row array behind `0x7beeac`. Described below. | `apps/d2d/load.cpp:353` reads the same seven names out of the MPQs into `Scene::class_icons` by class, with no expansion test (below) |
| `FUN_00493b50` | party portraits' icon choice | Reads those slots through the jump table at `0x493cc4`, its index coming from `roster_class` (roster `+0x1c`) and the slot it takes permuted against the load order (below). net-packets.md:875 already names it as the party frame's class icon. | `apps/d2d/session/draw.cpp:1039` indexes its own array by `unit.cls` |

## The seven names

Seven 0x20-byte buffers are built in the frame (`0x492c2c..0x492d6f`, four groups
of constant moves plus two `MOVSD.REP` copies) out of the string constants
`Hireables\AmazonIcon` at `0x6d9e38`, `Hireables\SorceressIcon` at `0x6d9e20`,
`Hireables\BarbarianIcon` at `0x6d9e08`, `Hireables\PaladinIcon` at `0x6d9df0`,
`Hireables\NecromancerIcon` at `0x6d9dd4`, `Hireables\AssassinIcon` at `0x6d9dbc`
and `Hireables\DruidIcon` at `0x6d9da8`. Five leftover slots below the second group
are cleared by `memset([ebp-0x144], 0, 0xa0)` (`0x492dad..0x492de4`) so that a walk
can recognise an empty name. Those slots sit directly under the first group's first
buffer at `[ebp-0xa4]`, which is where the loads start.

## What loads them, and in which order

The seven slots are zeroed (`0x492de9..0x492e0c`) and then `ui_dc6_load`
(`FUN_004520c0`, ECX a relative name; client-frontier.md) is called once per buffer
of the first group, five times at `0x492e11..0x492e37`, storing each result to
`0x7beeb0 + 4 * i`. The storage order is:

| Slot | Address | Name loaded |
|---|---|---|
| 0 | `0x7beeb0` | `Hireables\AmazonIcon` |
| 1 | `0x7beeb4` | `Hireables\SorceressIcon` |
| 2 | `0x7beeb8` | `Hireables\BarbarianIcon` |
| 3 | `0x7beebc` | `Hireables\PaladinIcon` |
| 4 | `0x7beec0` | `Hireables\NecromancerIcon` |

`FUN_00408f20`, the expansion test (char-select.md:19), decides the second group
(`0x492e39..0x492e40`). On a non-zero answer the code walks that group's buffers
from `[ebp-0x184]` 0x20 bytes apart, calling `ui_dc6_load` and storing from slot 5 on.
Each step measures the buffer: a first byte of NUL ends the walk
(`0x492e51..0x492e61`), and seven entries bound it (`CMP EDI,7 / JL` at `0x492e72`).
AssassinIcon and DruidIcon are that group's only named buffers, so the expansion adds
exactly two loads, to `0x7beec4` and `0x7beec8`. On the classic build those two slots
stay zero.

## The slot order against the class order

The party-portrait reader does not use the load order as an index. It bounds a value
from `FUN_00479ba0` at 6 (`CMP EAX,6 / JA`, `0x493bde..0x493be1`) and jumps through
the table at `0x493cc4` (`0x493be7`):

| Index (d2s class) | Target | Slot read | Loaded name |
|---|---|---|---|
| 0 | `0x493bee` | `0x7beeb0` | AmazonIcon |
| 1 | `0x493bf6` | `0x7beeb4` | SorceressIcon |
| 2 | `0x493c0e` | `0x7beec0` | NecromancerIcon |
| 3 | `0x493c06` | `0x7beebc` | PaladinIcon |
| 4 | `0x493bfe` | `0x7beeb8` | BarbarianIcon |
| 5 | `0x493c16` | `0x7beec4` | AssassinIcon |
| 6 | `0x493c1e` | `0x7beec8` | DruidIcon |

Classes 2 and 4 trade places against the load order. The two expansion slots do too,
under one further reading that this trace did not re-check: game.exe stores AssassinIcon
at slot 5 and DruidIcon at slot 6, while party.md:386 names roster `+0x1c` (the value
this jump indexes) simply "class" without its numbering. If that field carries the d2s
class in its usual order — Druid 5, Assassin 6, as `apps/d2d/scene.hpp:200`'s array
and party.md:463's class cases assume — then a Druid's party portrait draws the
Assassin icon and an Assassin's draws the Druid icon. The field's numbering is
unverified here; the storage order and the table above are read.

A null slot skips the portrait (`TEST EBX,EBX / JZ`, `0x493c24..0x493c26`).

## The row array

The count is read at `[[0x744304] + 0xbf0]` (`0x492e7a..0x492e7f`) — the same table
word `FUN_00492ec0` and `FUN_00493020` use (ui-hireables-frontier.md). game.exe asks
`count * 0x14` bytes from `alloc_checked(".\\UI\\Hireables.cpp" (0x6d9d94), 0x96, 0)`
with that size in EDX (`0x492e85..0x492e9c`; names.tsv's alloc_checked and its pool
argument order), stores the pointer at `0x7beeac` (`0x492ea5`) and zeroes the block
(`0x492ea1..0x492eaa`). Line 0x96 is 150; the matching release registers line 0xb7.

## d2d's counterpart

`apps/d2d/load.cpp:353` builds `kClassIcon[7] = { "Amazon", "Sorceress",
"Necromancer", "Paladin", "Barbarian", "Druid", "Assassin" }` and reads
`data\global\ui\Hireables\<Name>Icon.dc6` for each, keeping the sprite at its class's
index. The differences this trace shows are:

- d2d asks for the seven names whatever the edition, where game.exe gates Druid and
  Assassin on `FUN_00408f20`. On the classic build game.exe's last two slots stay null
  and its portraits are skipped; d2d's `try_read` returns nothing there too.
- d2d stores by class directly, so it holds no permutation: for classes 0 to 4 its
  sprite is the one game.exe draws (game.exe reaching them through the table above), and
  at classes 5 and 6 the two disagree under the reading marked unverified above — there
  d2d would draw each class its own icon where game.exe's slots hold them crossed.
- d2d keeps decoded sprites where game.exe keeps DC6 handles released by
  `FUN_00492ec0`.

The hireable row array behind `0x7beeac` has no d2d counterpart: the port's party
frame draws from the roster and its own scene data.