// SPDX-License-Identifier: GPL-3.0-or-later
// GameData: what the rules read (tables, timings, strings) and the World's
// view of them. No pixels, fonts or sound here: Scene (scene.hpp) adds those
// for the client. The levels (level.hpp), their spawning (spawning.hpp) and
// the composites' COFs (cof_anim.hpp) are apart: most files need none of them.
#pragma once

#include "function_ids.hpp"
#include "npc.hpp"
#include "tables/animation_tables.hpp"
#include "tables/class_tables.hpp"
#include "tables/difficulty_tables.hpp"
#include "tables/item_tables.hpp"
#include "tables/level_tables.hpp"
#include "tables/look_tables.hpp"
#include "tables/missile_tables.hpp"
#include "tables/monster_tables.hpp"
#include "tables/screen_layouts.hpp"
#include "tables/sound_tables.hpp"
#include "tables/state_tables.hpp"

#include <compcode.hpp>
#include <d2s_items.hpp>
#include <disguise.hpp>
#include <level_ids.hpp>
#include <light_colour.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <tbl.hpp>
#include <txt.hpp>

#include <array>
#include <atomic>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <map>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::mpq { class Stack; }

namespace d2d::game {

// When set, poll_levels waits for every pending level build and installs it at once (in level id order),
// so a wanted level is installed on the next tick whatever the wall time: a build that finishes "when its thread is done"
// is the one thing that makes two runs of a World differ by the clock. Off by default; the determinism tests set it.
inline std::atomic<bool> wait_for_level_builds{false};

struct ActLayouts;
struct DataFolder;
struct Level;
struct LevelWarp;

// Its act (0 the first), 0 for none.
int level_act(const Level* level);

class TileFiles;

// What the game's rules read: the tables, the levels, animation timings,
// string tables, the MPQs. The World (world.hpp) sees only this, so a
// standalone server loads no graphics beyond the levels' tiles.
// A Level's DT1s carry pixels only in the client (GameData::tile_files).
struct GameData : AnimationTables, ClassTables, DifficultyTables, ItemRows, LevelTables, LookTables, MissileTables, MonsterTables, ScreenLayouts, SoundTables, StateTables {
    GameData();
    GameData(GameData&&) noexcept;
    GameData(const GameData&) = delete;
    GameData& operator=(const GameData&) = delete;
    GameData& operator=(GameData&&) = delete;
    ~GameData();
    const AnimTiming& npc_timing(const Npc& npc, std::string_view mode) const;
    // tints ignored; `weapon_class` the unit's (rules::unit_weapon_class), empty for the look bytes'
    const AnimTiming& composite_timing(int d2s_class, int mode, const std::array<std::uint8_t, 32>& gfx, std::string_view weapon_class = {}) const;
    // A component code that is a shield: FUN_006225f0 asks FUN_00633640 for the code's item record and takes its type word
    // (+0x11e) equal to 2, ItemTypes' row `shie` itself (not Any Shield), over every item code of the tables.
    [[nodiscard]] bool shield_code(std::string_view code) const;
    // The Overlay.txt row of `name`, -1 for none or no file.
    [[nodiscard]] int overlay_row(std::string_view name) const;
    [[nodiscard]] bool fades(std::span<const std::string_view> held) const;   // one of them among `held`
    // A player holding `held` (States.txt names) in player mode `mode`: the
    // MonStats row (mon_npc) and MonMode token it shows as when a disguise
    // state gives it a monster's look (the wolf, the bear); nullopt when none does.
    struct Disguise { std::size_t row = 0; std::string_view mode; };
    [[nodiscard]] std::optional<Disguise> disguise_of(std::span<const std::string_view> held, int mode) const;
    // FUN_00645270 for a player of `player_class` in player `mode` holding `held`: the type, class and mode it answers as.
    [[nodiscard]] d2d::rules::DisguiseLook transformed_look(std::span<const std::string_view> held, int player_class, int mode) const;
    // A player's walk / run animation base (FUN_006213d0) and walk velocity (FUN_00621360): its class's,
    // or under a look its MonStats row's.
    [[nodiscard]] int move_anim_base(const std::optional<Disguise>& look, bool run) const;
    [[nodiscard]] int move_velocity(const std::optional<Disguise>& look, int save_class) const;
    // The look of what's worn (compcode::look). A state on the player with
    // an itemtrans colours worn items of its itemtype (FUN_0062c100's first
    // loop: Enchant's red weapons, Venom Claws' green). The save's look asks
    // the player's class (d2s) and mode (Fight::pmode, -1 none) for its
    // crossbow rule: none on LH in DT / DD; the sprite's ignores both. `shifted`
    // (States.txt names the player holds) is what the save's weapon class
    // asks FUN_00645270 about: a form's monster or class answers instead.
    [[nodiscard]] Appearance look_of(const std::vector<d2d::d2s::Item>& items, std::span<const std::string_view> active_states = {},
                                     d2d::compcode::LookTarget target = d2d::compcode::LookTarget::sprite, int player_class = 0,
                                     int mode = -1, std::span<const std::string_view> shifted = {}) const;
    // Kept open for lazy loads after startup. On the heap (mpq_stack owns it), so this header needn't
    // parse mpq.hpp; mpqs is it.
    std::unique_ptr<d2d::mpq::Stack> mpq_stack;
    d2d::mpq::Stack& mpqs;
    // True when 1.14d patch data is layered in. Without it patchstring.tbl
    // is the CD's (826 entries), whose IDs don't match what 1.14d code asks
    // for (10832 is "CREATE NEW" in 1.14d, "Bonus to Attack Rating" on CD).
    bool patched = false;
    bool direct = false;                       // -direct: loose files under data_dir before every archive, streams too
    // The columns the loader read by name that their tables don't have (each read as blank), logged as they're found.
    std::vector<d2d::txt::MissedColumn> missed_columns;
    // The function ids the tables name that game.exe wouldn't run as named (check_function_ids), logged as found.
    std::vector<FunctionIdProblem> function_id_problems;
    // The levels' DT1s: with their pixels for the client, which draws them; a
    // headless server's have only the tiles' headers and walk flags.
    std::shared_ptr<TileFiles> tile_files;
    // The install's language id (language.hpp: data\local\use), which names
    // the LNG, UI and video folders and the font folder.
    int language = 0;
    [[nodiscard]] const PetType* pet_type(std::string_view type) const;
    // inventory.txt's and belts.txt's 640x480 rows (the 800x600 ones are this struct's own ScreenLayouts).
    ScreenLayouts small_screen;
    // D2's three-tier string tables. Lookup order per D2's own convention:
    //   patchstring.tbl (826 entries) — patch-shipped overrides, wins
    //   expansionstring.tbl (2788 entries) — LoD additions (Druid/Assassin
    //     class names live here in some builds, but 1.14d put them in
    //     patchstring.tbl — see class-table.md)
    //   string.tbl (5099 entries) — base classic keys
    // Frontend button labels come out via ID lookup (see
    // docs/research/re/frontend-menu-table.md — records at 0x708ec0+ carry
    // TBL ids 0x13f2..0x13f7 in the +0x18 field). Class-name keys are bare
    // ("Barbarian", "Assassin", "Druid", …) — see class-table.md.
    d2d::tbl::Table       strings;         // string.tbl
    d2d::tbl::Table       patch_strings;   // patchstring.tbl (has Druid/Assassin)
    d2d::tbl::Table       exp_strings;     // expansionstring.tbl
    // The Rogue Encampment, built at start. On the heap (town_level owns it), so this header needn't
    // parse level.hpp; town is it.
    std::unique_ptr<Level> town_level;
    Level& town;
    // Every other level: built from the map seed the first time it's
    // wanted (the same on every machine), then kept. `level` builds it or
    // waits for its build; `want_level` starts one on the builder thread
    // (the levels next to the player's); `poll_levels` takes in finished
    // builds and links outdoor neighbours (Level::nearby). load.hpp.
    mutable std::map<int, std::unique_ptr<Level>> levels;
    const Level* level(int id) const;
    // The town of level `id`'s act: the camp, or a later act's town (built
    // on demand like any level; null while its act isn't built).
    [[nodiscard]] const Level* town_of(int id) const { return level(d2d::rules::level_ids::kActTowns[std::size_t(d2d::rules::level_ids::act_of(id))]); }
    void want_level(int id) const;
    void poll_levels() const;
    std::uint32_t map_seed = 3;                        // act layout + levels (3: townE1)
    int difficulty = 0;                                // the levels' (a maze's rooms: LvlMaze Rooms by difficulty)
    // The acts' layouts (level.hpp); layouts is them.
    std::unique_ptr<ActLayouts> act_layouts;
    ActLayouts& layouts;
    // How long Sounds.txt row `index` plays, in ms (its WAV under data\global\sfx, else
    // data\local\sfx: rules::wav_ms); 0 when it can't be read. Cached.
    std::uint32_t sound_ms(int index) const;
    std::unique_ptr<const DataFolder> data_folder;      // the MPQs', set once it's loaded
    std::array<Npc, 2> trap_fires;                         // objects 162 / 160, ON (a chest's traps 5 and 7)
    std::array<Npc, 3> river_objects;                   // River1..3 (objects 40..42): the client's river rows (drlg::river_rows)
    Npc afterglow;                                         // object 131 (9b), OP: the "vile dog afterglow" the Dark Wanderer leaves
    Npc town_portal;                                       // object 59 (TP): a town portal's look and light
    Npc red_portal;                                        // object 60 (PP): a permanent (red) portal's (World::portal_object)
    Npc duriel_portal;                                     // object 100 (SJ): the true tomb's way down to Duriel's Lair
    Npc cain_portal;                                       // object 189 (tP: TP's files): Tristram Cain's and the cages' portals
    // The level builder: its own MPQ handles, the DRLG tables and the
    // tables a build reads. Last, so it's torn down first: a build in
    // flight reads the rest of GameData.
    struct LevelBuilder;
    std::shared_ptr<LevelBuilder> builder;
};

// A table's 16-bit units as d2d's text, UTF-8 (tbl text_units.hpp).
std::string u16_to_utf8(std::u16string_view text);

// TBL lookup by key with D2's precedence: patch → expansion → base. The first
// table holding the key wins, its text empty or not (FUN_00524d30).
std::optional<std::u16string_view>
lookup_string(const GameData& game_data, std::string_view key);
std::optional<std::u16string_view>
lookup_string(const GameData& game_data, std::uint16_t id);

std::string string_id(const GameData& game_data, std::uint16_t id);

// Composite tokens: d2s class id -> CHARS folder (Assassin is "AI", its
// dev codename), D2 mode ids we use, and layer names by COF type.
constexpr const char* kCharCode[7] = { "AM", "SO", "NE", "PA", "BA", "DZ", "AI" };
constexpr int kModeDT = 0, kModeNU = 1, kModeWL = 2, kModeRN = 3, kModeGH = 4, kModeTN = 5, kModeTW = 6,
              kModeA1 = 7, kModeA2 = 8, kModeBL = 9, kModeSC = 10, kModeTH = 11, kModeKK = 12, kModeS1 = 13, kModeS3 = 15, kModeS4 = 16, kModeDD = 17,
              kModeSQ = 0x12;   // a skill's sequence (Skills.txt anim SQ)

// Movement speed from a unit's velocity (CharStats Walk/RunVelocity,
// MonStats Velocity): the path velocity is velocity << 8 (scaled by
// velocitypercent, FUN_00462a20), and a unit covers path velocity / 4096
// subtiles per 40 ms tick (arrival time (dist << 16) / ((v >> 8) << 12),
// 0x4c86a3) — velocity / 16 subtiles a tick. Walk 6: 1.875 cells/s.
constexpr float cells_per_sec(float velocity) { return velocity / 16.f * 25.f / 5.f; }
// A walker's path velocity (path +0x7c) as FUN_00623f50 sets it: the
// Velocity << 8 x its walk % / 100, truncated (tools/emu/walk_velocity.py).
// A frame moves it velocity / 4096 subtiles (FUN_006502d0).
constexpr int path_velocity(int velocity, int pct = 100) { return (velocity << 8) * pct / 100; }

// Direction (0..15, D2's DCC order) for a world-space step (dx, dy) in
// cells. Directions are screen-space: project to screen, take the angle
// clockwise from straight down, and map the 16 sectors through D2's
// ordering — the 8 main directions first (0 SW, 1 NW, 2 NE, 3 SE, 4 S,
// 5 W, 6 N, 7 E), then the half-steps (8 between S and SW, ...).
inline constexpr int kDir16FromSector[16] = { 4, 8, 0, 9, 5, 10, 1, 11, 6, 12, 2, 13, 7, 14, 3, 15 };
inline constexpr int kDir32FromSector[32] = { 4, 16, 8, 17, 0, 18, 9, 19, 5, 20, 10, 21, 1, 22, 11, 23,
                                              6, 24, 12, 25, 2, 26, 13, 27, 7, 28, 14, 29, 3, 30, 15, 31 };
int direction16(float dx, float dy);
// A composite's direction for a 16-direction facing.
std::uint8_t cof_direction(int dir16, int dirs);
std::uint8_t missile_direction(int dir64, int dirs);
// 0x12 (SQ, a skill's sequence) and 0x13 take GH's COF: the override table
// at 0x745900 (FUN_0064f5b0; compcode.md).
constexpr const char* kModeCode[20] = { "DT", "NU", "WL", "RN", "GH", "TN", "TW", "A1", "A2", "BL", "SC",
                                        "TH", "KK", "S1", "S2", "S3", "S4", "DD", "GH", "GH" };
constexpr const char* kLayerCode[16] = {
    "HD", "TR", "LG", "RA", "LA", "RH", "LH", "SH",
    "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8",
};

// Loading and building (gamedata.cpp).
[[nodiscard]] std::string ds1_path_to_mpq(std::string_view path);

// MonStats2 layer variants ("lit,med": quoted lists), HDv..S8v.
constexpr const char* kVariant[16] = {
    "HDv", "TRv", "LGv", "RAv", "LAv", "RHv", "LHv", "SHv",
    "S1v", "S2v", "S3v", "S4v", "S5v", "S6v", "S7v", "S8v",
};

// Encode (style, sequence, type) into a single lookup key.
[[nodiscard]] std::uint64_t tile_key(int style, int seq, int type);

// The Blood Moor from the map seed (components/drlg): act 1's layout
// places it against the town, the generator fills it, its tiles come from
// the Act 1 wilderness DT1s (LvlTypes).
// The levels d2d builds so far: Act 1's (the town is GameData::town),
// Act 2's, Kurast Docks (75: Meshif's boat lands there), the jungle
// (76-78), Kurast up to Travincal (79-83) and its dungeons (84-102),
// Act 4 (103-108) and Act 5 (109-136, the uber levels too).
constexpr std::array kBuiltLevels{ 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55,
                                    56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83,
                                    84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108,
                                    109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124, 125, 126, 127, 128, 129, 130,
                                    131, 132, 133, 134, 135, 136 };

std::vector<std::string> split_variants(std::string_view text);
std::unordered_map<std::string, std::size_t> id_rows(const d2d::txt::Table& table);
// Red, Green and Blue of a row, 0..255 each.
template <class Cell> d2d::rules::LightColour colour_cells(const Cell& cell, std::string_view red = "Red", std::string_view green = "Green", std::string_view blue = "Blue") {
    const auto channel = [&](std::string_view column) { return std::uint8_t(std::atoi(std::string(cell(std::string(column))).c_str())); };
    return { channel(red), channel(green), channel(blue) };
}
int level_light(std::string_view intensity, std::string_view red, std::string_view green, std::string_view blue);
Npc monster_npc(const GameData& game_data, const d2d::txt::Table& monstats, const d2d::txt::Table& ms2,
                const std::unordered_map<std::string, std::size_t>& ms2_rows, std::size_t row);

// A missile row's own elemental damage in 256ths: (EMin + MinELev brackets) plus its EDmgSymPerCalc % of that,
// then << HitShift.
int missile_elem(const GameData& game_data, const GameData::MissileInfo& missile, const d2d::rules::CalcEnv& env, int skill_id, int lvl, bool max);
// Its physical part in 256ths: plus its DmgSymPerCalc % of that, then << HitShift.
int missile_phys(const GameData& game_data, const GameData::MissileInfo& missile, const d2d::rules::CalcEnv& env, int skill_id, int lvl, bool max);
// An object's mode tokens, and the index of one (0 when unknown).
inline constexpr std::array<std::string_view, 8> kObjectModes{ "NU", "OP", "ON", "S1", "S2", "S3", "S4", "S5" };
int mode_index(std::string_view mode);
// A monster's mode tokens (MonMode: DT 0 .. RN 15), and the number of one
// (`unknown` when it isn't one: a MonSeq sequence or Skills.txt monanim xx
// plays SQ, 14).
inline constexpr std::array<std::string_view, 16> kMonsterModes{ "DT", "NU", "WL", "GH", "A1", "A2", "BL", "SC", "S1", "S2", "S3", "S4", "DD", "KB", "SQ", "RN" };
int monster_mode(std::string_view token, int unknown = 14);
// An object's frame rate in a mode (FUN_00624390, 0x624558): FrameDelta as
// written with Sync, else less its 1/16 plus a roll under its 1/8 on the
// unit's seed, kept within 0..0x7fff.
int object_frame_delta(int delta, bool sync, d2d::rules::Rng seed);
// The same for a placed object: its client seed (its spot) steps once on
// entering a mode, and the rate is kept until the mode changes.
int object_frame_delta(const Npc& npc, std::size_t mode);
// The rate object_frame_delta(npc, mode) would give, without drawing: the cached one while the unit is in that
// mode, else the roll its seed makes next.
int object_frame_delta_peek(const Npc& npc, std::size_t mode);
// The game's object seed: {the game seed's second step, 666}.
d2d::rules::Rng object_seed(std::uint32_t map_seed);

// FUN_0064dea0's search (`step` subtiles apart: FUN_0064e7b0 / FUN_0064e810
// pass 1, FUN_0064e7e0 its caller's 4 or 5): (x, y) itself if `clear`, else
// rings out at radius r = 1, 1 + step, 1 + 2 step, ... while r < `limit`
// (param_8: 0x32 from all three wrappers, so 49 rings at step 1, 13 at
// step 4, 10 at step 5), each ring's columns
// x - r and x + r from y - r every `step` (left then right a row), then its
// rows y - r and y + r from x - r + 1 every `step` (top then bottom a
// column); the first clear spot nearest (Manhattan) in the first ring with
// one wins. None: nullopt (the callers' "keep the room" flag then keeps
// (x, y) or fails). The limit by step: tools/emu/corpse_spot.py limit.
template <class Clear>
std::optional<std::pair<int, int>> nearest_spot(int x, int y, Clear clear, int step = 1, int limit = 50) {
    if (clear(x, y)) return std::pair{ x, y };
    int best = -1, best_x = x, best_y = y;
    for (int radius = 1; radius < limit && best < 0; radius += step) {
        auto test = [&](int test_x, int test_y) {
            const int distance = std::abs(test_x - x) + std::abs(test_y - y);
            if (clear(test_x, test_y) && (best < 0 || distance < best)) { best = distance; best_x = test_x; best_y = test_y; }
        };
        for (int ty = y - radius; ty <= y + radius; ty += step) { test(x - radius, ty); test(x + radius, ty); }
        for (int tx = x - radius + 1; tx <= x + radius - 1; tx += step) { test(tx, y - radius); test(tx, y + radius); }
    }
    if (best < 0) return std::nullopt;
    return std::pair{ best_x, best_y };
}

// Where a saved corpse lies (FUN_005394a0 -> FUN_005352c0 -> FUN_0064e7e0(room,
// &xy, 2, 0x9c19, 4)): from subtile (x, y), the act town's start, the nearest
// spot, 4 apart, whose plus (FUN_0064d9b0 case 2) meets no bit of 0x9c19 in
// `flags(x, y)` (0x27 off the rooms; 0x1000 the units' footprints: the player
// standing on the start pushes it off). None: (x, y). Checked against
// tools/emu/corpse_spot.py (test_corpse_spot).
template <class Flags>
std::pair<int, int> corpse_spot(int x, int y, Flags flags) {
    const auto hit = [&](int at_x, int at_y) { return (flags(at_x, at_y) & 0x9c19) != 0; };
    const auto clear = [&](int at_x, int at_y) { return !hit(at_x, at_y) && !hit(at_x - 1, at_y) && !hit(at_x + 1, at_y) && !hit(at_x, at_y - 1) && !hit(at_x, at_y + 1); };
    return nearest_spot(x, y, clear, 4).value_or(std::pair{ x, y });
}

// Where a portal's twin stands (FUN_0056cf40 -> FUN_0064e7e0(room, &xy, 3,
// 0xbe11, 5)): from subtile (x, y), the level's type 11 spawn tile + 3, the
// nearest spot, 5 apart, whose 3x3 square (FUN_0064d9b0 case 3) meets no
// bit of 0xbe11 in `flags(x, y)` (0x27 off the rooms). None: (x, y)
// (0x56d033). Checked against tools/emu/corpse_spot.py's twin mode.
template <class Flags>
std::pair<int, int> twin_spot(int x, int y, Flags flags) {
    const auto clear = [&](int at_x, int at_y) {
        for (int row = -1; row <= 1; ++row)
            for (int column = -1; column <= 1; ++column)
                if (flags(at_x + column, at_y + row) & 0xbe11) return false;
        return true;
    };
    return nearest_spot(x, y, clear, 5).value_or(std::pair{ x, y });
}

// Where a SearchOpenXY skill goes (Skills.txt +6 & 0x80: Fire Wall, Meteor,
// Blizzard, Eruption, Volcano): FUN_004677b0, from FUN_00467880 on the
// client before the skill is sent. From subtile (x, y), the target's or,
// with none, the click's: when its word has bit 1 (FUN_0064cb30; 0x27 off
// the rooms), the nearest subtile without it within 7 (FUN_0064e780(room,
// &xy, 1, 1, 0, 7) -> FUN_0064dea0: size 1, rings of radius 1 to 6). That
// spot: the skill goes there, at the ground (the target dropped). None:
// nullopt, the target and the click as they were. Checked against
// tools/emu/click_free_spot.py (test_search_open_xy).
template <class Flags>
std::optional<std::pair<int, int>> search_open_xy(int x, int y, Flags flags) {
    const auto wall = [&](int at_x, int at_y) { return (flags(at_x, at_y) & 1) != 0; };
    if (!wall(x, y)) return std::nullopt;
    return nearest_spot(x, y, [&](int at_x, int at_y) { return !wall(at_x, at_y); }, 1, 7);
}

// FUN_0064e810 -> nearest_spot with expfield.d2 (`field`): the free
// subtile nearest (x, y) where something `size` across (FUN_0064d9b0: 0 / 1
// the subtile, 2 the plus, 3 the 3 x 3 box) meets no bit of `mask` in
// `flags(x, y)` (FUN_0064ca50: 0x27 off the rooms), and the field's walk
// from it back to (origin_x, origin_y) meets no bit of `walk_mask`
// (FUN_0066a670).
template <class Flags>
std::optional<std::pair<int, int>> field_spot(const std::vector<std::uint8_t>& field, int origin_x, int origin_y, int x, int y, int size, int mask, int walk_mask, Flags flags) {
    auto hit = [&](int at_x, int at_y, int bits) { const int cell_flags = flags(at_x, at_y); return cell_flags == 0x27 || (cell_flags & bits); };
    auto walk = [&](int at_x, int at_y) {
        static constexpr int kStepX[9] = { 0, 1, 1, 1, 0, -1, -1, -1, 0 }, kStepY[9] = { -1, -1, 0, 1, 1, 1, 0, -1, 0 };
        auto dir = [&] { return field[std::size_t((at_y - origin_y + 128) * 256 + at_x - origin_x + 128)]; };
        if (field.empty()) return true;
        if (hit(at_x, at_y, walk_mask)) return false;
        for (;;) {
            const auto step = dir();
            at_x += kStepX[step]; at_y += kStepY[step];
            if (dir() == 8) return true;
            if (hit(at_x, at_y, walk_mask)) return false;
        }
    };
    auto fits = [&](int at_x, int at_y) {
        if (size <= 1) return !hit(at_x, at_y, mask);
        if (size == 2) return !hit(at_x, at_y, mask) && !hit(at_x - 1, at_y, mask) && !hit(at_x + 1, at_y, mask) && !hit(at_x, at_y - 1, mask) && !hit(at_x, at_y + 1, mask);
        if (size > 3) return false;
        for (int row = -1; row <= 1; ++row)
            for (int column = -1; column <= 1; ++column)
                if (hit(at_x + column, at_y + row, mask)) return false;
        return true;
    };
    return nearest_spot(x, y, [&](int test_x, int test_y) { return fits(test_x, test_y) && walk(test_x, test_y); });
}

// Where a drop at subtile (x, y) lands (FUN_00555da0): from (x + 2, y + 3)
// if that's in a room, else (x, y), field_spot's free subtile (size 1, mask
// 0x3e01, walk 0x801). None found: the start, as FUN_0064dea0 keeps it for
// FUN_00555da0's flag (FUN_0055a550 passes 1), when it is in a room; else
// FUN_00555da0 returns 0 and FUN_0055a550 makes no item: nullopt. (Which
// room FUN_00463740 is asked, drops.md "Where a drop lands": `flags` stands
// for it.)
template <class Flags>
std::optional<std::pair<int, int>> drop_place(const std::vector<std::uint8_t>& field, int x, int y, Flags flags) {
    int at_x = x + 2, at_y = y + 3;
    if (flags(at_x, at_y) == 0x27) { at_x = x; at_y = y; }
    if (const auto spot = field_spot(field, x, y, at_x, at_y, 1, 0x3e01, 0x801, flags)) return spot;
    if (flags(at_x, at_y) == 0x27) return std::nullopt;   // the start has no room (FUN_00463740)
    return std::pair{ at_x, at_y };
}
// drop_place's spot, the dropper's own subtile (x, y) when none was made.
template <class Flags>
std::pair<int, int> drop_spot(const std::vector<std::uint8_t>& field, int x, int y, Flags flags) {
    return drop_place(field, x, y, flags).value_or(std::pair{ x, y });
}

}  // namespace d2d::game
