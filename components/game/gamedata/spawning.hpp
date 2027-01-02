// SPDX-License-Identifier: GPL-3.0-or-later
// A game's rooms in play and what they spawned (Spawning), room by room as
// they come up round the players. Levels only by pointer and reference: the
// level itself is level.hpp's.
#pragma once

#include "gamedata.hpp"

#include <marker_records.hpp>
#include <monsters.hpp>
#include <rules.hpp>

#include <array>
#include <bitset>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace d2d::drlg {
struct Dt1File;
}  // namespace d2d::drlg

namespace d2d::game {

struct Level;
struct Monster;

// A level's preset object groups in one room (Level::group_rooms, Spawning::LevelState::group_rooms):
// its seed before and after its monsters, the objrgn draw and each object made (objects.txt id, level subtile).
struct GroupRoom { std::uint32_t pre = 0, post = 0, rgn = 0; std::vector<std::array<int, 3>> made; };

// A game's monster spawning (docs/research/re/monsters.md "When a room
// populates"). game.exe populates a room once, the tick after it first
// comes into play (FUN_0052d160): the rooms one step from the player's in
// its near list, across a level's edge and a warp too. Every level's
// region is made at game start; the game seed then takes three more steps
// (the object seed, sunitproxy, quests) before the first room rolls on it.
struct ObjectRooms;                                     // objgroups.cpp
struct Spawning {
    Spawning();
    Spawning(const Spawning&);
    Spawning(Spawning&&) noexcept;
    Spawning& operator=(const Spawning&);
    Spawning& operator=(Spawning&&) noexcept;
    ~Spawning();

    // A level's tile that a later room of the level next door re-picked (FUN_0066e740 -> FUN_0066d820, on
    // the owner room's seed and DT1s): its cell (level-relative), layer, orientation after the merge, word,
    // the tile before and after (the owner level's DT1s), and the step (room_order) of the room that re-picked it.
    struct Repick {
        int x, y, layer, orient;
        std::uint32_t word;
        const d2d::drlg::Dt1File* old_file;
        int old_index;
        const d2d::drlg::Dt1File* file;
        int index;
        std::size_t step;
        bool operator==(const Repick&) const = default;
    };
    struct LevelState {
        LevelState();
        LevelState(const LevelState&);
        LevelState(LevelState&&) noexcept;
        LevelState& operator=(const LevelState&);
        LevelState& operator=(LevelState&&) noexcept;
        ~LevelState();

        std::vector<d2d::rules::Spawn> spawns;             // every spawn so far, level-relative subtiles
        std::vector<int> spawn_slots;                      // by `spawns` index: where it landed in the level's monster list, -1 none
        std::vector<bool> rooms_up;                        // by Level::rooms index: its room1 made (and populated)
        // Which populated rooms currently have a server room1. FUN_0052d240
        // may drop one without clearing `rooms_up`: returning rebuilds its tiles,
        // but the stored units, rather than the preset population, come back.
        std::vector<bool> live;
        std::vector<std::uint8_t> idle_sweeps;              // FUN_0061a790's room1 +0xc, saturated for d2d
        std::vector<std::size_t> order;                    // Level::rooms indices as they came up
        std::vector<std::size_t> client_order;             // the same, each batch in made order (Level::drawn)
        // The level's object placement as it stands (objgroups.cpp): objrgn's
        // record of it, the units' collision so far; each room's object
        // groups (by Level::rooms index) and its seed after its monsters,
        // what a stand draws on.
        std::shared_ptr<ObjectRooms> objects;
        std::vector<GroupRoom> group_rooms;
        std::vector<d2d::rules::Rng> room_seeds;
        std::vector<bool> seeds_laid;                      // the camp's (keep_camp_seeds): by room index, its seed laid as it came up
        // A room's room1 seed stepped before it populated: a water monster's
        // party searching the room its leader stands in (FUN_005b2700).
        std::vector<std::optional<d2d::rules::Rng>> early_seeds;
        // Gold piles its gold placeholders made (InitFn 28, FUN_00559300), not yet
        // on the floor: level subtile x, y and the coins. World::drop_new_gold takes them.
        std::vector<std::array<int, 3>> gold;
        // Its tiles a room next door re-picked (relevel: that level's lay), by the level whose room did.
        std::map<const Level*, std::vector<Repick>> repicked;
        // By Level::rooms index, room1 +0x38: the ids of the last four units to start dying in it, next at
        // +0x14 (FUN_0061afa0). A room1 made again starts it empty (FUN_00619890 clears it; id 0 is no unit).
        struct DyingRing { std::array<int, 4> ids{}; std::uint8_t next = 0; };
        std::vector<DyingRing> dying;
    };
    int difficulty = 0;
    d2d::rules::Rng game;
    // The game's object seed (game +0x10f0, FUN_00546c60): every room's
    // objects, shrines, chests and every container opened step it, game-wide.
    d2d::rules::Rng objects;
    // The sunitproxy seed (FUN_00536070: {a game seed step, 666}, game
    // +0x1d24 +8, FUN_00536b40): the hire lists and the vendors' stock roll on it.
    d2d::rules::Rng proxy;
    d2d::rules::Rng quests;                 // the quests' seed (game +0x10f4 +0x18): its timers and drops (FUN_005438b0)
    std::vector<d2d::rules::Region> regions;               // by Levels.txt Id
    // A level's region (its monsters' looks, rules::region_sets), none off the list.
    d2d::rules::Region* region(int level_id) { return level_id >= 0 && std::size_t(level_id) < regions.size() ? &regions[std::size_t(level_id)] : nullptr; }
    std::unordered_map<const Level*, LevelState> levels;
    // The game's unit id counters (FUN_00552ee0, game +0x90 + type x 4, each from 1):
    // monsters +0x94 (Fight's monsters and pets, the NPCs), objects +0x98.
    int next_monster_id = 1;
    // Every unit that can start dying, with the level it stands on (Fight::tick sets it: its monsters, the
    // heroes' pets and mercs), and the last Monster::death_seq put on a room's ring.
    std::function<void(const std::function<void(const Level&, const Monster&)>&)> each_unit;
    std::uint64_t deaths_rung = 0;
    std::uint32_t next_object_id = 1;
    // An NPC or object made (FUN_00555230): its unit id from its type's counter.
    void number_npc(const Npc& npc);
    // Each room populate() ran, in order (FUN_0052d160 makes a room's units whole before the
    // next room's): the level's NPCs it made (Level::npcs indices; its objects are numbered
    // as made) and its spawns' range. Fight::rooms_up numbers the NPCs, then makes the spawns.
    struct Populated { const Level* level = nullptr; std::vector<std::size_t> npcs; std::size_t spawns_from = 0, spawns_to = 0; };
    std::vector<Populated> populated;
    // Room1 creation is act-wide in game.exe: FUN_0061b190 can walk a near
    // list containing rooms from either side of a level edge. Preserve that
    // order so shared tiles see only rooms which were already up.
    std::vector<std::pair<const Level*, std::size_t>> room_order;
    std::bitset<128> superuniques;                         // spawned this game (game +0x1d30)
    // a5q2's cages up so far (its record's data +0x86 / +0x8c, game-wide):
    // level id, spot (level subtiles).
    std::vector<std::array<int, 3>> rescue_cages;
    int tomb_symbols = 0;                                  // the Summoner's symbols handed out (FUN_0059d720: record 13 +0x3a)
    // The game's quest words (World::game_bits, a d2d::rules::QuestBits), as
    // the town markers' inits read them (FUN_00544760).
    std::array<std::uint8_t, 96> game_quests{};
    // The Seven Tombs record (13, FUN_00543640): +9 open, +0xc its state, as a2q4's palace inits read it.
    bool tombs_open = false;
    // Off only for tools/emu's bare games, which have no quest records (objgroups.py QUEST_STUBS): a2q4's palace
    // InitFns (18 0x5448b0, 19 0x5448e0) find none and make nothing.
    bool quest_records = true;
    int tombs_state = 0;
    std::uint8_t room_sweep_frame = 0;                      // FUN_0052d870 calls FUN_0052d240 every 12th frame
    // a3q5's record 0x13, its data +0xc: Khalim's Will done by a player at the
    // join (word 0x12 bit 0, FUN_005bb480): the compelling orb comes up broken.
    bool orb_smashed = false;
    // The Chaos Sanctuary's seals are broken (a4q2 data +0x13): none of its rooms fills with monsters any more.
    bool seals_broken = false;
    // a3q7's +0xd4 (LAB_005bd2c0): the game's first player has seen the Dark
    // Wanderer (word 0x20 bit 0), its data +1 cleared: InitFn 43 makes none.
    bool wanderer_seen = false;
    // Quest-record marker fields that outlive the levels containing them.
    d2d::rules::MarkerRecords marker_records;
    const Level* room_level = nullptr;                     // the player's room
    int room = -1;
    // One act's client status-2 list (act +0x294, FUN_0061b210 adds at its
    // tail) and FUN_0061b920's state: cursor (+0x460), frames to the next
    // bring-up (+0x45c) and room1s made since (+0x98).
    struct ClientRing {
        std::vector<std::pair<const Level*, std::size_t>> list;
        std::optional<std::pair<const Level*, std::size_t>> cursor;
        std::uint8_t countdown = 5;
        std::uint8_t made = 0;
    };
    std::array<ClientRing, 5> client_rings;
};
Spawning start_spawning(const GameData& game_data, int difficulty);
// The player at (x, y), cells, in `level`: rooms coming into play round the player's room populate, newest
// first.
std::vector<std::pair<const Level*, std::size_t>> player_moved(const GameData& game_data, Spawning& spawning, const Level& level,
                                                                 float x, float y, bool arrived);
struct RoomPosition { const Level* level; float cell_x, cell_y; };
// A client frame's FUN_0061b920: one room of each active act's status-2 list
// without a room1 comes up each 5 frames. With `players`, each active act's
// list is synced across all players in that act before stepping.
void step_client_ring(const GameData& game_data, Spawning& spawning,
                      std::span<const RoomPosition> players = {});
// `may_free` false (room_may_go said no): it still ages, but isn't released.
bool age_live_room(Spawning::LevelState& state, std::size_t room, bool held, bool may_free = true);
// FUN_0061ba30, the gate FUN_0061a3f0 puts on freeing a room1: not pinned (flag 0x400000), its room2 past
// status 1 (`room_near`: within a player's depth-1 near set), and in a town or the Arreat Summit every room
// of the level past status 1 (`level_near`: some room of the level is within one).
bool room_may_go(int level_id, bool pinned, bool room_near, bool level_near);
// FUN_0052d240: every twelfth server frame, age live room1s not held by a
// player's depth-1 near set and release those older than ten sweeps. Returns
// the rooms whose tiles were dropped; their population stays stored. `pins`: the
// rooms holding an open town portal's ends (FUN_0061aed0), kept up while it stands.
std::vector<std::pair<const Level*, std::size_t>> sweep_idle_rooms(const GameData& game_data, Spawning& spawning,
                                                                    std::span<const RoomPosition> players,
                                                                    std::span<const RoomPosition> pins = {});
// Where a missile in the room holding (x, y) cells can be: that room's rect, then its near list's, act subtiles
// {x, y, w, h}.
std::vector<std::array<int, 4>> missile_rooms(const GameData& game_data, const Level& level, float x, float y, const Spawning* spawning = nullptr);
// FUN_00463740: the room holding (x, y), subtiles off `level`'s origin, among
// room `from`'s own and its near list's (neighbour levels' rooms too).
struct NearHolder { const Level* level; std::size_t room; };
std::optional<NearHolder> near_room_holder(const GameData& game_data, const Level& level, std::size_t from, int x, int y, const Spawning* spawning = nullptr);
// Where a Teleport to subtile (x, y), off `level`'s origin, lands: Level::warp_spot on subtiles a
// room holds, never outside the map. None, also when no room holds (x, y).
std::optional<std::pair<int, int>> room_warp_spot(const GameData& game_data, const Level& level, int x, int y, const Spawning* spawning = nullptr);
// May a player's Leap start for the point (to_x, to_y), subtiles off `level`'s origin, from (from_x, from_y) cells:
// the point in the caster's room or its near list, not in a town room unless the skill is InTown.
bool leap_point_open(const GameData& game_data, const Level& level, float from_x, float from_y, int to_x, int to_y, bool skill_in_town,
                     const Spawning* spawning = nullptr);
// The automap's rooms (FUN_00459020): the one holding (x, y) cells and its
// near list (FUN_00619790), itself included, in the list's order: each
// room's level, its index (Level::rooms, or a preset level's 8x8 room in
// the order they're split, row by row) and its rect in act tiles.
struct AutomapRoom { const Level* level; int room; int x, y, width, height; };
std::vector<AutomapRoom> automap_rooms(const GameData& game_data, const Level& level, float x, float y);

// Every room of the level populated at once, newest first: tools/emu
// monsters.py's order, for diffing against game.exe (drlg-dump monsters).
// The rooms come up `came_up` (Level::rooms indices) first, the rest in list
// order. Returns each room in the order populated with its first spawn's
// index; `done` hears of each room as it's populated.
std::vector<std::pair<std::size_t, std::size_t>> populate_level(const GameData& game_data, Spawning& spawning, const Level& level,
                                                                 const std::vector<std::size_t>& came_up = {},
                                                                 const std::function<void(std::size_t)>& done = {});

}  // namespace d2d::game
