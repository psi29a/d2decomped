# Net packets: gameplay layouts (1.14d game.exe)

What a d2d client needs to join a TCP/IP game hosted by the original
1.14d game.exe (and, later, to host one): the server → client packets a
host sends during Act 1 play, the client → server packets d2d would
send, what game.exe's client works out for itself, and how it all maps
onto d2d's `View` (world.hpp) and `Command` (protocol.hpp).

Research notes, 2026-09-30. Read network.md first: it has the server
loop, the C→S dispatcher and both size tables. The join handshake (0x00
.. 0x06, 0x0b, 0x67 / 0x68 / 0x6a, 0xaf / 0xb0..) and the packet
compression are out of scope; another note covers them.

Everything here was read in game.exe's code (handlers and, where named,
the server builders). **(?)** marks what wasn't confirmed; community
names (d2-clientless, D2MOO) are labels only (re/unverified.md).

Byte order little-endian. Offsets count from the id byte at +0. Unit
types: 0 player, 1 monster (NPCs too), 2 object, 3 missile, 4 item,
5 warp. Positions are u16 subtiles (a DS1 cell is 5 × 5 subtiles).

## How the client takes S → C packets

- **Table** `0x7114d0`: 12 bytes an id, `{handler, size, unit handler}`
  for 0x00..0xae (−1 variable; `0x45c900` is a no-op). Past 0xae the
  table holds other data.
- **Sizes**: the server's table is `DAT_00730ae8` (u32 an id; 0 = never
  sent), `FUN_0052b920` works out the variable ones. The two tables agree
  except 0x17 (server 0: never sent) and 0x80 (server 0, client 4).

  | Id | Length |
  |---|---|
  | 0x16, 0x5b | u16 at +1 |
  | 0x26 | 12 + both string lengths (two NUL-terminated strings from +10) |
  | 0x3e | u8 at +1 |
  | 0x94 | (u8 at +1 + 2) × 3 |
  | 0x9c, 0x9d | u8 at +2 |
  | 0xa6 | u16 at +2 |
  | 0xa8, 0xaa | u8 at +6 |
  | 0xac | u8 at +0xc |
  | 0xae | u16 at +1 + 3 (0 if > 0x1fd) |

- **Dispatch** (`FUN_0045f7b0`): walks the received buffer packet by
  packet; an id over 0xae or a size that doesn't match the table is a
  fatal error (the game exits, error 0x1449 / 0x1450). A pre-pass unpacks
  0x18, 0x95, 0x96 (`FUN_0045d900`, `FUN_0045da90`, `FUN_0045dbe0`; 0x18's verified `s2c_decoders.py`, d2d: `s2c::life_mana`; the 0x95 one is traced in
  pkt-0x95-life-mana-position-unpack.md).
- **Unit handlers** (0x0c..0x10, 0x17, 0x4c, 0x4d, 0x67..0x72): the unit
  is looked up first (`FUN_00463990`: for 0x67..0x6d type 1 and the u32
  at +1, otherwise the type at +1 and the u32 at +2; hash at `0x7a5e70`,
  128 buckets a type). `FUN_00463990` (ECX id, EDX type; 21 bytes, 0x463990..0x4639a4) is a
  thin front to `FUN_00463940`: bucket `id & 0x7f` of the table at `0x7a5e70 + (type << 9)`,
  chained through unit +0xe4, matched on unit +0xc == id. No match returns 0. A match whose
  unit +0 (its type) differs from the type asked for is fatal: error 0x5a, exit -1
  (0x46396c..). The NPC code asks it with type 1 (`FUN_004b4380` at 0x4b439a, 0x4b43b7).
  **An unknown unit's packet is dropped**; a known
  one is queued (`FUN_0045f730`) and run later in the frame by
  `FUN_0045fa40` (ECX = unit, EDX = packet). So a host must send a unit's
  assign packet before anything about it.
- **Server side**: builders append to a per-client 0x200-byte buffer
  (`FUN_0053b280`), flushed every 40 ms (network.md).
- **Bitstreams** (0x18, 0x95, 0x96, 0x3e, 0x9c, 0x9d, 0xa8, 0xaa, 0xac):
  LSB-first, the same order as d2d's `d2s::detail::Bits`. Writer
  `FUN_00410eb0(buf, value, bits)`, reader `FUN_00411020(n)` (signed
  `FUN_00411030`).

### The unit command (`FUN_00480c10`)

Most unit packets become one "unit command": a command number and seven
dwords `s[0..6]`, handed to `FUN_00480c10(cmd, unit, &s, 1)`, which
switches on the unit's type: player `FUN_00461250`, monster
`FUN_004aff60`, object `FUN_004bd6d0`, item `FUN_004c1b80`. The client's
own clicks go through the same function (with 0) before they're sent
(below). Players and monsters share the numbering; for monsters
`DAT_006da4d8` maps each to `{mode, has target}`.

| Cmd | Mode | Meaning |
|---|---|---|
| 0 / 1 | WL | walk to a unit / to x, y |
| 4 / 5 | SC | cast at x, y / on a unit |
| 6 | GH | get hit (`s[2]` → unit +0xb0) |
| 7 | NU | stop at x, y |
| 8 / 9 | DT / DD | dying / dead |
| 0xa / 0xb | A1 | on a unit / at x, y |
| 0xc / 0xd | S1 | at x, y / on a unit |
| 0xe / 0xf | S2 | at x, y / on a unit |
| 0x10 / 0x11 | A2 | on a unit / at x, y |
| 0x12 | BL | block |
| 0x13 | (none) | hit: no mode change (what 0x0c sends) |
| 0x14 | KB | knockback (the player re-paths, type 0xb, to s0, s1) |
| 0x15 / 0x16 | SQ in the table | skill at x, y / on a unit (0x4d / 0x4c) |
| 0x17 / 0x18 | RN | run to x, y / to a unit |
| 0x19 | S1 | |
| 0x1a / 0x1b | S3 | at x, y / on a unit |
| 0x1c / 0x1d | S4 | at x, y / on a unit |

"At x, y" commands read `s[0], s[1]` as the point; "on a unit" ones
read them as the target's type and id. Objects take two: 3 (new mode,
`FUN_004bcf60` → `FUN_00624690`) and 0x15 (the object class's client
function, table `DAT_006da8c4`, 0x14 bytes a class).

The item arm is `FUN_004c1b80` (names.tsv `item_message`), called with
`s[0], s[1]` and EDX left as the dispatch's own caller had it. Its whole
body hangs off an incoming `ECX` of 2 (`SUB ECX, 2` then `JNZ`): when that
holds it calls `FUN_00624690(unit, s[1])` with `ECX` now 0, and then bit 1
of `[unit + 0xc4]` takes `s[0]` — set for anything nonzero, clear for
nothing. A null unit reaches the helper and skips that write; otherwise
`ECX` ends holding the `SUB`'s result and `ESI` is put back. Which call
gets there with 2 in `ECX` is not traced.
Verified: `cd tools/emu && .venv/bin/python item_message.py --exe
/path/to/game.exe --mutation-check`.

**Position correction** `FUN_004804e0(unit, x, y, a, b, c)`: runs when a
packet reports where a unit is. Nothing happens within a tolerance
(subtiles):

| Unit | Tolerance |
|---|---|
| Own player | (ping `FUN_0044ce60` + 50) / 128, plus 3 walking, 7 running, else 5 |
| Other players | 15 |
| Monsters | 15; 5 or 7 while moving |
| a = 1 / a = 2 | 10 / 0 (always) |

Outside it: another player snaps (`FUN_00463180`); a monster re-paths
from where it is to the reported point (`FUN_00650c60`); the own player
is **never snapped**: the client sends C→S 0x5f with where it thinks it
is, and the server walks it there, resyncs it (`FUN_0054cb10` /
`FUN_0054cc40`) or, for a big gap, reassigns it (S→C 0x15).

## Server → client, by subject

### Units: assign and remove

**0x59 assign player** (26; `0x45e4c0` → `FUN_00466200`)

| Off | Size | Field |
|---|---|---|
| +1 | u32 | unit id |
| +5 | u8 | class (0..6) |
| +6 | char[16] | name |
| +0x16 | u16 | x |
| +0x18 | u16 | y |

The look comes afterwards, from the items the player wears (0x9d).
Another player's arrive as 0x9d action 6 with them as owner (type 0,
their id), one per worn item (50 for one Amazon on joining, 2026-10-05);
d2d draws the look from them as from its own (`GameData::look_of`). Each
carries its props, so its faster run / walk (stat 96, the active set only) joins
its states' (0xa8 / 0xaa stat lists) in its walk % (`FUN_00623f50` on the client
unit; d2d: `client::worn_frw`, `test_worn_frw`). Where the client links the item's
stat list to its owner isn't traced.

**0xac assign monster** (variable; builder `0x53e2e0`, handler
`0x45f190`). NPCs, the merc and summons are monsters too.

| Off | Size | Field |
|---|---|---|
| +1 | u32 | unit id |
| +5 | u16 | MonStats row (class) |
| +7 | u16 | x |
| +9 | u16 | y |
| +0xb | u8 | life / 128 (`FUN_005a5650`) |
| +0xc | u8 | total length |
| +0xd | bits | the tail |

The tail, in order:

1. **Mode**, 4 bits: 0, 8, 9, 0xc kept; anything else becomes 1 (NU).
2. **Components**, 1 bit; if set 16 components, each 1 bit when
   MonStats2's count for it (+0x15 + i) is under 3, else
   `bitlen(count − 1)` bits. (MonStats2 rows 0x134 bytes at data
   +0xa90; MonStats +0x18 names the row; MonStats rows 0x1a8 at +0xa78.)
3. **Boss**, 1 bit; if set: 5 flag bits (champion 0x4, unique 0x8,
   superunique 0x2, minion 0x10, ghostly 0x40 in the client's flags); if
   superunique 16 bits of SuperUniques row; mods 8 bits each until a 0
   (at most 9); 16 bits of name seed; 1 bit, then if set 32 bits of an
   owning player's id.
4. **Owner**, 1 bit; if set 31 bits of the owner's id (`+0x98 &
   0x8fffffff`, so its low 28; sent when flags2 bit 10 is set and the
   owner's type `+0x94` is 0, a player; `FUN_00621cc0(unit, 0, id)`).
5. **Stats**, 1 bit; if set a stat list as in 0xa8 (the monster's list
   `FUN_006257d0(unit, 0, 0x40)`, at most 16), only stats whose
   ItemStatCost flags (+4) match `DAT_006ce268` and that have send bits
   (+8). A list with none of those writes two 0 bits, no list one.

d2d builds it with `scmd::assign_monster` (run: `scmd_senders.py`).

The bits are LSB-first. d2d reads the boss (`s2c::monster_boss`, checked
on Lord De Seis's: row 37, mods 5 / 30 / 22) and names the host's monster
with `make_boss`; an act boss (Andariel, Blood Raven) comes as unique
with name seed 0 and no mods, and keeps its own name: the client's mod
pass (`FUN_004ad020`, which runs the naming handler `FUN_004ac870`)
returns at once when the mod list's first byte (monster data +0x1c) is 0. A rolled unique has both
champion and unique set.

The client makes the monster (`FUN_00466360`), then sets stat 7 = 0x8000
and stat 6 = life << 8 (not for its own merc). **The exact hit points
never cross**: every monster's life is a byte, 0..128 of its maximum.

**0x51 assign object** (14; `0x45cbd0` → `FUN_00466300`; builder `FUN_0053bd10`)

| Off | Size | Field |
|---|---|---|
| +1 | u8 | type (2) |
| +2 | u32 | unit id |
| +6 | u16 | Objects.txt row (class) |
| +8 | u16 | x |
| +0xa | u16 | y |
| +0xc | u8 | mode (a door's open / closed, a used chest or shrine) |
| +0xd | u8 | interact type |

Doors, chests, shrines, waypoints, the stash, town portals and the
Cairn Stones' portal all come this way.

**0x09 assign warp** (11; `0x45cb90` → `FUN_004661c0`, then
`FUN_00470b70`; builder `FUN_0053bcd0`): +1 u8 type (5), +2 u32 id, +6 u8 warp class (the
LvlWarp row), +7 u16 x, +9 u16 y.

**0x0a remove unit** (6; `0x45cc10` → `FUN_00465ee0`; builder `FUN_0053bda0`): +1 u8 type, +2
u32 id. Ignored for the client's own player.

**0x0b** (6; `0x45cc50`): +1 type, +2 id: `FUN_00463d90` on the unit,
then `FUN_0046f360` (the handshake note covers its join-time use).

**0x15 reassign player** (11; `0x45d160`): +1 type, +2 u32 id, +6 u16
x, +8 u16 y, +0xa u8 (**(?)**, passed on). A hard teleport
(`FUN_004654c0`: act, room, COF, path); for the own player also
`FUN_0044db40(3000)`. Waypoints, portals and level warps arrive as this.

**0x07 / 0x08 map reveal / hide** (6; `0x45cab0` / `0x45cb20`): +1 u16
x, +3 u16 y, +5 u8 level (Levels.txt id). `FUN_0061a070` /
`FUN_0061a0c0`: rooms of the act's map come into / leave play around
(x, y); what the client builds and frees as the player moves.

**0x7a pet list** (13; `0x45e860`): +1 add (0: removed, `FUN_00478c90`),
+2 PetType row (7 the merc: `FUN_00478ab0` drops the old one first), +3
u16 MonStats class, +5 u32 owner, +9 u32 id. `FUN_00478b10` keeps a list
at `DAT_007bb5bc` (0x34 bytes: +0 class, +4 PetType row, +8 id, +0xc
owner, +0x1c life 100 at first, +0x30 next); the portraits
(`FUN_00494020`) draw from it. d2d: `NetGame::pets`.

**0x16** (variable; `0x45d2e0`): +1 u16 length, +3 u8 count (not 0),
then count × 9 bytes `{u8 type, u32 id, u16 x, u16 y}`, each put through
the position correction. A batch of unit positions.

### Units: movement and modes

The generic unit commands (players, and any unit type the table allows):
+1 u8 type, +2 u32 id, +6 u8 cmd (the table above).

| Id | Size | Handler | Rest | Command |
|---|---|---|---|---|
| 0x0c hit | 9 | `0x45cc70` | +7 u8 hit class (→ unit +0xb0); +8 u8 life / 128 (−1 when > 1; bit 7 set by `FUN_005a0180`) | cmd 0x13 always (builder `0x53b430`, from `FUN_00597cf0`); `{+7, +8, 0..0}` (verified `s2c_unit_actions.py`, `unit_commands.py`; d2d: `s2c::unit_command`) |
| 0x0d stop | 13 | `0x45ccc0` | +6 u8 unit command (0x13 hit, 8 dying, 9 dead: a player's death, live), +7 u16 x, +9 u16 y, +0xb u8, +0xc u8 life / 128 | `{x, y, +0xb}`; a player's (`+1 == 0`) party life bar (`FUN_0047a690`) (builder `0x53b4b0`; verified `s2c_unit_actions.py`, `unit_commands.py`; d2d: `s2c::unit_command`) |
| 0x0e object state | 12 | `0x45cd10` | +7 u8 **(?)** (1 when we operated it, 0 for a door already open as its room comes), +8 u32 new mode | object cmd 3 (mode) or 0x15 (operate effect); `{+7, +8}` (verified `s2c_unit_actions.py`, `unit_commands.py`; d2d: `s2c::unit_command`); d2d sets its nearest door to the mode |
| 0x0f move to x, y | 16 | `0x45cd40` | +6 u8 the unit command (1 walk, 0x17 run), +7 u16 target x, +9 u16 target y, +0xb u8, +0xc u16 x, +0xe u16 y (where it is) | correction at `(x, y)` (`FUN_004804e0`), then `{tx, ty, +0xb}` (builder `0x53b570`; verified `s2c_unit_actions.py`, `unit_commands.py`; d2d: `s2c::unit_command`) |
| 0x10 move to unit | 16 | `0x45cd90` | +6 u8 the unit command (0 walk, 0x18 run), +7 u8 target type, +8 u32 target id, +0xc u16 x, +0xe u16 y | correction (`FUN_004804e0`), then `{type, id}` (builder `0x53b520`; verified `s2c_unit_actions.py`, `unit_commands.py`; d2d: `s2c::unit_command`) |

Monsters (type always 1): +1 u32 id, +5 u8 cmd.

| Id | Size | Handler | Fields |
|---|---|---|---|
| 0x67 move to x, y | 16 | `0x45cde0` | +6 u16 x, +8 u16 y, +0xa u8 (path +0x93, + 1), +0xb u8 0, +0xc u8 path type (5 / 6 → 1 with the path's target; 8 → 0xb), +0xd i16 velocity (stat 0x43, clamped), +0xf u8 (path +0x91). Builder `0x53b710` in `FUN_00597e20`. The record: {x, y, +0xa, +0xc, +0xd sign-extended, +0xf, +0xb} (verified `unit_commands.py`; d2d: `s2c::unit_command`) |
| 0x68 move to unit | 21 | `0x45ce30` | +6 u16 x, +8 u16 y (where it is: correction), +0xa u8 target type, +0xb u32 target id, +0xf u8 **(?)**, +0x10 u8 **(?)**, +0x11 u8 path type (5 / 6 → 2; 8 → 0xb), +0x12 i16 velocity, +0x14 u8 (path +0x91). Builders `0x53b5f0` / `0x53b7f0`. The correction to (+6, +8), then the record {+0xa, +0xb, +0xf, +0x11, +0x12 sign-extended, +0x14, +0x10} (verified `unit_commands.py`; d2d: `s2c::unit_command`) |
| 0x69 | 12 | `0x45cea0` | +6 u16 x, +8 u16 y, +0xa u8 (s[2]), +0xb u8 (s[6]): a command at x, y. `FUN_004aff60` reads s[2] as the life for GH (6: & 0x7f, one more past 1, 0 none) and NU (7: as it is, 0 none), s[6] for GH as the hit class (unit +0xb0) |
| 0x6a | 12 | `0x45cef0` | +6 u8 target type, +7 u32 target id, +0xb u8 (s[2], as 0x69's); s[6] is left unset (the stack's) |
| 0x6b / 0x6c | 16 | `0x45cf40` / `0x45cfb0` | 0x69 / 0x6a plus +0xc u16 x, +0xe u16 y (correction) |
| 0x6d stop | 10 | `0x45d010` | +5 u16 x, +7 u16 y, +9 u8 life / 128; cmd 7, correction, stat 0x148 + 1 (builder `0x53bb70`) |
| 0x6e..0x72 | 1 | no-ops | |
| 0xab heal | 7 | `0x45f120` | +1 type, +2 u32 id, +6 u8 life / 128 (a monster: stat 6 = life << 8; a player: the party bar) — verified `pkt_ab_heal.py`, and the unit must not be the client player's own nor carry +0xc4 bit 9 |

The server picks 0x67 or 0x68 by the mode table `DAT_006e1d90` (0x18
bytes a mode: +0x10 the command for "at x, y", +0x14 "on a unit").
Which of the builders `0x53b9f0 / 0x53ba40 / 0x53baa0 / 0x53bb00` makes
which of 0x69..0x6c isn't settled **(?)**.

**A monster's speed** is the client's: its path velocity is MonStats
`Velocity` << 8 × stat 0x43 velocitypercent / 100 in any mode
(`FUN_00462a20`, `FUN_00620e40`'s walk). The velocity in 0x67 / 0x68
is that stat: `FUN_004aff60` adds the difference to 0x43 when it isn't
0. The host sent 70 / 75 for walks and 125 / 130 for runs in Act 1
Normal (1513 moves, 2026-10-05).

**A move to a unit follows it for a monster, not a player.** The
monster's command (`FUN_004aff60`, cmds 0 / 0x18 and 1 / 0x17) sets unit
`+0xc8` bit 13 (`FUN_006491b0(unit, 1)`); its frame step `FUN_004b13a0`,
in mode 1, looks the path's target up again by type and GUID (gone: the
target is cleared, `FUN_00648b90(path, 0)`, and the path kept) and calls
`FUN_00649210`, which every second frame rebuilds the path toward the
target if it isn't reached (`FUN_00650540`, `FUN_00650350(unit, 1)`).
`FUN_00649210` has no other caller, so a player's 0x10 (`FUN_00461250`
cmd 0 / 0x18 → `FUN_00480780`) paths once, to where the target was.

**The server sends one packet per decision, never per step.** A move
names the goal (and, in the correcting forms, where the unit is now);
the client paths and animates the unit there itself (below).

### Skills and missiles

**0x4c skill on a unit** (16; unit handler `0x45df00`, cmd 0x16)

| Off | Size | Field |
|---|---|---|
| +1 | u8 | caster type |
| +2 | u32 | caster id |
| +6 | u16 | skill (Skills.txt id) |
| +8 | u8 | skill level (`FUN_006442a0`) |
| +9 | u8 | target type |
| +0xa | u32 | target id |
| +0xe | u16 | 0 |

**0x4d skill at x, y** (17; `0x45df60`, cmd 0x15): +1 u8 caster type,
+2 u32 caster id, +6 u32 skill, +0xa u8 level, +0xb u16 x, +0xd u16 y,
+0xf u16 0. The server sends 0x4d instead of 0x4c when the recipient
can't see the target (the target's x, y).

Builders `0x53d530` / `0x53d4d0` (from `FUN_00548090` for players,
`FUN_00597d70` for monsters). With the builder's last argument set
(caller `0x571cd0`) the ids become 0x99 / 0x9a with the same layout,
handled by `FUN_004ca200` / `FUN_004ca230` (0x99 below: the effect
without a mode). `0x571cd0` is `SERVER_UnitQueuePacketSend`, below.

**0x73 missile** (32; `0x45e6d0` → `FUN_004cd540`): fills a missile
create struct (flags 0x40000001, or 0x40000021 when +0xf and +0x13 are
both non-zero): +5 u16 Missiles.txt row, +7 u32, +0xb u32, +0xf u32,
+0x13 u32 (**(?)**: source / target positions), +0x17 u16
(`FUN_0064a330`), +0x19 u8 owner type, +0x1a u32 owner id, +0x1e u8,
+0x1f u8 (stat 0x148).

Most missiles don't cross at all: the client plays a cast from 0x4c /
0x4d and makes the skill's missiles itself (Skills.txt's client
functions). Known D2 behaviour (D2MOO); in game.exe only the entry
point was read **(?)**.

### The server's per-unit outbound queue (SUnitMsg.cpp)

Several of the opcodes above are not sent straight away: each unit
(`D2UnitStrc`) keeps a singly linked list (`pMsgFirst` / `pMsgLast`) of
small `D2SUnitMsgStrc` records, allocated from the unit's own memory
pool (`pUnit->pMemory`, `Fog::Memory::AllocServerMemory`,
`.\UNIT\SUnitMsg.cpp`) and freed all at once by
`SERVER_UnitQueuePacketFree` (`unit_msg_queue_free`, `FUN_00571f40`): it walks the list freeing
each node from the unit's +8 pool (bare-ret getter `FUN_004dc0b0`, then the `RET 0xc` pool free
`FUN_0040b480` with the SUnitMsg.cpp tag and line 0x3ce), then clears `pMsgFirst` / `pMsgLast`
(+0xec / +0xf0); a null head leaves both words and EAX untouched. **Verified**:
`tools/emu/unit_msg_queue_free.py --mutation-check`. Queuing a message also
calls `ROOM_LinkUnitToUpdateList` to mark the unit dirty for the next
network flush.

| Builder | Opcode queued | Record size | Fields |
|---|---|---|---|
| `FUN_00571c60` | 0x23 set skill | 0x10 | skill slot, skill id, owner GUID |
| `FUN_005717c0` | 0x99 skill on a unit | 0x14 | `unit_msg_skill_target`: ECX unit, EDX a word into +8, stack two bytes, a dword and a byte: +4 = 0x99, +0xa/+0xb the two bytes, +0xc that dword, +0x10 the last byte. Line 0x284. One caller `FUN_005fdca0` at 0x5fdd40 (unit-msg-skill-target.md) |
| `FUN_00571840` | 0x9a skill at x, y | 0x14 | `unit_msg_skill_at_xy`: ECX unit, EDX skill id, stack level byte, x word, y word, flag byte: +4 = 0x9a, +8 u16 skill, +0xa u8 level, +0xc u16 x, +0xe u16 y, +0x10 u8 flag, +0 dword 0. Line 0x29b. One caller `FUN_005fdd60` (unit-msg-skill-at-xy.md) |
| `FUN_005718c0` | 0x9e unit stat set | 0x14 | unit GUID, stat id (asserts ≤ 0xfe), value |
| `FUN_00571960` | 0xa1 unit stat delta | 0x18 | unit GUID, stat id (asserts ≤ 0xfe), old value, new value — queued only when old != new |
| `FUN_00571aa0` | 0xa3 a skill's effect | 0x28 | ECX source unit, EDX target unit (null allowed), five stack words (`ret 0x14`): +8 u8 a4, +0xa u16 a0 (the Skills.txt row), +0xc u16 a1 (the skill level the do function was given, at `FUN_005c8080`; 1 at `FUN_005d2a10`), +0x10 source type, +0x14 source id, +0x18 target type, +0x1c target id (−1 with no target; the type stays 0), +0x20 u32 a2, +0x24 u32 a3. Line 0x2ea. Callers: `FUN_005c8080` (srvdofunc 123, Volcano; a2, a3 are the two words `FUN_0056d2c0` fills, a4 `FUN_0045c390`), `FUN_005c8520` (States.txt srvactivefunc 146, Armageddon), `FUN_005ca4d0` (srvdofunc 29, Thunder Storm), `FUN_005d2a10` (passes 1, 0, 0, 0 after the skill), `FUN_005d5220` (a finisher's release) |
| `FUN_00571a10` | 0xab health update | 0x14 | ECX unit, DL: +8 u8 unit type (6 with no unit), +0xc u32 id (−1), +0x10 u8 DL (life / 128 on the client, below). Line 0x2d9 |
| `FUN_00571b70` | 0xa5 stop a skill's move | 0x14 | ECX unit, u16 DX: +8 u8 unit type (6 with no unit), +0xc u32 id (−1), +0x10 u16 DX (the Skills.txt row). First clears state 0x12 on the unit (`FUN_00639db0(unit, 0x12, 0)`), at queue time, not at send. Line 0x30f. Callers `FUN_005cf900`, `FUN_005d8f50`, `FUN_005d9460`, `FUN_005da120` |
| `FUN_00571c00` | 0xa4 load a monster class | 0xc | ECX unit, u16 DX: +8 u16 DX (a MonStats row). Line 0x322. One caller, BaalThrone (`FUN_005ef320`), with the next wave's class (quests-act5.md) |

`SERVER_UnitQueuePacketSend` (`FUN_00571cd0`, 443 bytes) drains the list
per client and dispatches on `nOpcode` to the real S→C builders:
`NET_D2GS_SERVER_Send_0x23_SetSkill`,
`..._0x4C_UnitCastSkill_Target_0x4D_UnitCastSkill_XY` for 0x99,
`..._0x4D_SKILL_XY` for 0x9a (its `nCastDirection` argument, hardcoded 1
here, is the "last argument set" flag of line 287 above that turns 0x4c
/ 0x4d into 0x99 / 0x9a), `..._0x9E_0x9F_0xA0_MercAttribute`,
`..._0xA1_0xA2_0xA0_MercExperience`, `..._0xA3_PROGRESSIVE_SKILL`,
`..._0xA4_PRELOAD_MONSTER`, `..._0xA5_FORCESTOPSKILL`,
`..._0xAB_HEALTH_UPDATE` (names from D2MOO). In game.exe the 0xa3,
0xa4, 0xa5 and 0xab cases call `FUN_0053c0e0`, `FUN_0053e1a0`,
`FUN_0053c190` and `FUN_0053c150` ("Verified in the emulator: server
packet builders" below has their layouts).

Call site `0x571dab` (inside this function) is the second caller of
`FUN_0053bfd0`'s wrapper named in bugs.md #94: it passes (stat id, old
value, new value) in the same order as the other caller
(`FUN_0057e860`, merc experience), so the argument order is not the
source of that bug.

**0xab is gated again at send time, per client:** it only goes out when
the unit does not have `UNITFLAG_UPGRLIFENHITCLASS` set, the client has
a control unit, and that control unit can still legally attack the
target (`D2Game::UNIT::SUnit::UNITS_CheckIfCanAttackTarget`) — rechecked
on every drain, not only when the 0xab message was queued. Not ported
(d2d has no server-side per-client attack-legality gate for this
packet).

**What the client does with 0xa3, 0xa4 and 0xa5** (the table at
`0x7114d0`: 0xa3 `0x45d5e0` size 0x18, 0xa4 `0x45d760` size 3, 0xa5
`0x45d6a0` size 8; 0xab is in "Units: movement and modes"):

- **0xa3** (`0x45d5e0`): finds the source unit (type +6, id +7,
  `FUN_00463990`); none drops the packet. Then the target (type +0xb, id
  +0xc), which may be missing. The skill is the i16 at +2, dropped when
  negative or not below the Skills count (data tables +0xba0; rows of
  0x23c at +0xb98). With the row's flag byte +4 & 4 (the mask byte at
  `0x6ce270`) it calls `FUN_004c6ac0`, else `FUN_004c6930`, both with
  ECX source, EDX target, then skill, the i16 at +4, u32 +0x10,
  u32 +0x14, u8 +1. The `FUN_004c6930` branch is verified against a model
  (2026-12-29): it runs the record's cltprgfunc1 from the table at
  `0x727ba8` on the source with the level. When that answers nonzero the
  record's `+0x100` sound plays, target or not; its `+0x10a` sound and
  `+0x108` overlay need a target. The source's `+0x28` holds the u8 (or the
  u32 at +0x10, when that is set and the one at +0x14 is 0) until the end
  restores it, and the source moves along its path to the target point when
  there is no target. Run:
  `tools/emu/unit_cast_remote.py --mutation-check`.
- **0xa4** (`0x45d760`): the u16 at +1, if below the MonStats count (data
  tables +0xa80), goes to `FUN_0046f870(class, 0)` (a tail jump). That
  takes the class's MonStats2 row (MonStats +0x18; rows of 0x134 at
  +0xa90) and, for each mode in the list at `0x712ac4` (count
  `0x712b00`) whose bit is set in MonStats2 +0xf0, calls
  `FUN_0046f650(row, mode, 0)`, which walks the mode's components
  (`FUN_004dbcf0`, `FUN_006001f0`); what it builds is not traced
  further. Its one sender is BaalThrone, before the next wave.
- **0xa5** (`0x45d6a0`): finds the unit (type +1, id +2); none drops it.
  The u16 skill at +6 must be below the Skills count. By the row's i16
  at +0x2e (`0x45d6df`; a 12-entry byte table at `0x45d748`, jumps at
  `0x45d738`): 0x43 calls `FUN_004ca000`, 0x4c `FUN_004c9420`, 0x4d and
  0x4e `FUN_004c8b80` (the same split as `FUN_004c7890`, skills.md),
  any other does nothing. Every path that passes the checks then clears
  state 0x12 on the unit (`FUN_00639db0(unit, 0x12, 0)`), as the server
  did when it queued it.

### Life, mana, stamina and the own player's position

Bitstreams, unpacked by the dispatcher's pre-pass.

| Id | Size | Builder | Bits |
|---|---|---|---|
| 0x18 | 15 | `FUN_0053c230` | 8 id, 15 life, 15 mana, 15 stamina, 7 hpregen (stat 74), 7 manarecovery (stat 26), 16 x, 16 y, 8 dx, 8 dy |
| 0x95 | 13 | `FUN_0053c320` ✓ | 8 id, 15 life, 15 mana, 15 stamina, 16 x, 16 y, 8 dx, 8 dy |
| 0x96 walk verify | 9 | `FUN_0053c3f0` | 8 id, 15 stamina, 16 x, 16 y, 8 dx, 8 dy |

Life / mana / stamina go into stats 6 / 8 / 10 as value << 8. (x + dx,
y + dy) goes through the correction (dx, dy are signed, but only
converted when > 0x80, a quirk). Life ≠ 0 while the player's mode is
0x11 (dead) revives it (`FUN_00480e70`, mode 5). These are the only
way the own player's life, mana and stamina arrive.

### Stats, experience, level

**0x19..0x1f** (own player; handler `0x45d780` → `FUN_0045d4b0`)

| Id | Size | Layout | Effect | Builder |
|---|---|---|---|---|
| 0x19 | 2 | +1 u8 | gold (stat 14) += | `FUN_0053e9b0` |
| 0x1a | 2 | +1 u8 | experience (stat 13) += | `FUN_0053bdd0` |
| 0x1b | 3 | +1 u16 | experience += | `FUN_0053bdd0` |
| 0x1c | 5 | +1 u32 | experience = | `FUN_0053bdd0` |
| 0x1d | 3 | +1 u8 stat, +2 u8 | stat = | `FUN_0053be40` |
| 0x1e | 4 | +1 u8 stat, +2 u16 | stat = | `FUN_0053be40` |
| 0x1f | 6 | +1 u8 stat, +2 u32 | stat = | `FUN_0053be40` |

`FUN_0045d4b0`: stat 6 ≠ 0 while dead revives (as above); stat 12
(level) fires the level-up event (`FUN_0045d3b0`, which builds a block of
0x47, the record's low byte, a byte it leaves alone and `[record + 0xc]` for
`FUN_004c1bc0`, verified `tools/emu/level_up_event.py`; the own player also
`FUN_0045d3e0`) and refreshes the panel
(`FUN_004c1c10`); stats 0, 2 refresh the panel. **There is no level-up
packet**: the level arrives as stat 12, the sound as 0x2C event 2
(char-panel.md "Level up"). New stat / skill points presumably as stats
4 / 5 through 0x1d..0x1f **(?)**.

**0x20 stat of a player** (10; `0x45d880`): +1 u32 id, +5 u8 stat, +6
u32 value (set). There is no type byte: the client finds a player (EDX 0)
by the u32 at +1 (verified `s2c_decoders.py`; d2d: `s2c::unit_stat_set`).
The server's builder is `FUN_0053c1d0`: `FUN_00548520` (ECX the unit, EDX the stat, a0 the value, a1 the
player told) sends it to a client whose own player isn't the unit, id −1 for none, and `FUN_0053be40`'s
0x1d..0x1f otherwise.

**0x9e..0xa2 stat of another unit** (handler `0x45d540`; builders
`FUN_0053bee0` set, `FUN_0053bfd0` delta): +1 u8 stat, +2 u32 id, +6
value: 0x9e u8 set (7), 0x9f u16 set (8), 0xa0 u32 set (10), 0xa1 u8
delta (7), 0xa2 u16 delta (8). Stat 12 fires the level-up event too.

**Skills**

| Id | Size | Handler | Layout |
|---|---|---|---|
| 0x21 skill level | 12 | `0x45dcd0` (builder `FUN_0053c4a0`) | +1 u8 type, +2 u8 **(?)**, +3 u32 id, +7 u16 skill, +9 u8 base level, +10 u8 bonus level, +11 a byte the builder never writes. The client hands `FUN_00647280` (unit, skill, +9, +2) and reads neither +10 nor +11 (verified `s2c_decoders.py`; d2d: `s2c::skill_level`) |
| 0x22 item skill | 12 | `0x45ddb0` (`FUN_0053c520`) | +1 type, +3 u32 id, +7 u16 skill, +9 u8 count (the client reads one byte, `0045ddfb`; the builder stores the low byte of its third word), +2 and +10 have no store in the builder's decompile (bugs.md #103), +11 u8 flag (≠ 0: ignored; the builder sets 1 when the unit is found in the client's game and `FUN_00639df0(unit, 7)` is nonzero, else 0; what that call tests is not traced) |
| 0x23 set skill | 13 | `0x45de10` (`FUN_0053c590`) | +1 type, +2 u32 id, +6 u8 hand (0 right, 1 left), +7 u16 skill, +9 u32 item id (−1 none: a scroll / book's skill otherwise). The client finds the player by +2 alone (EDX 0), then +6 set: `FUN_00643bc0`, else `FUN_00643c50` (verified `s2c_decoders.py`; d2d: `s2c::set_skill`) |
| 0x94 skill list | var | `0x45dd60` (`FUN_0053c5d0`) | +1 u8 count, +2 u32 id, then count × `{u16 skill, u8 level}` |
| 0x7b hotkey | 8 | `0x45e8d0` | +1 u8 slot, +2 u16 skill (\| 0x8000 left), +4 u32 item id |

### States (auras, curses, shrines, buffs)

- **0xa7 delayed state** (7): +1 type, +2 u32 id, +6 u8 state
  (`FUN_004d9b20` / `FUN_004d9e60`).
- **0xa8 set state** (var; `0x45ee20`): +1 type, +2 u32 id, +6 u8
  length, +7 u8 state (States.txt), from +8 a stat list: 9 bits stat id
  until 0x1ff; if ItemStatCost +9 (param bits) ≠ 0 that many param bits;
  the value is ItemStatCost +8 bits (signed when under 32 bits and +4 &
  `DAT_006ce26c`). ItemStatCost rows 0x144 bytes at data +0xbcc. Applied
  by `FUN_004d9d70(state, stat, value, param)`. These are **send bits**
  (+8 / +9), not the save bits items use.
- **0xa9 end state** (7): +1 type, +2 u32 id, +6 u8 state
  (`FUN_004d9f40` / `FUN_004d9c30`).
- **0xaa add unit's states** (var; `0x45efa0`): +1 type, +2 u32 id, +6
  u8 length; bits from +7: 8 bits state (0xff ends), 1 bit has stats,
  then a stat list as in 0xa8. Sent with a unit as it comes into view.
  A capture: `aa 00 61 00 00 00 0c 69 59 f9 ff 1f` = player 0x61, state
  105 (alignment) with stat 172 (alignment) 2, then 0xff. d2d keeps every
  unit's states from 0xa8 / 0xa9 / 0xaa (`NetGame::Unit::states`, stat
  lists stepped over by ItemStatCost Send Bits / Send Param Bits) and draws
  them on the host's monsters and players.
- **0x57 monster enchants** (14; `0x45e400`, type 1 only): +1 u32 id, +5
  u8 type, +6 u16, +8 u16, +0xa u8, +0xc u16 **(?)** field names.

### Items

Both item packets carry the item as a bitstream, parsed by the same
function that reads saves (`FUN_0062e430(unit, bits, len, is_save = 0,
sockets = 0, version 0x60, &err)`; full items `FUN_0062cbe0`, compact
`FUN_0062a970`). The server encodes with `FUN_006313e0` →
`FUN_006312b0(item, buf, is_save, with_sockets, header_only)` (full
`FUN_0062fff0`, compact `FUN_0062af80`).

**0x9c item in the world** (var; `0x45eb10`, builder `FUN_0053eae0`)

| Off | Size | Field |
|---|---|---|
| +1 | u8 | action (0..4, 0xa..0x10, 0x12; else error 0xf6d) |
| +2 | u8 | total length (< 0xfd) |
| +3 | u8 | category (`FUN_00623d60`: ItemsTxt +0x115 via `ITEM_GetItemsTxt_bComponent`, or 6 for a dual-wielded off-hand weapon — oracle: `tools/emu/units_small.py check_item_component`, callees mocked; d2d's `scmd::item_in_world` takes it from its caller) |
| +4 | u32 | item unit id |
| +8 | bits | the item |

**0x9d item owned by a unit** (var; `0x45ec70`, builder `FUN_0053cef0`):
as 0x9c, then +8 u8 owner type, +9 u32 owner id (type 6 / −1: none),
the item from +13. Actions 5..9, 0x11, 0x13..0x17 (else error 0xfb7).

| 0x9c action | Handler | What |
|---|---|---|
| 0x00 | `4c25b0` | new on the ground at x, y (header mode 3; mode 5 plays the drop) |
| 0x01 | `4c2650` | ground → cursor (pick up) |
| 0x02 | `4c26f0` | dropped to the ground (clears the cursor) |
| 0x03 | `4c2810` | a ground item comes into view |
| 0x04 | `4c2ad0` | into a grid at x, y, page (`FUN_0063bcf0`) |
| 0x0a | `4c3b30` | re-parsed into the existing item (an update) |
| 0x0b / 0x0c | `4c3c00` | into / out of a store's stock (the store must be open) |
| 0x0d | `4c40d0` | swapped inside a grid (with the cursor's) |
| 0x0e / 0x0f / 0x10 | `4c4130` / `4c42a0` / `4c45c0` | into / out of / swapped in the belt |
| 0x12 | `4c20b0` | onto the cursor |

| 0x9d action | Handler | What |
|---|---|---|
| 0x05 | `4c2c80` | out of a grid |
| 0x06 | `4c2e90` | equipped in the slot of header +0x11 (slots 0xb / 0xc: the switch) |
| 0x07 | `4c3070` | swapped hands (4 / 0xb ↔ 5 / 0xc) |
| 0x08 | `4c3380` | unequipped |
| 0x09 | `4c3920` | swapped on the body |
| 0x11 | `4c4740` | unequipped into the grid at x, y |
| 0x13 | `4c4990` | into the owner's grid; owner an item: socketed **(?)** |
| 0x14 / 0x15 / 0x16 | `4c4aa0` / `4c4c70` / `4c2340` | placed by the header's mode (grid, body, belt, cursor); 0x16 recreates it with quantity 1 on the cursor **(?)** names |
| 0x17 | `4c3b00` | weapon switch |

Each has its sender on the server, ECX the client (run: `scmd_senders.py`;
d2d: `scmd::item_in_world`, `item_owned`, `item_contents`, handed the
item's bits). 0x9c, through `FUN_0053eae0`: `FUN_0053ec00` 0, `FUN_0053ec20`
1 (it zeroes the item's place first), `FUN_0053ec90` 2, `FUN_0053ecf0` 3,
`FUN_0053ed50` 4, `FUN_0053edb0` 0xa, `FUN_0053ee10` 0xd, `FUN_0053ee70` 0xe,
`FUN_0053eed0` 0xf, `FUN_0053eef0` 0x10, `FUN_0053ef10` 0x12, and
`FUN_0053ef30` by its code: 0x38 sends 0xb (header only for an unidentified
item of quality 4 to 9), 0x39 sends 0xc (with data byte +0x47 written as
the page +0x45, put back after), any other nothing. The seven with EDX a
player stop the game when ECX isn't that player's client. 0x9d, through
`FUN_0053cef0`: `FUN_0053d090` 6, `FUN_0053d0b0` 7, `FUN_0053d0d0` 8,
`FUN_0053d0f0` 9, `FUN_0053d110` 0x17, `FUN_0053d2c0` 0x11, `FUN_0053d350`
0x14, `FUN_0053d420` 0x15, `FUN_0053d4b0` 0x16. Both add their flags to the
item's for the writing, then call `FUN_0053ea50`: an item with ItemsTxt
hasinv and an inventory sends each item in it as 0x9d / 0x13, flag 8 added,
unless the flags have 0x20.

Where things are: ground 0x9c / 0, 2, 3; inventory, stash, cube 0x9c / 4
(page in the header); belt 0x9c / 0xe..0x10; body 0x9d / 6..9, 0x11;
cursor 0x9c / 1, 0x12, 0x9d / 0x16; store stock 0x9c / 0xb, 0xc; gold on
the ground an item of type 4 (compact) with the amount in stat 14;
socketed items 0x9d / 0x13 with the parent item as owner. Header modes:
0 stored, 1 equipped, 2 belt, 3 ground, 4 cursor, 5 dropping.

**The item bitstream on the wire**, next to the .d2s one (d2s_items.hpp):

| | .d2s | Network |
|---|---|---|
| JM marker | 16 bits | none |
| Flags | 32 bits | 32 bits: 0x80000 cleared, 0x800000 set; compact 0x200000 when ItemsTxt +0x143; unidentified (0x10 clear): socketed 0x800 cleared |
| Version, mode | 10, 3 bits | the same (version 0x60) |
| Position | slot 4, x 4, y 4, page 3 | the same, except modes 3 / 5 (ground): x 16, y 16 **in place of all four** (no slot; live 2026-10-04) |
| Code | 32 (compact: 32; ear: class 3, level 7, 7-bit name) | the same |
| Uid / seed | 32 | none |
| Quality fields | all | rare / crafted names only when identified; charm / normal fields gated likewise |
| bit_after, realm data | present | none |
| Stat lists | always | **none when unidentified**; else base, set lists (5-bit mask), runeword |
| Stat widths | ItemStatCost save bits (+0x19), save add (+0x1c), save param (+0x24) | the same: **save bits, not send bits** |
| Sockets' items | inline, byte-aligned | separate 0x9d / 0x13 packets |
| Header-only (flag 0x2000000) | — | stops after the code |
| Compact (flag 0x200000) | code, 3 bits, realm bit | code, then gold's amount (1 bit: 32 or 12) when gold, a quest item's difficulty bits; **no socket count** (`FUN_0062a970`) |

Checked on 1139 captured 0x9c / 0x9d packets (2026-10-04): every one
parses to within 8 bits of its end (d2s_items.hpp `parse_net_item`).

Full item order after the code: 3 filled sockets, 7 ilvl, 4 quality, 1
(+3) gfx, 1 (+11) class affix, the quality fields (low / superior 3;
magic 11 + 11; set 12; unique 12; rare / crafted 8 + 8 and 6 × (1 + 11)),
16 runeword (flag 0x4000000), personalized 7-bit name (0x1000000),
defense (armour, stat 31), max / current durability (stats 73 / 72),
gold amount (1, then 12 or 32), quantity 9 (stackable), sockets (stat
194, flag 0x800), then the stat lists (9-bit id … 0x1ff; stats 17/18,
48/49, 50/51, 52/53, 54/55/56, 57/58/59 carry their partners without
ids).

**Other item packets**

- **0x3e item stat** (var; `0x45e130` → `4c1f30`): +1 u8 length, bits
  from +2: item id (1 bit, then 1 bit ? 32 : 16, else 8), 1 bit set, 9
  bits stat, value (the same width rule), param (1 bit ? 16 : 8). Stat
  0xcc (charged skill) → `FUN_004c1e40`; quantity (0x46) > 0 clears
  item flags 4, 0x4000.
- **0x3f stackable used** (8; `4c4620`; built by `53d220`): +1 u8 cursor
  code (FUN_0062bb20: Books.txt SpellIcon for a scroll / tome, else
  ItemsTxt +0x134 spellicon; codes 0 and 2, list `DAT_00727a40`, close a
  panel first), +2 u32 item id, +6 u16 skill (the book's; 0xffff with code
  0xff clears flag 4 and the cursor). Otherwise FUN_00468010(item, code):
  cursor state 6, `buysell.dc6` frame = code; identify is 0.
- **0x40 item flags** (13; `4c2020`): +1 u32 item id, +5 u32 mask, +9
  u32 on / off (`FUN_006280d0`).
- **0x42 clear cursor** (6; `4c2050`): +1 type, +2 u32 id; the own
  player's cursor item goes.
- **0x2a NPC transaction** (15; `4b6390`, copied to `0x7c0d87`): +2 u8
  result (0 bought, 1 sold (refreshes the store, `FUN_004b9a00`), 5
  `FUN_004939b0`, 7..0x10 errors), +7 u32 item id; +1, +3, +11 not read
  by the client (community: type, gold **(?)**).

### Quests

- **0x28 quest info** (103; `0x45d370` → `FUN_004b6dd0`; builder
  `FUN_0053d670`): +1 u8 unit type, +2 u32 unit id, +6 u8, +7 96 bytes.
  Type 6: the 96 bytes become the player's quest state (`DAT_007c0d43`,
  `FUN_0065c4d0(…, 0x60, 0)`); otherwise the NPC is looked up and the
  quest log opens.
- **0x29 game quest info** (97): 96 bytes at +1 → `DAT_007c0d47` (the
  game's quest words; the log's "done in this game" bits 13 / 15).
  d2d: `NetGame::game_quests` → the View's `game_quests` in a joined game.
- **0x53 the act's day** (10; `0x45e300` → `FUN_0061c240`): +1 u32 phase,
  +5 u32 time, +9 u8 eclipse. The Tainted Sun sends `{5, 0, 1}` dark,
  `{2, 0, 0}` sunrise. d2d: `NetGame::sky` → `Day::set`.
- **0x52 player quest info** (42): the whole packet, id included, →
  `DAT_007bf355` (a jump to `FUN_004a40d0`), then the log refresh
  `FUN_004a3220`. Byte k + 1 is the log state of row k of the log's table
  (0x723f30, 41 rows of 16 bytes: +8 the quest record id, 37 none; +0xc
  the row, which is the quest word). So 41 log states by quest word.
  d2d: `NetGame::quest_log` → the View's `quest_log` in a joined game.

### NPCs, UI, waypoints, portals

- **0x27 NPC info** (40; `0x45e0a0` → `FUN_004a1600`): +1 u8 mode (1 /
  2), +2 u32 unit id. Mode 1 is the NPC's quest lines for this player
  (the host's records' +0xa0 build them with `FUN_00543790` →
  `FUN_006612f0(list, message, kind)`, kind 1 sent as 0): +6 u8 count
  (< 8), then from +8 four bytes a line, u8 kind (0 greets as the menu
  opens, 2 a topic under Talk) and u16 message at +10; the client keeps
  the list (`FUN_00661510`, sorted by `FUN_006616e0`). A lone line of
  kind 3 is a number over the NPC (`FUN_00661110`), not quest lines.
  d2d: `NetGame::npc_quests` → `ClientSession::net_quests` / `take_npc_quest`. The server's `FUN_005456a0` (the
  Moldy Tome's message 127) sends mode 2, the object's unit id, +8 byte
  0, +10 u16 the message; the client's mode 2 (+8 not 3) keeps the id
  (0x7bf206) and opens the speech box (`FUN_004a1320`, 0x145 wide at
  y 12; message 0x7f flags 0x7bf230). d2d: `ev::Speech`.
- **0x8a NPC interaction** (6; `FUN_004b3380`): +1 type, +2 u32 id. The
  host's NPC think sends it (`LAB_00544660`) when one of the act's quests
  (+0xec) has something for the player: the client puts overlay 0x48
  (`npcalert`, the "!") on the NPC as a kind-3 loop (`FUN_00470390`,
  `FUN_00470c30`; LoopWaitTime is unused). d2d:
  `NetGame::npc_alerts` → an independent balloon start at the packet's
  arrival, AnimRate 9 at 25 ticks/s; it stays until an NPC's talk
  opens (0x28 of another unit than ours: `FUN_004b6dd0` -> `FUN_004b2390`,
  quests.md "The balloon over an NPC").
  In full (asm 0x4b3380..0x4b346c):
  - class 0x216 (act5pow, the Act 5 prisoners) gets no "!": a sound on it
    (`FUN_004b9a00`, the sound player, EDX the unit): 0x11fb
    (wussie_cheer_1) when `FUN_004ae130` (a monster's data +0x14 → +0x3c)
    isn't -1, else 0x11ff (wussie_help_me);
  - any other unit but the one being talked to (`DAT_007c0d29` on,
    `DAT_007c0d25` its id) gets the "!" (`FUN_00470390`, ECX the unit,
    EDX 0x48, kind 3);
  - then class 0x14b (act2guard2, the palace guard), with no talk open
    (`FUN_004b1620`), the client's quest record `DAT_007c0d43` there and
    quest 12 (the Arcane Sanctuary) bits 8 and 1 both clear
    (`FUN_0065c310`): the client's objects (hash 0x7a6270,
    `FUN_004649d0` → `FUN_00463c90`) are searched for class 0x13e (318,
    the eunuch harem blocker `ss`) in mode 2 (`LAB_004b3360` sets
    `DAT_007c0dda`); none found, sound 0xf8f (3983 guard_halt) on the
    guard. d2d keeps each host object's mode (0x51 +0xc, then 0x0e:
    `NetGame::Unit::object_mode`) and asks `NetGame::object_in_mode`
    (`test_harem_blocker_mode`).
- **0x58 open UI** (7; `0x45e490`): +1 u32 unit id, +5 u8 UI (0 open;
  1 / 4 / 5 / 6 / 7 close variants) **(?)** which is which.
- **0x77 button action** (2; `FUN_004b8cf0`): +1 u8 action on the trade
  state `DAT_007c0e7c` (0 none, 1 we asked, 2 asked of us, 3 open, 5 they
  accepted, 7 close wait: we sent the close request C->S 0x4f 2 and no reply
  has come, see below): 0 our request is out, 1 someone asks us, 2 close,
  5 they accepted, 6 the window opens / an offer changed (accepts off),
  0xc cancelled, 0xd done; 9..0x15 other windows **(?)**.
- **The trade close wait** (`FUN_004b9180`, 0x4b9180..0x4b91e1; called at 0x455d64 and by the
  action throttle `FUN_00486d10` at 0x486d23). Three places send C->S 0x4f with 2 (close)
  and arm the close wait (0x4b8ab0, 0x4b8bc5, and `FUN_004b8cb0`, a whole function,
  0x4b8cb0..0x4b8ce5, not just its GetTickCount call at 0x4b8cdb): `FUN_004b8cb0` always
  sends C->S 0x4f 2 0 0, then, only while the trade state `DAT_007c0e7c` isn't already 7,
  sets a byte `DAT_007c0e74` = 1 (unread before this: decompiled as `gbTradeResetFlag`,
  no caller of it was traced), the tick `DAT_007c0e70` = `GetTickCount`, and the state = 7.
  Already-7 is a no-op past the send: state, tick and the reset flag are left alone, so a
  second close while waiting doesn't restart the 30 s timer. Run for real
  (`tools/emu/trade_close.py`). The 0x77 handler
  (the code at 0x4b8cf0, not a function entry in `game-functions.tsv`) sets the state back to 0 for two of its actions (0x4b8d13, 0x4b8d24;
  which ones was not read). `FUN_004b9180` returns 0 for any other state and 1
  for state 7. In state 7 with a tick other than -1 it waits for `tick + 30000` (unsigned,
  see bugs.md #109) to pass; if no reply came by then it closes the item panel
  (`FUN_0048a6a0`), clears the state, calls `FUN_004b8940` and runs the client's leave
  sequence (C->S 0x69 `FUN_00477ee0`, then `FUN_0044b880`(0), `FUN_0044c860`(1),
  `FUN_0044d520`; net-join.md "The client's leave flags"). So a host that does not answer a
  trade close drops the client out of the game after 30 s; until then the throttle refuses
  actions (`FUN_00486d10` returns 0 and calls `FUN_004b90b0` whenever `FUN_004b9180` is
  non-zero and the game type, `FUN_0044db30`, is neither 0 nor 1; those two types return 1 at once). d2d: not ported.
  `FUN_004b9070` (called at `0x489641`, from the release handler `FUN_00489580` while
  `0x7bcbf0` is 0xb, when the point test at `0x489624` (EAX x, EDX y) answers and `0x7bce18` and `0x7bce20` are set) sends C->S 0x4f 4 (`FUN_00478600`, CL 0x4f, EDX 4,
  the words at `0x7c0e6a` then `0x7c0e68` as its stack arguments), sets the state to 7 and
  the tick to −1: it waits for the answer with no 30 s limit.
- **0x78 trade with** (21; `FUN_004b9010`): +1 char[16] name, +0x11 u32
  player id. Sent as the window opens.
- **0x79 trade gold** (6; `FUN_004b90d0`): +1 u8 (1 ours, 0 theirs), +2 u32.
- **A trade, live 2026-10-05** (d2d's Tux and a game.exe client): their
  click on us → 0x77 1; our C->S 0x4f 3 → 0x77 6, 0x78, 0x79; their item
  into the offer → 0x9c action 4 into page 2, 0x77 6, 0x79; ours goes in
  with C->S 0x18 buffer 2 (no echo); they accept → 0x77 5; our 0x4f 4 →
  0x77 0xd and what we got as 0x9c action 4 into our bags. Our 0x4f 2 →
  0x77 0xc and **all** our bags', stash's and belt's items again (0x9c 4 /
  0xe, new ids). Our request is C->S 0x13 type 0 on them → 0x77 0.
  Gold: our C->S 0x4f 8 (high, low) → 0x79 1 echoes it; done, our gold
  comes as 0x1e stat 14 (live: 100 gold, 32047 → 31947). Trades only in town.
  The hand-over (`FUN_00567c70` → `FUN_005670e0`, giver then taker): each
  offered item goes to the taker as a new item through `FUN_00560200`
  (0x9c action 4 into the bags), then each of the giver's page-1 and
  page-2 items goes out as 0x9d action 5 with header flag 0x20
  (`FUN_0053d010` → `FUN_0053cef0`; `FUN_006287b0(&flags, 0x20, 1)`),
  which the client's `FUN_004c2c80` frees; without 0x20 an action 5
  item goes onto the cursor. d2d: `client::own_item_heard`.
- **0x62** (7; `LAB_004b5320`): +1 u8 type (1 an NPC: its unit flag
  +0xc4 |= 2 and the NPC window shut, town-npcs.md "Gone"; 2, 4, 6 call
  0x456300, not traced), +2 u32 unit id.
- **0x63 waypoints** (21; `0x45e670`): +1 u32 waypoint object id, +5 the
  known waypoints' bits (`FUN_00661030`).
- **0x4e / 0x4f / 0x50 hirelings**: 0x4e (7) +1 u16 name id, +3 u32
  seed (one offer); 0x4f (1) clears the list; 0x50 (15, "quest
  special", `FUN_004b9210`) switch on the u16 at +1: 2 drops a hire
  offer, 4 the Cairn Stones' order (quests-act1.md).
- **0x81 assign merc** (20; `FUN_00478bb0`): +1 u8, +2 u16 MonStats row,
  +4 u32 owner id, +8 u32 merc id, +0xc u32, +0x10 u32. Live (2026-10-04):
  `81 07 52 01 0d 00 00 00 41 00 00 00 ...` for Tux (id 0x0d) and his
  act2hire (0x41, its 0xac class 338).
- **0x60 town portal state** (7; `FUN_004bdf30`): +1 u8 state, +2 u8
  area, +3 u32 unit id.
- **0x82 portal owner** (29): +1 u32 owner id, +5 char[16] name, +0x15
  u32 local portal id, +0x19 u32 remote portal id. Live: sent as the
  portal opens and again on arriving through it, the two ids swapped:
  "local" is the end in the receiver's area. 0x13 on it (type 2) warps the
  player there (0x15); d2d sends that once the host has us beside it.

### Sounds, text

- **0x2c unit sound** (8; `0x45e110` → `FUN_004cbde0`): +1 type, +2 u32
  id, +6 u16 sound (ids 10..0x12, 0x54..0x5d special-cased). Only the
  sounds the server decides (quest speech, NPC greetings **(?)**); a
  unit's mode sounds are the client's own.
- **0x26 chat / overhead** (var; → `FUN_0049f490`; builder
  `FUN_0053c750`): +1 u8 type, +2 u8 language, +3 u8 unit type, +4 u32
  unit id, +8 u8 colour **(?)**, +9 u8 **(?)**, +10 name (≤ 16, NUL),
  then the message (NUL). Types: 1 to all, 2 a whisper, 4, 5 overhead
  on the unit (`FUN_0049f410`; a shrine's message comes as its string
  id in decimal, "3684" ShrMsg1), 6, 7. Type 1's line is the name in
  gold (`FUN_004521c0` puts colour code 4 before it), then 0xfd0 ": "
  and the message in colour +8; type 2's is name + 0xe46 " whispers: "
  + message, all green (2). A player's chat (C→S 0x15,
  `54a5d0`) goes out as type 1 (2 with a target), +3 unit type 2, +4
  id 0, +9 the sender's level (stat 0xc), their name.
- **The chat lines** (`FUN_0049e3a0` adds, `FUN_0049dc40` draws):
  wrapped to the screen's width − 70, at most 6 lines a message, each
  message 10 s (GetTickCount + 10000); past 18 lines the oldest message
  goes. FontInGameChat (0xd), x 15 (W/2 + 15 when `FUN_0045ae90` is 2,
  taken as a left panel open **(?)**), baselines 20 + 15 a line (0x5f
  when `FUN_004538d0` **(?)**), each on a dark box (`FUN_0046efd0`: x − 5,
  baseline − 14, the width + 10, 16 high, colour 0, mode 1).
  `FUN_0049e3a0` (ECX text, EDX kind byte): a 0x26-byte node from
  `FUN_0040b380` (line 0xd46): six line pointers at +0, a u16 line count
  (at most 6) at +0x18, the kind at +0x1a, the expiry at +0x1e, next at
  +0x22. The queue head is `DAT_007bf1e4`, its count a u16 at
  `DAT_007bf1e8`; a head chain of a different length than count - 1 is a
  fatal error (`FUN_00681e09(-1)`). Lines past six are freed; one line of
  kind 4 also goes to the ignore list's vtable slot +0x18. When the queue's
  lines total more than 18 one head is dropped (once, not repeatedly) and
  the count goes back. `tools/emu/ui_client_helpers.py` runs it for 113
  cases with the allocator, free, line wrapper, font, draw and refresh
  callees, GetTickCount and the fatal report hooked (the wrapper returns a
  scripted line list); the ignore list's own work, wrapping and d2d are not
  checked.
- **The chat edit box** (`FUN_0047b720`, `.\UI\chat.cpp`; UI flag 5 is
  the box open, `FUN_00455f20(5, 1)` shuts it while `DAT_007a0620` **(?)**):
  FontInGameChat (0xd); a dark box (`FUN_0046efd0` colour 0, mode 1) at
  x 0x7f, y H − 0x67, W − 0xff wide, 0x2f high; the text (`FUN_00526790`)
  wrapped to W − 0x109 (`FUN_00502970`), white, at x 0x83 on baselines
  H − 0x58 + 15 a line, only the first 3 lines drawn. The caret
  (`FUN_0047b450`) is string 0xd4c "_" (strMenuMain15) after the last line
  drawn, on 500 ms, off 100 (0x713000 / 0x713004, GetTickCount). The IME
  states (0x7bb5e0 / e1 / f0) draw a candidate list instead, not ported.
  `FUN_00502970` (`.\Src\D2WinFont.cpp`, 708 bytes, `RET 4`): ECX the
  text, EDX the line count, stack the pixel width. `FUN_00501730` sums
  glyph widths (record byte +3). A line feed adds none. `0xff`, `c`,
  then `0`..`6` add none while three count slots remain (EBX starts at
  3). The whole string is one line when its width is at most the limit.
  Otherwise each line is the longest prefix that fits, walked back while
  `FUN_00526d30` returns 0. Language ids other than 6, 8 and 9
  (`FUN_00525150`; 7 stays on this path): return 0 when the unit at the
  index is `_isspace` (`00687006`, `DAT_0096dfe4` is 0, ctype bit 8, so
  9..13 and 32), and 1 when the previous unit is. The space stays on the
  line. Ids 6, 8 and 9 read only that 16-bit unit: return 0 for 0x2026,
  0x3001, 0x3002, 0xff01, 0xff0c, 0xff0e, 0xff1f, 0xff61, 0xff64, for
  0x30..0x39, 0x41..0x5a, 0x61..0x7a, and for 0xff10..0xff19,
  0xff21..0xff3a, 0xff41..0xff5a, and 1 for any other unit. `FUN_005028e0`
  flag 1 drops one leading space. No break in the prefix: cut on the last
  glyph that fits, one glyph if it is over. A line that ends on the last
  unit (the index walks to the length) is followed by an empty line; a
  remainder that fits, including the early whole-string return, is not.
  d2d's box does this over the text's 16-bit units (tbl `text_units.hpp`)
  with the install's language id, the code points above 255 included. The shrink at `0x502b60` repeats that search
  when the saved width is still over the limit; the first search stores
  a width that already fits before the walk back, so that path is not
  taken.
- **0x5a event message** (40; `FUN_0049eb10`; builder `FUN_0053c850`):
  +1 u8 event, +2 u8 the line's colour (4 gold for a join), +3 u32
  argument, +7 u8, +8 char[16] name, +0x18 char[16] second name. A
  chat line (`FUN_0049e3a0`) by event, the strings by id:

  | Event | Line |
  |---|---|
  | 0 / 1 | name + 0xe37 " dropped due to timeout." / 0xe38 "... errors." |
  | 2 / 3 | 0xe39 "%s joined our world..." / 0xe3a "%s left ..." (0xe3b / 0xe3c "%s(%s)" with the second name); a join of our own name isn't shown |
  | 4 / 5 / 0xd | name + 0xe3d " is not in the game." / 0xe3e " is not logged in." / 0xe44 " is not listening to you." |
  | 6 | a death, by +7: 0 a player (name + 0xe40 " was slain by " + second name), 1 a monster (0xe3f + MonStats NameStr of +3; a SuperUnique's name, row u16 +0x18, with 0xe40), 2 an object (Objects.txt row +3, `FUN_00640e90`, with 0xe3f: 0xb 0xc98 "an Exploding Barrel", any other the row's +0x40, its Name key's string, `LAB_0049f170`); else name + 0xe41 " was slain." |
  | 7 | party news (`FUN_0049e8f0`), the player of +3, by +7 1..11: 0x277a / 0x277b "%s permits you to loot his / her corpse.", 0xfba..0xfbe and 0xfc0 name + " has expressed hostility ..." / " is no longer hostile ..." / " invites you to ally ..." / " has cancelled the party invite." / " has joined your party ..." / " has left your party.", 8 0xfbf "You are now allied with " + name, 0x277c / 0x277d "%s no longer allows ..." |
  | 8 / 9 / 0xa | name + 0xfcc " is busy" / 0xfcf "You must wait ... to trade ..." / name + 0x1026 " has items in his box." (no name: 0x1027) |
  | 0xb / 0xf / 0x10..0x12 | 0x69b formatted with an empty string (1.14d English: 33 spaces) / realm going down 0xe43 / 0x2a38 hostility timeout / 0x2afc SOJs sold / 0x2afd Diablo Walks the Earth; 0x12 then sets the act's day to phase 5, time 0, eclipse (`FUN_0061c240`), quakes (`FUN_00476a80`, ECX 6, EDX 4000, stack 10000, 4000) and plays Sounds.txt 0x1220 (`FUN_004b9a00`, no unit), 0x49f319..0x49f360 |

### Players and party

- **0x5b player joins** (var; `0x45e4e0`, builder `FUN_0053c940`): +1
  u16 length, +3 u32 id, +7 u8 class, +8 char[16] name, +0x18 u16 level,
  +0x1a u16 party (0xffff none), +0x1c, +0x1e u16 0, +0x20 u16 **(?)**,
  +0x22 two NUL strings (account / realm **(?)**). `FUN_0047a6f0`
  (`0x45e525`): the roster record, a new one at the list's head, then the
  regroup (party.md "The party groups").
- **0x5c player leaves** (5): +1 u32 id. `0x45e530` -> `0x47a8b0` (not in
  Ghidra's function list; only jumps reach it): the roster record out, then
  the regroup.
- **0x65** (7): +1 u32 id, +5 i16 (kills, roster +0x18). `0x45e6b0` ->
  `0x479b10`: the record by id (none: dropped), the word sign-extended into
  +0x18, then the regroup. d2d keeps it (`NetGame::Unit::sort_key`); the
  roster sorts by it when bit 1 of 0x01's flags is set (party.md).
- **0x75 party roster** (13; `FUN_0047a850`): +1 u32 id, +5 u16 party,
  +7 u16 level, +9, +11 u16 **(?)**.
- **0x7f party member** (10): +1 u8 is player, +2 u16 life %, +4 u32 id,
  +8 u16 area. Handler `0x45e990` (table row at `0x711ac4`: handler,
  size 0xa): +1 nonzero calls `FUN_0047a0d0(id, life, area)`; +1 zero
  calls `FUN_00479010(id, life, area)`, which sets the pet list node's
  +0x1c to the life and +0x10 to the area, and for a PetType 7 node (the
  merc) whose unit is known sets its life (stat 6) to max life x life /
  100. So the sender (`FUN_0053cdf0`, +1 0 for a non-player) feeds the
  portraits' pet life: icon type 1 calls `FUN_00493a00` with ECX the
  pet's id and its PetType row as the flag (0x493e43..0x493e4d); a
  nonzero flag reads +0x1c through `FUN_00479080` (0 would read the party
  roster's `+0x14`, `FUN_0047a150`). 0 draws no bar, over 99 a full one.
  d2d: `NetGame::Pet::life` for every row.
- **0x8b relationship** (6): +1 u32 id, +5 u8 (roster +0x30).
- **0x8c player relation** (11): +1 u32 id, +5 u32 id, +9 u16 flags. One
  sender is `FUN_0053de20` (ECX unused, EDX the first id, stack the
  second id and the u16, `ret 8`): builds `{0x8c, id1, id2, flags}` and
  passes it to `FUN_005538d0` (UNIT/PlayerList.cpp). Its caller
  `FUN_0055b4c0(param_1, player, record)` (ECX `param_1`, passed through
  unused; EDX `player`; stack `record`; `ret 4`) resolves `player`'s data
  (`FUN_006221a0`, fatal on a bad `player`) and does nothing when `player`
  and `record` are the same pointer. Otherwise it looks up the relation
  list at `player`'s data `+0x38` for the node whose id (`+0`) is
  `record`'s id (`+0xc`, or -1 when `record` is null); a match's word
  (`+4`) sends `FUN_0053de20(param_1, player's own id (`+0xc`), that key,
  that word)` — `{0x8c, player's id, record's id (or -1), the node's
  word}`. No match, no send. One branch on `player`'s own nullness is
  unreachable (`FUN_006221a0` already faults on that). Not traced:
  `FUN_0055b4c0`'s own callers, `param_1`, or what the id/word pair mean
  (friend, ignore, hostile).
- **0x8d assign party** (7): +1 u32 id, +5 u16 party (roster +0x22;
  `0x45ea90` -> `0x47a330` (likewise): a known record regroups).
- **Party portraits** (`FUN_00494020`): the other players in our party
  (`FUN_00493b50`), then the merc (`FUN_00493ce0`) and pets by PetType.txt
  row (icontype 1 `FUN_00493e10`, 2 `FUN_00493eb0` with the count in Font6
  at (x + 8, baseline 0x37), 3 `FUN_00493f80`; the icon `hireables\<micon>`
  of the unit's MonStats class, else baseicon, `FUN_00493240`; the name the
  PetType name or the merc's), left to right from x 15, 0x38 apart: the class's `Hireables\<Class>Icon`
  (by d2s class; `FUN_00492c20` loads them) with its bottom at y 0x3c, a
  life bar over it (`FUN_00493a00`: x .. x + 0x2e, y 0xe .. 0x13, life %
  of it in (0, 0x80, 0), (0xc0, 0xc0, 0) under 50 %, red under 25 %, the
  rest black, mode 5), and the name in Font6 cut to 0x42 px, centred on
  x + 0x16, baseline y 0x48 and 0x52 by turns (`FUN_00492fa0`). Hidden
  while `FUN_0045ae90` is 2 or 3, UI flags 9 / 0xb are up, or the Show
  Portraits toggle (`DAT_007beecc`, string 0xf8e) is off.
- **0x8e corpse** (10): +1 u8 add / remove, +2 u32 player id, +6 u32
  corpse id (list at roster +0x38).
- **0x76 player in proximity** (6; `FUN_0049f8c0`).
- **0x89 unique event** (2): +1 u8 (< 0x14) → a bit of `DAT_007a7458`.
- **0x8f pong** (33): zeros; the latency the correction uses.
- **0x97 weapon switch** (1): toggles `DAT_007bcc4c` (the inventory's set
  II art; [weapon-switch.md](weapon-switch.md)).

### Traced from a recorded session (2026-10-05)

The ids apps/d2proxy flagged in a real game.exe client's session (table
`0x7114d0`: handler, size):

- **0x47 / 0x48 check equipment** (11; `0x45e2a0` / `0x45e2d0` →
  `FUN_004c1bc0` / `FUN_004c1bf0`): +1 u8 unit type, +3 u32 unit id. The
  0x48 handler's copy is verified against a model (2026-12-29):
  `tools/emu/pkt48_check_equipment_handler.py` pins the eleven bytes and the
  pointer handed over. Both
  run `FUN_004c1350` on that player: each of the 11 body slots' items are
  checked against its requirements (`FUN_004c10e0`), item flag 0x4000 set
  or cleared (the red "can't use"), then the look is refreshed
  (`FUN_0046f950` / `FUN_00470610` for the own player, `FUN_004aff60` for
  another). Sent in pairs after item and stat changes. Which one the host
  sends when isn't traced.
- **0x5d quest log news** (6; `0x45e540` → `FUN_004a2cb0`): quests.md's
  Quest Log button. +1 is the quest **record** id (the host's
  `FUN_00544190` sends by record), mapped to its row / word by
  `FUN_004a1910` (Radament: record 8, word 9); no flags (or flags 0x20,
  the Den's, with +4 s16 its count) writes +3, the log state, into
  0x7bf355. d2d: `d2gs::s2c::quest_word_of_record`.
- **0x5e quests open in this game** (38; `0x45e570`): 37 bytes copied to
  `0x7c0ea4` (flag `0x7c0ecc` = 1), read by `FUN_004b92e0(_, quest)` (the
  mini panel, the quest buttons). The host (`FUN_00546270`) fills them from
  the game's quest records (game +0x10f4) in the order of the table at
  `0x731520` (24 bytes a row, `DAT_00731888` rows): each record's +9, "open
  in this game" (quests-act1.md). All 1 at a game's start.
- **0x5f portal levels visited** (5; `0x45e5d0`): +1 u32 into the own
  player's data +0x2c (`FUN_006221e0`). The host sends it from the join
  (`FUN_00539760`: `FUN_00622230`, the getter). It's a mask over the
  levels with Levels.txt `Portal` = 1 (the list `0x96c9f4` /
  `0x96c9f8`, built by `FUN_0061dd00` from the level records' +0x8c, in
  Id order: 1.14d has 16, Act 1's Town, Cold Plains, Dark Wood, Tamoe
  Highland, Courtyard 1, Jail 1, Cathedral, Catacombs 3, ...): bit i, the
  i-th of them entered (`FUN_0061ae30`). Host (`FUN_00537b50`) and client
  (`FUN_00460e70`) OR in the bit of each new room's level. Player data
  creation (`FUN_00621f90`, Units.cpp) starts it at `FUN_0061ae30(1)`, the
  Act 1 town's bit: hence 1 at a new character's join. **Nothing in 1.14d
  reads it**: every access to player data +0x2c (tools/ghidra/scripts
  FieldUses.java `14 2c 8`: 41 hits, the rest monster / item data / other
  structs; the getter `FUN_00622230` has 3 callers, all of them writers or
  the 0x5f send) writes it; it isn't saved (`FUN_00569ad0`'s writers don't
  touch it). A field kept up to date and sent, but never used: d2d can
  take 0x5f and ignore it.
- **0x7c item: end a stat list** (6; `0x45e910` → `FUN_004c51b0`): +1 u8
  unit type (4), +2 u32 item id; `FUN_004c2180` removes the item's stat
  list 0x36 (as 0x3f's clearing case does).
- **0x7e load act COFs** (5; `0x45e970`): reloads `DATA\GLOBAL\cmncof_a<act>`
  for the own player's act (`FUN_006427f0`); the payload isn't read.

- **0x11 overlay on a unit** (8; `0x45d0f0` → `FUN_00464e50`): +1 u8
  unit type, +2 u32 id, +6 u16 Overlay.txt row (under the count at data
  +0xbc0): played once on the unit (`FUN_00470390` kind 2). Rows 0x97
  `steallife` and 0x98 `stealmana` also play sound 0x18c / 0x18d
  (`FUN_004b9a00`). The 2026-10-18 logs: 1202, all on our merc's leech.
  d2d: not drawn (ponytail: a one-shot overlay on a host unit).
- **0x74 assign corpse** (10; `0x45e7b0` → `FUN_00462f60`): +1 u8 flag,
  +2 u32 player id, +6 u32 corpse id. With the flag 0 (every one of the
  49 logged) the client does nothing; set, it moves the corpse's items
  (`FUN_00462ee0`, type 3 entries) to the player and revives it as 0x8e
  does. d2d: corpses by 0x8e. The handler's copy is verified against a
  model (2026-12-29): `tools/emu/pkt_0x74_assign_corpse_copy.py` pins the
  ten bytes and the pointer handed over.
- **0x90 party member at** (13; `0x45e9c0` → `FUN_0047a100`): +1 u32
  player id, +5 u32 x, +9 u32 y (act subtiles): kept in the roster
  entry (`FUN_004792e0`, +0x28 / +0x2c) for the automap's party marks.
  About one a second per member. d2d: not kept (its automap marks the
  players it has units for).
- **0x99 skill effect on a unit** (16; `0x45de80` → `FUN_004ca200` →
  `FUN_004ca060`): 0x4c's layout (+1 type, +2 id, +6 u16 skill, +8 u8
  level, +9 target type, +0xa id, +0xe u16): the caster faces the
  target, the skill's sound (Skills +0x122) and overlay (+0x124) play,
  no mode change (verified `s2c_decoders.py`; d2d: `s2c::skill_effect` decodes it). d2d: not drawn. **(?)** All 351 logged are our Act 2
  merc's with skill 84 (Bone Spear) at level 16: the u16 may not be a
  plain skill row here.

### The table's thin handlers (read from the disassembly)

Read in the disassembly, not run. The id is the handler's slot in the
table at `0x7114d0` (12 bytes an id), and the size is the table's,
which matches the server's (`0x730ae8`) for each id here but 0x17. "Copy" means
the handler copies the packet's bytes to the stack and calls the routine
with ECX = the copy. Most of these packets' fields are described above
under their subject.

| Id | Size | Handler | What it does |
|---|---|---|---|
| 0x17 | var | `FUN_0045d260` (the unit handler; the entry's handler is the no-op `0x45c900`) | ECX the unit, EDX the packet. Does nothing for the client's own player (`FUN_00463dd0`). A null unit is fatal (line 0x841). Otherwise `FUN_00480c10(&{u8 +6 >> 1, pointer to two words}, 1)` with ECX = u8 +7, EDX = the unit. The two words are read **through** the u16s at +8 and +0xa, used as addresses (`0x45d298`..`0x45d2a7`). The server's size for 0x17 is 0 (not sent, above) |
| 0x26 | var | `FUN_0045dfc0` | Copies bytes +0..+3, the u32 at +4, and bytes +8 and +9 into a local record. Then copies the name from +10 (at most 0x10, `FUN_004135d0`) and the message after its NUL (at most 0x100), and calls `FUN_0049f490` (ECX = the record) |
| 0x2a | 15 | `FUN_0045e0d0` | copy → `FUN_004b6390` |
| 0x3f | 8 | `FUN_0045e220` | copy → `FUN_004c4620` |
| 0x4e | 7 | `FUN_0045e3d0` | copy → `FUN_004b3240`. Verified against a model (2026-12-29): `tools/emu/pkt_0x4e_hireling_copy.py` pins the seven bytes and the pointer handed over |
| 0x5a | 40 | `FUN_0045e070` | copy (`rep movsd`, 10 dwords) → `FUN_0049eb10` |
| 0x60 | 7 | `FUN_0045e610` | copy, then a fatal error (line 0xd21) when `FUN_00463de0` finds no player, then `FUN_004bdf30` |
| 0x76 | 6 | `FUN_0045e050` | copy → `FUN_0049f8c0` |
| 0x78 | 21 | `FUN_0045e810` | copy → `FUN_004b9010` |
| 0x7d | 18 | `FUN_0045e930` | copy → `FUN_004c2270` |
| 0x81 | 20 | `FUN_0045e890` | not a copy: `FUN_00478bb0(u8 +1, u16 +2, &{u32 +0xc, u32 +0x10, 0})` with ECX = u32 +8, EDX = u32 +4 (verified `s2c_decoders.py`; d2d: `s2c::merc_assign`) |
| 0x8a | 6 | `FUN_0045ea40` | copy → `FUN_004b3380` |
| 0x93 | 8 | `FUN_0045dd10` | Looks up the type 0 unit with the u32 at +1 (`FUN_00463990`, EDX 0). If found, calls `FUN_004c7990(ECX unit, EDX = +5 as a signed byte (converted only above 0x80), u8 +6, u8 +7)`. The server's only 0x93 builder, `FUN_0053c6f0`, is an orphan (stubs.md) (verified `s2c_decoders.py`; d2d: `s2c::player_event`) |
| 0x96 | 9 | `FUN_0045dc50` | Unpacks (`FUN_0045dbe0`), then acts on the client's player (`FUN_00463de0`; none: nothing). Sets stat 10 to stamina << 8 (`FUN_00627260(unit, 10, v << 8, 0)`). Then calls `FUN_004804e0` with ECX = the unit, EDX = the dword at x (x is its low word), and on the stack the dword at y, 0, (x + dx) & 0xffff, (y + dy) & 0xffff. dx and dy are signed only above 0x80, as above |
| 0x98 | 7 | `FUN_0045de50` | copy → `FUN_004b1240`: the monster with the u32 at +1 keeps the u16 at +5 (0xffff as −1) at its data +0x40. The host sends it for monster 0x210 (the Evil Hut) with the class it spawns (`FUN_0058f710`, at `0x5720f6`) |
| 0x9a | 17 | `FUN_0045dec0` | The unit of type u8 +1, id u32 +2 (`FUN_00463990`). If found, calls `FUN_004ca230(ECX unit, EDX u16 +6, u8 +0xa, u16 +0xb, u16 +0xd, u16 +0xf)` (verified `s2c_decoders.py`; d2d: `s2c::skill_sound`) |
| 0xa7 | 7 | `FUN_0045ede0` | The unit of type u8 +1, id u32 +2. If found, calls `FUN_004d9b20` then `FUN_004d9e60`, each with ECX = the unit, EDX = u8 +6 (the state). Builder `FUN_0053e260` |
| 0xa9 | 7 | `FUN_0045ef60` | the same, with `FUN_004d9f40` then `FUN_004d9c30`. Builder `FUN_0053e290` |

**The unit packet queue's growth** (`FUN_0045f610`, EAX = the unit;
only caller `FUN_0045f730`, `0x45f74d`; allocations name SCmd.cpp,
`0x6d69e4`). On first use it caches a slot size in
`DAT_007a5230`: the largest table size among the ids that have a unit
handler, plus 5. Variable ids (−1) lose the signed compare. It takes the unit's queue
record (`FUN_00464770`, unit +0xd8). With none, it allocates a zeroed 16-byte record
(line 0x1266) and stores it (`FUN_004647a0`). It allocates a zeroed
buffer of slot × (count + 5) bytes (line 0x126b), copies the old buffer
at record +0xc into it and frees the old one (line 0x126f). Then
count (+0) grows by 5 and the new buffer goes to +0xc, and it returns the
record.

### Not traced

0x12..0x14
and 0x66 (no-op handlers), 0x45 and 0x54 (no-ops), 0x47 / 0x48
relators, 0x53 darkness, 0x5d / 0x5e / 0x5f, 0x61, 0x79,
0x7c / 0x7d, 0x7e (loads `cmncof_aN.d2`), 0x91, 0x92, 0x9b,
0xa3..0xa6: handlers are known (the table), fields not.

## Client → server: layouts and d2d's commands

The client builds a packet and sends it through `FUN_00478350`, which
**drops a packet identical to the last one** sent within 200 ms (50 ms
for the skill ids 05..0a, 0c..11; 0x3a never) — a held button doesn't
flood. Raw send `FUN_0052ae50`; the server's dispatcher `FUN_0054d750`
(network.md), handlers return 0 ok, 2 bad value, 3 bad length.

### Movement and skills

| Id | Size | Layout | Server | d2d |
|---|---|---|---|---|
| 01 / 03 walk / run to x, y | 5 | u16 x, u16 y | `5497e0` / `5498d0` → `FUN_005496f0` (bounds `FUN_00548ef0`, flood 0x19 frames), `FUN_005809d0` mode 2 / 3 | `cmd::Move` (+ `cmd::Run`) |
| 02 / 04 walk / run to a unit | 9 | u32 type, u32 id | `549890` / `549920` → `FUN_00549830`, `FUN_00580a70` | **none** |
| 05 / 0c left / right skill at x, y | 5 | u16 x, u16 y | `549d00` / `549fc0` → `FUN_00549ad0`; the skill is the selected one | `cmd::UseSkill` (no unit) |
| 08 / 0f | 5 | the same, held | the same | the same |
| 06 / 0d left / right on a unit | 9 | u32 type, u32 id | `549d80` / `54a040` → `FUN_00549ba0(type, id, approach 1)` | `cmd::UseSkill{unit}` |
| 07 / 0e | 9 | the same, no approach (shift **(?)**) | approach 0 | the same |
| 09, 0a / 10, 11 | 9 | the same, held (0a / 11 held + no approach) | as 06, 07 / 0d, 0e | the same |
| 53 / 54 run / walk | 1 | — | `54c940` / `54c990` | `cmd::Run` |
| 5f where I am | 5 | u16 x, u16 y | `54cd50`: within 4 walks there; 0xf..0x2e resyncs; farther reassigns | **none** |

The skill packets carry **no skill id**: the server uses the skill last
put on that button with 0x3c. The client picks the id in `FUN_00461700`
from a flag word (bit 0 left, bit 1 right, 0x8 held, 0x20 no approach):
on a unit left 06 / 07 (0x20) / 09 (0x8) / 0a (both), right 0d / 0e /
10 / 11; at x, y left 05 / 08 (0x8), right 0c / 0f. A unit target must
be type 0, 1 or 3 unless the skill allows others; with approach a
melee-range skill runs up first (`FUN_00548a50`). The x, y forms are
refused past 0x32 subtiles on either axis from the caster (`FUN_005496f0`
→ `FUN_00548ef0`, EBX 0x32); within it the skill runs and its mana goes
even when the missile can't reach (seen live: Chain Lightning from ~34
subtiles spent 641 mana and hit nothing). The host sends a caster's own
skill to the others only (0x4c / 0x4d), not back to it.

### Interaction, NPCs, quests

| Id | Size | Layout | Server | d2d |
|---|---|---|---|---|
| 13 interact | 9 | u32 type, u32 id | `54aa90` → `FUN_00548b00`: player (corpse / trade), NPC (walk up; ≤ 6 talk, `FUN_00573020`), object (range < 0x33, `FUN_00584540`; a walking player's 0x13 is dropped), warp (case 5: `FUN_00641530` < 0x33, under 5 `FUN_005550b0` takes it, else `FUN_00548a50` walks the player toward the warp unit) | `cmd::Interact` (by `Level::npcs` index); a joined d2d sends it once the host has the player stopped within 4 subtiles (a warp: within 50) |
| 2f start NPC chat | 9 | u32 type, u32 NPC id | `54b930` → `FUN_00572e60` | `cmd::Chat{npc}` |
| 30 end NPC chat | 9 | the same | `54b9f0` → `FUN_00572f20`, first `FUN_00543d50`: every quest's "talk closed" (+0xa8, event 2) | `cmd::Chat{-1}` / `CloseTrade`; a joined d2d opens (0x2f) and shuts (0x30) every NPC talk, as game.exe's client does |
| 31 quest message heard | 9 | u32 NPC id, u32 message (+5; the client's `FUN_004786a0` zero-extends the u16) | `54ba90` → `FUN_005443b0`: the NPC by id (type 1), every record of the player's act gets +0xcc; no open chat needed | `cmd::QuestMessage`; a joined d2d sends it with the host's NPC (an object's for the Moldy Tome). The client sends it as a quest line starts (0x4b4812) and again when one playing is cut (0x4b4670 / 0x4b46d0) |
| 3d operate object | 5 | u32 object id | `54bf10` → `FUN_005845d0`: a door under the cursor (`FUN_00466de0`, each 500 ms), within 10, between ON and S3 by its doorway (objects.md "A door under the cursor") | `cmd::DoorHover`; a joined d2d sends it for the host's object (`c2s::door_hover`) |
| 3f phrase | 3 | u16 phrase (0x19..0x20) | `54c070` | none |
| 40 update quests | 1 | — | `54c0c0` → `FUN_00546040`; the client sends it as the quest log opens (0x4a4052, 0x4a40a4) | `cmd::UpdateQuests` |
| 41 resurrect | 1 | — | `54c0e0` (dead only) | `cmd::Resurrect` |
| 49 waypoint | 9 | u32 waypoint object id, u16 level (+5) | `54c5d0` → `FUN_00584f60` | `cmd::Waypoint` |
| 58 quest state | 3 | u16 quest (< 0x2a) | `54c9c0` | none |
| 4b unit update | 9 | u32 type, u32 id | `54c6d0` | none |
| 59 unit position | 17 | u32 type, u32 id, u32 x, u32 y | `54ca10` | none |

### NPC trade

| Id | Size | Layout | Server | d2d |
|---|---|---|---|---|
| 38 NPC action | 13 | u32 action (**1 trade**: a real client's, recorded through d2proxy 2026-10-05; gamble, Go East, imbue **(?)**), u32 NPC id, u32 extra | `54bca0` → `FUN_00579d60` | `OpenTrade`, `OpenHire`, `Respec`, `Caravan`, `Imbue` (a kind byte of d2d's own) |
| 32 buy | 17 | u32 NPC id, u32 item id, u32 flags (0 for a potion on page 4: recorded; 0x80000000 fill), u32 cost | `54bac0` → `FUN_00577f30` | `cmd::Buy{stock}`: **stock index, not item id** |
| 33 sell | 17 | u32 NPC id, u32 item id, u16 mode (+9), u32 cost (+0xd) | `54bb20` → `FUN_00579510` | `cmd::Sell` |
| 35 repair | 17 | the same shape | `54bb60` → `FUN_00578050` | `cmd::Repair` (−1 = all **(?)**) |
| 34 Cain identifies | 5 | u32 NPC id | `54bba0` | `cmd::Identify` |
| 36 hire | 9 | u32 NPC id, u16 merc id (+5) | `54bbd0` | `cmd::Hire{offer}`: **index, not merc id** |
| 37 gamble confirm **(?)** | 5 | u32 item id | `54bc30` | none |

### Items

| Id | Size | Layout | Server | d2d |
|---|---|---|---|---|
| 16 pick up | 13 | u32 type (4), u32 id, u32 to cursor (0: into the bags, `FUN_00563560`; else `FUN_0055cf50`). The client's sender `FUN_00480930` sets it to `FUN_004538d0(1)` (`0x480afd`): UI panel 1, the inventory, open | `54aad0` → `FUN_00548b00` case 4: the item on the ground (mode 3) and **under 5 subtiles away**, else refused (`FUN_00548a50`); the host doesn't walk the player up | `cmd::Pickup{to_cursor}` (`Loot::take_to_cursor`); a joined d2d walks there first; its answer, 0x9c action 1, puts the item in the hand |
| 17 drop the cursor's | 5 | u32 id | `54ab40` → `FUN_00563c00` | `cmd::Drop` |
| 18 cursor → grid | 17 | u32 id, u32 x, u32 y, u32 buffer (0 inventory, 2 trade, 3 cube, 4 stash; only 4 proven) | `54abb0` → `FUN_00560200` | `cmd::ToGrid`: d2d's panel 1 / 4 / 5 → 0 / 3 / 4 |
| 19 grid → cursor | 5 | u32 id | `54acd0` | `cmd::ToCursor` |
| 1a equip | 9 | u32 id, u32 body slot 1..10 (the server reads its low byte) | `54ad90` | `cmd::ToBody` |
| 1b equip, the other hand's off | 9 | u32 id, u32 body slot 4 / 5 (low byte read) | `54ae30` → `FUN_00563d20`: the other hand's item to the cursor, this one in (`FUN_0063de60` code 2) | `cmd::ToBody`; joined: `c2s::equip` (`other_off`) |
| 1c body → cursor | 3 | u16 body slot | `54aec0` | `cmd::ToCursor`: **slot, not id** |
| 1d swap cursor ↔ body | 9 | u32 id, u32 slot (low byte read) | `54af50` | `cmd::ToBody` |
| 1e swap, the other hand's to the inventory | 9 | u32 id, u32 slot 4 / 5 (low byte read) | `54b030` → `FUN_00561220`: the other hand's item to the inventory, this hand's to the cursor (`FUN_0063de60` code 7) | `cmd::ToBody`; joined: `c2s::equip` (`other_off`) |
| 1f swap cursor ↔ grid item | 17 | u32 cursor id, u32 target id, u32 x, u32 y | `54b0f0` | `cmd::ToGrid` (swap) |
| 20 use item | 13 | u32 id, u32 x, u32 y (the player's position) | `54b1e0` → `FUN_0055e170` | `cmd::UseItem` |
| 21 stack | 9 | u32 cursor id, u32 target id | `54b300` → `FUN_0055e7c0`: not onto page 2; `FUN_0062c850`, then `FUN_0055e590` merges | `cmd::ToBody` onto a hand's stack (`rules::stack_onto`), `cmd::Stack` onto a stored one (itemmode.md "The client's grid click"); joined: `c2s::stack` |
| 23 cursor → belt | 9 | u32 id, u32 belt slot | `54b3e0` | `cmd::ToBelt` |
| 24 belt → cursor | 5 | u32 id | `54b450` | `cmd::ToCursor` |
| 26 use belt | 13 | u32 item id, u32 flag, u32 (unused) | `54b560` → `FUN_00562390` | `cmd::UseBelt{slot}`: **column, not id** |
| 27 identify with a scroll | 9 | u32 scroll id, u32 item id | `54b280` | `cmd::IdentifyWith` |
| 25 / 28 / 29 / 4c / 63 | | belt swap, socket, scroll to book, transmute, auto-belt | | none |
| 2a into the cube | 9 | u32 cursor id, u32 cube id (the client's `FUN_0048ffe0`, `0x4905f2`) | `54b790` → `FUN_005628c0` | `cmd::ToCube`; joined: `c2s::to_cube` |
| 50 drop gold | 9 | u32 player id, u32 amount | `54c800` | none |

**Chat's framing** (`FUN_0052bc20`, the host's C→S sizer): 3 + message +
1 + target + 1 + 1 + n, where n is the byte after the target's NUL. A 0x15
without that byte is framed into the next packet: its first byte is read
as n and that many more go with it, so every later packet from that client
is cut wrong (seen live 2026-10-17: d2d's chat ate its next ping or move;
whisper's raw sends left a host's own client unheard until it restarted).
With the framing right, the host's 0x26 comes back to the sender too.

### Stats, skills, system

| Id | Size | Layout | Server | d2d |
|---|---|---|---|---|
| 3a stat point | 3 | u8 stat (< 16), u8 count − 1 (< 100) | `54bd10` | `cmd::StatPoint` (order matches) |
| 3b skill point | 3 | u16 Skills.txt id | `54bd90` | `cmd::SkillPoint`: **class index 0..29** |
| 3c select skill | 9 | u32 skill (bit 31: the hand, set by `FUN_004a9bd0` when `DAT_007c07fc`; left **(?)**), u32 item id (−1) | `54be70` | `cmd::SelectSkill` |
| 51 hotkey | 9 | u32 (hotkey << 16, bit 15 left, skill), u32 item id | `54c870` | none |
| 4f click button | 7 | u16 button, u16, u16 | `54c7c0` | a trade's (`FUN_004b8730`..`FUN_004b9110`): 2 decline / cancel, 3 accept the request, 4 accept (our gold high, low), 7 take it back, 8 our gold |
| 5d / 5e party | 7 / 6 | | `FUN_005a6000` | none |
| 14 / 15 overhead / chat | var | u8 type, u8 language, message\0, target\0, u8 n, n bytes | `54a290` / `54a5d0` | d2d's chat line: `c2s::chat`, type 1, the install's language, n 0 |
| 6d ping | 13 | u32 tick, u32 (`FUN_0044ce70` >> 1), u32 checksum | system | **none** (the host expects it, at most every 5 s) |

## What the client does itself

The host sends decisions, not frames. game.exe's client fills in the
rest, and a d2d client talking to it must too.

- **Its own player moves at once.** Every move or skill click goes
  through `FUN_00481030`: the unit command is started on the local unit
  first (`FUN_00480c10(…, 0)` → `FUN_00461250`: the path for a walk /
  run, `FUN_00480780` / `FUN_004804a0`; the swing for a skill), then
  sent (`FUN_00480b40`). The server never acknowledges a move; it only
  corrects: 0x96 / 0x95 / 0x18 carry its idea of the position, the
  client sends 0x5f when they differ past the tolerance, and 0x15 snaps
  it if the gap is big.
- **Other units are walked by the client.** A 0x0f / 0x10 / 0x67 / 0x68
  gives a goal (x, y or a unit), a path type and a velocity; the client
  sets the mode (`DAT_006da4d8`), the path (`FUN_00648cf0`) and walks it
  with its own pathing, frame by frame. There is no interpolation
  buffer: a correcting form re-paths from where the unit is.
  d2d plays a host monster's (or its merc's) act mode for that mode's
  animation length (`Scene::npc_anim`), then stands or walks again
  (`ClientSession::net_overlay`).
- **Animation is the client's.** Modes come as commands; the frame
  pacing, the COF / AnimData timing, where an attack's frame falls are
  local (d2d already does this from its tables). The host's hits come as
  0x0c (get-hit with life), deaths as mode commands.
- **Missiles of a cast** are made on the client from 0x4c / 0x4d (the
  skill's client functions); 0x73 is the exception **(?)**.
- **Mode sounds, overlays, light** are the client's; the server sends
  only 0x2c sounds.
- **Rooms come and go** by 0x07 / 0x08: the client builds the act's map
  from the seed (0x03, the handshake note) and adds rooms as they come
  into play; units are only sent for rooms in play. The server's side is
  `FUN_00537b50`, run as the player's room (unit +0x1b4) changes: each room
  in the new room's near list (`d2d_act5_rooms_near`) but not the old one's
  goes through `FUN_0053a8e0` (0x07 for it, then `FUN_00571f90` for each
  unit in its list, room +0x74, next +0xe8), each room only in the old
  list through `FUN_0053a9b0` (0x08). d2d: `World::view`'s monsters.
- **Monster life** is a byte (life / 128) and the client shows only
  that; exact numbers stay on the server.
- **A held button** repeats the same packet; the send throttle drops
  repeats inside 200 ms (50 for skills).
- **Only 0x6d is periodic** (at most every 5 s); 0x5f goes out only on
  drift.

Not traced **(?)**: whether the client's pathing (`FUN_00480780`,
`FUN_004804a0`) is the server's path code; the per-frame stepping of a
walking monster; how the own walk is paced against the server's frames.

## Mapping onto d2d's View

What game.exe's host sends for each part of d2d's `View` (world.hpp)
and `Event`s, and where the View can't hold it. "Client" means game.exe
works it out locally; d2d's View gets it from its own World today.

| View field / Event | From (S → C) | Gap |
|---|---|---|
| `level` | 0x03 (act, seed), 0x07 room level, 0x15 | d2d names the level; game.exe has the client find it from its rooms. The client must work out its level from its position |
| `player` (UnitState) | 0x59, 0x15, 0x18 / 0x95 / 0x96, own prediction | positions u16 subtiles, not float cells; d2d's client has no prediction |
| `running`, `dead` | own (0x53 / 0x54 state), mode commands; 0x18 revive | player death mode packet not pinned down **(?)** |
| `pmode`, `prate`, `seq*` | client, from the unit command + skill | d2d computes them on the server; a client must compute them |
| `gfx` | the items worn (0x9d / 6..9, 0x17) | d2d sends the look; game.exe sends items and the client composes |
| `merc` | 0x81, 0xac (owner bit), then monster moves | |
| `pets` | 0xac with owner, monster moves | |
| `monsters` (`Monster`) | 0xac, 0x67..0x6d, 0x0c, 0xab, 0x57, 0xa7..0xaa | **exact hit points, stats, level, curse / cry / poison timers aren't sent**: life / 128 and states only. `Monster` needs a client form (class, life byte, mods, states, command) |
| `missiles` | client (from 0x4c / 0x4d), 0x73 | the View carries missiles from the server; with game.exe's host the client must make them |
| `attack`, `attack_skill` | own | |
| `ground` | 0x9c / 0, 2, 3 (+ 0x0a remove) | the net item codec; labels and colours are the client's already |
| `fires` | objects / missiles **(?)** | not traced |
| `portals` | 0x51 (TownPortal objects), 0x60, 0x82 | d2d's View has the player's only; objects have unit ids there |
| `corpses` | 0x8e, a player unit in a dead mode | |
| `npc_states` | 0xac (NPCs are monsters) and their moves; objects 0x51 / 0x0e | **by `Level::npcs` index in d2d, by unit id in game.exe**; in a joined game each level NPC is drawn as the host's of its class nearest its spot, each host unit once (`client::pair_host_npcs`, `test_host_npcs`) |
| `boost`, `aura`, `buffs`, `curse` | 0xa8 / 0xaa / 0xa9 (states with stat lists) | the View lists skills, game.exe states: map States.txt ↔ skills; a joined d2d keeps the states the host sets on its own player (0xa8 / 0xa9, `NetGame::self_states`) and draws them |
| `gold_lost` | stat 175 (0x1d..0x1f) **(?)** | |
| `day` | not sent **(?)** | game time on the client |
| `den_cleared`, `quest_log`, `game_quests`, `den_left` | 0x28 / 0x29 / 0x52 | d2d keeps Act 1's 7; game.exe sends all 41 quests' 16-bit words (96 bytes) |
| `light_bonus` | client (item stats) | |
| `header` | 0x59 (name, class), stat 12, 0x5b | no single packet; build it |
| `stats` | 0x1a..0x1f, 0x18 / 0x95 / 0x96, 0x94, 0x21..0x23 | fine grained; d2d sends the whole section |
| `items` | 0x9c / 4, 0xe..0x10; 0x9d / 5..9, 0x11, 0x13..0x17; 0x3e, 0x40 | **item ids**: game.exe's, not d2d's runtime ids; the codec |
| `held` | 0x9c / 1, 0x12; 0x9d / 0x16; 0x42 | |
| `store` | 0x9c / 0xb, 0xc (stock as items with ids), 0x2a | d2d's stock is by index |
| `hire_offers` | 0x4e / 0x4f | d2d's offers are by index |
| `sounds` | 0x2c; the rest client | d2d cues world sounds on the server |
| `ev::LevelChanged` | 0x15, room changes | derived on the client |
| `ev::OpenUI` | 0x58, 0x27, 0x63, 0x77, 0x8a | |
| — | 0x59 / 0x5b / 0x5c / 0x75 / 0x7f / 0x8b..0x8d (other players, party) | **no field**: the View has one player |
| — | 0x26 / 0x5a (chat, events) | **no field**: d2d's client takes 0x26 types 1 / 2 itself (`NetGame::chat`) |
| — | 0x07 / 0x08 (rooms in play) | d2d reveals client-side; fine for drawing, but units only exist in rooms in play |
| — | 0x20, 0x9e..0xa2 (other units' stats) | **no field** |
| — | 0x63 known waypoints | d2d copies them into the character (scmd-client-verified.md) |

## What d2d needs

For "Bret joins his daughter's game.exe host with d2d", in order. Sizes
are rough.

1. **A D2GS codec** beside protocol.hpp / replication.hpp: packet
   framing by the two size tables (including the variable rules), the
   bitstream reader / writer (d2s's `Bits` reused). Plus the join and
   compression from the other note. ~400 lines.
2. **The net item codec**: `d2s_items.hpp` / `d2s_write.hpp` with a
   `net` switch (the table above: no JM, ground x / y 16 bits, no uid /
   realm, unidentified items without stat lists, sockets separate).
   Round-trip tests (identified, unidentified, ground gold). ~250 lines.
3. **A client world**: units by (type, id) built from 0x59 / 0xac /
   0x51 / 0x09 / 0x9c and freed on 0x0a; the unit command
   (`FUN_00480c10`'s table) setting mode and path; the client walking
   units with d2d's own pathing; the position correction with game.exe's
   tolerances. This is the big one: d2d's client today draws the
   server's positions every tick and walks nothing. ~800–1200 lines.
4. **Own-player prediction**: start walks and swings locally, send
   01 / 03 / 05.. with u16 subtiles, send 0x5f on drift, take 0x15 /
   0x95 / 0x96 corrections. ~200 lines.
5. **Client-made casts**: the skill's missiles and effects from 0x4c /
   0x4d (d2d's Fight code has the missile rules; they'd run for display
   only on the client). ~300 lines, after tracing the client skill
   functions.
6. **Commands in game.exe's shapes**: 0x3c before a skill with a
   different skill; skill ids from hand, target, held and shift; units
   as (type, id); item ids and body slots; Skills.txt ids for 0x3b;
   merc ids for 0x36; item id + cost for 0x32; 0x02 / 0x04, 0x5f, 0x6d.
   Mostly the codec; `Interact` and `UseSkill.unit` need a unit type.
   ~200 lines.
7. **View additions**: other players and party, chat / event text,
   per-unit states, monster life as a fraction, quest words for all
   acts, store stock and hire offers by unit id. ~300 lines plus the
   client UI for chat and the party.
8. **Id mapping for NPCs and objects**: the host's NPCs / objects come
   with unit ids; d2d's client code indexes `Level::npcs`. Either match
   (class, position) to the index or move the client to unit ids
   throughout (better, and needed for hosting). ~150 lines.

Later, for d2d hosting game.exe clients: the same codec in the other
direction, plus the server sending decisions rather than Views (one
packet per move / cast, not positions per tick), assign packets for
units entering rooms in play, 0xac's component and boss tail, and the
host-side checks game.exe's server makes (flood guards, ranges).

## Open questions

- Answered 2026-10-04: a monster's death is unit command 8 then 9 in
  0x69 (no 0x0c); a skill that comes mid-swing is dropped (`FUN_0057edd0`),
  not restarted; the own player's stats at join arrive as 0x1d..0x1f.
- NPC trade, answered 2026-10-05 by recording a real game.exe client
  through apps/d2proxy: standing (a walking player is busy, network.md),
  the client sends 0x59 (u32 type, u32 id, u32 x, u32 y: where it sees the
  NPC) and 0x13; the host answers 0x27 NPC info (+2 the NPC's id), 0x29,
  0x28; then 0x2f, and on Trade 0x38 action 1. The stock comes as 0x9c
  action 0xb, its header's page 2 weapons / 4 misc (store tab + 1). A buy's
  0x2a: +1 u8 4, +2 result (0 bought; 0x0c with too little gold), +7 the
  new item's id, +0xb u32 gold left; then 0x9c action 4 brings the item
  (a new id: stock stays), 0x1d stat 14 the gold. d2d does the same.
- Player death, answered 2026-10-05 live (a level-1 d2d character killed
  by Fallen on a game.exe host): 0x5a 6 (the slain message), 0x0d with
  command 8 on our unit, 0x65; 1.5 s later 0x8e 1 (+2 us, +6 a new player
  unit: the corpse, assigned by 0x59, our worn items 0x9d onto it), 0x74,
  0x0d command 9, and a save-back. Respawn: C->S 0x41 -> 0x15 in town.
  The corpse: 0x13 type 0 on its unit -> 0x8e 0, the items back.
- Which builders make 0x69..0x6c; what 0x68's +0xf / +0x10 are.
- 0x99 / 0x9a (skill packets with the builder's flag set) and 0x73's
  fields.
- Whether the client's pathing is the server's; how a walking monster
  is stepped per frame.
- 0x0e's +7 byte; 0x57's fields; 0x27 past +10; 0x58's UI values.
- New stat / skill points after a level-up: stats 4 / 5 through
  0x1d..0x1f?
- 0x18's buffer numbers other than 4 (stash). (The 0x16 pick-up's third
  word is settled: `DAT_007a27c0` is the UI panel flags, and the client
  sends panel 1's, the inventory; see the Items table.)
- Time of day: sent, or the client's own clock?
- Which host packets a joining client gets for the units already in its
  rooms (0xaa with 0xac, item 0x9c / 3), and in what order; best settled
  by capturing a real game.exe host's traffic.

## Verified in the emulator: small client-packet handlers (PlrMsg.cpp)

`tools/emu/plrmsg_small.py` runs 13 handlers of the server's C->S table for
real in the emulator against stock game.exe 1.14d, with every callee hooked
and logged (its work is not claimed). A handler is called with the game in
ECX, the unit in EDX, then the packet and its size on the stack (`ret 8`);
it answers 0 ok, 1 bad target, 2 bad data, 3 bad length (0x33 and 0x4f instead return their callee's status, the others 0 after the callee; each hook returns a random non-zero value to show it). Checked: every
wrong size answers 3 with no callee run, and the exact registers and
stack arguments each callee gets on the right size.

| Id | Handler | Size | Behaviour (as run) |
|---|---|---|---|
| 0x31 | `FUN_0054ba90` | 9 | `FUN_005443b0(game, unit, guid u32 +1, gossip u16 +5)` |
| 0x33 | `FUN_0054bb20` | 0x11 | `FUN_00579510(game, unit, npc +1, item +5, mode u16 +9, price u32 +0xd)`; returns that callee's status |
| 0x34 | `FUN_0054bba0` | 5 | `FUN_00578460(game, unit, guid)` |
| 0x35 | `FUN_0054bb60` | 0x11 | repair: `FUN_00578050(game, unit, npc +1, item +5, u16 +9, u32 +0xd)` |
| 0x36 | `FUN_0054bbd0` | 9 | `FUN_00577fe0(game, unit, npc +1, merc u16 +5)` |
| 0x62 | `FUN_0054bc00` | 5 | resurrect merc: refused with 3 while game +0x70 (expansion) is 0; else `FUN_00579c00(game, unit, npc guid +1)` |
| 0x3f | `FUN_0054c070` | 3 | emote u16 +1: outside 0x19..0x20 answers 0 and does nothing; a non-null unit with flag bit 10 (+0xc4) answers 1; else `FUN_00553380(ecx = unit, edx = emote, 0)` (a null unit passes) |
| 0x40 | `FUN_0054c0c0` | 1 | `FUN_00546040(game, unit)` |
| 0x48 | `FUN_0054c590` | 1 | player data (`FUN_006221a0(unit)`, unit on the stack) +0x4c zero answers 2, else `FUN_005350b0(ecx = unit)` |
| 0x4f | `FUN_0054c7c0` | 7 | `FUN_00568060(game, unit, button u16 +1, (u16 +3 << 16) or u16 +5)`; returns that callee's status |
| 0x53 | `FUN_0054c940` | 1 | a player (type 0) in mode 2 (walk) asks `FUN_00625480(unit, 10, 0)`; non-zero sets update flag 3 (`FUN_00624690(unit, 3)`); a null unit does nothing |
| 0x54 | `FUN_0054c990` | 1 | a player in mode 3 (run): `FUN_00624690(unit, 2)`; a null unit does nothing |
| 0x58 | `FUN_0054c9c0` | 3 | quest u16 +1 under 0x2a: `FUN_0065c360(record, quest, 0xc)` with record = the pointer stored at player data +0x10 + 4 * byte game +0x6d; else answers 2 |

Not claimed: what the hooked callees do. The click-on-unit handlers (0x02, 0x04,
0x06, 0x07, 0x09, 0x0a, 0x0d, 0x0e, 0x10, 0x11, 0x13) are in the next section; the
location handlers (0x01, 0x03, 0x05, 0x08, 0x0b, 0x0c, 0x0f) are in the one after.

### Click-on-unit handlers (verified, `plrmsg_click.py`)

Run for real against stock 1.14d with the callees hooked and logged
(`FUN_00548f80` range check, `FUN_00549ba0` skill processor, the skill and stat
getters, `FUN_00580a70` start-mode, `FUN_00548b00` interact; their work is not claimed).

- **Shared click check `FUN_00549830`** (packet in EAX, unit in EDI, stack game,
  size, &type, &id; `ret 0x10`): zeroes both outs first; size must be 9 (else 3);
  the type word must be under 6 (unsigned; else 2); then
  `FUN_00548f80(game, type, id, range 0x32)` and its status passes through; only
  status 0 stores type and id into the outs.
- **0x02 walk / 0x04 run** (`FUN_00549890` / `FUN_00549920`): the click check, then
  `FUN_00580a70(game, unit, 0, mode, type, id, 0)` with mode 2 / 3; answer 0.
- **0x06 / 0x07 left skill, 0x0d / 0x0e right skill on a unit** (`FUN_00549d80`,
  `00549e00`, `0054a040`, `0054a0c0`): the click check (its status passes), the
  left (`FUN_00620190`) or right (`FUN_006201d0`) skill (none answers 3), stat
  0x148 (the pierce index) raised by one, the skill fetched again, then
  `FUN_00549ba0` with the second skill, game, type, id and approach 1 (0x06,
  0x0d) or 0 (0x07, 0x0e; read as walk-to-target and hold-position from the client
  flags, only the value is run); answer 0.
- **0x09 / 0x0a / 0x10 / 0x11 held handlers** (`FUN_00549ee0`, `00549f40`,
  `0054a1a0`, `0054a200`): the click check (its status passes), the skill test (3),
  then the matching plain handler (0x09 to 0x06, 0x0a to 0x07, 0x10 to 0x0d, 0x11 to
  0x0e) on the same packet and size, whose answer is dropped: they answer 0 after it
  ran (a click failure and no skill pass through).
- **0x13 interact** (`FUN_0054aa90`): size 9 (else 3), type under 6 (else 2), then
  `FUN_00548b00(ECX unit, EDX type, id, 0, game)`; its answer passes through.

### Location handlers (verified, `plrmsg_loc.py`)

Run for real against stock 1.14d with the callees hooked and logged
(`FUN_006221a0` player data, `FUN_00548ef0` range check, `FUN_005531c0` client
lookup, `FUN_0045ae20` / `FUN_0045adf0` position, `FUN_0053bc10` reassign sender,
`FUN_005809d0` move, the skill and stat getters, and for the cast `FUN_006235a0`,
`FUN_00549960`, `FUN_00647960`, `FUN_00644140`, `FUN_006439b0`, `FUN_00643860`;
their work is not claimed).

- **Shared location check `FUN_005496f0`** (packet in EAX, unit in ESI, stack game,
  size, &x, &y; `ret 0x10`): zeroes both outs (words) first; size must be 5 (else 3);
  player data (`FUN_006221a0(unit)`) missing answers 2; then `FUN_00548ef0` with the
  unit in EAX, range 0x32 in EBX and the packet's x (u16 +1) and y (u16 +3). A
  non-zero status passes through; before that, when the game frame is more than 0x19
  past the stamp at player data +0x168 (signed difference) and the unit has a client
  (`FUN_005531c0`, line 0x667), the client gets the 0x15 reassign packet
  (`FUN_0053bc10`, unit id or -1, the server's x and y, flag 1). Status 0 stamps
  +0x168 with the frame and stores x and y in the outs. The stamp is not moved by a
  failure, so once more than 0x19 frames have passed since the last accepted check,
  every refused packet gets a reassign (at most one reply per packet).
- **0x01 walk / 0x03 run to x, y** (`FUN_005497e0` / `FUN_005498d0`): the location
  check, then `FUN_005809d0(game, unit, skill 0, mode 2 / 3, x, y, 0)`; answer 0.
- **0x05 / 0x0c left / right skill at x, y** (`FUN_00549d00` / `FUN_00549fc0`): the
  location check (its status passes), the left (`FUN_00620190`) or right
  (`FUN_006201d0`) skill (none answers 3), stat 0x148 raised by one, the skill
  fetched again, then the cast `FUN_00549ad0(unit, skill, game, x, y)`; answer 0
  whatever the cast says.
- **0x08 / 0x0f held** (`FUN_00549e80` / `FUN_0054a140`): the location check (its
  status passes), the skill test (3), then the 0x05 / 0x0c handler on the same game,
  unit, packet and size, whose answer is dropped; answer 0. The range check and the
  stamp therefore run twice, the second always agreeing (read from the disassembly; the
  delegates are hooked in the oracle).
- **Cast `FUN_00549ad0`** (ECX unit, EAX skill, stack game, x, y; `ret 0xc`): no
  unit, mode 0 (death) or 0x11 (dead) answer 2. A dual-wield unit (`FUN_006235a0`)
  swaps the skill through `FUN_00549960` (`dual_wield_skill_swap`, verified
  against a model (2026-12-16), Run:
  `cd tools/emu && .venv/bin/python dual_wield_skill_swap.py --exe /path/to/game.exe --mutation-check`).
  Usability (`FUN_00647960`) of 1, 2 or 4
  (signed, above 0) together with bit 4 of skills.txt byte +7 (the byte mask at
  0x6ce278) retries with the basic attack (`FUN_006439b0(unit, 0, -1)`) and asks
  again. No skill mode (`FUN_00643860`) or any other usability answers 2; usability 1
  first sends the inventory-full message (`FUN_00549a60`), usability 0 moves
  (`FUN_005809d0(game, unit, skill, mode, x, y, 0)`) and answers 0.
- **`FUN_00549a60`**: builds the 40-byte 0x5a system message (byte 1 = 0x0e, byte 2
  = 1, the rest zero) and sends it to the unit's client (line 0x73c; also with a
  null client); the stack cookie is checked.
- **0x0b keepalive** (`FUN_00549fa0`): size 1 answers 0, anything else 3.
Not claimed: what the hooked callees do, the click-on-map family (0x02, 0x04,
0x06, 0x13) and the skill handlers.

## Verified in the emulator: server packet builders (SCmd.cpp)

`tools/emu/scmd_senders.py` runs 37 server-to-client packet builders of
`GAME/SCmd.cpp` and the queue they hand their packet to (`FUN_0053b280`) for real in the
emulator against stock game.exe 1.14d: 2503 cases (run of 2026-11-19), 37 deliberate model defects
planted and caught (`--mutation-check`). A builder takes the client in ECX
(copied to EDI for the queue), the packet id or a pointer in EDX and the rest
on the stack (`ret 4 * n`); the oracle hooks the queue to log EDI, the buffer
and the size, and compares them with a model written from the disassembly.
Random 32-bit garbage fills the unused upper bytes of the registers and
stack word, so a builder that reads a field wider than its model says shows.

**The queue `FUN_0053b280(buffer, size)`** (client in EDI, `ret 8`): a null
client queues nothing. The client keeps a list of 0x208-byte blocks (head
+0x1b8, tail +0x1bc, free list +0x1c0; a block is u32 length, 0x200 data
bytes, u32 next at +0x204). A packet is appended to the tail block when
length + size is at most 0x200; otherwise a block is taken from the free list
(its head moves to the block's next) or allocated with the pool allocator
(`FUN_0040b430`, `.\GAME\SCmd.cpp`, line 0xa0), zeroed, and linked after the
old tail (the new next is 0). **There is no size check**: a packet over 0x200
bytes is copied past the data area, over the block's next link, and for more
than 0x204 bytes past the block (bugs.md 93).

**Fixed layouts** (EDX low byte is the id unless the id is a constant; stack
words `a0`, `a1` ... are the arguments in order, each read at its field width):

| Builder | Size | Packet |
|---|---|---|
| `FUN_0053b320` | 1 | the id (the "loading" packet) |
| `FUN_0053b340` | 8 | id, difficulty (game +0x6d), `FUN_0053fd40(game)` dword at +2, game +0x70 != 0 at +6, game +0x74 != 0 at +7; `a0` is the game |
| `FUN_0053b390` | 0xc | id, u8 a0, u32 a1 (+2), u16 a3 (+6), u32 a2 (+8): the act-load packet |
| `FUN_0053b430` | 9 | id, u8 a0, u32 a1 (+2), u8 a2, a3, a4 (+6, +7, +8): the monster hit |
| `FUN_0053b4b0` | 0xd | id, u8 a0 (fatal at 6 or more, line 0x136), u32 a1, u8 a2, u16 a3 (+7), u16 a4 (+9), u8 a5, u8 a6: the stop |
| `FUN_0053b520` | 0x10 | id, u8 a0, u32 a1, u8 a2, u8 a3, u32 a4 (+8), u16 a5 (+0xc), u16 a6 (+0xe): move to unit |
| `FUN_0053b570` | 0x10 | as `FUN_0053b4b0` (fatal at 6 or more, line 0x166) with u16 a6, u16 a7 at +0xc, +0xe: move to x, y |
| `FUN_0053b910` | 0x10 | 0x67 move to x, y, the seven-word form (`ret 0x1c`): id (DL; `FUN_00597e20` reaches it with EDX = its packet id, 0x67 here, `005980c7..0059810e`), u32 a0 (+1, the monster id), u8 a1 (+5), u16 a2 (+6), u16 a3 (+8), u8 a4 (+0xa), u8 a6 (+0xb), path type (+0xc), i16 stat 0x43 (+0xd), u8 a5 (+0xf). Only mode 0xd (and the `FUN_0053b7f0` sibling for 0x68) takes it; `FUN_00597e20` passes a4 `FUN_00648e60(path)`, a5 `FUN_005a5650`, a6 unit +0xb0. The monster is looked up as type 1 in the client's game and a miss queues nothing (no fatal report). From the path (`unit +0x2c`): type 5 or 6 sends 1 with `FUN_00648a40` / `FUN_00648a60` as x, y, type 8 sends 0xb, other types pass through; the velocity (stat 0x43, `FUN_00625480`) is clamped to -0x8000..0x7fff. The five-word `FUN_0053b710` writes +0xb as 0 and +0xf as `FUN_00648ea0(path)` instead |
| `FUN_0053b9f0` | 0xc | id, u32 a0, u8 a1, u8 a2, u32 a3 (+7), u8 a4 (+0xb) |
| `FUN_0053ba40` | 0xc | id, u32 a0, u8 a1, u16 a2 (+6), u16 a3 (+8), u8 a4, u8 a5 |
| `FUN_0053baa0` | 0x10 | id, u32 a0, u8 a1, u8 a2, u32 a3 (+7), u8 a4, u16 a5 (+0xc), u16 a6 (+0xe) |
| `FUN_0053bb00` | 0x10 | id, u32 a0, u8 a1, u16 a2, u16 a3 (+8), u8 a4, u8 a5, u16 a6, u16 a7 |
| `FUN_0053bb70` | 10 | 0x6d, u32 EDX (+1), u16 a0 (+5), u16 a1 (+7), u8 a2 (+9): monster stop |
| `FUN_0053bc10` | 0xb | id, u8 a0, u32 a1 (+2), u16 a2 (+6), u16 a3 (+8), u8 a4 (+0xa) |
| `FUN_0053bc50` | 6 | 0x07 (a constant), u16 a0 (+1), u16 a1 (+3), u8 level id (+5, EDX): map reveal (run: `scmd_senders.py`; d2d: `scmd::map_reveal`) |
| `FUN_0053bc90` | 6 | as `FUN_0053bc50` with the constant 0x08: map hide. Its one caller `FUN_0053a9b0` (room in EDX, client in the stack word) passes the words at +0x10 and +0x14 of what `FUN_00619730(room, out)` fills, and `FUN_0061a1b0(room)` as the level; `FUN_00554ea0` passes the same two words to `FUN_0053bc50` (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053bcd0` | 0xb | id (DL; 9 at its one call site `005721e2` in `FUN_00571f90`), u8 a0 (+1, the unit type), u32 a1 (+2), u8 a2 (+6), u16 a3 (+7), u16 a4 (+9): the 0x09 assign warp packet (the caller passes the type byte of its record, the id at +0xc, the warp class byte at +4 and two words); no lookup, no checks (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053bd10` | 0xe | id (DL; `0x51` at its one call site `0x572067`, in `FUN_00571f90`), u8 a0 (unit type, 2 there), u32 a1 (+2, the unit id), u16 a2 (+6), u16 a3 (+8), u16 a4 (+0xa), u8 a5 (+0xc), u8 a6 (+0xd): the assign object packet. It first finds the unit (a0, a1) in the client's game (`FUN_005387c0`, `FUN_00552f60`) and takes the fatal report (line 0x341) when there is none (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053bda0` | 6 | id (DL; 0x0a at its three call sites `0052e03d`, `0053a7fe`, `0057160e`), u8 a0 (+1, the unit type), u32 a1 (+2, the id): the 0x0a remove unit packet. A type of 3 (a missile) queues nothing |
| `FUN_0053c0e0` | 0x18 | 0xa3 (a constant), DL (+1), u16 a0 (+2), u16 a1 (+4), u8 a2 (+6), u32 a3 (+7), u8 a4 (+0xb), u32 a5 (+0xc), u32 a6 (+0x10), u32 a7 (+0x14); eight stack words, `ret 0x20`. Its one caller, the unit-queue drain `FUN_00571cd0` (`0x571dc5..0x571dec`), passes the 0xa3 record's byte +8 in DL and its u16 +0xa, u16 +0xc, dwords +0x10, +0x14, +0x18, +0x1c, +0x20, +0x24 (below, "The server's per-unit outbound queue") |
| `FUN_0053c150` | 7 | 0xab (a constant), DL (+1), u32 a0 (+2), u8 a1 (+6): health update. `FUN_00571cd0` (`0x571e2a..0x571e38`) passes the record's byte +8, dword +0xc, byte +0x10 |
| `FUN_0053c190` | 8 | 0xa5 (a constant), DL (+1), u32 a0 (+2), u16 a1 (+6). `FUN_00571cd0` (`0x571e3f..0x571e4d`) passes the record's byte +8, dword +0xc, u16 +0x10 |
| `FUN_0053c520` | 0xc | 0x22 (a constant), u8 EDX (+1, unit type), u32 a0 (+3, unit id), u16 a1 (+7, skill), low byte of a2 (+9, count), +0xa not written, +0xb flag: 1 when `FUN_00552f60` finds the unit (type EDX, id a0) in the client's game and `FUN_00639df0(unit, 7)` is nonzero, else 0. Callers `FUN_0055c070`, `FUN_0055c110`, `FUN_0055e0d0`, `FUN_0055e170`, `FUN_0055f9c0` |
| `FUN_0053c590` | 0xd | 0x23, EDX byte, u32 a0 (+2), u8 a1 (+6), u16 a2 (+7), u32 a3 (+9): set skill |
| `FUN_0053cb30` | 0xd | 0x7a, EDX byte, u8 a0, u16 a3 (+3), u32 a2 (+5), u32 a1 (+9): pet list |
| `FUN_0053cb80` | 0x14 | 0x81 (no EDX), u8 a0, u16 a3 (+2), u32 a2 (+4), u32 a1 (+8), u32 a4, u32 a5: assign merc (six stack words, `ret 0x18`) |
| `FUN_0053d4d0` | 0x11 | 0x4d, or 0x9a when a6 != 0; EDX byte, u32 a0 (+2), u32 a3 (+6), u8 a5 (+0xa), u16 a1 (+0xb), u16 a2 (+0xd), u16 a4 (+0xf): skill at x, y |
| `FUN_0053d2e0` | 6 | 0x42, the byte at EDX+0 (6 when EDX is null), u32 at EDX+0xc (0xffffffff when null): clear cursor |
| `FUN_0053e020` | 0x21 | 0x8f then 32 zero bytes: the pong |
| `FUN_0053e1a0` | 3 | 0xa4 (a constant), u16 DX (+1); no stack words (`ret`). `FUN_00571cd0` (`0x571db5`) passes the record's u16 +8 |

**Struct copies**: the packet is the first n bytes of the structure EDX points
at (its first byte is the id the caller set): `FUN_0053c900` 10 (0x53,
the act's day), `FUN_0053d710` 6, `FUN_0053d780` 8, `FUN_0053d7e0` 15, `FUN_0053d8d0` 7,
`FUN_0053d960` 0x15, `FUN_0053e060` 0x1a.

**Size tiers** (x = EDX, y = a0, d = x - y; compares are unsigned unless said):

| Builder | Packet |
|---|---|
| `FUN_0053bdd0` | d above 0xfffe (a negative d too): 0x1c, x (5); else d below 0xff (signed): 0x1a, d byte (2); else 0x1b, d u16 (3). Experience: add a byte, add a word, or set |
| `FUN_0053e9b0` | d from 1 to 0xfe: 0x19, d byte (2: gold add). Otherwise gold is set with the stat packet for stat 0x0e: x below 0xff `1d 0e x` (3), below 0xffff `1e 0e x` (4), else `1f 0e x` (6) |
| `FUN_0053be40` | EDX u16 is the stat (fatal at 0xff or more, line 0x3cb), a0 the value: below 0xff `1d stat v` (3), below 0xffff `1e stat v` (4), else `1f stat v` (6) |
| `FUN_0053bee0` | stat of another unit, EDX the unit (id at +0xc, 0xffffffff for null), a0 the stat (u16 below 0xff, else fatal line 0x3f5), a1 the value: below 0xff `9e` (7), below 0xffff `9f` (8), else `a0` (10) |
| `FUN_0053bfd0` | the same, a1 the old value and a2 the new, d = a2 - a1: d below 0xff `a1 d` (7), above 0xfffe `a0` with **a1** (10), else `a2 d` (8). Fatal line 0x42d |

**Bit-packed** (LSB-first through `FUN_00410eb0`; the writer runs as stock):
`FUN_0053c320` is 0x95 (13 bytes): 8 id, 15 EDX, 15 a0, 15 a1, 16 a2, 16 a3,
8 a4, 8 a5. `FUN_0053c3f0` is 0x96 (9 bytes): 8 id, 15 EDX, 16 a0, 16 a1, 8 a2,
8 a3. Values above a field's width are cut to it.

**Fatal reports**: the unit-and-stat builders print through `FUN_00408a60`
with the file string `0x6cc837` and the call site (`FUN_00408090` returns its
return address), then `exit(-1)` (`FUN_00681e09`): `FUN_0053b4b0` 0x53b4f5,
`FUN_0053b570` 0x53b5bf, `FUN_0053be40` 0x53be5a, `FUN_0053bee0` 0x53befe,
`FUN_0053bfd0` 0x53bff0.

**d2d's port**: `components/net/d2gs/scmd.{hpp,cpp}` builds the same packets
(one function per fixed-layout builder, the id first where the caller passes
it; a fatal report is `std::nullopt`; the seven record copies share
`scmd::record(bytes, size)`) and `scmd::PacketQueue` bundles them as the
queue does, except that a packet over 0x200 bytes gets a block of its own
instead of overrunning one (bugs.md 93, deviations.md improvement 24).
`tests/test_scmd_builders.cpp` checks them against game.exe's own output,
which `scmd_senders.py inc 80` records in `tests/scmd_builders_cases.inc`;
for the queue it compares where the packet goes and the block's length, not
the stock code's memory past the block.

Not claimed: what the hooked `FUN_0053fd40` returns (see net-join.md), the
unit-reading builders outside "The unit batch" below (`FUN_0053b7f0` and
others) and the remaining SCmd.cpp senders after `FUN_0053e060`, which read
units, rooms and items.

### The assign player builder (`FUN_0053e8f0`)

(`scmd_senders.py` runs its packet, for names of 0..19 bytes; d2d: `scmd::assign_player`.) `FUN_0053e8f0`
is 0x1a bytes, 0x59 (a constant) assign player, `ret 0x10`: u32 EDX (+1, the
player's unit id), u8 a0 (+5, class), the string a1 copied with
`FUN_004135d0(dest, src, 0x7fffffff)` into the zeroed 16 bytes at +6 (name),
u16 a2 (+0x16, x), u16 a3 (+0x18, y). It queues the packet, then looks the id
up as a type 0 unit in the client's game (`FUN_005387c0`, `FUN_00552f60`) and,
if found, calls `FUN_0053da90(client player unit from FUN_00537860, found
unit)` (the 0x75 packet; d2d: `scmd::party_roster`). Its one caller `FUN_00571f90` (`00571ff0`) passes the
id at record +0xc, the class byte at +4, the name pointer at +0x14 and two
words of its frame. Re-check: `python3 tools/ghidra/fn.py 0053e8f0 00571f90`.

### The unit batch: builders that read units, rooms and lists

`scmd_senders.py`'s `UnitRig` runs these in the emulator over a stack filled
with 0xaa, so a byte a builder never writes shows. Real: the path getters, the
client getter `FUN_005531c0`, the skill list walk, the string copy. Scripted: the unit lookup, stats, rooms, parties. d2d's `scmd::` builder
takes what game.exe looks up as arguments; which client gets the packet, and
the packets a builder sends after its own, are the caller's.

| Builder | Packet | What it reads, and d2d's |
|---|---|---|
| `FUN_0053b5f0` | 0x68 | five stack words: u32 a0 the monster, u8 a1, u8 a2 (+0xa), u32 a3 (+0xb), u8 a4 (+0xf); +6, +8 its place, +0x10 0, +0x11 the path's type (+0x3c: 5 and 6 go out as 2, 8 as 0xb), +0x12 stat 0x43 held to an i16, +0x14 the path's byte +0x91. No null test on the lookup: a missing monster faults (its sibling `FUN_0053b7f0` tests). `scmd::monster_to_unit` |
| `FUN_0053b710` | 0x67 | five stack words: u32 a0 the monster, u8 a1, u16 a2, a3 (+6, +8), u8 a4 (+0xa); +0xb 0, +0xc the type (5 and 6 as 1, 8 as 0xb), +0xd and +0xf as `FUN_0053b5f0`'s last two. A path of type 5 or 6 sends its own last step (`FUN_00648a40` / `FUN_00648a60`; 0, 0 with no steps) in place of a2, a3. No monster: nothing. `scmd::monster_to_xy` |
| `FUN_0053bc90` | 0x08 | nothing. `scmd::map_hide` |
| `FUN_0053bcd0` | 0x09 | nothing. `scmd::assign_warp` |
| `FUN_0053bd10` | 0x51 | the unit must be in the client's game (fatal, line 0x341). `scmd::assign_object` |
| `FUN_0053c4a0` | 0x21 | EDX the unit, u16 a0 the skill, u8 a1 its base level, u8 a2 (+2); +0xa the bonus (`FUN_00644300`). +0xb is never written: a byte of the stack goes out. With no client given (ECX 0) a monster's (type 1) goes to its leader's client (`FUN_0058f0d0`); no unit, no leader: nothing. `scmd::skill_level` |
| `FUN_0053c5d0` | 0x94 | EDX the unit (null fatal, line 0x55a; no skill list +0xa8, line 0x55d); each skill of the list with its base level (`FUN_006442a0`, last argument 0). 0x100 skills or more: fatal, line 0x56e. `scmd::skill_list` |
| `FUN_0053c750` | 0x26 | EDX a record: ten bytes, char[16] name at +0xa (15 go out), the message at +0x1a, fatal at 0x100 bytes or more (line 0x5ba). `scmd::chat` |
| `FUN_0053c850` | 0x5a | EDX the 40 bytes; a name at +8 of 0x10 bytes or more is fatal (line 0x5da). `scmd::event_message` |
| `FUN_0053c940` | 0x5b | ECX the client told, EDX the player, a0 its client. +0x18 its level (stat 0xc), +0x1a its party (`FUN_00554630`), +0x20 the client's word +0x45e, then the four bytes at its +0x460 as a string and the string at +0x464. The builder bounds neither; the join does (`FUN_00532690`, `0x532960..0x532985`: 28 bytes for the second, the last byte of each set to 0), so they are 3 and 27 characters at most. The name copy has no bound: 16 characters run over +0x18 on. Then the player's pets (`FUN_00574f80`: 0x7a, 0x81), to the client told. `scmd::player_joined` |
| `FUN_0053cad0` | 0x78 | the 0x15 bytes at EDX. `scmd::record` |
| `FUN_0053d530` | 0x4c, 0x99 with a6 set | DL caster type, u32 a0 its id, u8 a1 and u32 a2 the target, u16 a3 the skill, u16 a4 (+0xe), u8 a5 the level. A target in the client's game but in none of the rooms near the client's player (`FUN_00619790`; or the player in no room) makes it 0x4d / 0x9a (17 bytes) at the target path's +0x10, +0x12, a3 widened to the u32. `scmd::skill_on_unit` |
| `FUN_0053d830`, `FUN_0053d840` | 0x5e, 0x52 | the 0x26 / 0x2a bytes at EDX. `scmd::record` |
| `FUN_0053d9c0` | 0x65 | nothing. `scmd::roster_key` |
| `FUN_0053db90` | 0x82 | the portal a0 and its owner, both in the client's game (else nothing). 15 bytes of the name go out; the ones after its NUL are the stack's. `scmd::portal_owner` |
| `FUN_0053ddc0` | 0x8b | u32 EDX, u8 a0 as it is. `scmd::relationship` |
| `FUN_0053de50` | 0x8c | ECX the player told; u32 EDX, u32 a0, u16 a1. `scmd::player_relation` |
| `FUN_0053df00` | 0x8d | ECX the player told, EDX the player: its id (−1 for none), its party. `scmd::assign_party` |
| `FUN_0053e260`, `FUN_0053e290` | 0xa7, 0xa9 | nothing. `scmd::set_state`, `scmd::end_state` |

### Read from the disassembly: more SCmd.cpp builders

These builders were read in the disassembly (register and stack arguments,
`ret n`, the stores into the packet and the queue call). The queue is
`FUN_0053b280(buffer, size)` with the client in EDI, as above. The
emulator has run only the ones marked. Offsets are into the packet, and a0, a1 ... are
stack words in order.

| Builder | Size | Packet |
|---|---|---|
| `FUN_0053b400` | 5 | id (DL), u32 a0 at +1 (run: `scmd_senders.py`; d2d: `scmd::id_dword`) |
| `FUN_0053b470` | 0xc | id (DL), u8 a0 at +1, u32 a1 at +2, u8 a2 at +6, u8 a3 at +7, u32 a4 at +8. Its caller `FUN_00581a20` sends 0x0e: 2, the object's id, command 3, bit 1 of its +0xc4 and its mode (run: `scmd_senders.py`; d2d: `scmd::object_state`) |
| `FUN_0053c1d0` | 0xa | id (DL), u32 a0 at +1, u8 a1 at +5, u32 a2 at +6. A word a1 of 0xff or more is fatal (line 0x4b8, file string `0x6cc837`) (run: `scmd_senders.py`; d2d: `scmd::player_stat`) |
| `FUN_0053c6f0` | 8 | 0x93, u32 EDX at +1, u8 a0 at +5, u8 a1 at +6, u8 at +7 (a3 when the stack word a2 is not 0, else 4) (`ret 0x10`). An orphan (stubs.md): the client's 0x93 handler is `FUN_0045dd10` |
| `FUN_0053cab0` | 2 | 0x77, u8 DL at +1 (run: `scmd_senders.py`; d2d: `scmd::trade_action`) |
| `FUN_0053cad0` | 0x15 | the 0x15 bytes of the structure at EDX (the id is its first byte, set by the caller) (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053cbe0` | 6 | 0x79, u8 a0 at +1, u32 EDX at +2 (run: `scmd_senders.py`; d2d: `scmd::trade_gold`) |
| `FUN_0053cc90` | (none) | Not a sender: a change test (EAX = a unit; stack words a0 a unit, a1, a2; `ret 0xc`). It returns 0 in three cases: `FUN_00554010` (ECX = the unit) gives 0; `FUN_00540710` (ECX = that result, EDX = the unit) gives 0xffff or differs from the same call with EDX = a0; or `FUN_006221a0(unit)` is null. Otherwise it walks the 0x14-byte records at that data's +0x98 (next at +0x10) for a0's id (`[a0+0xc]`, or 0xffffffff when a0 is null). When none matches, it allocates one (`FUN_0040b430`, SCmd.cpp line 0x6fa, ECX = `[result+0x1c]`; a failed allocation returns 0), zeroes it, stores the id at +0 and links it at the head. If the record's +8 differs from a2, it stores a1 at +4 and a2 at +8 and returns 1; else it returns `FUN_0053cc10()`. Only caller `FUN_0053cd80` (`0x53cdda`) |
| `FUN_0053d220` | 8 | 0x3f, u8 at +1 (a0 when the stack word a1 is 0, else 0xff), u32 at +2 (`[EDX+0xc]`, or 0 when EDX is null), u16 a3 at +6. The stack word at +0x10 is not read (run: `scmd_senders.py`; d2d: `scmd::stackable_used`) |
| `FUN_0053d270` | 0xd | 0x40, u32 at +1 (`[EDX+0xc]`, or 0xffffffff when EDX is null), u32 a0 at +5, u32 a1 at +9 |
| `FUN_0053d330` | (wrapper) | `FUN_0053cef0(a0, 0x13, a1, 0)` with ECX and EDX as they came in; `FUN_0053cef0` is the 0x9d builder |
| `FUN_0053d370` | 0xb | 0x47, u8 at +1 (low byte of `[EDX]`, or 6 when EDX is null), +2 zero, u32 at +3 (`[EDX+0xc]`, or 0xffffffff when EDX is null), +7 to +10 zero (run: `scmd_senders.py`; d2d: `scmd::check_equipment`) |
| `FUN_0053d3c0` | 0xb | 0x48, u8 at +1 (low byte of `[EDX]`, or 6 when EDX is null), u8 a0 at +2, u32 at +3 (`[EDX+0xc]`, or 0xffffffff when EDX is null), +7 to +10 zero (run: `scmd_senders.py`; d2d: `scmd::check_equipment_48`) |
| `FUN_0053d6d0` | 7 | id (DL), u8 a0 at +1, u32 a1 at +2. The third stack word is not read |
| `FUN_0053d7b0` | 7 | the 7 bytes of the structure at EDX (u32 at +0, u16 at +4, u8 at +6) (run: `scmd_senders.py`; d2d: `scmd::record`) |
| `FUN_0053d830` | 0x26 | the 0x26 bytes of the structure at EDX (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053d840` | 0x2a | the 0x2a bytes of the structure at EDX (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053d850` | 8 | 0x11, u8 DL at +1, u32 a0 at +2, u16 a1 at +6 (run: `scmd_senders.py`; d2d: `scmd::unit_overlay`) |
| `FUN_0053d880` | 0xe | 0x57, u32 EDX at +1, u8 a0 at +5, u16 a1 at +6, u16 a2 at +8, u16 a3 at +0xa, u16 a4 at +0xc (`ret 0x14`) (run: `scmd_senders.py`; d2d: `scmd::monster_enchants`) |
| `FUN_0053d900` | 7 | 0x60, u8 at +1 (low byte of `FUN_006222c0(unit)`), u8 at +2 (`[[unit+0x14]+4]`, read with no null test), u32 at +3 (`[unit+0xc]`) (run: `scmd_senders.py`; d2d: `scmd::portal_state`) |
| `FUN_0053d9c0` | 7 | 0x65, u32 EDX at +1, u16 a0 at +5 (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053da10` | 0x20 | the 32 bytes of the structure at EDX (the caller sets the id) (run: `scmd_senders.py`; d2d: `scmd::record`) |
| `FUN_0053da40` | 0xa | 0x74, u8 a1 at +1, u32 at +2 (`[EDX+0xc]`, or 0xffffffff when EDX is null), u32 at +6 (`[a0+0xc]`, or 0xffffffff when a0 is null) (run: `scmd_senders.py`; d2d: `scmd::assign_corpse`) |
| `FUN_0053db20` | 8 | 0x7b, u8 DL at +1, u16 at +2 (a0 & 0xfff, with 0x8000 set when the stack word a1 is not 0), u32 a2 at +4 (run: `scmd_senders.py`; d2d: `scmd::skill_hotkey`) |
| `FUN_0053db70` | 5 | 0x7e at +0. The four bytes after it are not written, so the queue copies what is on the stack (bugs.md #113; run: `scmd_senders.py`; d2d: `scmd::load_act_cofs` sends zeros, deviations.md 28) |
| `FUN_0053db90` | 0x1d | 0x82, u32 at +1 (`[P+0xc]`), 16 bytes at +5 (the name from `FUN_006221a0(P)`, copied by `FUN_004135d0` with count 0x10), u32 a0 at +0x15, u32 a1 at +0x19. P is found in two steps: `FUN_00552f60(client, type 2, a0)` gives the first unit, `FUN_00552b10` on it gives an id, and `FUN_00552f60(client, type 0, id)` gives P. Sent only when both lookups find a unit (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053de20`, `FUN_0053dec0` | 0xb, 7 | not senders: like `FUN_0053df80`, one record for every player of the game (ECX the game; `FUN_005538d0`). `FUN_0053de20`: 0x8c, u32 EDX, u32 a0, u16 a1, through `FUN_0053ddf0`. `FUN_0053dec0`: 0x8d, the id of the player in EDX (−1 for none) and its party (`FUN_00554630`), through `FUN_0053de90` (run: `scmd_senders.py`; d2d: `scmd::player_relation`, `scmd::assign_party` and `scmd::send_to_all`) |
| `FUN_0053dc20` | a0 + 0xb | 0x83. The string at EDX is copied to +1 with no bound, then u16 a1 at +5, u16 a0 (the data length) at +7, u16 a2 at +9 and the a0 bytes at a3 from +0xb are stored, so a string past 4 characters is overwritten. `ret 0x10`, a 0x1a0-byte stack buffer. An orphan (stubs.md), and the server's size for 0x83 is 0 |
| `FUN_0053dcc0` | a0 + 2 | 0x84, u8 DL at +1, the a0 bytes at a1 from +2 (`ret 8`). An orphan; the server's size for 0x84 is 0 |
| `FUN_0053dd20` | a0 + 0xb | 0x88, laid out as `FUN_0053dc20`. An orphan; the server's size for 0x88 is 0 |
| `FUN_0053df50` | 0xa | the callback of `FUN_0053df80`: ECX is the unit (the walker's EDX), the stack word the record pointer (`ret 4`). Calls `FUN_005531c0(0xbff)` with ECX = unit, then queues the record with EDI set to that result, so the walker's client is not the queue target. `FUN_005531c0` returns 0 when the unit is null or its first dword is not 0; otherwise the dword at +0x9c of `FUN_006221a0(unit)` (run: `scmd_senders.py`; d2d: `scmd::send_to_all`) |
| `FUN_0053df80` | (none) | not a sender here: it stores a 10-byte record (0x8e, u8 a1 at +1, u32 EDX at +2, u32 a0 at +6) and passes its address to `FUN_005538d0` with EDX = 0x53df50 (the callback, `FUN_0053df50`, below). `FUN_005538d0` walks the client's unit lists (the 0x80 heads at client +0x1120, the link at unit +0xe4) and calls that routine for each unit where `FUN_00639df0(unit, 7)` is 0 (run: `scmd_senders.py`; d2d: `scmd::corpse` and `scmd::send_to_all`) |
| `FUN_0053dff0` | 6 | the 6 bytes of the structure at EDX (u32 at +0, u16 at +4) (run: `scmd_senders.py`; d2d: `scmd::record`) |
| `FUN_0053e0a0` | 7 | 0x98, u32 EDX at +1, u16 a0 at +5 (run: `scmd_senders.py`; d2d: `scmd::hut_spawn`) |
| `FUN_0053e0e0` | 7 | 0x9b, u16 DX at +1, u32 a0 at +3 (run: `scmd_senders.py`; d2d: `scmd::merc_revive_cost`) |
| `FUN_0053e110` | 1 | 0x97 (run: `scmd_senders.py`; d2d: `scmd::weapon_switch`) |
| `FUN_0053e130` | 9 x n + 0xd | 0x16 (net-join.md "The nearby-player list"), written into the client's head queue block: u16 the size at +1, u8 the count n (client +0x3bc) at +3, then the n records of 9 bytes at client +0x1cc. Nothing for n = 0. It writes 9 x n + 4 bytes, so the last nine are what the block held (bugs.md 173) (run: `scmd_senders.py`; d2d: `scmd::unit_places`) |
| `FUN_0053e1c0` | a1 + 6 | 0xa6, u8 DL at +1, u16 size (a1 + 6) at +2, u16 a0 at +4, the a1 bytes at a2 from +6 (`ret 0xc`). A size of 0xffff or more is fatal (line 0xd0d). That is the only bound, though the stack buffer runs 0x1008 bytes to the cookie. An orphan (stubs.md) |
| `FUN_0053e260` | 7 | 0xa7 (delayed state), u8 DL at +1, u32 a0 at +2, u8 a1 at +6 (`ret 8`); client handler `FUN_0045ede0`. Called twice by `FUN_005711d0` (`0x5714f4`, `0x57150f`) (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053e290` | 7 | 0xa9 (end state), laid out as `FUN_0053e260`; client handler `FUN_0045ef60`. Caller `FUN_005711d0` (`0x571523`) (run: `scmd_senders.py`, "The unit batch") |
| `FUN_0053e2c0` | (none) | `FUN_00410eb0(ECX, a0 != 0, 1)`: writes one bit to the bit writer at ECX (`ret 4`). An orphan |
| `FUN_0053e840` | a0 + 3 | 0xae, u16 a0 at +1, the a0 bytes at EDX from +3, returns 1 (`ret 4`). a0 above 0x1fd is fatal (line 0xe38), the bound the client's size rule for 0xae uses. An orphan |
| `FUN_0053e8d0` | a0 | queues the a0 bytes at EDX as they are (`FUN_0053b280` with EDI = ECX; `ret 4`). Callers `FUN_00570e30` (`0x5711ac`) and `FUN_005711d0` (`0x5714df`) (run: `scmd_senders.py`; d2d: `scmd::record`) |
| `FUN_0053ec00` | (none) | a wrapper: `FUN_0053eae0(0, a0, 0)` with ECX and EDX as they came in (run: `scmd_senders.py`; d2d: `scmd::item_in_world`) |

**`FUN_0053cdf0`** (EDX the unit; a null unit is fatal, line 0x72a) sends up
to two packets. The first is 10 bytes, 0x7f, sent when `FUN_0053cd80`
returns nonzero: +1 is 1 when the dword at unit +0 is 0, else 0; +2 is the
low word of `FUN_00621f20(unit)`, or 0xffff when that value is 0xffff or
more (signed compare); +4 is `[unit+0xc]`; +8 is the low word of
`FUN_0061a1b0(FUN_00620bb0(unit))`. `FUN_0053cd80` takes the zero-extended
0x61a1b0 word as its stack argument, the client's player unit (from
`FUN_00537860(client, 0)`) in ECX and the 0x621f20 value in EDX. The second is
13 bytes, 0x90, sent when the +1 flag is nonzero and `FUN_006416d0(player
unit, unit)` is above 0x32 (signed): +1 is `[unit+0xc]`, +5 is
`FUN_0045adf0(unit)`, +9 is `FUN_0045ae20(unit)`.

Re-check: `python3 tools/ghidra/fn.py 0053cdf0 0053d220 0053db90`, and read
the same addresses in the disassembly (`ret n` and the stores).

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00478f20`, `FUN_00479120`, `FUN_00479180` | walk of the pet list 0x7bb5bc for one id, owner or type | keeps the pets in NetGame::pets and View::pets, looked up with std::ranges::find |
| `FUN_0055b440` | sends node +0xc's low byte to the player's client when it changed | its View carries every other player's roster row (World::view's roster_row: party button, relation flags) each tick: no 0x8b packet |
| `FUN_0055d9d0`, `FUN_005801e0` | reads stats 6, 8, 10 and both hand skills' ids and owner items into the caller's words before a gear pass or an ammo spend | its View carries life, mana, stamina and the hand skills each tick: no snapshot to compare before a send |
| `FUN_00570850`, `FUN_00571580`, `FUN_005715a0`, `FUN_00571600`, `FUN_00571620`, `FUN_00571740`, `FUN_005726c0`, `FUN_00573ae0`, `FUN_00574410`, `FUN_00574930`, `FUN_00574f80` | fills one S->C packet (0x99, 0x9a, 0x9e, 0xa3, 0xaa, 0xab, 0x11, 0x23, 0x7a, 0x81) or appends it to the unit's list +0xec | its host sends each client its View, encoded against what it was sent last (components/game/replication.cpp encode_view), and events in each player's own list (ev::*): no per-unit S->C packets or message queues |
| `FUN_00575630`, `FUN_00580860`, `FUN_00581a20`, `FUN_00581ad0`, `FUN_00619f90`, `FUN_0061ab60`, `FUN_00639e30`, `FUN_00639ee0`, `FUN_00639f20`, `FUN_00639f70`, `FUN_0063a100` | the update pass and its dirty lists (unit +0xc4 / +0xc8 bits, the state words FUN_00625be0, room +0x1c); 00575630 is player event 11 (0x580be0): S->C 0x7f a pet's life, d2d's View::pets life | its host sends each client its View, encoded against what it was sent last (components/game/replication.cpp encode_view): no changed-unit list, changed-state words or per-client update pass |
| `FUN_005805d0` | (life >> 8) x 128 / (max >> 8), 128 for full or none: only for S->C packets and the sent-life test at stat 0x160 | its View carries every unit's life: no life byte in a packet |
| `FUN_0053cd80`, `FUN_0053cc40`, `FUN_0053cc90`, `FUN_0053cc10` | whether `FUN_0053cdf0` sends a 0x7f now. `FUN_0053cd80` (ECX the client's player, EAX the unit, EDX its life %, a0 its level): a player goes to `FUN_0053cc90` (same party, or never; a changed level always sends), a monster to `FUN_0053cc40` (only to its owner, `FUN_0058f0d0`; its record is its data's +0x3c), any other type is never sent. `FUN_0053cc10` (EAX the record, EDX the life %): the same % never sends; one more than 8 off the last sent does and clears the count at +0xc; a smaller change adds one to the count and sends at the seventh | its View carries the roster's and the pets' life % and area each tick: nothing to hold back |
| `FUN_005973f0`, `FUN_00597890`, `FUN_005979b0`, `FUN_00597a20`, `FUN_00597b00`, `FUN_00597c70`, `FUN_0059fee0` | InvMode.cpp / MonsterMsg.cpp / missile senders choose a packet by the item's transient flags (0x738c4c / 0x738c70 lists cleared after) | its host sends each client its View, encoded against what it was sent last (components/game/replication.cpp encode_view): no changed-item flags, no per-item, missile or monster packets |
