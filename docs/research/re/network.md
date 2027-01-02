# Network — packets and the server loop (1.14d game.exe)

What d2d's client/server split follows (docs/design/multiplayer.md).
Single player runs the server inside the client process. The client's
main loop (`FUN_0044cf20`, `FUN_0044efa0`) calls the server's frame and
flush passes itself, and the two sides trade the same packets a
TCP / Battle.net game uses.

## The server loop

- **Game frames** (`FUN_0052fc20`): by `timeGetTime`, once
  `DAT_00883d60` ms have passed. That is signed `1000 / fps` (truncated
  toward zero), set alongside `DAT_00731014 = fps` by `FUN_0052df80`
  (stdcall, 1 stack arg; oracle `tools/emu/server_loop_helpers.py`; the
  rate passed at runtime isn't traced, 25 per the animation and sound
  timings). With `param_1` set it
  catches up at most one frame. Every live game slot (`DAT_00882d38`, 0x400
  of them, so up to 1024 games) is locked (`FUN_0052e860`), gets a speed
  factor (game +0x1dbc, 0x400 = 1.0, from the real time since its last
  frame, clamped 10..0x800), and runs one frame.
- **One frame** (`FUN_0052d870`): frame counter + 1 (game +0xa8), then in
  order `FUN_0052d7b0`, `FUN_0052d720`, `FUN_0052d160`, `FUN_005414d0`,
  `FUN_0052d440` (132 lines, the unit updates), `FUN_0053b000` (5-act
  room-unit flush + `FUN_0053fae0`), `FUN_0053a820` (5-act dirty-room
  cleanup; both checked by `tools/emu/server_act_room_walkers.py
  --mutation-check`). Then every 20 frames the quests (`FUN_00543e10`), every
  12 `FUN_0052d240`, every 11 each act's `FUN_0061aa20`, and last
  `FUN_0052d310` (EDI = game: when `game+0xa8 % 0x5dc == 0`, i.e. every
  1,500 frames / 60 s at 25 fps, runs `FUN_00558b90` then `FUN_00542ac0`
  for acts `0..4` with ECX = game, EDX = act; oracle
  `tools/emu/server_loop_helpers.py`). The other subsystems aren't traced
  one by one. The second call, `FUN_0052d720`, samples the frame rate: it
  reads `GetTickCount` (`[0x6cc260]`), and while `tick - (game +0xb4)` stays
  below 0x3e8 it only counts (`game +0xb0` += 1) and returns the tick. At
  0x3e8 or above it stores `rate = ((game +0xb0) * 0x3e8, wrapped) / elapsed`
  into `game +0xac` and `DAT_00731010`, restarts the count at 1 and the
  stamp, calls `FUN_0040a040(game +0x1c)` (the protected dword: +0x17a8 of
  its argument under the lock at +4, or of 0x74f104 for a zero argument), and
  updates `DAT_00883d68`/`DAT_00883d48`: when `tick - DAT_00883d68` is past
  0x2710 both take the tick and that answer, else `DAT_00883d48` only grows
  to the answer. Verified by `tools/emu/frame_rate_sample.py`.
- **Flush** (`FUN_0052fd90`): at most every 40 ms (0x28) unless forced.
  Each game is locked, and each client's queued outgoing packets are sent
  (`FUN_0052e320` → `FUN_0052b330`; three failures in a row drop the
  client). A game with nobody in it for 300000 ms (5 min) is closed.
- Clients' packets are queued as they come and handled by the dispatcher
  below, not from the socket callback. That is the "commands in, then
  the tick" rule.

## Client → server

- **Sizes** (`DAT_00730dc0`, u32 per id 0x00..0x70; `FUN_0052bc20`): 0
  means not valid, −1 variable: 0x14 / 0x15 are chat, 0x66 is `u16 len +
  3`, 0x6c is the save upload. `FUN_0052b100` frames them. Ids under 0x67
  are game packets (class 1); 0x67..0x70 are join and system packets
  (class 0); anything over 0x70 other than 0xff is refused.
- **Dispatch** (`FUN_0054d750(game, player unit, packet, len)`): table
  `DAT_006e0d18`, 8 bytes an id: handler, then a flag (1 on most item /
  NPC ids; not traced). Ids 0 and over 0x66 are refused. All ids but
  0x14, 0x15, 0x3c, 0x43, 0x66 and 0x41 pass the gate
  `FUN_0057eec0(1, 0, 0)` (pushed at LAB_0054d7a8): it refuses only a
  player in state 0x36, a null unit and modes 0 and 0x11, so a walking or
  running player (mode 2 or 3) gets through (`tools/emu/player_may_act.py`;
  collision.md). What drops a walking player's packets on a recorded host
  is not this gate; not traced. 0x41 only goes through while the
  player's mode is 0x11 (dead).
- **Layout**: `[id]`, then the fields, little-endian. A 5-byte packet is
  `u16 x, u16 y` (subtiles); a 9-byte one is `u32 unit type, u32 unit id`.
  Unit types: 0 player, 1 monster, 2 object, 3 missile, 4 item, 5 warp.
  Handlers refuse a type over 5 or a wrong length (return 2 / 3).

Names: the community's (d2-clientless, D2MOO), each checked against its
handler from `DAT_006e0d18` (read with tools/emu, 8 bytes an id): ✓ = the
handler and the callees named were read and agree.

| Id | Size | Handler | What |
|---|---|---|---|
| 01 | 5 | 0x5497e0 ✓ | walk to x, y (`FUN_005809d0`, mode 2) (verified `plrmsg_loc.py`) |
| 02 | 9 | 0x549890 ✓ | walk to unit (`FUN_00549830` checks it, then mode 2); d2d has no walk-to-a-unit command (replaced.tsv) |
| 03 | 5 | 0x5498d0 ✓ | run to x, y (mode 3) (verified `plrmsg_loc.py`) |
| 04 | 9 | 0x549920 ✓ | run to unit (mode 3) |
| 05 | 5 | 0x549d00 ✓ | left skill at x, y (verified `plrmsg_loc.py`) (`c2s_handlers.py`) |
| 06 | 9 | 0x549d80 ✓ | left skill on unit: pierce index + 1, then `FUN_00549ba0` (`c2s_handlers.py`) |
| 07 | 9 | 0x549e00 ✓ | left skill on unit, no approach: as 0x06 with approach 0 (`c2s_handlers.py`) |
| 09 | 9 | 0x549ee0 ✓ | left skill on unit (held): click check, skill test, then 0x06's handler; d2d never sends it: a held button asks again as a click |
| 0a | 9 | 0x549f40 ✓ | left skill on unit (held, no approach): then 0x07's handler; d2d never sends it: a held button asks again as a click |
| 08 | 5 | 0x549e80 ✓ | left skill at x, y (held): range check, then 0x05's handler (verified `plrmsg_loc.py`); d2d never sends it: a held button asks again as a click |
| 0c | 5 | 0x549fc0 ✓ | right skill at x, y: pierce index + 1, then `FUN_00549ad0` (verified `plrmsg_loc.py`) (`c2s_handlers.py`) |
| 0f | 5 | 0x54a140 ✓ | right skill at x, y (held): range check, then 0x0c's handler (verified `plrmsg_loc.py`); d2d never sends it: a held button asks again as a click |
| 0d | 9 | 0x54a040 ✓ | right skill on unit: as 0x06 with the right skill (`c2s_handlers.py`) |
| 0e | 9 | 0x54a0c0 ✓ | right skill on unit, no approach: as 0x0d with approach 0 (`c2s_handlers.py`) |
| 10 | 9 | 0x54a1a0 ✓ | right skill on unit (held): click check, skill test, then 0x0d's handler; d2d never sends it: a held button asks again as a click |
| 11 | 9 | 0x54a200 ✓ | right skill on unit (held, no approach): then 0x0e's handler; d2d never sends it: a held button asks again as a click |
| 13 | 9 | 0x54aa90 ✓ | interact with unit (type ≤ 5, id) |
| 14 | var | 0x54a290 ✓ | overhead message (4..0x113 bytes): the unit's hover text, language code |
| 15 | var | 0x54a5d0 ✓ | chat message: copied, sent on to the clients (`FUN_0052ded0`) (`c2s_handlers.py`) |
| 16 | 13 | 0x54aad0 ✓ | pick up item / unit interact (type ≤ 5, refuses self-player, `FUN_00548b00`; verified `plrmsg_party_unit.py`) |
| 17 | 5 | 0x54ab40 ✓ | drop item: the cursor's item (its id at +1) at the nearest free spot to the player (`FUN_00563c00` → `FUN_00555da0`); refused while dead or trading. d2d: `cmd::Drop` |
| 18 | 17 | 0x54abb0 ✓ | cursor item into a grid (`FUN_00560200`): page 0 or 3, the stash (4) only in a town, the trade page (2) only while trading (plrmsg-verified.md) (`c2s_handlers.py`) |
| 19 | 5 | 0x54acd0 ✓ | the player's item (`FUN_00549150`) to an empty cursor (`FUN_0063c1e0`; a full one sends `FUN_00549a60`'s message): not in mode 1 (`FUN_00628250`), allowed by `FUN_00535610`, then `FUN_00560420` |
| 1a | 9 | 0x54ad90 ✓ | cursor item to body slot `+5` (1..10): the cursor-item check (`FUN_005490e0`), then `FUN_005606b0` |
| 1b | 9 | 0x54ae30 ✓ | as 0x1a, but `FUN_00563d20` |
| 1c | 3 | 0x54aec0 ✓ | body slot `+1` (1..10) to cursor: the slot's item (`FUN_0063bde0`) allowed by `FUN_00535610`, slot 8 also by `FUN_00567840`, then `FUN_00560cd0` |
| 1d | 9 | 0x54af50 ✓ | cursor item swapped with body slot `+5`: `FUN_005490e0`, the gates of 0x1c, then `FUN_00560f00` |
| 1e | 9 | 0x54b030 ✓ | as 0x1d for slots 4 and 5 only, no slot-8 gate: `FUN_00561220` |
| 1f | 17 | 0x54b0f0 ✓ | cursor item swapped with a stored item (`FUN_005490e0`, `FUN_00549150`; the stored one not in mode 1 or 2, allowed by `FUN_00535610`): `FUN_00561b00` |
| 20 | 13 | 0x54b1e0 ✓ | use item (`FUN_0055e170`) (`c2s_handlers.py`) |
| 21..26 | | 0x54b300.. ✓ | stack (`FUN_0055e7c0`); belt: to (`FUN_0055e9b0`), remove (`FUN_00562250`), switch (`FUN_0055eb30`), use (`FUN_0054b560` → `FUN_00562390`; its +5 is shift held, the merc drinks it; `c2s_handlers.py`) |
| 27 | 9 | 0x54b280 ✓ | identify item (`FUN_00561ed0`) |
| 28 | 9 | 0x54b650 ✓ | socket an item (`FUN_00562660`) |
| 29, 2a | 9 | 0x54b710, 0x54b790 ✓ | scroll to book; item to cube (`FUN_00549350`, `FUN_00549150`, `FUN_005628c0`; verified `plrmsg_party_unit.py`) |
| 2f, 30 | 9 | 0x54b930, 0x54b9f0 ✓ | start / end NPC chat |
| 31 | 9 | 0x54ba90 ✓ | quest message to an NPC (`FUN_005443b0`) |
| 32, 33 | 17 | 0x54bac0, 0x54bb20 ✓ | buy / sell (`FUN_00577f30`, `FUN_00579510`) |
| 34 | 5 | 0x54bba0 ✓ | Cain identifies (`FUN_00578460`) |
| 35 | 17 | 0x54bb60 ✓ | repair (`FUN_00578050`: flag 0x80000000 repairs all) |
| 37 | 5 | 0x54bc30 ✓ | identify remembered gamble item (`FUN_00552f60` item lookup, `player_data+0x6c == id`, `FUN_00578640`; verified `plrmsg_actions.py`) |
| 36 | 9 | 0x54bbd0 ✓ | hire merc (`FUN_00577fe0`) |
| 38 | 13 | 0x54bca0 ✓ | NPC action (quest/imbue/reward: `FUN_00548f80(1, npc, 0x32)`, then `FUN_00579d60`; verified `plrmsg_actions.py`) (`c2s_handlers.py`) |
| 3a | 3 | 0x54bd10 ✓ | add stat point (`FUN_00570d60`) |
| 3b | 3 | 0x54bd90 ✓ | add skill point (a skill lookup, `FUN_006439b0`) |
| 3c | 9 | 0x54be70 ✓ | select skill (let through when busy): `FUN_006439b0`, then the left or right skill kept |
| 3d | 5 | 0x54bf10 ✓ | object action (`FUN_00548f80(2, obj, 10)`, then `FUN_005845d0`; verified `plrmsg_actions.py`) |
| 3f | 3 | 0x54c070 ✓ | character phrase (`FUN_00553380`) |
| 40 | 1 | 0x54c0c0 ✓ | update quests (`FUN_00546040`) |
| 41 | 1 | 0x54c0e0 ✓ | resurrect (only when dead): `FUN_005531c0`, the passives refreshed |
| 44..47 | | ✓ | 44 staff in orifice (`FUN_0054c380` → `FUN_005852e0`; `c2s_handlers.py`); 45 refused (0x54c420: `mov eax, 3; ret 8`); 46, 47 merc interact / move (`FUN_00548f80` / `FUN_00548ef0`, then `FUN_0054c430`) |
| 48 | 1 | 0x54c590 ✓ | busy state off (`FUN_005350b0` on the player's data) |
| 49 | 9 | 0x54c5d0 ✓ | waypoint (`FUN_00584f60`) |
| 4b | 9 | 0x54c6d0 ✓ | request unit update (type ≤ 5, player self-only, `FUN_0065a590` near check, `FUN_0064c040`, sets `0x10000` at `+0xc8`; verified `plrmsg_party_unit.py`) |
| 4c | 5 | 0x54c760 ✓ | transmogrify reply (`FUN_00552f60` item lookup allowing `-1` cancel, then `FUN_0056c6a0`; verified `plrmsg_actions.py`) |
| 4f | 7 | 0x54c7c0 ✓ | click button (trade, stash, ...): `FUN_00568060` |
| 50 | 9 | 0x54c800 ✓ | drop gold (`FUN_00535510`) |
| 51 | 9 | 0x54c870 ✓ | bind hotkey (`FUN_006439b0`, `FUN_005356b0`) |
| 53 | 1 | 0x54c940 ✓ | run on: a walking player with stamina left goes to run (update flag 3) |
| 54 | 1 | 0x54c990 ✓ | run off: a running player walks (update flag 2) |
| 58 | 3 | 0x54c9c0 ✓ | quest completed (`FUN_0065c360` on the player's quest flags) |
| 59 | 17 | 0x54ca10 ✓ | move unit (a monster of the player's: `FUN_00641530`, `FUN_00648730`) (`c2s_handlers.py`) |
| 5d | 7 | 0x54c2a0 ✓ | party screen action ≤ 10 with a player id and a byte (`FUN_005a6000`, returns its status; refused when `FUN_0053fd10` says so: bit 16 of `*(*(game+0x1d28)+8)`, fatal abort on null `game+0x1d28`; verified `server_loop_helpers.py`, `plrmsg_party_unit.py`) |
| 5e | 6 | 0x54c300 ✓ | party screen action ≤ 10 with a player id (`FUN_005a6000` with flag 0, returns 0; also refused when `FUN_0053fd10` says so; verified `plrmsg_party_unit.py`) |
| 5f | 5 | 0x54cd50 ✓ | where the client thinks it is: with no skill in use and alive, at 0xf..0x2d off (`FUN_006417f0`) without state 0x6c it is put there (`FUN_0054cb10` finds a way, `FUN_0054cc40` jumps and sets 0x6c for a while) or else told to come back (`FUN_00548010`); under 5 nothing; at any other distance it walks or runs there when it has no target. d2d's host takes no position (replaced.tsv) |
| 60 | 1 | 0x54ce70 ✓ | swap weapons (`FUN_005616a0`) |
| 61, 62 | 3, 5 | 0x54d430, 0x54bc00 ✓ | merc item (`FUN_00574ec0`); resurrect merc (`FUN_00579c00`) |
| 63 | 5 | 0x54d520 ✓ | item to belt (`FUN_0062bad0`) |
| 66 | var | 0x54d740 ✓ | warden reply: accepted and dropped (`xor eax, eax; ret 8`) |
| 67, 68 | 46, 37 | (not in the table) | join game |
| 69 | 1 | | leave game |
| 6d | 13 | | ping |

## Server → client

The client's table `DAT_007114d0`: 12 bytes an id, `{handler, size,
second handler}` for 0x00..0xb5 (−1 variable; `0x45c900` is the no-op).
Ids 0x0c..0x10, 0x17, 0x24, 0x25, 0x4c, 0x4d have a unit handler
third; the table beyond 0xae holds other data.

Each id checked against its handler (read with tools/emu, 12 bytes an id)
and the callee it hands the packet to; a handler that's a bare `ret` is
ignored by the client, `0x45c900` a no-op:

| Id | Size | What (community names, checked) |
|---|---|---|
| 00..06 | 1, 8, 1, 12, 1, 1, 1 | loading (no-op), game flags (`FUN_0044dc70`, byte +7), load done (`FUN_00477da0`: the answer sent), load act (`FUN_0044e100`), load complete (`0x45c9a0`), unload (`0x44c880`: the act freed), exit (`0x45ca60`) |
| 12..14 | 26, 14, 18 | ignored (bare `ret`) |
| 07, 08 | 6 | map reveal / hide |
| 09 | 11 | assign warp |
| 0a | 6 | remove unit |
| 0b | 6 | handshake |
| 0c | 9 | monster hit |
| 0d | 13 | player stop |
| 0e | 12 | object state |
| 0f, 10 | 16 | player moves (to x, y / to unit) |
| 11 | 8 | report kill |
| 15 | 11 | reassign player (position) |
| 18..20 | 15, 2..6, 10 | life / mana, gold, experience, attributes |
| 21..23 | 12, 12, 13 | item skill, skill level, set skill |
| 26 | var | chat |
| 27..2a | 40, 103, 97, 15 | NPC info, quest info, game quest info, NPC transaction |
| 2c | 8 | play sound |
| 3e, 3f | var, 8 | item stats; stackable used |
| 42 | 6 | clear cursor |
| 45, 54, 66 | 13, 3, 7 | ignored (bare `ret`) |
| 47, 48 | 11 | relators |
| 4c, 4d | 16, 17 | unit casts a skill (on unit / at x, y) |
| 4e, 4f | 7, 1 | merc for hire; merc list |
| 51 | 14 | assign object |
| 52 | 42 | player quest info |
| 53 | 10 | darkness |
| 57 | 14 | monster enchants |
| 58 | 7 | open UI |
| 59 | 26 | assign player |
| 5a | 40 | event messages |
| 5b, 5c | var, 5 | player joins / leaves |
| 60 | 7 | town portal state |
| 63 | 21 | waypoints |
| 67..6d | 16, 21, 12, 12, 16, 16, 10 | monster move, move to unit, state, update, action, attack, stop |
| 76, 77 | 6, 2 | player in proximity; button actions |
| 81, 82 | 20, 29 | assign merc; portal owner |
| 89..8f | 2, 6, 6, 11, 7, 10, 33 | unique event (`0x46b630`, number under 0x14), NPC wants to talk (`FUN_004b3380`), player relationship (roster +0x30 byte, `0x47a350`), relationship update (the roster's relation word, `FUN_0047a370`), assign to party (roster +0x22, `0x47a330`), corpse (a roster id, `FUN_0047a3d0`), pong (the ping times, `0x44cdb0`) |
| 94..97 | var, 13, 9, 1 | skill levels, life / mana / stamina, walk verify, weapon switch |
| 9c, 9d | var | item in the world / owned |
| 9e..a0 | 7, 8, 10 | merc attributes |
| a7..a9 | 7, var, 7 | delayed state, set state, end state |
| aa | var | add unit |
| ab, ac | 7, var | monster heal; assign monster |
| ae | var | warden |

## What d2d takes from this

- The **message shapes** for `Command` (client → server): walk / run to
  x, y or a unit, left / right skill at x, y or on a unit, interact
  (operate) with a unit, pick up / drop / move items, stat and skill
  points, select skill, NPC chat, buy / sell, waypoint, swap weapons. Units
  are named by (type, id), never by index.
- The **events** (server → client): unit added / removed, moves, casts,
  hits, state changes, life / mana, items in the world or owned, sounds.
- The **tick**: game frames at 1000 / 25 = 40 ms; commands are queued and
  applied inside the frame; outgoing updates are flushed after it.
- Not taken: the byte-exact layouts, Warden, the save upload. Those belong
  to a later D2GS codec.

d2d's `cmd::UseItem` is 0x20 (use an inventory item); right-clicking a
belt potion sends it too, where game.exe sends 0x26 with the item's id.

The field layouts of the gameplay packets (both directions), what the
client works out for itself, and how they map onto d2d's View:
net-packets.md.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00478590`, `FUN_004785d0` | a 5-byte or 1-byte packet queued | sends each C->S packet through NetGame::send |
