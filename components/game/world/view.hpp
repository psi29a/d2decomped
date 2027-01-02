// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "events.hpp"

#include <ai/units.hpp>
#include <character.hpp>
#include <cues.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata/gamedata.hpp>
#include <hire.hpp>
#include <level.hpp>
#include <light.hpp>
#include <loot.hpp>
#include <motion.hpp>
#include <npc.hpp>
#include <overlays.hpp>
#include <quest.hpp>
#include <rules.hpp>
#include <sequences.hpp>
#include <vendor.hpp>

#include <array>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::game {

using QuestNoticeSerials = std::array<std::uint64_t, d2d::rules::kQuestLogCount>;

// Latest recoverable panel events for this LAN player. Serial zero means
// there is no event to recover for that panel.
struct LanPanelEvents {
    std::uint64_t stash = 0, orifice = 0;
    int orifice_npc = -1, orifice_kind = -1;
};

// What a client is told after each tick (the S -> C side, network.md):
// everything it draws and clicks on. In-process these are copies; a LAN
// host sends them as bytes (encode_view, replication.cpp): a monster's
// look and state only (wire::monster_look / monster_state); the character
// in sections: its header (5), its stats and skills (7), and one for its
// items, the item in hand and the store (6), resent whole when any of them
// changes. Levels are pointers into the shared GameData: the map seed gives
// every machine the same map, but a joiner's rooms (and so its NPC lists)
// may come up otherwise (npc_keys).
struct View {
    const Level* level = nullptr;
    UnitState player;
    float path_target_x = 0, path_target_y = 0;  // player's path +0x10 / +0x12 (SP1), for FUN_006238c0's facing
    bool running = false, dead = false;
    bool poisoned = false;                 // a monster's poison on the player (the life globe's green, state 2)
    bool chilled = false;                  // a monster's cold on the player (state 11, its blue)
    bool stamina_blue = false;             // a stambarblue state on the player (staminapot, shrine_stamina): the stamina bar full and blue (FUN_004975b0)
    bool stamina_shrine = false;           // state 0x88 (shrine_stamina) on it: the stamina text blue too
    bool uninterruptable = false;          // state 0x36 on it (Fight::uninterruptable: a whirl, a leap): the grid's items red
    // With a healthpot / manapot (state 100 / 0x6a) on the player: the
    // client's stat 0x4a / 0x1a, the percent of the max at the potion's end
    // plus the gear's regen, for the globes' preview (FUN_00496f80 /
    // FUN_00497110; rules::life_end_percent); 0 without.
    int life_preview = 0, mana_preview = 0;
    int curse = -1;                        // a monster's curse on the player (Fight::curses): its skill, -1 none
    d2d::rules::OneShots one_shots;        // the player's one-shot overlays (Hero::one_shots)
    bool stunned = false;                  // a monster's Smite on the player (state 21)
    int pmode = -1;                        // Fight::pmode: A1, GH, BL, DT, DD ... (-1 none)
    float prate = 1.f;
    // A get-hit as the client draws it (FUN_00463390): the server's end, a knockback slide (drawn GH, not stepped), the FHR.
    std::uint32_t pmode_until = 0;
    bool knocked = false;
    int fhr = 0;
    int walk_percent = 100;                // a walk's / run's % (World::walk_percent): its animation's rate
    bool hostile_to_us = false;            // a player in the game hostile to ours (relation bit 8 their way: FUN_0047a560's roster walk)
    int armor_pool = 0, armor_max = 0;    // Bone / Cyclone Armor's stats 0x84 / 0x85 (256ths): its layers' tier (rules::ArmorOverlays)
    // Maul's or Feral Rage's charges showing (States setfunc 16, rules::stacked_overlay_rows): stat 169 and calc2; 0 none.
    struct Stacks { int count = 0, max = 0; bool operator==(const Stacks&) const = default; };
    Stacks stacks{};
    int stance_rate = 100;                 // a stand's (NU, TN) animation %: Hero::other_rate, 15..175 (FUN_00623f50)
    std::vector<d2d::rules::SeqFrame> seq;   // an SQ skill's frames while it plays
    std::uint32_t seq_frame_ms = 40;
    int seq_loop = 0;                          // rules::seq_row's
    GameData::Appearance gfx{};               // what the character wears
    // fhr: its faster hit recovery (merc_fighter), for its get-hit's drawn frame; states: its aura states (Fight::aura_states_on)
    // id: its Monster::id; type: its MonStats row (the client's searches, input.cpp)
    struct Merc { UnitState unit; const Npc* npc = nullptr; std::string_view mode; int fhr = 0; d2d::rules::OneShots one_shots; std::vector<std::string_view> states; int id = -1, type = -1; };
    std::optional<Merc> merc;
    // The Hireling screen's numbers (FUN_0048a990): level, experience and the
    // next level's, strength, dexterity, damage, defense, the resistances
    // (fire, lightning, cold, poison), life now and its most; its MonStats row.
    struct MercSheet {
        int level = 0, str = 0, dex = 0, min = 0, max = 0, defense = 0, life = 0, max_life = 0, cls = 0;
        std::int64_t exp = 0, next = 0;
        std::array<int, 4> res{};
        // Each value's text colour, in the screen's order: experience, level,
        // next, strength, dexterity, damage, defense, fire, cold, lightning,
        // poison, life.
        std::array<int, 12> colour{};
    };
    std::optional<MercSheet> merc_sheet;
    std::vector<d2d::d2s::Item> merc_items;   // what the merc wears, for the Hireling screen's slots
    // pettype: its skill's Skills.txt pettype (PetType.txt row); life: percent.
    struct Pet { Npc npc; UnitState unit; std::string_view mode; std::string_view pettype; int life = 100; d2d::rules::OneShots one_shots; int fhr = 0;
                 std::vector<std::string_view> states; int id = -1; std::uint32_t owner = 0; int type = -1; int fade = -1; };   // fade: rules::fade_effect of its stat 181 and items; fhr: a party merc's (its items', merc_gear), for its get-hit; states: its own aura's and the friendly auras' over it; id: its Monster::id (a merc's may be -1); owner: its player's id; type: its MonStats row
    std::vector<Pet> pets;                 // the player's summons on this level
    std::vector<Pet> party_pets;           // the other players' mercs ("hireable") and summons on it (local co-op; life unused)
    std::vector<Monster> monsters;         // the level's
    // motion_z: in pixels, negative up (gfx.md "The motion record": draw z = -z); a client spark's (client/sparks.hpp).
    struct Shot { const GameData::MissileInfo* info = nullptr; float x = 0, y = 0; int dir = 0; std::uint32_t born = 0; int sound = 0; int anim_rate = 0; int motion_z = 0;
                  std::uint32_t dies = 0;      // when its Range runs out (a ground fire's frames left, rules::ground_fire_frame), 0 unknown
                  std::optional<d2d::rules::Rng> client_seed;   // its client unit's seed as made (Missile::client_seed), none yet
                  d2d::rules::MotionRecord motion;              // its motion record as launched (Missile::motion)
                  int light = -1;                               // its light radius now (Missile::light), -1 its row's
                  std::uint32_t host_born = 0; };               // `born` as the host stamped it: a LAN joiner moves `born`, not this
    std::vector<Shot> missiles;
    std::uint32_t clock_ms = 0;            // the host's World clock the missiles' born / dies are on (a LAN joiner moves them onto its own)
    int attack = -1, attack_skill = 0;     // the monster the player's attacking (unit id), with what
    std::vector<Loot::GroundItem> ground;  // the level's floor
    struct Fire { float x, y; const Npc* npc; std::uint32_t born = 0; };   // born: its mode's start (0: from the clock)
    std::vector<Fire> fires;
    // The player's town portal where they stand (which 0: where it was cast,
    // 1: its twin in town), leading to level `to`.
    // closed_ms: an object 189's mode 4 (rules::CainQuest::portal_mode), 0 not due.
    struct Portal {
        float x = 0, y = 0;
        int destination = 0;
        std::uint32_t born = 0;
        int which = 0;
        std::uint32_t closed_ms = 0;
        // Client only, never sent. A new assignment starts its own animation.
        struct Animation {
            std::uint32_t start = 0, opening_ms = 0;
            std::uint16_t opening = 0, open = 0;
        } animation{};
    };
    std::vector<Portal> portals;
    // The player's corpses where they stand: their look when they fell.
    struct Corpse { float x = 0, y = 0; int dir = 0; GameData::Appearance gfx{}; int which = 0; };
    std::vector<Corpse> corpses;
    // A joined game's other players (a game.exe host's 0x59 / 0x0f): not
    // replicated, the client sets them after each View (apps/d2d netgame).
    struct OtherPlayer { UnitState unit; int cls = 0; std::string name; std::uint32_t id = 0; GameData::Appearance gfx{}; int mode = -1; bool running = false;
                        std::vector<std::string_view> states; bool ghost = false, hostile = false, dead = false; int walk_percent = 100; d2d::rules::OneShots one_shots; Stacks stacks{}; };   // id: the host's unit; mode: an act, -1 walk / stand; states: the host's on it (States.txt names); ghost: local co-op's dead; hostile: relation flag 8 from this client; dead: a joined game's, dying or dead on the host (0x0d command 8 / 9; not replicated); walk_percent: as View's (a joined game's: its class's run or walk and chill, no FRW); flash: as View's
    std::vector<OtherPlayer> others;
    // The Party screen's roster: every other player in the game, on any level, as game.exe's
    // client keeps them (S->C 0x5b, 0x8b, 0x8c, 0x8d; party.md "The roster"): the party button's
    // state toward them (0x8b), our relation flags toward them (0x8c: 1 loot, 2 not heard, 4
    // squelched, 8 hostile), and a party member's level and life % (0x7f goes to the party alone,
    // FUN_005406a0), for the portraits.
    struct RosterRow { std::uint32_t id = 0; std::string name; int cls = 0, level = 0, party = -1, area = 0, button = 0, life = 100; std::uint32_t flags = 0, their_flags = 0; };
    std::vector<RosterRow> roster;
    int party = -1;                        // our own party (-1 none)
    // Local co-op's death (docs/design/local-coop.md): the screen's player a
    // ghost; everyone dead (the death screen, Esc back to town); the bodies
    // on the level (a player's id, what they wore, the Resurrect channel's
    // share done and how many channel on it).
    bool ghost = false, all_dead = false;
    struct Body { float x = 0, y = 0; int dir = 0; GameData::Appearance gfx{}; int id = 0, cls = 0; float raised = 0; int raisers = 0; };
    std::vector<Body> bodies;
    // The level's NPCs as they patrol, then each Level::nearby level's in
    // that order (its npcs.size() each, its own cells).
    std::vector<UnitState> npc_states;
    // Who each npc_states entry is: the host's Level::npcs in its order (the
    // level's, then each nearby level's). A machine drawing another's game
    // (a LAN joiner) lays its own lists out as these say: its rooms came up
    // in another order, or not at all (ClientSession::lan_take_npcs, lan-host.md).
    struct NpcKey { int level = 0, hc_idx = -1, object_id = 0; float x = 0, y = 0; int palace = 0, quest = 0; };
    std::vector<NpcKey> npc_keys;
    std::vector<std::pair<int, int>> boost;   // the shrine boost's stats while it lasts
    struct Effect { int kind = 0, code = 0; std::uint64_t instance = 0; std::uint32_t remaining_ms = 0; bool dismissible = false; };
    std::vector<Effect> effects;
    int boost_code = 0;                    // ... its Shrines.txt Code (its state: rules::shrine_state)
    std::vector<std::pair<int, int>> tome_counts;   // the player's scroll and tome skills and their counts (Hero::tomes, S->C 0x22)
    int aura = 0;                          // the aura that's on
    std::vector<std::string_view> aura_states;   // the player's aura states: its own aura's, then those it stands in (Fight::aura_states_on)
    int gold_lost = 0;                     // goldlost (175) of the last death: the death screen's line
    std::array<int, 2> hand_status{};      // the left / right skill's status (Player::hand_status)
    std::vector<int> buffs;                // skills whose state is on the player (their aurastate: Frozen Armor, Shout ...)
    d2d::rules::Day day;                   // the time of day (lighting, day/night sounds)
    bool den_cleared = false;              // the Den of Evil cleared in this game (its quest state, S→C 0x02)
    bool diablo_red = false;               // Diablo's release (S→C 0x89 event 12) until event 13 (classic, his death): rules::release_light
    int light_bonus = 0;                   // item_lightradius (stat 89) from what's worn: the player's light grows by it
    std::vector<std::pair<int, int>> stat_sum;   // the player's stats the calcs read (gear, passives, masteries, states: Fight::psum), the non-zero ones
    PanelStats panel;                      // the char panel's numbers as the server has them: gear, passives, states, the skill blocks (FUN_004eda20)
    d2d::rules::QuestLogStates quest_log{};      // log states as the server sends them, by quest (FUN_00544190)
    QuestNoticeSerials quest_notices{};        // LAN: the latest QuestNews serial for each quest
    LanPanelEvents lan_panels{};
    d2d::rules::QuestGameFlags game_quests{};    // the game's quest flags (FUN_00544720): 13 done in this game, 15 closed at the first join
    int den_left = 0;                            // the Den's monsters left (the quest log)
    int arreat_left = 0;                         // Rescue on Mount Arreat's soldiers left (the quest log)
    // The player's own character (what only its owner is told): header,
    // stats, items with their unit ids, the item in hand; the open store's
    // stock and the hire list.
    bool has_character = false;
    d2d::d2s::Header header;
    d2d::d2s::Stats stats;
    std::vector<d2d::d2s::Item> items;
    // FUN_004680a0 returns stock's raw client cursor-item pointer; the typed
    // optional is its d2d counterpart, tested directly at each call site.
    std::optional<d2d::d2s::Item> held;
    std::optional<d2d::rules::Store> store;
    std::vector<d2d::rules::MercOffer> hire_offers;
    std::vector<Cues::Cue> sounds;         // the world's sounds cued since the last View
    std::vector<Event> events;             // what the World said since the last View
    // A monster by unit id: its index in `monsters`, or -1.
    [[nodiscard]] int monster(int id) const;
};

// A missile as the client is shown it.
[[nodiscard]] View::Shot shot_of(const Missile& missile);

}  // namespace d2d::game
