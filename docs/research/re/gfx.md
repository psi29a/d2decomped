# Gfx.cpp and GfxUtil.cpp — game.exe 1.14d

The client's per-unit graphics: the COF cache, the overlay list, the
little helpers around the unit draw (`FUN_00470ec0`, see
[cof-draw-order.md](cof-draw-order.md)) and the motion record. Source
files from the asserts (`.\ENGINE\Gfx.cpp`, `.\ENGINE\GfxUtil.cpp`,
`ENGINE\Particle.cpp`; `game-srcfiles.tsv`); the unnamed run at
`0x4da0b0..0x4da8e0` sits between Particle.cpp and GfxUtil.cpp. Re-check
any row with `tools/ghidra/fn.py <address>`; register arguments are where
the decompile reads them (`unaff_` / `in_EAX`). "No caller" rows were
byte-scanned (rel32 calls, jumps, raw pointers) and are in
[stubs.md](stubs.md).

Most functions here first take the unit's type, class and mode through
the transform state (`FUN_00645270`, [compcode.md](compcode.md));
`FUN_0046d9f0`, `FUN_0046dac0` and `FUN_0046da60` (Engine.h) are those
three getters.

## The unit's graphics record

Unit `+0x54` (`FUN_00463e10`), 0x3c bytes from `FUN_0046ebb0` (line 0x804):
the function zeroes the record and sets `+0x34` and `+0x38` to 2; allocation
failure is fatal at line 0x805 (`tools/emu/engine_gfx_alloc.py`, pool hooked).

| Offset | What |
|---|---|
| `+0x00` | 20 two-byte slots, byte 0 a "loaded" flag per COF layer (`FUN_004db1a0` get, `FUN_004db1c0` set) |
| `+0x28` | COF list: 0x14-byte nodes, `+0` mode, `+4` weapon-class token, `+8` the loaded COF graphic (`+0x14` its data), `+0x10` next |
| `+0x2c` | overlay list: 0xa8-byte nodes, next at `+0xa4` (the overlay draw is `FUN_00470c30`, `tools/emu/overlays.py`) |
| `+0x30` | the motion record below |
| `+0x34` / `+0x38` | two values, 2 each when made (`FUN_0046f1c0` / `FUN_0046f220` set, `FUN_0046f1f0` / `FUN_0046f250` get) |

## The COF caches

Two caches of 0x80c bytes, `0x7a8100` and `0x7a78f0`. `FUN_0046d9f0` (ECX
unit) returns the unit's type, after the shape-change transform when `+0xc8`
bit 3 is set (6 for a null unit), and `FUN_0046e740` picks `0x7a78f0` when
that is non-zero and `0x7a8100` when it is zero: so `0x7a8100` serves players
(type 0) and `0x7a78f0` every other type, monsters included, which is also the
cache `FUN_0046f650` preloads. In each cache `+0` loaded, `+4` the block, `+8` its
size, `+0xc` 512 hash buckets. The bucket hash is
[chat.md](chat.md)'s `FUN_0046db90`; the bytes in use are summed in
`0x7a8918`.

| Address | What |
|---|---|
| `FUN_0046ddf0` | Loads a bundle (EBX the cache) once: reads the file (lines 0x10b, 0x10c), then walks its entries (0x18-byte header, `+8` size, name at `+0xc`, at most 7 characters (fatal 0x79), data at `+0x18`; a layer count above 0x40 is fatal, 0x126), hashing each into its bucket |
| `FUN_0046f310` | `DATA\GLOBAL\` + the bundle name at `0x6d6c30[n]` (`cmncof_a1.d2`, ...) into `FUN_0046ddf0`. Caller `FUN_0044e100` |
| `FUN_0046f370` | Frees a cache's separately loaded entries (flag bit 0; lines 0xe3c, 0xe3d) |
| `FUN_0046f3f0` | Frees the player cache (`0x7a8100`): entries, then the block (0xe50), then zeroes it. No caller |
| `FUN_0046f440` | The same for the other-types cache (`0x7a78f0`, 0xe61). Caller `FUN_0044e100` |
| `FUN_0046f490` | A monster's COF path (EAX MonStats row, mode, out): `DATA\GLOBAL\MONSTERS\<token>\COF\<token><mode><wclass>.COF`, the token from MonStats `+0x10` (MonStats2 flag `+6` bit 0 clear in modes 0 and 0xc: `hth`), a mode override from `0x712b04` |
| `FUN_0046f870` | (MonStats row, arg): for each mode in `0x712ac4` (count `0x712b00`) the monster has (MonStats2 `+0xf0` bits), loads its COF (`FUN_0046f650`). Callers `FUN_004a2cb0`, `FUN_004a30a0`, `FUN_004a30c0` |
| `FUN_0046f980` / `FUN_0046f990` / `FUN_0046f9a0` | Return `0x7a8914`, `0x7a8918` (bytes in use), `0x7a891c` |
| `FUN_0046f9d0` | Row n of `0x7a80fc` (n × 0xa0) |
| `FUN_00470200` | Start: zeroes both caches and `0x7a7490` (0x460 bytes), allocates `0x7a80fc` (0xa0 bytes per MonStats row, line 0x7e1), `0x7a8928` = d2char.mpq missing (`FUN_004fac90`), `0x7a891c` = arg; then `FUN_004da790`. Caller `FUN_00457300` |
| `FUN_00470290` | Both of the above, then frees the per-class table `0x7a80fc` (line 0x7f9). Caller `FUN_00457420` |

### The unit's COF list

| Address | What |
|---|---|
| `FUN_0046e570` | The COF data (`+8` → `+0x14`) of the list node for mode ECX |
| `FUN_0046e5a0` | The node for (mode, token); mode -1 means the unit's (`FUN_0046da60`) |
| `FUN_0046e610` | Unlinks and frees the node whose graphic is EAX (line 0x3d0); 1 when found, 0 when not; fatal 0x3c8 without a graphics record |
| `FUN_0046e690` | Is the mode's node current (EAX mode, -1 the unit's): its token equal to arg 1 gives it in `*arg 2` and 0; another token sets `*arg 2` = 0, puts its old data in `*arg 3`, frees it (`FUN_0046e610`) and gives 1; no node: 1 (fatal 0x3f0 without a graphics record; the fatal 0x406 after the free cannot be reached) |
| `FUN_0046e8d0` | Loads a monster's COF for mode EDI unless the layer flag says it's loaded (MonStats2 check `FUN_0046c140`, fatal 0x486; line 0x464). It returns 1 only when the load succeeds and marks the flag, else 0 |
| `FUN_0046e980` | Loads an object's COF unless the layer flag says it's loaded. A missing Objects.txt row is fatal 0x4c2, a failed load fatal 0x4d4, and `+0x13f + mode` other than 1 fatal 0x4dc. A successful load sets the flag and returns 1; an already loaded flag returns 0 |
| `FUN_0046ea50` | The same with no checks (a player). No caller |
| `FUN_0046eac0` | Clears 16 layer flags and frees the COF list (lines 0x65f..0x66d); n is only checked (>= 16, signed, is fatal 0x65f) and the flags 0..15 are always cleared. Caller `FUN_0046f000` |
| `FUN_0046eb70` | Frees the overlay list (an overlay's sound at `+0x40` first, `FUN_004743d0`; line 0x690) |
| `FUN_0046ec10` | Frees the whole record: COF list, overlays (`FUN_0046eb70`), the record (0x814..0x820) |
| `FUN_0046ec80` | Frees the COF list (0x82a, 0x830) |
| `FUN_0046ece0` | Frees the list's nodes except modes 0 and 0x11 (death and dead stay) |
| `FUN_0046f000` | `FUN_0046eac0(0..15)`. One caller |
| `FUN_0046f020` | Sets the 20 layer flags to DL |
| `FUN_0046f280` | Clears the layer flags: 20 for a player, 16 for a monster, 8 for an object; another type is fatal (0xd3e); nothing is done when n (EDX, signed) is 16 or more |
| `FUN_0046f9e0` | A monster's: mode 0xe means the current one; mode 0xc first clears the list (`FUN_0046ec80`) and the flags (`FUN_0046f020`) |
| `FUN_0046fa80` | Loads by unit type (0 player, 1 monster, 2 object), then returns the node (`FUN_0046e5a0`) |

### Preloading

| Address | What |
|---|---|
| `FUN_0046fb60` | Loads every layer's cel file of a unit's COF for mode EBX (`FUN_004db2e0` row, `FUN_004db110` order, `FUN_006001f0` load); 1 when all are in, 0 when one is pending, -1 on a hard fail. A missing COF prints `sAsyncLoadBlock failed on async:%d unittype:%d ...` |
| `FUN_0046fda0` | A monster's mode once: the slot `0x7a80fc[(mode + class × 0x28)]` set when done, the pending flag at `+0x50` (a queued load, `FUN_005ff300`) |
| `FUN_0046feb0` | Every mode in `0x712ac4` the monster has, through `FUN_0046fda0` |
| `FUN_0046ff50` | The same for a player in `0x7a7490` / `0x7a74e0` |
| `FUN_00470070` | Over the rooms near the player (`d2d_act5_rooms_near`): every monster (`FUN_0046feb0`, skipping mode 0xc when `+0x30` is set) and player (`FUN_0046ff50` per mode in `0x712ac0`), stopping when more than 0x1d loads are queued (`FUN_005ff2a0`) |
| `FUN_00470350` | Runs `FUN_00470070` at most every 600 ms (unless `0x7a8920`). Caller `FUN_0044c790` |

## Overlays

| Address | What |
|---|---|
| `FUN_0046e100` | Has the unit an overlay of row EDX (fatal 0x1ea) |
| `FUN_0046e150` | Sets `+8` of the unit's overlays of row EDX; a kind other than 1 is fatal (0x205). No caller |
| `FUN_0046e1b0` | Draws the unit's overlays of row EDX at (x, y) in one pass over the nodes whose `+0x34` is clear (the second pass the code is written for never runs), skipping kind 6 without `+8` and kind 8 without `+0x3c`; Overlay.txt row at `0x744304 + 0xbbc`, 0x84 bytes. Caller `FUN_00453470` |
| `FUN_0046e300` | Draws a unit's overlays (filtered by `+0x34` and kinds 6 and 8) at its screen spot (or its automap spot in the perspective modes for a unit that is null, not an item or an item in mode 3, shifted a quarter screen for a side panel as [bugs.md](bugs.md) #38 says), plus the motion offsets; an item's own x / y arguments replace the spot when neither is -1. A node is drawn when its `+0x34` flag agrees with the match argument; Overlay.txt `+0x81` may trigger `FUN_00477680`. A unit without a graphics record is fatal 0x271 and a bad Overlay.txt row 0x2d1 (`tools/emu/engine_overlay_place.py`) |
| `FUN_0046f0c0` | Removes (`FUN_0046e040`) the first overlay of row n; for either kind 4 or 9, a match at either `+8` or `+0xc` also qualifies. A bad row is fatal (0xca9) after a unit and graphics record are found (`tools/emu/engine_overlay_remove.py`; removal hooked) |
| `FUN_0046f170` | Removes all of a unit's overlays, saving the next pointer before each removal; a missing graphics record is fatal (0xccf; `tools/emu/engine_overlay_clear.py`, removal hooked) |
| `FUN_004c6140` | The client's skill start (Skills.cpp): after its start sounds, the cast overlay: Skills.txt castoverlay (`+0x106`), or ItemCastOverlay (`+0x124`) when cast from an item (EDX ≠ −1) and that is positive. Played as kind 2 (`FUN_00470390(2, …)`, once) when 0 < row < the Overlay.txt count (`0x744304 + 0xbc0`) and the unit has no overlay of that row (`FUN_0046e100`). d2d: `rules::cast_overlay_starts`, on the caster's one-shot (`Fight` setup.cpp; `test_cast_overlay`) |
| `FUN_004dad50` | Overlay.txt `+0x80` of row EAX (1 when out of range) |

## Drawing helpers

`FUN_0046f950` asks `FUN_00464820` whether the unit is dead; when it
returns zero and the unit's type is player (0), it calls `FUN_00461250`
with action 7, the unit, and stack arguments 0 and 1. The predicate is
called before the null check and itself dereferences the unit. The oracle
`tools/emu/engine_action.py` hooks both callees, so its null case covers
only this caller with a synthetic predicate, not the real predicate.

| Address | What |
|---|---|
| `FUN_0046ed50` | A tint by life (a non-monster is always green): blue `(0,0,0xc0)` for a monster with MonStats `+0xd` bit 1, else green `(0,0xc0,0)`, yellow at 33 % to 65 %, red at 32 % and under (palette indices from `FUN_004fb180`, cached once) |
| `FUN_0046ee80` | An item cel at (x, y): gold by stack (stat 0xe: 100..499 frame 1, to 4999 frame 2, else 3), the item's colour (`FUN_0062c100`), draw mode 1 for an ethereal item (flag 0x400000, else 5), then its overlays (`FUN_0046e300`). Eight callers, the inventory panels |
| `FUN_004706e0` | The x and y offset (`FUN_00601920` cel +0xc, `FUN_00601950` +0x10) of a unit's composite layer's cel (ECX unit, EDX layer: 8 S1, 0xe S7) in the frame it shows, into two outputs; a failed lookup writes neither, a null cel is fatal (0xd7a) |
| `FUN_00470860` | Is (x, y) inside the unit's COF box (`+8..+0xc`, `+0x10..+0x14`) grown by 16 |
| `FUN_004709a0` | Is the unit's COF box on screen (`0x71146c` × `0x711470`; with the shift argument set the left edge moves by half the box's height, `+0x14 - +0x10`, not its width: [bugs.md](bugs.md) #102) |
| `FUN_00471a30` | Draws a non-unit-type or object in that solid tint (renderer slot 0x94, `FUN_004f6570`); objects need Objects.txt `+0x150` and `+0x118 + mode`, and offset by `+0x148` / `+0x14c` |
| `FUN_00471bd0` | The same for a player, monster or object, layer by layer through the COF; called by the unit draw `FUN_00471ec0` while `FUN_00464c40` counts (unit `+0x58`, state 0x8f) |
| `FUN_004dab40` | Is a cel at (x, y) on screen: adds the cel x/y metrics, adjusts x and width for a flip, then checks x ≤ screen width, x + width ≥ 0, y − radius ≤ screen height and y + radius ≥ 0. The signed comparisons use 32-bit wrapping arithmetic (`tools/emu/engine_cel_bounds.py`; metric getters hooked) |
| `FUN_004db1e0` | When its second stack argument is nonzero, turns the unit's path to a new direction (`FUN_006488a0`) only in the death and dead modes (players 0 = DT and 0x11 = DD; monsters 0 and 0xc) and when EBX ≠ EDI (`tools/emu/engine_death_direction.py`; transform and path calls hooked) |
| `FUN_004db290` | Converts a packed direction from 8 to 4 (EAX 8, ECX 4) or 16 to 8 steps (`FUN_00600cb0`), writing through ESI; other pairs leave it alone. The wrapper extracts `(word & 0x1fffffff) >> 3` or `(word & 0x0fffffff) >> 2` respectively, then masks the lookup result to 26 bits and shifts it left by 3 or 2 (`tools/emu/engine_direction.py`; lookup hooked) |
| `FUN_004db570` | A layer's tint: the item drawn on that component (or on TR for the armour layers, `FUN_0064f420`) unless broken or unusable (flags 0x100, 0x4000) or `lit `; `FUN_0062c100`'s colour, else arg 3 |
| `FUN_004db670` | Is the unit on screen with its COF loaded, then `FUN_004db0d0` |

## The COF parameters (GfxUtil.cpp)

`FUN_004db7b0` (cited in [compcode.md](compcode.md)) fills the cel request;
these are its pieces:

| Address | What |
|---|---|
| `FUN_004da720` | Copies a token of up to three characters, space-padded to four (EAX out). Callers `FUN_004db7b0`, `FUN_004dbb80` |
| `FUN_004da770` | A monster's mode byte at MonStats2 extension `+4 + n` (n < 16); 0 unless the record's first dword is 1 and its `+0x14` pointer is non-null. Caller `FUN_004db7b0` |
| `FUN_004da790` | Caches the type tokens: 16 player (`FUN_0065b5e0`), 20 player-mode (`FUN_0065b480`), 16 monster-mode (`FUN_0065b500`), 8 object-mode (`FUN_0065b570`), 3 more (`FUN_0065b620`) at `0x7c8920`, `0x7c88d0`, `0x7c8980`, `0x7c8960`, `0x7c89c0` (fatal 0x36..0x5a) |
| `FUN_004da8e0` | Monster: the request's `+0x2c` = MonStats2 row `+0x138` |
| `FUN_004daa00` | The base token: player (`FUN_0065b480`), monster (MonStats `+0x10`), object (`FUN_0065b570`). Invalid monster indices, missing player/object rows, and other types return zero (`tools/emu/engine_mode_token.py`; player/object lookups hooked) |
| `FUN_004daa70` | Folds a draw type: 0, 1, 2, 4, 6 → 4; 3, 5 → 3 |
| `FUN_004daab0` | The torso item's six armour tier bytes (Items `+0x116..+0x11b`), zeros when bypassed or unusable. A null inventory or missing item-table row leaves the output unchanged (`tools/emu/engine_armor_tiers.py`; equipment and table lookups hooked) |
| `FUN_004dabc0` | An item's cel name (EDI the request, ESI the item): on the ground (`+0x10` 3) a unique's / set's own `+0x3a` / `+0x42`; in the inventory (4) a set's `+0x62` invfile (flag 0x10 in `+4`) or the base's `+0x60`, a unique's `+0x5a` (flag 1) or the base's `+0x40`, else the base `+0x20` or a variant `FUN_0062e920` |
| `FUN_004dad80` | A layer's weapon token (EBX the layer, ESI the unit): `lit ` past 15; with a crossbow (`xbw `) the right hand's alternategfx / code for layers 5, 6; with a bow (`bow `) `lit ` on 5; layer 7 `hsh ` when state 0x65 and a shield (`FUN_0063c8f0`); else 0 |
| `FUN_004dae60` | Has the unit layer n: player 0..4, 8, 9; monster the MonStats2 `+0xe8` bit; object Objects.txt `+0x151 + n`; missile layer 1 |
| `FUN_004daf70` | A layer's draw type by EAX input: 0 gives 0x10 (the local player, d2char.mpq present) or 8; 1 uses MonStats2 `+0xf4 + layer`, 4 when 8 and the class slot is clear; 3 (a missile) uses the Missiles.txt row's `+0x1a0` (1 without a row); 6 uses the overlay's; other kinds return 1. A negative layer returns 1 |
| `FUN_004db090` | COF layer n's byte 1 (9-byte layer records from `+0x1c`, byte 0 the layer id; 0 for a null header, n >= 16 signed, or no match, so a negative n never matches). `FUN_004db050` returns byte 3 the same way. Caller `FUN_00471620` |
| `FUN_004db0d0` | COF layer n's byte 2 |
| `FUN_004db180` | Is it a player, monster or object (type 0..2) |

### Unused list helpers (GfxUtil.cpp)

16-byte nodes (`+0` .. `+8` data, `+0xc` next) with a count and a byte
total: `FUN_004da920` adds one (line 0x81), `FUN_004da990` finds by
(`+4`, `+8`), `FUN_004da9c0` frees all (line 0xa8). None has a caller.

## Item pictures

An item's cel is `FUN_004dabc0`'s, for the inventory (request mode 4) and the
ground (3). In the inventory only an identified item (flag 0x10) shows more
than its base: a set item its SetItems `invfile` (`+0x62`) or its base's
`setinvfile` (`+0x60`), a unique its UniqueItems `invfile` (`+0x5a`, only for
a row over 0, so never The Gnasher's) or its base's `uniqueinvfile` (`+0x40`).
Without one, the type's variant (`FUN_0062e8d0`, `FUN_0062e920`), else the
base's `invfile` (`+0x20`). On the ground a unique's or set item's own
`flippyfile` (`+0x3a`, `+0x42`) shows identified or not. In 1.14d no set item
has an `invfile` of its own, and three uniques have a `flippyfile`: Larzuk's
Champion, Annihilus and Hellfire Torch. The client has the row only of an
identified item (`FUN_0062cbe0` cases 5 and 7 read it with flag 0x10), so an
unidentified one lies in its base's art.

d2d: `rules::inventory_art` and `rules::ground_art`
(`components/rules/items/item_art.cpp`), checked by `tools/emu/item_art.py`
and `tests/test_item_art.cpp`.

## See-through layers

The composite draw (`FUN_00470ec0`) asks `FUN_004db360` for each layer's draw
effect before the COF's (`FUN_004db140`). In order:

1. a player with stat 0xb5 (181, `fade`) set: effect 1, every layer;
2. a monster's fade 1..15: effect 1; over 15: 1 when it carries an ethereal
   item (flag 0x400000), else the COF's, its layers' items not asked;
3. the layer's own item row's `transtbl` (`+0x12d`) when `transparent`
   (`+0x12c`) is set. `FUN_004db7b0` finds the row by the layer's token
   (`FUN_00633640`). misc.txt's `tch`, a Fallen's torch, is effect 3;
4. a player's ethereal item on component 5 or 6: 1; on 7 (a shield): 2.

The kind is the shapeshifted unit's (`FUN_0046d9f0`). Stat 181 comes from
MonProp (`baboon6` 1 or 2) and from the Fade skill's passivestat, put on the
self state by `FUN_005c6dc0`. MonProp's `irongolem` row has 16, but no
MonStats row names it (monsters.md), so in 1.14d no monster's fade is over 15
and an ethereal item never makes an Iron Golem see-through. The hovered unit's
brightening applies only to a layer `FUN_004db360` gave nothing.

d2d: `rules::fade_effect`, `rules::ethereal_effect` and `rules::layer_effect`
(`components/rules/items/layer_effect.cpp`), checked by
`tools/emu/layer_effect.py` and `tests/test_layer_effect.cpp`. A look carries
its ethereal layers (`compcode::Appearance::ethereal`), a view a pet's effect
and a monster's fade (`tests/game/test_see_through_wire.cpp`), and the states
a merc cast on itself (`tests/game/test_aura_states.cpp`). Not done: the hover
brightens an ethereal weapon with the rest of the unit.

## The motion record (unit graphics `+0x30`)

0x4c bytes (`FUN_004da000`, line 0x4a; `FUN_004da080` frees it, line 0x64;
`FUN_0046f060` / `FUN_0046f070` get and set the pointer),
coordinates in 21.11 fixed point. `FUN_004da000` zeroes the record whether
it allocated it or found it already there (calling it again resets a live
motion); a unit with no graphics record still gets a block allocated, but
`FUN_0046f070` has nowhere to store it, so the block is lost. Every function
below that takes a unit does nothing, or returns 0, when the unit, its
graphics record or its motion record is missing, except `FUN_004da6b0`,
which returns 1:

| Offset | What |
|---|---|
| `+0x00` | flags: 1 stops the step (set on arrival, a finished throw, the last bounce and by `FUN_004da640`), 2 thrown (`FUN_004da5b0`), 4 target set (`FUN_004da2f0`), 8 done, 0x10 follow the owner's frame, 0x20 arrive when at or above the limit |
| `+0x04..+0x0c` | position x, y, z |
| `+0x10..+0x18` | velocity |
| `+0x1c..+0x24` | acceleration (z defaults to `-0x1000`) |
| `+0x28..+0x30` | a third vector: the arrival limit in whole units (`FUN_004da350`) |
| `+0x34..+0x3c` | draw offsets x, y, z |
| `+0x40` / `+0x44` | target (`FUN_004da2f0`). The step reads them as a count that falls by one on each ground hit and a percent of the vertical velocity kept (see the step) |
| `+0x48` | flight time (ticks left, at least 1 when thrown) |

| Address | What |
|---|---|
| `FUN_00471620` | Draws a unit's **shadow** (it ends in `d2d_renderer_unit_shadow`, `FUN_004f6540`): without perspective (`0x47172a`..`0x471767`) the path's screen x and y (`FUN_00620650` / `FUN_006206b0`) plus half the drawn z (truncated) on both, then the drawn x and y. d2d: `rules::motion_shadow` |
| `FUN_00471ec0` | Draws the unit itself, at the screen spot `FUN_004dc7b0` hands it, plus the drawn x, and the drawn y and whole drawn z on y (`0x471f46`..`0x471f5f`): a height is straight up. Its overlays the same (`FUN_0046e300`, `0x46e417`..`0x46e430`). d2d: `rules::motion_screen` |
| `FUN_00480810` | The client's unit tick: runs `FUN_004da350` on the unit before its type's do (a missile's `FUN_004d2c70`), unless the unit, not the local player, has `+0xc4` bit 23; so a client missile's launch (`FUN_004ce420`'s Blizzard shard) moves each frame it's ticked. d2d: `rules::motion_after`, `tools/emu/motion_draw.py` (`--toss` for a throw) |
| `FUN_004da0b0` / `FUN_004da0d0` / `FUN_004da0f0` | Draw offset x, y, z (0 without a record) |
| `FUN_004da110` / `FUN_004da130` / `FUN_004da150` | Position x, y, z in whole units (>> 11) |
| `FUN_004da170` / `FUN_004da190` / `FUN_004da1b0` | Position x, y, z raw. x and y have no caller |
| `FUN_004da1d0` | Sets the position (<< 11) |
| `FUN_004da200` / `FUN_004da250` / `FUN_004da2a0` | Set velocity / acceleration / the third vector, shifted when arg 5 |
| `FUN_004da2f0` | Sets the target, flag 4: `+0x40`, `+0x44` from its two arguments |
| `FUN_004da320` | `+0x40` (the target's first value) |
| `FUN_004da340` | Clears flag 2 |
| `FUN_004da350` | The per-tick step (stack: unit; the record's flag 1 stops it): position += velocity, velocity += acceleration, all three axes (the old velocity moves the position). Flag 2: `+0x48` counts down, then flag 1 is set and x and y are zeroed. Flag 4 (ground bounce): once `z >> 11` is at or below `+0x30`, vz becomes `+0x44 × vz / −100` (truncated), z becomes the raw `+0x30` (not shifted, so a hit leaves z tiny), and `+0x40` counts down; at 0 flag 1 is set. Else flag 0x10: the owner unit (`FUN_004639d0`) gives its cel offset (`FUN_004706e0`, layer 0xe for a monster-type unit (type 1) or a missile (type 3), 8 otherwise; for a missile the owner must be a monster, fatal 0x1a9, and an owner mode of 0 or 0xc ends the step with nothing stored). `+0x34` = x offset + the owner's draw x (`FUN_004da0b0`), `+0x3c` = y offset (+10 for a missile) + the owner's draw z (`FUN_004da0f0`); then `+0x34` / `+0x38` are copied, unshifted, into position x / y, `FUN_00643510` converts them in place (it maps the draw offset back to a position), and only z is shifted: z = −(`+0x3c` << 11). Else arrival: with flag 0x20 clear, if x, y, z (each `>> 11`) are all at or below `+0x28`, `+0x2c`, `+0x30` the position is set to that limit and flag 1 is set; with flag 0x20 all must be at or above. Unless flag 0x10, the tail sets `+0x34` / `+0x38` to x / y `>> 11`, `FUN_00643290` converts them, `+0x3c` = −(z `>> 11`) |
| `FUN_004da5b0` | A throw from height h (EDX) over t ticks (stack): flag 2, t kept in `+0x48` and raised to 1 if below (signed), position (0, 0, h << 11), az `+0x24` set to `-0x1000` when zero, vx and vy zeroed, velocity z = (−(h << 11) − az·t²/2) / t. All in 32-bit wraparound; the half rounds toward zero and the divide truncates (idiv). d2d: `rules::Toss`; 6,104 throws under `motion_draw.py --toss 6000`, 0 differ (2026-12-22) |
| `FUN_004da620` / `FUN_004da6e0` | Set (EDX non-zero) or clear flag 0x10 / 0x20 |
| `FUN_004da640` | Sets flag 1. `FUN_004da660` tests it (no caller) |
| `FUN_004da690` | Done: clears 1, sets 8. `FUN_004da6b0` returns 0 only when flag 1 is set and flag 8 is not, else 1 (also with no record) |

## Checked against game.exe

The oracles run the real code on synthetic records and compare the model's
return value, callee calls, record bytes, fatal line and stack cleanup as
applicable. Each script identifies its hooked callees and the resulting
limits. These checks cover game.exe's behavior, not a d2d implementation.

| Oracle | Functions |
|---|---|
| `tools/emu/engine_action.py` | `FUN_0046f950` |
| `tools/emu/engine_armor_tiers.py` | `FUN_004daab0` |
| `tools/emu/engine_cel_bounds.py` | `FUN_004dab40` |
| `tools/emu/engine_cof_blocking.py` | `FUN_0046fb60` |
| `tools/emu/engine_cof_box.py` | `FUN_00470860`, `FUN_004709a0` |
| `tools/emu/engine_cof_cache.py` | `FUN_00470200`, `FUN_00470290`, `FUN_00470350` |
| `tools/emu/engine_cof_file.py` | `FUN_0046dcc0`, `FUN_0046ddf0` |
| `tools/emu/engine_cof_layers.py` | `FUN_0046f650` |
| `tools/emu/engine_cof_load.py` | `FUN_0046e8d0`, `FUN_0046e980`, `FUN_0046ea50` |
| `tools/emu/engine_cof_node.py` | `FUN_0046e740` |
| `tools/emu/engine_cof_params.py` | `FUN_004db7b0` |
| `tools/emu/engine_cof_path.py` | `FUN_0046f490`, `FUN_0046ed50` |
| `tools/emu/engine_cof_preload.py` | `FUN_0046f9e0`, `FUN_0046fa80`, `FUN_0046fda0`, `FUN_0046feb0`, `FUN_0046ff50` |
| `tools/emu/engine_cof_request.py` | `FUN_004da790`, `FUN_0046f870`, `FUN_004db2e0` |
| `tools/emu/engine_cof_rooms.py` | `FUN_00470070` |
| `tools/emu/engine_death_direction.py` | `FUN_004db1e0` |
| `tools/emu/engine_direction.py` | `FUN_004db290` |
| `tools/emu/engine_gfx_alloc.py` | `FUN_0046ebb0` |
| `tools/emu/engine_gfx_free.py` | `FUN_0046eb70`, `FUN_0046ec10`, `FUN_0046f370`, `FUN_0046f3f0`, `FUN_0046f440`, `FUN_0046f310`, `FUN_0046e150` |
| `tools/emu/engine_gfx_small.py` | `FUN_0046e100`, `FUN_0046e570`, `FUN_0046e5a0`, `FUN_0046e610`, `FUN_0046e690`, `FUN_0046eac0`, `FUN_0046ec80`, `FUN_0046ece0`, `FUN_0046f000`, `FUN_0046f020`, `FUN_0046f1c0` ... `FUN_0046f250`, `FUN_0046f280`, `FUN_0046f980` ... `FUN_0046f9d0`, `FUN_004da720`, `FUN_004da770`, `FUN_004da8e0`, `FUN_004da920`, `FUN_004da990`, `FUN_004da9c0`, `FUN_004daa70`, `FUN_004dad50`, `FUN_004db040`, `FUN_004db050`, `FUN_004db090`, `FUN_004db0d0`, `FUN_004db180`, `FUN_004db1a0`, `FUN_004db1c0` |
| `tools/emu/engine_item_cel.py` | `FUN_0046ee80` |
| `tools/emu/engine_item_gfx.py` | `FUN_004dabc0`, `FUN_004db360` |
| `tools/emu/engine_layer_info.py` | `FUN_004dae60`, `FUN_004daf70` |
| `tools/emu/engine_layer_token.py` | `FUN_004dad80`, `FUN_004db570` |
| `tools/emu/engine_mode_token.py` | `FUN_004daa00` |
| `tools/emu/engine_motion.py` | `FUN_0046f060`, `FUN_0046f070`, `FUN_004da000`, `FUN_004da080`, `FUN_004da0b0` ... `FUN_004da1b0`, `FUN_004da1d0`, `FUN_004da200`, `FUN_004da250`, `FUN_004da2a0`, `FUN_004da2f0`, `FUN_004da320`, `FUN_004da340`, `FUN_004da350` (every branch of the step is reached), `FUN_004da5b0`, `FUN_004da620`, `FUN_004da640`, `FUN_004da660`, `FUN_004da690`, `FUN_004da6b0`, `FUN_004da6e0` |
| `tools/emu/engine_overlay_clear.py` | `FUN_0046f170` |
| `tools/emu/engine_overlay_draw.py` | `FUN_0046e1b0` |
| `tools/emu/engine_overlay_frames.py` | `FUN_0046def0`, `FUN_0046df40` |
| `tools/emu/engine_overlay_place.py` | `FUN_0046e300` |
| `tools/emu/engine_overlay_remove.py` | `FUN_0046f0c0` |
| `tools/emu/engine_rect_size.py` | `FUN_0046efd0` |
| `tools/emu/engine_unit_cel.py` | `FUN_00471450` |
| `tools/emu/engine_unit_onscreen.py` | `FUN_004db670` |
| `tools/emu/engine_unit_outline.py` | `FUN_00471bd0` |
| `tools/emu/engine_unit_preload.py` | `FUN_00470610`, `FUN_00470b70` |
| `tools/emu/engine_unit_shape.py` | `FUN_00471a30` |

Changelog of what the checks changed in the rows above (each is also applied to its row):

- `FUN_004da350` was not in this page; it is the step above.
- `FUN_004da000` re-zeroes an existing record, and the block is lost when the unit has no graphics record.
- `FUN_0046eac0` uses n only for its check (n >= 16, signed, is fatal 0x65f); it always clears flags 0 to 15. `FUN_0046f280` does nothing at all when n >= 16 (signed).
- `FUN_0046e610` returns 0 (not found) as well as 1; `FUN_0046e690`'s fatal 0x406 cannot be reached because the node it frees was just found, and its other-token path writes `*arg 2` = 0 before the old data goes to `*arg 3`.
- `FUN_004db050` returns byte 3 of the layer record (`FUN_004db090` byte 1, `FUN_004db0d0` byte 2); for all three, a layer number of 16 or more (signed, so a negative number is looked up and never matches) gives 0.
- `FUN_004da770` also needs the record's first dword to be 1, and the data pointer at `+0x14` to be non-null.
- `FUN_004da920` adds one to the caller's count and 0x10 to its byte total; `FUN_004da9c0` takes 0x10 off the total per node but leaves the count alone.
- `FUN_0046e1b0` walks the overlay list once and skips nodes with `+0x34` set; its second pass (for those nodes) runs on a null list pointer, so they are never drawn ([bugs.md](bugs.md) #98). `FUN_0046e300` is the same filter the other way round: a node is drawn when its `+0x34` flag agrees with the match argument.
- `FUN_0046df40` switches the unit's state on twice when it was set and the state test is zero ([bugs.md](bugs.md) #99); `FUN_0046def0` copies a sibling's `+0x3c` / `+8` or clears the node's own `+0x3c`, and with no sibling sets `+0x3c` to 1 and clears `+8`.
- `FUN_0046fda0` and its sibling `FUN_00470b70` (the slot reset: it writes the slot and its `+0x50` word) check the class against the count at `0x744304 + 0xa80` (the MonStats rows) with a signed upper bound only, so a negative class passes the bound and indexes the slot table before its start; the mode is not bounded below 20 in either ([bugs.md](bugs.md) #100).
- `FUN_0046f650` loads a monster's COF through `0x7a78f0`, the cache `FUN_0046e740` also picks for a monster (`FUN_0046d9f0` returns the unit type, 1); the earlier reading of `0x7a78f0` as "the player cache" had the two caches the wrong way round, and `FUN_0046f3f0` / `FUN_0046f440` are renamed to match. No bug: the preload warms the cache the loader reads.
- `FUN_00471a30` and `FUN_00471bd0` hand `FUN_004f6570` a dword whose low byte is the `FUN_0046ed50` colour: in `FUN_00471a30` the rest is the upper 24 bits of the `FUN_004f51d0` result, in `FUN_00471bd0` it is stack residue ([bugs.md](bugs.md) #101).
- `FUN_0046e300` writes the converted position back through its own x / y argument slots in the perspective path (`FUN_00620410` takes their addresses), then adds the three offset getters; the shift flag takes 8 off y.
- `FUN_0046ee80` is `FUN_0046e300`'s caller for items: the overlays are drawn at the cel centre (half its width and height) with match 0 and mode 0xff; a failed request or load, or an off-screen cel, returns 0 before anything is drawn.
- `FUN_004db7b0` returns 0 for a type above 6 and for type 5 (warp), and for the player / monster / object layer scan stops at the first layer value of 16 or more; the item class out pointer is written -1 first and set only when `FUN_00633640` finds the armour code.

Overlay kinds at their wrap in `FUN_00470c30` (the counter `+0x18` past the frames `+0x1c`, the jump table at
0x470e9c by kind - 1): 1, 3 and 8 loop (0x470e2a); 2 ends a tick on; 4 is removed for kind 3 overlays of its `+8`
then its `+0xc` (0x470d7a); 5 holds its last frame; 6 loops after its wait; 7 is removed for a kind 4 of row 0x8c
with 0x8d / 0x8e (Bone Armor's cast, front and back, 0x470e4e); 9 is removed for kind 8 overlays of its `+8` /
`+0xc` while its state `+0x10` is on. Each node is ticked once a tick, the pass starting from the head after each,
so one made in the pass (stamp `+0x2c` 0) is ticked in it too. `tools/emu/armor_overlays.py` runs kinds 3, 4 and 7
(`rules::ArmorOverlays::tick`).

A removal (`FUN_004d8660`, EBX the row; the unit on the stack) calls `FUN_0046f0c0` for each row of the row's
1ofN (`FUN_00664740`): the first node from the head of that row, or a kind 4 / 9 naming it at `+8` / `+0xc`, is
unlinked (`FUN_0046e040`). So Bone Armor losing a tier while a cast's kind 4 is up loses that cast to the front's
removal and an older layer's back to the back's: from 300 / 300, a hit to 150 / 300 16 ticks in settles on two
fronts and one back. `armor_overlays.py` runs it for real (1,500 lists, `inc-remove`); d2d's
`rules::remove_overlay` (`test_armor_overlays`).

Not checked: the transform-state branch of `FUN_0046da60` / `FUN_0046d9f0` (unit
`+0xc8` bit 3 set) and the three Gfx.cpp functions that d2d already ports,
`FUN_00470390`, `FUN_00471620` and `FUN_00471ec0` (17 to 44
callees each that need a live unit, room and renderer state; the port is
exercised by the d2d game tests, not by an oracle). Static notes for the rows
not named in the table above come from the decompile only.

## Which of these d2d does

d2d's Scene loads a composite's or NPC's COF and pieces the first time it's
used (drawn, or a LAN joiner's mode check) and keeps them in maps (`Scene::composites`, `Scene::npc_anims`,
`apps/d2d/scene.hpp`), and a unit's motion lives on the unit itself
(`rules::motion_draw`). So the cache, the per-unit record and COF list, the
layer flags and the preloading are plumbing d2d replaces (replaced.tsv):

- the COF caches and bundles: `FUN_0046dcc0`, `FUN_0046ddf0`, `FUN_0046e740`,
  `FUN_0046f310`, `FUN_0046f980`, `FUN_0046f990`, `FUN_0046f9a0`,
  `FUN_00470200`, `FUN_00470290`, `FUN_004da790`;
- the unit's graphics record and its COF list: `FUN_0046ebb0`,
  `FUN_0046ec10`, `FUN_0046eb70`, `FUN_0046e570`, `FUN_0046e5a0`,
  `FUN_0046e610`, `FUN_0046e690`, `FUN_0046ec80`, `FUN_0046ece0`,
  `FUN_0046f060`, `FUN_0046f070`;
- the loads behind the layer flags: `FUN_0046e8d0`, `FUN_0046e980`,
  `FUN_0046eac0`, `FUN_0046f000`, `FUN_0046f020`, `FUN_0046f280`,
  `FUN_0046f650`, `FUN_0046f9e0`, `FUN_0046fa80`, `FUN_004db1a0`,
  `FUN_004db1c0`;
- the preloading: `FUN_0046f870`, `FUN_0046f9d0`, `FUN_0046fb60`,
  `FUN_0046fda0`, `FUN_0046feb0`, `FUN_0046ff50`, `FUN_00470070`,
  `FUN_00470350`, `FUN_00470b70`.

Done and compared: the item pictures and see-through layers (above), the
hands, shield and torso as drawn (compcode.md "The hands and shield as
drawn"). The rest of this page (the overlays, the COF box, the cel request's
other pieces, the motion record's getters) stays counted: what they decide is
drawing d2d does, but no d2d code has been compared with them yet.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_0044db60` | preloads an act's LvlTypes .dt1 files into the tile cache, plus two fixed ones | keeps its decoded sprites, COFs and tiles in its own maps (apps/d2d/scene.hpp, components/drlg/tile_pick.hpp) |
| `FUN_004608c0`, `FUN_004afb60` | warms the COF cache for a unit's mode / sequence / the rooms' uncached units / Act 5's monsters | loads a graphic when it is first drawn (Scene::npc_anim, composite) |
| `FUN_0046db30` | type / class / mode after the shape-change transform 0x645270 when unit flag 8 is set; or its owner's inventory for state 0x25 | reads each unit's look from its own states where it draws (Scene::disguise_anim) |
| `FUN_0046dbf0`, `FUN_0046dc40` | the COF cache's hash table: a path's base name, its hash, the bucket walk; d2d keys std::unordered_map by name | keeps its decoded sprites, COFs and tiles in its own maps (apps/d2d/scene.hpp) |
| `FUN_00481840` | sizes the CelData (0x600000), sound and tile caches from ptr+0xc physical memory and starts them; 0x457420 ends them | has no lru sprite/tile cache sized from physical memory (its sprites, COFs and tiles live in its own maps) |
| `FUN_004dbb50` | direction, frame and layer put in the request, then 0x4db7b0 | its composites are looked up by class, mode and look (Scene::composite, apps/d2d/scene.cpp) |
| `FUN_004dbcf0` | the same request for a monster mode loaded ahead; only the preload 0x46f650 asks | loads a graphic when it is first drawn (Scene::npc_anim, composite) |
| `FUN_004dbea0` | an item cel's width and height, for centring it | its sprites are owned values |
| `FUN_004dcf70` | whether a cell is on the view's grid | draws the cells within its reach of the player (kReach, apps/d2d/render/world_view.cpp): no grid record |
| `FUN_005031d0` | up to 3 letters copied, the rest spaces | names layers and files with strings, no space-padded 4-byte tokens (components/compcode, apps/d2d/load.cpp) |
