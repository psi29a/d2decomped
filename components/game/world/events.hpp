// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <quest.hpp>
#include <rules.hpp>
#include <shake.hpp>

#include <array>
#include <cstdint>
#include <string>
#include <variant>
#include <vector>

namespace d2d::game {

struct Level;

// What the server tells the client (the S -> C side, network.md).
namespace ev {
// The player's level changed (`from`): a crossing or warp (`keep_map`:
// the automap stays open) or a respawn. `warp`: put there at once, as the
// host's S->C 0x15 with flag 1 (FUN_00554ea0's 0x10000), not a walk over an edge.
// warp_skill: the player's current skill (skill list +0x10) has Skills.txt warp, which skips the warp's fade.
struct LevelChanged { const Level* from = nullptr; bool keep_map = false; bool warp = false; bool warp_skill = false; };
// The player put somewhere at once in its level (a Teleport, Dragon Flight:
// FUN_00554ea0's flag 0x10000, the host's S->C 0x15).
struct Reassigned {};
// A Thunder Storm bolt struck (its client do 84, FUN_004e3c50): the
// weather's lightning (FUN_00472c50).
struct Lightning {};
// Client control missile effects, started once on receipt (FUN_0046ba50,
// FUN_0046b290); carried by the native view codec too.
struct Quake { d2d::rules::Quake quake; };                 // the screen shakes (FUN_00476a80): a show's (client/shows.cpp)
struct QuestQuake { d2d::rules::QuestQuake::Kind kind = d2d::rules::QuestQuake::andariel; };
// Arrived at an object or NPC that opens a panel (game.exe's 0x58 "open
// UI" and the NPC interaction).
// A talk carries the NPC's quest messages for the player (quest.hpp).
struct OpenUI { enum Kind { stash, waypoint, talk, trade, hire, shut, unclickable } kind = stash; int npc = -1; std::vector<d2d::rules::QuestMsg> quest; };
// An object's message for the player (S->C 0x27 mode 2: the Moldy Tome's
// 127): the speech box plays it, and the client answers it heard.
struct Speech { int npc = -1; int string = 0; };
// A quest's log state sent again (S->C 0x5d, no flags): the Quest Log button.
struct QuestNews { int quest = 0; int state = -1; };   // S->C 0x5d's quest and state byte (the record's log); -1 the View's
// Every quest's log state (S->C 0x52), cmd::UpdateQuests' answer.
struct QuestLogs { d2d::rules::QuestLogStates states{}; };
// A quest's music sequence (rules::QuestMusic): the level's song fades out
// now, `sound` plays `jingle_ms` on, the song comes back `back_ms` on (from
// its Block 1 cue with `from_block`); 0 / 0: the sound at once, the song on.
struct MusicCue { int sound = 0; int jingle_ms = 0, back_ms = 0; bool from_block = false; };
// A store buy or sale the server refused, or a merc resurrect's answer (S->C 0x2a's
// result, rules::Trade); `npc` the resurrect's NPC (-1: the store's).
struct TradeResult { d2d::rules::Trade result = d2d::rules::Trade::no_gold; int npc = -1; };
// The ambient's dip to black starts (FUN_0046ae50, rules::AmbientDip): its
// frames and the level it's for.
struct AmbientDip { int fade_in = 0, hold = 0, back = 0, level = 0; };
// The item panel (S->C 0x58 {unit, kind}, FUN_004c0550): 0 an object's
// opens (the orifice, FUN_0059dc70); for an open one 1 shuts it, 4 takes
// the wait box down, 5 the item's gone in (FUN_005852e0), 6 an NPC's
// service done / 7 refused (FUN_00579d60).
struct ServiceResult { int npc = -1; int kind = 1; };
// The Cairn Stones' order, each stone 0..4 (StoneAlpha..StoneLambda), for
// the deciphered scroll (S->C 0x50 subtype 4, FUN_00593cb0).
struct StoneOrder { std::array<int, 5> order{}; };
// A line for everyone in the game, wherever they are (a LAN game's chat
// and news): typed chat, who joined or left, who was slain; or for one
// player, a party line (S->C 0x5a event 7, FUN_005a5690: `sub` its type,
// FUN_0049e8f0's table; `name` the player it names) or the hostility
// cooldown notice (S->C 0x5a event 0x10, FUN_00566d90).
// speaker: a chat line's player id on the host (World::hand_out_announced), not on the wire.
struct Message { enum Kind : std::uint8_t { chat, joined, left, slain, party, hostile_cooldown } kind = chat; std::string name, text; int sub = 0, speaker = -1; };
// A unique event (S->C 0x89 {event}, FUN_00545760 to every client): the
// client's quest event table 0x7129d8 runs it; 3, the staff in the orifice
// (FUN_0059dd80): its light show (0x46b100).
struct UniqueEvent { int event = 0; };
// An item's use cursor (S->C 0x3f, FUN_005be130: books.txt pSpell 1's first step): an Identify scroll or tome
// read through its skill; the client picks the item to identify with it (C->S 0x27, FUN_005be230).
struct UseCursor { int item = -1; };
}  // namespace ev
// What the World said, one of them. A type of its own, so world.hpp can name it without reading them.
struct Event : std::variant<ev::LevelChanged, ev::Reassigned, ev::Lightning, ev::QuestQuake, ev::OpenUI, ev::Speech, ev::QuestNews, ev::MusicCue, ev::TradeResult, ev::AmbientDip, ev::ServiceResult, ev::Message, ev::StoneOrder, ev::UniqueEvent, ev::UseCursor, ev::Quake, ev::QuestLogs> {
    using variant::variant;
};

}  // namespace d2d::game
