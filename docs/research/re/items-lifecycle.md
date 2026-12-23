# Item creation, replenishment and expiry

Static observations of stock 1.14d, at source baseline
`1265c32d6903e856257733878bb04d9085f9af30`. These nine functions complete
the remaining server `ITEMS/Items.cpp` entries below the common item helpers.
The cached Ghidra export was read alongside assembly: omitted register
arguments and inferred `void` return types are not reliable signatures.

| Address | Static finding |
|---|---|
| `FUN_00558270` | ECX game, EDX output, stack item: clear a 0x84-byte creation block. Fill game, item level (at least 1), class, mode, position, quality, item version, flags, seed pointer/initial seed, file index and durability fields from the source. Category 4 copies gold stat 14 to block `+0x34`; otherwise a stackable item copies quantity stat 70 there and asserts if negative. Set word `+0x28=1` and dword `+0x2c=0`. Category 7 copies name and ear class; otherwise a personalized item (flag `0x1000000`) copies its name. Assumes a real item: the partial null defaults do not make later dereferences safe. |
| `FUN_00558530` | ECX game, EDX item: read stat `0xfc` (replenish durability). Zero does nothing. Otherwise look up event 3 for that game/item; an existing event prevents duplication. If absent, queue event 3 at game frame plus signed `2500 / rate + 1`, with two zero trailing arguments. The division truncates toward zero; there is no positive-rate clamp. |
| `FUN_00558580` | Same event gate, argument convention and formula as the preceding helper, using stat `0xfd` (replenish quantity). Both helpers look for event kind 3; this trace does not establish how the real queue shares their work. |
| `FUN_00558a10` | ECX game, EDX item: a nonzero quest-item predicate returns deadline 0. Otherwise quality 4 returns current frame +30000; qualities 5 through 9 return +45000. Remaining category-4 items use +45000 only when gold stat 14 is strictly greater than 10000, otherwise +15000. Other items matching type `0x35` use +30000, the rest +15000. Results are absolute frames with 32-bit wrap, not elapsed durations. |
| `FUN_00558b90` | ECX game, EDX act index: if game act slot `+0xbc+4*index` exists, walk its rooms and units. Cache the next unit before deleting the current one. For type-4 units whose item data `+0x24` expiry is nonzero and signed-less-than-or-equal to the captured game frame, remove room membership/path/collision when a room exists, clear unit flag 2, run `FUN_005538d0(game,FUN_00557fa0,item)` and destroy the unit through `FUN_00555600(game,item)`. No local act-index bounds check. |
| `FUN_00558c50` | EDX item: null/nonitem or an item without flag `0x4000000` does nothing. Otherwise clear that runeword flag, zero magic-prefix slot 0, find stat list state `0xab` with flags `0x40`, and if present detach then free it. Other prefix slots and unrelated item flags are preserved. |
| `FUN_00558cb0` | ECX game, EDX room, six stack arguments: reject null game, then require the descriptor's class in the Items table's range. Create a type-4 unit from descriptor coordinates/mode and call the item reader `FUN_0062e430`; store its result in the output argument. Nonzero reader result plus zero reader error succeeds: set item flag `0x80000`, clear `0x2000`, schedule both replenishment helpers, return item. Reader failure destroys the new unit and returns 0. Invalid class writes output 0; null game/allocation failure return 0 without that output write. `RET 0x18`. |
| `FUN_00559130` | ECX game, EDX room, stack coordinate pair and optional output creation block. Derive area monster level from level/difficulty/expansion, subtract 1 only above 1, then cap at 64. Pick a class with `FUN_00556240` using the room seed at room `+0x6c` when nonnull. Try coordinates `(x+2,y+3)` if `FUN_00463740` accepts them, else the original point; resolve placement through `FUN_0064e810` with masks `0x3e01/0x801`. On success build a 0x84-byte ground-mode-3 block with level, game, seed pointer, version and placement room; call `FUN_00558d90(game,&block,0)`, optionally copy the completed block to output. Placement failure leaves output untouched. |
| `FUN_00559830` | ECX game, EDX room, stack coordinates, two class-selection arguments and optional context. Use area level minus 1 above 1 only for a nonnull nontown level, otherwise 1; unlike `FUN_00559130`, no level-64 cap. Pass that level and a boolean for context first dword ==1 to `FUN_005560f0`, using the room seed. Apply the same offset-coordinate and placement search, then create a ground-mode-3 item through `FUN_00558d90`, with context in block `+0`. Placement failure returns without creation. |

## Original-code observations

Run with the existing emulator environment, from its directory:

```sh
D2_MPQ_DIR=/path/to/game-data python item_lifecycle.py
```

`tools/emu/item_lifecycle.py` runs the two scheduling functions on 48
synthetic cases, expiry on 288, and runeword cleanup on 8. Rates include
zero, negative, nondividing positive, and values at/above 2500; frames
include wraparound. Expiry covers quest precedence, quality boundaries,
both sides of the 10000-gold threshold, and type `0x35`. Cleanup checks
null/nonitem/unflagged cases, absent/present lists, prefix preservation
and detach-before-free order. All 344 cases passed on the binary below.

The scheduling oracle replaces stat lookup, event lookup and event queueing
with argument-recording hooks. The expiry oracle replaces quest, quality,
category, ancestry and stat queries with synthetic values, but executes
`FUN_0062beb0` for real and checks that it forwards the item and type `0x35`
to the ancestry predicate. The cleanup oracle
runs the real item flag and prefix accessors but hooks stat-list lookup,
detach and free. It checks original control flow and recorded calls, not
the real queue, tables, stat-list effects, gameplay, or d2d parity. The runner does not check that
`EIP` reached the return sentinel: on instruction-budget exhaustion Unicorn stops without an error and
`Emu.call` returns EAX, so a partial run is not rejected by the runner itself.

`tools/emu/items_lifecycle_live.py` runs `FUN_00558270`, `FUN_005585d0`,
`FUN_00558b90`, `FUN_00558cb0` and `FUN_00559130` for real on synthetic units
with item getters, stat reads, room/path/collision removal, event, create,
read and placement calls hooked and logged. It confirms: the creation block
copies game, class (unit `+4`), mode (unit `+0x10`), position, quantity (gold
stat 14, stackable stat 70) and ear name/class; `FUN_005585d0` (ESI = killer)
accepts unit types 0 and 1 only and adds the owner's stat `0x50` to the killer's
(owner from `FUN_0058f0d0`); expiry removes the room, path and collision records
in that order, clears flag 2 then runs `FUN_005538d0` and `FUN_00555600`, and only
for items whose deadline is nonzero and not after the frame; the loader sets
`0x80000` then clears `0x2000` before the two replenish helpers and destroys the
unit on reader failure or reader error; `FUN_00559130` offsets the point by
(+2,+3) when `FUN_00463740` accepts it, caps the level at 64 after the
subtract-one rule, writes mode 3 at block `+0x18` and the level at `+0x0c`,
and leaves the output untouched on placement failure. `--mutation-check` flips
five behaviours and the oracle catches each. The area level (`d2d_ai_area_monster_level`,
`FUN_0061dca0`) and subsystem calls are hooked: their internals are not traced
here. No d2d function implements these five routines one for one, so d2d is not
compared.

Artifact identity (local game data is never included):

- Stock executable SHA-256: `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`.
- Cached Ghidra export SHA-256: `3ecaa0c989f37641ccc23bb57c6f45d1f08965fd13ad7329c7e88c9749542ccc`.
- Assembly listing SHA-256: `39aa9fe25018092a6b735e9d7f969adc68452c95a4345c0522ed2355a8cc91f5`.

## Ground items' time

How long an item lies on the floor, end to end. Deadlines and the frame are
game frames (game `+0xa8`, 25 a second), compared signed 32-bit; the quality
test 5..9 is unsigned (`ADD EAX,-5; CMP EAX,4; JA`, `0x558a30`).

- **The deadline** (`FUN_00558a10`, table above) goes into item data `+0x24`
  whenever an item reaches the floor: a drop (`FUN_00558aa0`, `0x558b0e`) and
  a unit put into a room in mode 3 (`FUN_00554a30`, case 4). The quest flag
  is Items `+0x12a`: the Items loader pairs the column name `"quest"`
  (`0x6e9744`) with offset `0x12a` (`0x632049`, `0x63205f`). Type row 4 is
  ItemTypes `gold`, matched exactly (`FUN_00628700`, Items `+0x11e`); row
  `0x35` is `sock` (Socket Filler), matched through Equiv on the type and
  then type2 (`FUN_00629bb0`), so gems, runes and jewels get 30000.
- **The sweep** (`FUN_0052d310`, last in the server frame `FUN_0052d870`):
  on a frame where `frame % 1500 == 0` (`IDIV`), for acts 0..4,
  `FUN_00558b90` removes each item in a room that's up whose deadline isn't
  0 and is at or before the frame (`CMP EAX,[EBP-8]; JG`, `0x558be7`), then
  `FUN_00542ac0` frees each inactive record whose deadline isn't 0 and is
  before the frame (`CMP [EBX+0xa8],EAX; JLE`, `0x542af9`).
- **A room released** (`FUN_0052d240`, every 12th frame: an age over 10 and
  `FUN_0061a3f0`'s consent) hands each of its units to `FUN_005433f0`; an
  item ends in `FUN_00541b10` (through `FUN_00542e10`, collision.md), which
  stores it as a record with a **fresh** deadline from `FUN_00558a10`.
- **A room brought up again** (`FUN_0052d160` -> `FUN_00542b40` ->
  `FUN_00541ac0`): a record whose deadline isn't 0 and is before the frame
  is only freed (`0x541ad9`); the rest are made again by `FUN_00541990`,
  which stores the record's deadline when it is 0 or not before the frame
  + 15000, else the frame + 15000 (`ADD ECX,0x3a98; CMP EBX,ECX; JGE`,
  `0x5419ef`). So an item whose room comes back has 15000 frames at least,
  unless the frame + 15000 is above `0x7fffffff`: the signed compare reads it
  as negative, and a positive saved deadline is kept.

d2d: `rules::ground_deadline`, `ground_sweep_frame`, `ground_due`,
`asleep_due` and `ground_wake` (components/rules/items/ground_expiry.hpp),
driven each frame by `World::ground_expiry_frame` (world/tick.cpp) after
`sweep_idle_rooms` (d2d's `FUN_0052d240`), and once more right after rooms
come up (`World::ground_rooms_up`, after `Fight::rooms_up`: before an
arrival or the autoloot can take a kept item). An item takes its deadline
on the first of those passes after it lands, at that pass's frame (a tick
that has stepped no frame: the next one, when game.exe's frame would run).
It goes asleep as the room holding it (`room_of`) leaves
`Spawning::LevelState::live`, and wakes, or goes, as it rejoins. A game joined on
a game.exe host leaves the sweep to that host. Not ported: the record is
made as a new unit (a new id) when its room comes back; d2d keeps the item.

`tools/emu/ground_expiry.py` runs `FUN_00558a10`, `FUN_0052d310`,
`FUN_00558b90`, `FUN_00542ac0`, and `FUN_00541ac0` with `FUN_00541990`, on
the same cases as `tests/test_ground_expiry.cpp`: 50000 random cases over
the whole 32-bit range of the frame and the deadline matched (2026-12-05).
`tests/game/test_ground_expiry_world.cpp` runs the World side on real data.

Re-check: `python3 tools/ghidra/fn.py 00558a10 0052d310 00558b90 00542ac0 00541ac0 00541990`;
the command block at the top of `tools/emu/ground_expiry.py`.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_0057f690` | ids no longer in the game dropped from the list, the rest counted | a player's corpses are a vector (Player::corpses), erased as each goes |
