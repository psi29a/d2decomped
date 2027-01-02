// SPDX-License-Identifier: GPL-3.0-or-later
// A game joined on a game.exe host (--join): the connection, the join and
// the host's units as its packets place and move them
// (docs/design/net-join-plan.md, the weekend cut of M6). d2d's own World
// still builds Act 1 from the host's map seed (0x03) and walks the
// player; this adds the host's other players and monsters on top, and
// sends the player's own moves (move_to), skills by the host's unit ids
// (skill_at, skill_on), item moves, pick-ups, trades and NPC talk to it.
#pragma once

#include "panels/party.hpp"

#include <combat.hpp>
#include <d2gs/s2c.hpp>
#include <d2s_items.hpp>
#include <ignore_list.hpp>
#include <join.hpp>
#include <net_log.hpp>
#include <overlays.hpp>
#include <quest.hpp>
#include <shake.hpp>
#include <tcp.hpp>

#include <algorithm>
#include <array>
#include <cstdint>
#include <expected>
#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

struct NetGame {
    // A unit the host told us about: positions in act subtiles.
    struct Unit {
        int type = 0;                 // 0 player, 1 monster (NPCs and mercs too), 2 object, 5 warp
        std::uint32_t id = 0;
        int cls = 0;                  // player: d2s class; monster: MonStats row
        std::string name;             // players
        float x = 0, y = 0;
        float goal_x = 0, goal_y = 0;
        bool moving = false;
        bool running = false;         // a player's move is a run (command 0x17 / 0x18)
        int party = 0xffff;           // a player's party (0x8d, 0x75; 0xffff none)
        int level = 0;                // a player's level (0x75 +7)
        int area = 0;                 // a party member's level id (0x7f +8)
        int relation = 0;             // the party button's state toward it (0x8b: 0 invite, 2 accept, 3 leave, 4 asked; roster +0x30)
        int flags = 0;                // our relation flags toward it (0x8c: 1 loot, 2 not heard, 4 squelched, 8 hostile)
        int life = 128;               // of 128
        int hit_class = 0;            // the last hit's (0x0c +7 -> unit +0xb0): a monster's impact sound on GH / KB / DT
        int mode = -1;                // a monster's last unit command (0x69..0x6c: 8 dying, 0xa attack, ...), a player's last 0x0d one (8 dying, 9 dead; -1 again at its 0x15), -1 none
        int object_mode = 0;          // an object's mode (0x51 +0xc, then 0x0e): a door open, a chest used, the harem blocker's 2
        int object_data = 0;          // an object's (0x51 +0xd): a shrine's Shrines.txt row, a chest's lock (0x80)
        std::uint32_t owner = 0;      // a pet's or merc's player (0xac's owner), 0 none
        std::uint32_t mode_ms = 0;    // when it came (steady ms)
        std::optional<std::pair<float, float>> attack_aim;
        d2d::rules::FixedAnimationClock attack_pose;
        std::unordered_map<std::uint32_t, d2d::d2s::Item> worn;   // another player's: by item id (0x9d)
        int skill = -1;               // a player or Council skill (0x4c / 0x4d), Skills.txt id
        std::uint32_t skill_ms = 0;   // when (steady ms)
        float skill_x = 0, skill_y = 0;   // where it went
        std::vector<int> cast_starts;    // received 0x4c / 0x4d starts awaiting the view
        d2d::rules::OneShots cast_overlays;
        // The current monster skill command's aim. Target IDs use the units map key.
        std::optional<std::uint64_t> cast_target;
        int cast_level = 0;
        bool cast_action = false;    // the current mode passed its action frame
        std::uint64_t follow = 0;     // a monster's 0x68 target (type << 32 | id), re-pathed to while it walks; 0 none
        std::uint32_t follow_ms = 0;  // when it last was (steady ms)
        int velocity_pct = 100;       // a monster's stat 0x43 velocitypercent, from its moves (0x67 / 0x68)
        std::vector<int> states;      // the States.txt rows the host has on it (0xa8 / 0xaa set, 0xa9 end)
        // A state list's charges (stat 0xa9) with its skill and level, by row: setfunc 16's (FUN_004d9480).
        struct Charged { int skill = -1, level = 0, charges = 0; };
        std::unordered_map<int, Charged> charged_states;
        std::optional<int> animation_base_velocity;
        std::unordered_map<int, d2d::net::d2gs::s2c::AnimationStats> animation_states;
        [[nodiscard]] auto animation_stats() const -> d2d::net::d2gs::s2c::AnimationStats;
        int boss_flags = 0;           // a monster's 0xac boss bits: 1 champion, 2 unique, 4 superunique, 8 minion, 0x10 ghostly
        int super = -1;               // its SuperUniques row, -1 none
        std::vector<int> mods;        // its MonUMod mods
        int name_seed = 0;            // a unique's name roll
    };

    // An item on the ground (0x9c actions 0 / 2 / 3): act subtiles.
    struct GroundItem {
        std::uint32_t id = 0;
        d2d::d2s::Item item;
        int x = 0, y = 0, gold = 0;
    };

    // Why a join failed: d2d's account of it, and what game.exe would show
    // its player for (docs/research/re/tcpip-menu.md, "Join errors").
    struct JoinError {
        std::string what;
        bool no_connect = false;         // the TCP connect itself failed
        std::int64_t refused = -1;       // the host's B4 reason, when it refused
    };

    // Connects, uploads the save and waits (up to timeout_ms) until the host
    // has put the player in the world (0x04). The log goes to `log_path`; the
    // ignore list is kept in `ignore_file` (empty: in memory).
    static auto join(const std::string& host, const std::filesystem::path& game_exe, std::vector<std::uint8_t> save,
                     const std::filesystem::path& log_path, int timeout_ms, const d2d::d2s::ItemTables* item_tables, bool auto_party = true,
                     std::vector<std::pair<int, int>> send_bits = {}, std::vector<std::array<std::uint8_t, 16>> monster_parts = {},
                     std::uint8_t language = 0, const std::filesystem::path& ignore_file = {})
        -> std::expected<std::unique_ptr<NetGame>, JoinError>;

    // What arrived, the ping when due, units walked on by `elapsed_ms`.
    auto pump(std::uint32_t now_ms, std::uint32_t elapsed_ms) -> void;
    // Our moves, as game.exe's client sends them (0x01 / 0x03, 0x53 / 0x54).
    auto move_to(float subtile_x, float subtile_y, bool run) -> void;
    auto set_running(bool run) -> void;
    auto swap_weapons() -> void;   // C->S 0x60: the weapon switch
    // Skills: the hand's skill first when it changed (0x3c), then 05 / 0c
    // at a point or 06 / 0d on a unit.
    // `item`: the host's id of a charged entry's item (0x3c's second dword; none -1).
    auto hand(int skill, bool left) -> void;   // the host's right or left skill (0x3c), no cast
    auto skill_at(int skill, bool left, float subtile_x, float subtile_y, std::uint32_t item = 0xffffffff) -> void;
    auto skill_on(int skill, bool left, int type, std::uint32_t id, std::uint32_t item = 0xffffffff) -> void;
    auto interact(int type, std::uint32_t id) -> void;
    auto waypoint(std::uint32_t id, int level) -> void;
    auto pick_up(std::uint32_t id, bool to_cursor = false) -> void;   // to_cursor: the inventory open (0x16's third word)
    // The host's id for one of our items as d2d has it: same code, same
    // place (grid cell and panel, body slot, belt box, cursor); 0: none.
    auto host_item(const d2d::d2s::Item& local) const -> std::uint32_t;
    // An item's use (0x20) waits for the host's player to stop: a walking
    // player's is dropped (FUN_0054d750); the rest go now.
    auto send_items(const std::vector<d2d::net::Bytes>& packets) -> void;
    // Packets that aren't item traffic, sent now; items_quiet's clock stays (a door hover repeats each 500 ms).
    auto send_plain(const std::vector<d2d::net::Bytes>& packets) -> void;
    auto holding() const -> bool { return !when_still.empty(); }   // an item's use waits: don't walk the host's player on
    // No item traffic in flight: nothing asked or sent for a second, no item heard for one, no trade,
    // no pick-up or buy asked in the last kPickAnswerMs that the host hasn't answered:
    // our items as the host has them (own_items) stand, so d2d's may be brought to them.
    auto items_quiet() const -> bool;
    // Where the host has our player by now: its last word (0x95 / 0x96 /
    // 0x18, a few seconds apart), or our last walk's end once the walk has
    // had its time with no word since.
    auto host_spot() const -> std::pair<float, float>;
    // Our last walk sent ends within `reach` of act subtile (x, y), and no
    // word since its time says it stopped short.
    auto heading_to(float subtile_x, float subtile_y, float reach) const -> bool;
    // The host's unit of `type` (2 object, 5 warp) nearest act subtile
    // (x, y), of `cls` when >= 0; nullptr when none within `within`.
    auto nearest(int type, int cls, float subtile_x, float subtile_y, float within) const -> const Unit*;
    // The host moved us (0x15: a warp, a waypoint, a correction): once.
    auto take_reassign() -> bool { return std::exchange(reassigned, false); }
    // The host killed us (0x0d, our unit's command 8: dying): once.
    auto take_death() -> bool { return std::exchange(died, false); }
    // 0x69, then up to a second for the host to close.
    auto leave() -> void;
    auto closed() const -> bool;
    static auto steady_now() -> std::uint32_t;   // the clock unit.mode_ms is on

    d2d::net::JoinSession session;
    std::uint8_t language = 0;        // the install's (FUN_00525150): the join's and each chat's
    d2d::net::TcpConnection connection;
    d2d::net::NetLog log;
    std::uint32_t map_seed = 0;       // 0x03
    int act = 0, area = 0;            // 0x03
    int difficulty = 0;               // 0x01
    std::uint32_t game_flags = 0;     // 0x01 +2 (0x712efc): bit 1 sorts the Party roster by 0x65
    // The Party roster's list (0x7bb5c0, from its head): the players' records, ours too, apart
    // from `units` (a 0x0a leaves them). 0x5b puts a new one first (FUN_0047a6f0), 0x5c takes it
    // out (0x47a8b0), and each of those, 0x65, 0x75, 0x7f, 0x8d, the party button and LEAVE
    // regroup it (FUN_00479ab0: regroup_roster).
    d2d::rules::IgnoreList ignored;   // squelched players' names: their chat and overhead lines are dropped (join opens its file)
    d2d::client::PartyRoster roster;
    std::uint32_t self_id = 0;        // our 0x59 / 0x15
    std::uint32_t merc_id = 0;        // our merc (0x81): d2d's World draws its own
    // The client's pet list (0x7a, FUN_0045e860 / FUN_00478b10): the portraits'.
    // `life`: the node's +0x1c, 100 at first, then 0x7f's with +1 0 (FUN_00479010).
    struct Pet { std::uint32_t id = 0, owner = 0; int pettype = 0, cls = 0, life = 100; };
    std::vector<Pet> pets;
    // A listed pet whose owner isn't hostile to us (FUN_004791b0).
    [[nodiscard]] bool friendly_pet(std::uint32_t id) const;
    float self_x = 0, self_y = 0;     // where the host put us (0x15)
    float host_x = 0, host_y = 0;     // where the host has us now (0x95 / 0x96 / 0x18)
    std::uint32_t waypoint_menu = 0;  // the waypoint whose menu the host opened for us (0x63); 0x49 only then
    // The host's known waypoints from the last 0x63, till the ClientSession takes them into the character.
    std::optional<std::array<std::uint8_t, 14>> waypoints_known;
    std::uint32_t walked_ms = 0;      // the host's last word of our walk (0x96), steady ms: still walking
    std::unordered_map<std::uint64_t, Unit> units;
    // A monster command's life and hit class on the unit (S->C 0x69..0x6c, as FUN_004aff60 reads its s[2] / s[6]):
    // GH (6) takes the life & 0x7f, one more past 1 (0 none), and the hit class; NU (7) the life as it is (0 none).
    static constexpr void command_life(Unit& unit, const d2d::net::d2gs::s2c::MonsterCommand& command) {
        if (command.command == 6) {
            const int life = command.life & 0x7f;
            if (life != 0) unit.life = life > 1 ? life + 1 : life;
            if (command.hit_class) unit.hit_class = *command.hit_class;
        } else if (command.command == 7 && command.life != 0) {
            unit.life = command.life;
        }
    }
    // Whether any object the host sent is of Objects.txt row `cls` in `mode` (the client's object hash walk, FUN_004649d0).
    [[nodiscard]] static bool object_in_mode(const std::unordered_map<std::uint64_t, Unit>& known, int cls, int mode) {
        return std::ranges::any_of(known, [&](const auto& entry) { return entry.second.type == 2 && entry.second.cls == cls && entry.second.object_mode == mode; });
    }
    std::vector<std::array<std::uint8_t, 16>> monster_parts;   // MonStats2 HDv..S8v entry counts by MonStats row (0xac's component widths)
    std::vector<int> monster_velocity;   // MonStats Velocity by row: a monster's walk (empty: a player's walk)
    std::unordered_map<std::uint32_t, GroundItem> ground;   // by the host's item id
    // The States.txt rows the host has on our player (0xa8 set, 0xa9 end):
    // a monster's curse, an aura, a shrine's; their overlays are drawn.
    // Every other unit's are its Unit::states (0xaa too, as it comes into view).
    std::vector<int> self_states;
    // Their skill and level (stats 0x15e / 0x15f of the 0xa8 / 0xaa stat list), by row, for those with a skill.
    std::unordered_map<int, std::pair<int, int>> self_state_skills;
    // ItemStatCost Send Bits / Send Param Bits by stat id: 0xaa's stat lists
    // are stepped over by them (their values unread).
    std::vector<std::pair<int, int>> stat_send_bits;
    std::unordered_map<std::uint32_t, d2d::d2s::Item> own_items;   // ours as the host has them (grids, body, belt, cursor), by its ids
    std::unordered_map<std::uint32_t, d2d::d2s::Item> store_items;   // the open store's stock (0x9c 0xb), by its ids
    std::uint32_t trade_npc = 0;               // the NPC we trade with (its unit id), 0 none
    std::uint32_t npc_info = 0;                // the unit the host last sent NPC info for (0x27): talking
    std::uint32_t picking = 0;                 // the ground item we asked for (0x16), until it lands with us
    bool buying = false;                       // a buy went out: the next new item in our bags is it
    std::vector<d2d::d2s::Item> picked;        // what came to us since (0x9c into a grid / the belt): the client takes them
    // The ground items asked for with the inventory open (0x16's third word set), each until
    // it comes off the ground to us. A later pick-up overwrites `picking`, so these are kept
    // apart. A refused one gets no answer and stays: ids are unique in a game, so it can only
    // match that item's own later move to our cursor.
    std::vector<std::uint32_t> picking_to_hand;
    // One of them, onto our cursor (0x9c action 1, FUN_004c2650): the client takes it into the hand.
    std::optional<std::pair<std::uint32_t, d2d::d2s::Item>> picked_to_hand;
    // Our stats as the host sets them (0x19..0x1f): id, value, delta (true:
    // add). The client takes them each frame.
    struct StatChange { int id = 0; std::int64_t value = 0; bool add = false; };
    std::vector<StatChange> stat_changes;
    // Our scroll and tome skills' counts as the host sets them (0x22): Skills.txt id, count.
    std::vector<std::pair<int, int>> tome_counts;
    struct ObjectMode { std::uint32_t id = 0; int mode = 0; };
    std::vector<ObjectMode> object_modes;      // objects' new modes (0x0e): the client sets its doors
    // A trade with another player (game.exe's DAT_007c0e7c, FUN_004b8cf0):
    // 0 none, 1 we asked, 2 they asked us, 3 open, 5 they accepted, 7 we
    // accepted. Their offer arrives as 0x9c action 4 into page 2 (kept in
    // store_items, the store's stock while one's open); ours is what we
    // put in. Done (0x77 0xd), what we got comes as 0x9c action 4 into our
    // bags (live 2026-10-05: an isc for an ibk).
    struct Trade {
        int state = 0;
        std::uint32_t with = 0;                // the other player (0x78)
        std::string with_name;
        std::uint32_t our_gold = 0, their_gold = 0;   // 0x79
        std::vector<d2d::d2s::Item> ours;      // by the host's ids
        std::uint32_t settle_until = 0;        // steady ms: items coming to our bags then are the trade's (back or new)
    };
    Trade trade;
    auto trade_request(std::uint32_t player) -> void { trade.with = player; interact(0, player); }
    auto trade_answer(bool accept) -> void;
    auto trade_accept() -> void;
    auto trade_cancel() -> void;
    auto say(std::string_view message, std::string_view target = {}) -> void;   // chat to all, or a whisper to `target` (0x15)
    auto phrase(std::uint16_t which) -> void;     // a Say (0x3f, 0x19..0x20)
    auto merc_item(std::uint16_t slot) -> void;   // the merc's items (0x61): 0 give the held one, 1..10 take that one
    // The Party screen's (docs/research/re/party.md): its big button
    // (FUN_00479eb0: 0x5e 6 invite / 7 cancel / 8 accept / 9 leave, the
    // state as game.exe sets it before the host answers) and a click on
    // the box of a relation flag (1 loot, 2 hear, 4 squelch, 8 hostile;
    // 0x5d sends the action instead: 1, 2, 3, 4).
    auto party_button(std::uint32_t player) -> void;
    auto relation(std::uint32_t player, int flag) -> void;
    auto leave_party() -> void;                   // LEAVE (FUN_00479fc0: 0x5e 9)
    auto out_of_party() -> void;                  // FUN_00479f60: our record out of the party, nothing sent
    auto regroup_roster() -> void;                // FUN_00479ab0 on `roster` (PartyRoster::regroup)
    auto trade_gold(std::uint32_t gold) -> void;   // our offer (0x4f 8); an accept up is taken back first (7), as FUN_004b9110 does
    auto trade_settling() const -> bool;   // a trade just ended: the host sends our items again (a cancel: all of them, new ids)
    std::uint32_t portal_here = 0;             // our town portal's end in the host's area for us (0x82 +0x15; +0x19 the other)
    std::vector<std::uint32_t> no_auto_invite;   // players the Party screen cancelled an invite to or left: autoparty leaves them be
    bool auto_party = true;                    // invite the other players, accept their invites (deviations.md)
    std::vector<std::uint32_t> corpses;        // our corpses' player units (0x8e), oldest first
    std::optional<std::array<std::uint8_t, 96>> quest_words;   // our quest words in the host's game (0x28 type 6): the client takes them
    struct ChatLine { int type = 1, colour = 0; std::string name, message; };   // type 1 to all, 2 a whisper, 6 our own sent; colour +8
    std::vector<ChatLine> chat;                // players' chat (0x26 types 1, 2), for the client to take
    // An event message (0x5a): +1 event, +2 colour, +3 u32 argument, +7
    // u8, +8 name[16], +0x18 second name[16] (or a u16), for the client.
    struct Event { int event = 0, colour = 0, sub = 0; std::uint32_t argument = 0; std::string name, second; std::uint16_t second_id = 0; };
    std::vector<Event> events;
    struct Overhead { int type = 0; std::uint32_t id = 0; std::string text; int language = 0; };   // 0x26 type 5: over a unit; +2 its language
    std::vector<Overhead> overheads;
    struct Phrase { int cls = 0, phrase = 0; std::uint32_t id = 0; };   // another player's Say (0x2c): class, phrase, unit id
    std::vector<Phrase> phrases;
    int movie = -1;                            // the cinematic the host asked for (0x61), -1 none
    std::vector<d2d::rules::QuestQuake::Kind> quest_quakes;
    bool diablo_red = false;                   // 0x89 event 12 until 13 (rules::release_light)
    std::optional<std::array<int, 5>> stone_order;   // S->C 0x50 subtype 4: the deciphered scroll's order, taken by the ClientSession
    bool cairn_opened = false;                 // 0x89 event 1: the Cairn Stones opened (0x46aee0's dip)
    // State 153 (cloak_of_shadows) set on a unit (0xa8 / 0xaa): its stat
    // list's skill (0x15e) and level (0x15f), and where the unit stands
    // (act subtiles): ClientSession's net step dips the ambient (rules::state_cloak_dip).
    struct CloakCast { int skill = -1, level = 0; float x = 0, y = 0; };
    std::vector<CloakCast> cloak_casts;
    std::vector<int> unique_events;            // 0x89 events the client runs itself (3: the staff's light show), for the ClientSession to take
    std::vector<int> quest_news;               // quests (words) whose log state the host sent (0x5d, no flags): the Quest Log button
    // The quest log as the host has it: each quest's log state by its word
    // (0x52 whole, 0x5d one), the game's quest words (0x29), the Den's
    // count (0x5d flags 0x20). `quest_log_known` once 0x52 came.
    d2d::rules::QuestLogStates quest_log{};
    d2d::rules::QuestGameFlags game_quests{};
    int den_left = 0;
    int arreat_left = 0;   // DAT_007bf2ac
    bool quest_log_known = false;
    bool quest_log_answer = false;             // a 0x52 for the ClientSession to take
    // An NPC's quest lines as the host has them for us (0x27 mode 1), for
    // the client to take: what its menu greets with and lists under Talk.
    struct NpcQuest { std::uint32_t id = 0; std::vector<d2d::rules::QuestMsg> lines; };
    std::vector<NpcQuest> npc_quests;
    std::vector<std::uint32_t> npc_alerts;
    bool npc_talk_opened = false;              // 0x28 for another unit than ours (an NPC's talk), for the client to take
    struct Sky { int phase = 0, time = 0; bool eclipse = false; };
    std::optional<Sky> sky;
    bool cube_opened = false;                  // the host opened our Cube (0x77 0x15), for the client to take                    // the act's day the host set (0x53: the Tainted Sun's dark), for the client to take     // NPCs the host balloons for us (0x8a: the "!"), for the client to take
    int use_item_reply = -1;                   // S->C 0x58's kind for our item panel (FUN_004c0550), for the client to take; -1 none
    std::uint32_t object_panel = 0;            // S->C 0x58 UI 0: the object the host opened its item panel for (the orifice), 0 none

private:
    bool socket_gone = false;
    std::uint32_t heard_ms = 0;                // when the host last sent anything
    static constexpr std::uint32_t kSilentMs = 20000;
    const d2d::d2s::ItemTables* item_tables = nullptr;
    bool reassigned = false;
    std::vector<d2d::net::Bytes> when_still;   // held till the host's player stops (or 3 s)
    std::uint32_t still_since_ms = 0;          // when the first of them was held
    std::uint32_t item_traffic_ms = 0;         // the last item packet sent or heard of ours (items_quiet)
    std::uint32_t pick_asked_ms = 0;           // the last pick-up asked for (0x16)
    static constexpr std::uint32_t kPickAnswerMs = 3000;   // after this an unanswered pick-up or buy was refused
    float walk_to_x = 0, walk_to_y = 0;        // our last walk sent (0x01 / 0x03), and when
    std::uint32_t walk_sent_ms = 0;
    std::uint32_t walk_needs_ms = 0;           // ... how long the host's player takes to walk it
    std::uint32_t spot_heard_ms = 0;           // the host's last word of our spot (0x95 / 0x96 / 0x18 / 0x15)
    [[nodiscard]] auto heard_after_walk() const -> bool;   // a word of our spot since the walk's time
    // A walk past the host's reach goes in legs (kWalkReach): where it ends,
    // and whether it runs; the next leg leaves when the host nears this one's end.
    float walk_goal_x = -1, walk_goal_y = -1;
    bool walk_goal_run = false;
    bool died = false;
    d2d::net::Bytes last_sent;
    std::uint32_t last_sent_ms = 0;
    std::array<std::pair<int, std::uint32_t>, 2> hand_skill{ { { -1, 0xffffffff }, { -1, 0xffffffff } } };   // what the host has on the right / left hand, and its item
    auto select(int skill, bool left, std::uint32_t item) -> void;
    NetGame(d2d::net::JoinSession joined, d2d::net::TcpConnection socket, const std::filesystem::path& log_path);
    auto handle(const d2d::net::Bytes& packet) -> void;
    auto send(const std::vector<d2d::net::Bytes>& packets) -> void;
};
