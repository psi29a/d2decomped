# The server side of the messages: fifteen handlers and senders run

Issue #1271's PlrMsg.cpp handlers and SCmd.cpp senders, run in
`tools/emu/plrmsg_verbs.py` and `tools/emu/scmd_unit_sends.py`. Both use
made-up units and tables and hook the callees they don't name, so a hooked
callee's work isn't claimed. network.md has the packets' layouts.

## The command handlers (PlrMsg.cpp)

Each takes the game, the player, the packet and its size, and answers 0 done,
1 to 3 refused. "Size" below is the packet with its id; a wrong one is 3.

| Function | C->S | What it checks, in order | d2d |
|---|---|---|---|
| `FUN_0054a420` | (chat) | 1 when the player's interaction is a player's (kind 0) that exists and isn't the one asked | `World::hand_out_announced`: a chat line skips one in a trade unless it's their partner's |
| `FUN_0054b930` | 0x2f, size 9 | the monster with that id (1); an NPC control (3); the same act (2); within 10 subtiles on each axis (1); then the chat `FUN_00572e60` | differs: `cmd::Chat` checks neither act nor reach |
| `FUN_0054bac0` | 0x32, size 17 | none: npc, item, the third word's bits 16..30, its low 31 bits, the cost and its bit 31 go to `FUN_00577f30` | its own command, `cmd::Buy` {item, fill} |
| `FUN_0054bd10` | 0x3a, size 3 | stat below 16, points (byte + 1) at most 100; one `FUN_00570d60` a point, 2 at the first that fails (no stat 4 left, or a stat past 3) | agrees: `rules::spend_stat_points` |
| `FUN_0054bd90` | 0x3b, size 3 | a skill in the table (2); the class's, its level, stat and prerequisite gates (3, `FUN_00549490`); under maxlvl, 20 when under 1 (2); a point to spend (`FUN_00570080`, 2) | agrees: `rules::can_learn`, `learn_skill` |
| `FUN_0054be70` | 0x3c, size 9 | a skill in the table, on the unit's list with that item, at a level above 0 (3); then `FUN_005701b0` sets the hand and `FUN_00622f10` / `FUN_00622ea0` keeps it | differs: `cmd::SelectSkill` takes any id |
| `FUN_0054bf60` | 0x3e, size 5 | the item with that id (1); one that is neither in the inventory nor on the cursor: same act (2), within 10 (1); `FUN_00544840` then acts only on one that is | agrees for `bkd ` |
| `FUN_0054c800` | 0x50, size 9 | not while busy in a trade with a player (3); the player's own id, amount 0 to the gold carried and to level x 10000 (3); 0 drops nothing; else `FUN_0055a090` makes the piles | agrees: `cmd::DropGold` |
| `FUN_0054ce70` | 0x60, size 1 | an expansion game (3); nothing while a skill is current or the player is dying or dead; 3 when the switch `FUN_005616a0` fails and says so | fixed: d2d switched mid-skill (weapon-switch.md) |

Notes:

- `FUN_006446c0`, the prerequisite walk under `FUN_006447d0`, matches a
  skill node's row pointer (its +0), and reads the levels without gear.
- `FUN_00544840` also has a branch for an item code `trs `
  (`FUN_0059d6a0`); the loaded item tables hold no such code.
- `FUN_00570080` takes `skpoints` (row +0x170) as the cost; no class skill
  has one in the loaded tables, so d2d's one point holds.

Differences left in d2d (no way to reach either from its client is traced):

- `cmd::SelectSkill` should be refused for a skill at level 0
  (`FUN_0054be70`). `apps/d2d/session/walk.cpp` sends its skillbar's pick
  every frame it differs from the header, so a bare refusal in the server
  would be re-sent; the client has to take the header back first.
- `cmd::Chat` should ask the NPC within 10 subtiles in the same act
  (`FUN_0054b930`). d2d also opens talks its own way (its comment in
  `World::apply`).

The walk up to a skill's target holds no skill, so game.exe switches weapons
during it, as d2d does: `FUN_00549ba0` hands the skill's id to `FUN_00548a50`
as the pending marker, `FUN_00548a50` calls `FUN_00580a70` with skill 0, and the
walk's start (`FUN_0057f190` -> `FUN_0057f090`, 0x57f11f) clears the used skill
(`FUN_00620210(unit, 0)`). The skill is set when the walk's end starts it
(`FUN_00580c20`, 0x580e01). `uv run python skill_walk_hold.py --mutation-check`;
`tests/game/test_swap_mid_skill.cpp`.

## The senders (SCmd.cpp)

Each takes the client in ECX and queues through `FUN_0053b280`.

| Function | Id, size | Bytes | d2d |
|---|---|---|---|
| `FUN_0053c230` | 0x18, 15 | bits, LSB first: id 8, life 15, mana 15, stamina 15, two regen bytes 7 each, x 16, y 16, two corrections 8 each; `FUN_0045d900` reads them back | no such packet (its View) |
| `FUN_0053cdf0` | 0x7f, 10, when `FUN_0053cd80` says it changed; 0x90, 13, for a player more than 50 (`FUN_006416d0`) from the client's | 0x7f: +1 player, +2 life percent capped at 0xffff, +4 id, +8 level id. 0x90: +1 id, +5 x, +9 y | the roster's percent agrees (below) |
| `FUN_0053cef0` | 0x9d, 13 + the item's bits | +1 action, +2 size, +3 category, +4 item id, +8 owner's type, +9 owner's id (6 and -1 with none), then the bits; the item's flag is set while packed and put back, then its contents follow (`FUN_0053ea50`) | no such packet |
| `FUN_0053d6d0` | the DL byte, 7 | +1 u8, +2 u32 | `ev::OpenUI` shut for 0x62 |
| `FUN_0053d740` | the DL byte, 15 | +1 its fourth word's byte, +2 the first's, +7 the third, +11 the second; +3..6 unwritten | `ev::TradeResult` for 0x2a |
| `FUN_0053d940` | 0x61, 2 | +1 the cinematic | `World`'s `movie` |

The life percent is `FUN_00621f20`: (life >> 8) x 100 / (max life >> 8),
0 with no whole point of max. `World::view`'s roster row gives the same
(`tests/game/test_scmd_life_percent.cpp`).

## How it was checked

- `uv run python plrmsg_verbs.py --mutation-check`,
  `uv run python scmd_unit_sends.py --mutation-check`.
- Frozen answers, read by tests that need no game data:
  `tests/plrmsg_verbs_cases.inc` (`tests/game/test_plrmsg_verbs.cpp`: stat
  points, skill points, dropped gold) and
  `tests/scmd_life_percent_cases.inc`. The weapon switch's gate:
  `tests/game/test_swap_mid_skill.cpp`.
- Those agreements are with d2d's rule functions and `World`, not with its
  packet parsing: d2d's commands aren't game.exe's bytes.

Not covered: what each hooked callee does (the chat, the buy, the switch,
the gold piles, the item's bits); the gold taken from a purse already past
its cap; `FUN_0053cd80`'s change test.
