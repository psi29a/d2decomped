# Game-state memory: what d2d's containers replace — game.exe 1.14d

game.exe allocates its game state from pools and frees it node by node:
each unit, list node and per-game record through `FUN_0040b480` (the
game's pool, with the source file and line) or `FUN_0040b3c0` (the
client's), the table blocks through `d2d_table_free`. d2d holds the same
state in C++ containers (`World::monsters`, `World::missiles`,
`World::ground`, `Hero`, the quest and party state) that free themselves
when the game, level or unit goes. So these functions have nothing to port:
each only allocates a block, zeroes it, or walks a list freeing it. They
are listed in replaced.tsv and stay out of the gap map's totals while no
d2d code ports them.

Every row was read in the decompile (`python3 tools/ghidra/fn.py <address>`).
A function that does more than allocate or free (removes a unit from its
room, clears a target's state, unschedules events, picks a slot) is not
here: it stays counted.

| game.exe | Source (assert) | What it does |
|---|---|---|
| `FUN_00464930` | `UNIT\CUnit.cpp` | frees a client unit's light map (+0x64) through `FUN_004743d0`, clears it |
| `FUN_004743d0` | (client pool, lines 0x17a..0x183) | unlinks a light-map node from the list at `0x7b5668` (next +0x28), frees its block +0x30 and the node, counts the free |
| `FUN_00478a50` | `GAME\RosterPets.cpp` 0x2f | frees every roster pet node (`0x7bb5bc`, next +0x30), clears the head |
| `FUN_004797c0` | `GAME\Roster.cpp` 0x22f | frees every roster group node (`0x7bb5c8`, next +8), clears the head |
| `FUN_004da080` | `ENGINE\Particle.cpp` 100 | frees a unit's motion record when set, clears it |
| `FUN_004dc0c0` | `UNIT\CUnitEvent.cpp` 0x2f | frees a client unit's event list (+0x90, next +0x1c), clears it |
| `FUN_00527720` | (`delete[]`) | frees the three buffers at `0x882b24`, `0x882b28`, `0x882b2c`, clears them |
| `FUN_00534840` | `PLAYER\Player.cpp` 0x2b | frees the list at player data +0x98 (next +0x10), clears it |
| `FUN_00534880` | `PLAYER\Player.cpp` | `FUN_00534840`, then `FUN_00572620` on each of the three per-difficulty records at player data +0x60 and clears them |
| `FUN_00534a50` | `PLAYER\Player.cpp` | frees (`FUN_00555600`) every unit of the 128 player chains at game +0x1120 |
| `FUN_00537730` | | deletes the two server critical sections (`0x8846a8`, `0x8846c0`), clears `0x8846d8` |
| `FUN_00537ac0` | `GAME\Clients.cpp` 0x617 | frees every client record on game +0x88 (next +0x4a8) |
| `FUN_00538f10` | `GAME\Clients.cpp` 0xb80 | frees a client's save copy (+0x17c), clears it, +0x180..+0x188 and +0x3d4 bit 4 |
| `FUN_0053f500` | `GAME\Arena.cpp` 0x40 | frees the game's arena block (+0x1d28), clears it |
| `FUN_0053f530` | `GAME\Arena.cpp` 0x47 | allocates 8 zeroed bytes as player data +0x34 |
| `FUN_0053f580` | `GAME\Arena.cpp` 0x57 | frees player data +0x34, clears it |
| `FUN_00540000` | `UNIT\Party.cpp` 0x3f..0x47 | frees the party control at game +0x1d2c: each party's member nodes, the party, the control |
| `FUN_00541400` | `GAME\Event.cpp` 0x314, 0x317 | frees the event manager's node blocks (next +0x7084) and the manager, clears game +0xb8 |
| `FUN_00541cd0` | `UNIT\SUnitInactive.cpp` 0x8c | frees an inactive room's monster records (next +0x58), each one's minion nodes (`FUN_0058f350`) and preset block (`FUN_00666130`) |
| `FUN_00543080` | `UNIT\SUnitInactive.cpp` 0x29a..0x2ab | frees the five acts' inactive-room lists at game +0xd8: their unit and object nodes, `FUN_00541cd0`, the room node |
| `FUN_00543590` | `QUESTS\QUESTS.CPP` 0x50 | frees a quest node list (next +4) |
| `FUN_00543800` | `QUESTS\QUESTS.CPP` 0x1df..0x1ec | frees the quest state at game +0x10f4: each record and its data, the extra list, the quest buffer (`FUN_0065c490`), the state |
| `FUN_00552a40` | | frees every unit of the 128 object chains at game +0x1520 |
| `FUN_00557f10` | | frees every unit of the 128 item chains at game +0x1720 but those whose +0x10 is 6 |
| `FUN_00566bf0` | `PLAYER\PlrTrade.cpp` 0x822..0x82b | frees the trade backup at player data +0x5c and its chain (next +8), clears it |
| `FUN_0056c2a0` | `SKILLS\Skills.cpp` 0x465 | frees a unit finder's list (`FUN_0065aa00`) and the finder |
| `FUN_00572620` | `PLAYER\PlrIntro.cpp` 0xdb..0xe5 | frees an NPC-intro record's two flag blocks and the record |
| `FUN_00573640` | | frees every unit of the 128 monster chains at game +0x1320 |
| `FUN_0058ed80` | `Ai\AiGeneral.cpp` 0xc4 | frees the AI control's circular command list (+0x20 / +0x24) |
| `FUN_0058f350` | `Ai\AiGeneral.cpp` 0x246 | frees a minion node chain (next +4) |
| `FUN_0058f810` | `Ai\AiGeneral.cpp` 0x19d | frees an AI control: its preset block (+0x38, `FUN_00666130`), minion nodes (+0x34), commands, the control |
| `FUN_0059f840` | | frees every unit of the 128 missile chains at game +0x1920 |
| `FUN_005c0a90` | `UNIT\SUnitEvent.cpp` 0x3d | frees a server unit's event list (+0x90, next +0x1c), clears it |
| `FUN_0061bec0` | `ENVIRONMENT\Env.cpp` 0x13f | frees an environment block |
| `FUN_0061dc60` | | frees the table at table base +0xc58, clears its count +0xc5c |
| `FUN_00620300` | `UNITS\Units.cpp` 0x69a, 0x6a4 | frees a unit's stat lists (`FUN_00626d10`), skills (`FUN_00643a60`), a player's extra block, marks it type 6 id -1 and frees it |
| `FUN_00622060` | `UNITS\Units.cpp` 0xf76 | frees a player's quest (`FUN_0065c490`) and waypoint (`FUN_00660fd0`) buffers of each difficulty and the block at +0x14 |
| `FUN_00623520` | `UNITS\Units.cpp` 0x151e | allocates a unit's 32-byte static path (+0x2c) zeroed, once |
| `FUN_00623570` | `UNITS\Units.cpp` 0x152b | frees a unit's static path (+0x2c) |
| `FUN_00627c90` | `ITEMS\Items.cpp` 0xd2 | allocates an item's 0x74-byte data zeroed, +0xc = -1, as unit +0x14 |
| `FUN_00640ee0` | | frees the table at `0x96d470`, clears it and its count |
| `FUN_00640f00` | | frees the table at `0x96d478`, clears it and its count |
| `FUN_00641510` | | frees the shrines table (`0x96d468`), clears it and its count |
| `FUN_0064a100` | `UNITS\Missile.cpp` 0x22 | allocates a missile's 0x34-byte data zeroed, +0x1c = -1, as unit +0x14 |
| `FUN_0064a150` | `UNITS\Missile.cpp` 0x3e | frees a missile's data (unit +0x14), clears it |
| `FUN_0065aa00` | `UNITS\UnitFinds.cpp` 0xff | frees a unit finder's list (+4), clears it |
| `FUN_0065c130` | | frees the inventory table (`0x96d4f4`) |
| `FUN_00660c60` | | frees the belts table (`0x96d4f8`) |
| `FUN_00663d90` | `UNITS\MisStream.cpp` 0x3b, 0x3c | frees a missile's stream block and the stream |
| `FUN_00664530` | | `FUN_006bd0b0` on `0x96c7e8`, frees the table at `0x96c7ec`, clears it |
| `FUN_00664af0` | | frees the table at `0x96d608`, clears it |
| `FUN_00665740` | | frees the table at `0x96d600`, clears it |
| `FUN_00666130` | `DRLG\Preset.cpp` 0x597, 0x598 | frees a preset's two blocks |
| `FUN_0066a1a0` | | frees the table at `0x96d628` |
| `FUN_0066eea0` | `DRLG\RoomTile.cpp` 0x533 | allocates a room's 0x2c-byte tile record (+0x54) zeroed, once |
