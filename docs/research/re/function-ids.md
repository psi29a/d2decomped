# Function ids: where game.exe calls code by a number from a table

Modding plan item 1.3 (`docs/design/modding.md`). A row of a `.txt` table
names code by a number (Skills.txt `srvdofunc`, Missiles.txt
`pSrvHitFunc`, Objects.txt `OperateFn` and the rest), and game.exe calls
through a table of function pointers at that index. A mod can change the
number but not the code, so these tables are the edge between the data a
mod controls and the code the engine has to provide. In stage 2 this list
maps what the Diablo II game layer needs from the engine.

**How the list was made.** Every instruction in game.exe's functions
(`game-functions.tsv`, `game-ranges.tsv`) was disassembled with capstone,
looking for a call or jump through `[index × 4 + table]`, or a load from
there that a later `call reg` uses. That found 63 tables. A table reached
another way (MonAI's, whose row address is `add eax, 0x73ca18`; the unit
events', filed for later) was found from the reader of its column
instead, so a table reached some third way could still be missing. The ones below
have an index read from a `.txt` record: the column's record offset comes
from the table's column list (`tools/emu/txt_fields.py <column>`), and the
dispatcher reads that offset just before the call. Each dispatcher was
then read in Ghidra's disassembly. The other tables are indexed by
something else: the unit mode (`0x6e1740`, `0x6e1744`), a packet id
(SCmd), a menu, Storm, the video drivers, the chat dialog. They are not
listed here. Read from the code and the bytes, not run: **cited**.

Re-check: `cd tools/emu && uv run python function_ids.py` reads every
table, each column's bound and the null slots below from your own
game.exe, and the ids the shipped 1.14d tables use. It doesn't read this
page: its `TABLES` holds the bounds, null tests and what an id past the
bound does, as given here, and it prints `ok` when game.exe agrees with
them and no shipped id runs what it shouldn't. The Shipped column is its
output; compare that by eye.

## The tables

In table-address order. **Slots** is the table's size: the count stored
before it where there is one, or else the length up to the next address
the code references. **Bound** is what the dispatcher tests before
indexing. An id at or past the bound runs nothing unless noted. **Null**
says whether a dispatcher skips an empty slot. One that doesn't calls
address 0 for a row naming an empty slot. **Shipped** is the number of
distinct ids the 1.14d rows use, then the highest
(`function_ids.py`, 2026-12-06).

| Table | Column (record offset) | Slots | Bound | Null | Dispatcher, call site | Shipped | d2d |
|---|---|---|---|---|---|---|---|
| `0x7277f0` | Objects.txt `ClientFn` (byte `+0x1b4`) | 19 | `< 0x13` at `0x4bdef2`; 19 or more **halts** (`FUN_00408090` / `FUN_00681e09`) | skipped | `FUN_004bdee0`, a jump at `0x4bdf26` (client) | 17, max 18 | no id dispatch: the client's object effects are d2d's own (objects.md "ClientFn") |
| `0x727a90` | Skills.txt `cltstfunc` (`+0xf2`) | 70 (`0x727a8c`) | `< [0x727a8c]` at `0x4c6450` | skipped | `FUN_004c6140` at `0x4c646b` | 51, max 82: row 285's 82 runs nothing (bugs.md 138) | `SkillRow::clt_st_func` (skills.hpp); d2d draws its own client effects |
| `0x727ba8` | Skills.txt `cltdofunc` (`+0xf4`), `cltprgfunc1..3` (`+0xf6..`), `ItemCltEffect` (`+0x16c`, over 1, cast from an item); States.txt `cltactivefunc` (`+0x34`) | 130 (`0x727db0`) | `< [0x727db0]` (`0x4c66cf` and the others) | skipped | `FUN_004c6680` at `0x4c67dc`, `FUN_004c6930`, `FUN_004c6ac0`, `FUN_004c72f0` (skill-functions.md "The tables") | cltdofunc 74, max 95; ItemCltEffect 2, max 96 | `clt_do_func`, `clt_prg_func` (skills.hpp); states.cpp for cltactivefunc |
| `0x72a398` | Missiles.txt `pCltDoFunc` (`+0x8`) | 91 (`0x72a34c`) | `0 <` id `< [0x72a34c]` at `0x4d2d4a` | not tested: slots 69..90 are empty, a jump to 0 | `FUN_004d2c70`, a tail jump at `0x4d2d5d` (ECX the missile) | 65, max 68 | `MissileInfo::clt_do` (gamedata.hpp), branched on in missile_flight.hpp |
| `0x72a508` | Missiles.txt `pCltHitFunc` (`+0xa`) | 81 (`0x72a504`) | `0 <` id `< [0x72a504]` at `0x4d2f13` | skipped | `FUN_004d2d70` at `0x4d2f2a` (ECX the missile, EDX the unit hit; missiles.md "The client's hit") | 46, max 63 | `MissileInfo::clt_hit` |
| `0x72a690` | States.txt `setfunc` (`+0x1a`) | 32 | `0 <=` id `< 0x1f` at `0x4d9ed3` | skipped | `FUN_004d9e60` at `0x4d9eeb` (client, the state coming on) | 19, max 19 | `State::set_func` (gamedata.hpp), apps/d2d/session/draw.cpp |
| `0x72a710` | States.txt `remfunc` (`+0x1c`) | 30 | `0 <=` id `< 0x1e` at `0x4d9f79` | skipped | `FUN_004d9f40` at `0x4d9f91` (client, the state going) | 12, max 12 | `State::rem_func` |
| `0x731bc0` | Objects.txt `InitFn` (byte `+0x1b1`) | 80 | `< 0x50` at `0x54f6a0` | skipped | `FUN_0054f5d0` at `0x54f6f9` (ECX a block on the stack: the object, its record, the game, the room and the rest; objects.md "The seed") | 77, max 79 | branches on `init_fn` (gamedata.cpp `add_object`) |
| `0x731d00` | Objects.txt `PopulateFn` (byte `+0x1b2`) | 10 | `< 0xa` at `0x5527a9` | skipped | `FUN_00552610` at `0x5527ee`, also `FUN_00552840`, `FUN_005528e0` | 9, max 9 | objgroups.cpp |
| `0x732140` | Skills.txt `srvstfunc` (`+0x2c`) | 92 | `0 <=` id `< 0x5b` at `0x56f75d` | an empty slot counts as started | `FUN_0056f640` at `0x56f784` | 64, max 65 | `ServerStartFunction` (skills.hpp, 41 named) |
| `0x7322b0` | Skills.txt `srvdofunc` (`+0x2e`), `srvprgfunc1..3` (`+0x30..`), `ItemEffect` (`+0x16a`); States.txt `srvactivefunc` (`+0x36`) | 192 | srvdofunc `0 <=` id `< 0xbf` at `0x56f911`, **but** the ItemEffect that replaces it (over 1, cast from an item, `0x56f943`) is not bounded; srvactivefunc `< 0xbf` (`FUN_0056d790`, `0x56d7e8`); srvprgfunc `< [0x6e1274]` (191, `0x5d542c`) | skipped | `FUN_0056f7f0` at `0x56f953`; `FUN_0056d790` at `0x56d805`; `FUN_005d5220` at `0x5d544c` (and `0x5d53f8`, below); `FUN_0056d810` (an id `<= 0xbe`) | srvdofunc 138, max 152; ItemEffect 1, 36, 151 | `ServerDoFunction` (skills.hpp, 133 named); srvactivefunc in states.cpp |
| `0x7325b0` | Skills.txt `auraeventfunc1..3` (`+0x8a..`); ItemStatCost.txt `itemeventfunc1` / `2` (`+0x4c` / `+0x4e`, read at `0x55b883` / `0x55b8a5`) | 50 | `<= 0x31` at `0x56e746` | skipped: no event filed | `FUN_0056e740` files a unit event (`FUN_005c0ad0`) whose handler is the slot; `FUN_005c0c30` runs it later (skills.md "Aura event functions") | aura 10 / 2 / 1, max 27; item 18 / 10, max 31 | `aura_event_func` (skills.hpp); item events in combat.cpp (combat.md "Open Wounds") |
| `0x732d18` | Objects.txt `OperateFn` (byte `+0x1b3`) | 101: 0..73 set, 74..100 empty | **none**: a byte, so 101..255 read past the table | skipped | `FUN_00584420` at `0x58450e` | 72, max 73 | `operate_fn` branches (components/game/world/objects.cpp) |
| `0x73c768` | Missiles.txt `pSrvDoFunc` (`+0xc`) | 53 (`0x73c71c`) | `0 <` id `< [0x73c71c]` at `0x5adbfe` | **not tested**: slot 4 and 38..52 are empty | `FUN_005adbb0` at `0x5adca7` (ECX the game, EDX the missile; missiles.md "Each frame") | 34, max 36 | `MissileInfo::srv_do`, branched on in components/game/fight/missiles.cpp |
| `0x73c840` | Missiles.txt `pSrvHitFunc` (`+0xe`) | 71 (`0x73c83c`) | `0 <` id `< [0x73c83c]` (`0x5ada19`, `0x5ae0a7`, `0x5ae112`, `0x5b02db`) | **not tested**: 30, 34, 41, 42, 46, 49 and 60..70 are empty | `FUN_005ad9d0` at `0x5ada2c`; `FUN_005adf10` at `0x5ae0bb`, `0x5ae126`; `FUN_005b01f0` at `0x5b02f0` | 49, max 59 | `MissileInfo` hit fields (gamedata.hpp), missile_damage.hpp |
| `0x73c960` | Missiles.txt `pSrvDmgFunc` (`+0x10`) | 31 (`0x73c95c`) | `0 <` id `< [0x73c95c]` at `0x5ae164` | **not tested**: 15..30 are empty | `FUN_005adf10` at `0x5ae17f` | 13, max 14 | `MissileDamageFunction` (missile_damage.hpp, 9 named) |
| `0x73ca18` | MonStats.txt `AI` (`+0x1e`, a MonAI.txt row), 16-byte rows {search type, init `+4`, think `+8`, other think `+0xc`} | 148 | `0 <=` AI `< 0x94` at `0x5b1628`, else row 0; a special AI (10..12 and others) takes `0x73d358` + n × 16 instead | the row's think is always set | `FUN_005b15d0` returns the row; the think runs from the AI tick (monster-ai.md) | 146 names | by AI **name**, not row: `rules::mon_think` (thinks.hpp) |
| `0x741790` | Misc.txt `pSpell` (item `+0x94`), 8-byte rows of two function pointers (`+0` tested at `0x5bf2db`, `+4` at `0x5bf355`) | 31 (`0x74178c`) | `0 <` id `< [0x74178c]` at `0x5bf2d3` | skipped | `FUN_005bf240` | 8, max 9 | branched on where items are used (gamedata_load.cpp's `pSpell`, travel.cpp) |
| `0x7462f8` | Properties.txt `func1..7` (bytes `+0x18..+0x1e`) | 37 (`0x745b54`) | `< [0x745b54]` at `0x65fdb8` | skipped | `FUN_0065fd70` at `0x65fdf5` | func1 21, max 36 | item_gen.hpp, character.cpp |

## What a function receives

- **Skills.** A client function gets ECX the unit, EDX the skill id and the
  level on the stack, and returns 1 or 0. A server function gets ECX the
  game, EDX the unit, then the skill and level on the stack
  (skill-functions.md "Shared pieces"). A server start's result decides
  whether the skill starts; an empty start slot counts as started
  (`0x56f775`: EBX = 1).
- **Missiles.** The server do and hit functions get ECX the game and
  EDX the missile (missiles.md "Each frame", "Server hit function 58").
  The damage function gets two registers and two stack arguments, one a
  record on the caller's stack (`0x5ae173..0x5ae17f`); which is which is
  not traced here. The client do gets ECX the missile (`0x4d2d5a`).
- **Unit events** (`0x7325b0`): ECX the game, EDX the event id, then the
  unit that holds the event, the other unit, the hit record and the two
  values filed with it (the skill and level, or the stat's) (`ret 0x14`,
  skills.md "Aura event functions").
- **Objects.** InitFn gets ECX pointing at a block on the dispatcher's
  stack: `{game, unit, room, the object rng, the Objects.txt record, ...}`
  (objects.md "The seed"). OperateFn gets ECX a block built the same way
  (`0x5844d9..0x58450b`); its fields are not traced here. PopulateFn gets
  two registers and three stack arguments (`0x5527e0..0x5527ee`).
- **MonAI.** Not traced here; each think's inputs are in monster-ai.md
  and ai-control.md.

What each function may change is in its subsystem's page: skills.md and
skill-functions.md, missiles.md, objects.md, monster-ai.md, states.md,
combat.md. Not traced here as a whole.

## What a mod can break

- **An id past a table.** OperateFn has no bound, and srvdofunc's
  ItemEffect substitute has no upper bound, so an id past the table calls
  whatever the bytes after it hold. ClientFn 19 or more halts the client.
  A MonStats AI at or past 0x94 (not a special one) runs MonAI row 0's
  think. Every other table above ignores an id at or past its bound.
- **An empty slot where the dispatcher doesn't test for null.** The
  missile server do, hit and damage dispatchers, and the client do, call
  the slot as it is. A row naming an empty slot (pSrvDoFunc 4,
  pSrvHitFunc 30, pSrvDmgFunc 15, pCltDoFunc 69) calls address 0. No
  1.14d row does (`function_ids.py`).
- d2d's loader reports each of these at load (`check_function_ids`,
  `GameData::function_id_problems`), naming file, row, column and id:
  as a warning when game.exe would halt or call stray code, as info when
  it would only run nothing (1.14d's own Skills row 285 cltstfunc 82
  does). Its bounds and untested empty slots are
  `components/game/gamedata/function_ids.inc`, which
  `function_ids.py --inc` checks against game.exe.

## Not traced

- The client's ItemStatCost `descfunc` and `dgrpfunc` (`+0x36`, `+0x40`):
  no call table was found for them; they are probably a `switch` in the
  item text code (d2d: item_text.cpp).
- Skills.txt `auratgteventfunc` (`+0x92`) and `passiveeventfunc`
  (`+0xba`): no 1.14d row sets them. Their dispatcher was not found.
- `FUN_005d5220`'s first call through `0x7322b0` (`0x5d53dd`) reads its
  index through a pointer stepped by 2, with no bound; what it points at
  is not traced.
- The tables indexed by something other than a `.txt` column (above).
