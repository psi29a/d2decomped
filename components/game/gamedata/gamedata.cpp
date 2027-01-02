// SPDX-License-Identifier: GPL-3.0-or-later
// GameData's runtime side: levels built on demand (the level builder),
// their populations, the COF timings the World reads. A translation unit
// of its own; load.hpp fills GameData at start.
#include "gamedata.hpp"

#include "cof_anim.hpp"
#include "data_folder.hpp"   // IWYU pragma: keep
#include "game.hpp"
#include "level.hpp"
#include "log.hpp"
#include "npc.hpp"
#include "spawning.hpp"
#include "tile_files.hpp"   // IWYU pragma: keep

#include <act1/cain.hpp>
#include <compcode.hpp>
#include <disguise.hpp>
#include <drlg.hpp>
#include <dt1.hpp>
#include <level_builder.hpp>
#include <level_ids.hpp>
#include <maze.hpp>
#include <monster_ids.hpp>
#include <monsters.hpp>
#include <mpq.hpp>
#include <object_ids.hpp>
#include <outdoor.hpp>
#include <outdoor_data.hpp>
#include <pops.hpp>
#include <room_tiles.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <skills.hpp>
#include <text_units.hpp>
#include <tile_pick.hpp>
#include <txt.hpp>
#include <unit_size.hpp>
#include <units.hpp>
#include <wav_length.hpp>
#include <world/events.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <format>
#include <functional>
#include <future>
#include <initializer_list>
#include <iterator>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

// The heavy members (the MPQs, the town, the act layouts) on the heap: the
// header holds them by pointer, so most files never parse their types.
GameData::GameData()
    : mpq_stack(std::make_unique<d2d::mpq::Stack>()), mpqs(*mpq_stack), town_level(std::make_unique<Level>()), town(*town_level),
      act_layouts(std::make_unique<ActLayouts>()), layouts(*act_layouts) {}
// Moved, the references bind to the same heap objects the pointers hand over.
GameData::GameData(GameData&&) noexcept = default;
GameData::~GameData() = default;

// Built once here: defaulted in the header, every file that holds one compiles its own copy.
Level::Level() = default;
Level::Level(const Level&) = default;
Level::Level(Level&&) noexcept = default;
Level& Level::operator=(const Level&) = default;
Level& Level::operator=(Level&&) noexcept = default;
Level::~Level() = default;

Spawning::LevelState::LevelState() = default;
Spawning::LevelState::LevelState(const LevelState&) = default;
Spawning::LevelState::LevelState(LevelState&&) noexcept = default;
Spawning::LevelState& Spawning::LevelState::operator=(const LevelState&) = default;
Spawning::LevelState& Spawning::LevelState::operator=(LevelState&&) noexcept = default;
Spawning::LevelState::~LevelState() = default;

Spawning::Spawning() = default;
Spawning::Spawning(const Spawning&) = default;
Spawning::Spawning(Spawning&&) noexcept = default;
Spawning& Spawning::operator=(const Spawning&) = default;
Spawning& Spawning::operator=(Spawning&&) noexcept = default;
Spawning::~Spawning() = default;

// FUN_00645270 as the draw asks it (FUN_0064fa00 -> FUN_0064f5b0) for a
// player: the disguise list, each entry held when the player has that
// state. Its +0xc8 bit 3 is "any held": FUN_00625a70 sets it as one goes
// on and clears it when none is left (FUN_0063a7b0(unit, 0x10)). A player
// of gfxtype 1 shows as that MonStats class in the mode FUN_00645190 gives.
// Fight::player_anim times the hero's modes by the same look; move_anim_base
// and move_velocity give its walk's rate and speed.
auto GameData::disguise_of(std::span<const std::string_view> held, int mode) const -> std::optional<Disguise> {
    const auto look = transformed_look(held, -1, mode);
    if (look.type != 1 || look.cls < 0 || std::size_t(look.cls) >= mon_npc.size() || mon_npc[std::size_t(look.cls)].code.empty()
        || look.mode < 0 || std::size_t(look.mode) >= kMonsterModes.size())
        return std::nullopt;
    return Disguise{ std::size_t(look.cls), kMonsterModes[std::size_t(look.mode)] };
}

// FUN_00645270 for a player of class `player_class` in player mode `mode`: its type, class and mode after the
// disguise list (each entry held when `held` has that state), the unit's own when none is.
auto GameData::transformed_look(std::span<const std::string_view> held, int player_class, int mode) const -> d2d::rules::DisguiseLook {
    std::vector<d2d::rules::DisguiseState> list;
    list.reserve(disguise_rows.size());
    bool flagged = false;
    for (const int row : disguise_rows) {
        auto& entry = list.emplace_back();
        if (row < 0 || std::size_t(row) >= state_names.size()) continue;
        const auto& name = state_names[std::size_t(row)];
        entry.held = std::ranges::contains(held, std::string_view(name));
        if (const auto info = states.find(name); info != states.end()) std::tie(entry.gfx_type, entry.gfx_class) = std::tuple{ info->second.gfx_type, info->second.gfx_class };
        flagged = flagged || entry.held;
    }
    std::vector<std::optional<std::uint32_t>> class_modes;
    if (flagged) {
        class_modes.reserve(mon_npc.size());
        for (const auto& npc : mon_npc) class_modes.emplace_back(npc.modes);
    }
    return d2d::rules::disguise_look({ 0, player_class, mode }, flagged, list, class_modes);
}

// FUN_006213d0 (EAX the mode): a player (type 0) 0x65 in RN, else 0xd5 (rules::moving_anim_rate); a look's
// type 1 its MonStats row's +0x38 in RN (15), else +0x36: the walk / run bases the loader derives.
int GameData::move_anim_base(const std::optional<Disguise>& look, bool run) const {
    if (!look || look->row >= monsters.types.size()) return run ? 0x65 : 0xd5;
    const auto& row = monsters.types[look->row];
    return run ? row.run_base : row.walk_base;
}

// FUN_00621360 (EAX the class): a player's CharStats WalkVelocity (+0x40); a look's MonStats Velocity (+0x32).
int GameData::move_velocity(const std::optional<Disguise>& look, int save_class) const {
    if (look && look->row < monsters.types.size()) return monsters.types[look->row].velocity;
    if (walk_velocity.empty()) return 0;
    return walk_velocity[std::size_t(std::clamp(save_class, 0, int(walk_velocity.size()) - 1))];
}

int level_act(const Level* level) { return level ? d2d::rules::level_ids::act_of(level->id) : 0; }

const std::vector<d2d::drlg::Placed>& ActLayouts::layout_of(int id) const {
    static const std::vector<d2d::drlg::Placed> kNone;
    switch (d2d::rules::level_ids::act_of(id)) {
        case 0: return act1_layout;
        case 1: return act2_layout;
        case 2: return act3_layout.levels;
        case 3: return act4_layout;
        case 4: return act5_layout;
        default: return kNone;
    }
}

// A composite's COF, the World's part of loading it: the file, its name
// (animdata's key) and timing.
CofAnim open_cof(const d2d::mpq::Stack& mpqs, const std::string& path) {
    CofAnim out;
    const auto bytes = mpqs.try_read(path);
    if (!bytes) return out;
    try {
        out.cof = d2d::cof::Cof(*bytes);
        out.timing.cof_speed = out.cof.speed(); out.timing.cof_frames = out.cof.frames_per_direction();
        out.timing.directions = out.cof.directions();
        const std::string_view path_view(path);
        out.timing.name = std::string(path_view.substr(path_view.rfind('\\') + 1, path_view.rfind('.') - path_view.rfind('\\') - 1));
        for (auto& letter : out.timing.name) letter = char(std::toupper(letter));
        out.path = path;
        out.ok = true;
    } catch (const std::exception& error) {
        d2d::log::warn("{}: {}", path, error.what());
    }
    return out;
}
// A player class's mode: COF <CC><mode><wclass>, the weapon class from the
// hand/shield bytes (compcode::weapon_class), hth when that one's missing.
CofAnim player_cof(const d2d::mpq::Stack& mpqs, const std::vector<d2d::compcode::Entry>& comp, int cls, int mode,
                   const std::array<std::uint8_t, 32>& gfx, std::string_view unit_class) {
    const char* class_code = kCharCode[cls];
    const std::string weapon_class(!unit_class.empty() ? unit_class : comp.empty() ? std::string_view{} : d2d::compcode::weapon_class(cls, comp, gfx[5], gfx[6], gfx[7]));
    // 0x5034b0: the path for all.
    auto path = [&](std::string_view weapon) { return std::format(R"(data\global\CHARS\{}\COF\{}{}{}.cof)", class_code, class_code, kModeCode[mode], weapon); };
    if (auto cof = open_cof(mpqs, path(weapon_class.empty() ? "hth" : weapon_class)); cof.ok) return cof;
    return open_cof(mpqs, path("hth"));
}
// An NPC's or object's: <root>\<code>\COF\<code><mode><weapon class>, the
// class from cof_weapon_class (BaseW, or hth for a monster's death).
// A monster's mode draws with MonMode.txt's token: knockback (code KB) is
// GH's COF, as no monster has a KB one.
CofAnim npc_cof(const d2d::mpq::Stack& mpqs, const Npc& npc, std::string_view mode) {
    const std::string_view token = npc.root == "monsters" && mode == "KB" ? std::string_view("GH") : mode;
    return open_cof(mpqs, std::format(R"(data\global\{}\{}\COF\{}{}{}.cof)", npc.root, npc.code, npc.code, token, cof_weapon_class(npc, token)));
}
// The timing lookups: the COF and animdata only (the World's).
template <class Key, class Load>
const GameData::AnimTiming& timing_of(const GameData& game_data, std::map<Key, GameData::AnimTiming>& cache, const Key& key, Load&& load) {
    auto found = cache.find(key);
    if (found == cache.end()) {
        GameData::AnimTiming timing = load();
        if (const auto anim = game_data.anim_data.find(timing.name); anim != game_data.anim_data.end()) std::tie(timing.speed, timing.frames, timing.action) = std::tuple{ anim->second.speed, anim->second.frames, anim->second.action };
        found = cache.emplace(key, std::move(timing)).first;
    }
    return found->second;
}
// A monster's or object's COF timing for a mode, cached by the COF it names.
std::uint32_t GameData::sound_ms(int index) const {
    if (index < 0 || std::size_t(index) >= sounds.size()) return 0;
    if (const auto found = sound_lengths.find(index); found != sound_lengths.end()) return found->second;
    std::uint32_t length = 0;
    for (const char* folder : { R"(data\global\sfx\)", R"(data\local\sfx\)" })
        if (const auto file = mpqs.try_read(std::string(folder) + sounds[std::size_t(index)].file)) {
            length = d2d::rules::wav_ms(*file).value_or(0);
            break;
        }
    sound_lengths.emplace(index, length);
    return length;
}

const GameData::AnimTiming& GameData::npc_timing(const Npc& npc, std::string_view mode) const {
    auto key = npc.root + "/" + npc.code + "/" + std::string(mode) + "/" + std::string(cof_weapon_class(npc, mode));
    for (const auto& component : npc.comp) key += "/" + component;
    return timing_of(*this, npc_timings, key, [&] { return npc_cof(mpqs, npc, mode).timing; });
}
const GameData::AnimTiming& GameData::composite_timing(int d2s_class, int mode, const std::array<std::uint8_t, 32>& gfx,
                                                       std::string_view weapon_class) const {
    std::array<std::uint8_t, 19> key{ std::uint8_t(d2s_class), std::uint8_t(mode) };
    std::copy(gfx.begin(), gfx.begin() + 16, key.begin() + 2);
    // The token as its id names it (an unknown one hth, as the token map at 0x72ef30 has it), so the key and the COF agree.
    const int class_id = weapon_class.empty() ? -1 : d2d::compcode::wclass_id(weapon_class);
    const std::string_view canonical = class_id < 0 ? std::string_view{} : d2d::compcode::kWClass[std::size_t(class_id)];
    key[18] = class_id < 0 ? std::uint8_t(0xff) : std::uint8_t(class_id);
    return timing_of(*this, composite_timings, key, [&] { return player_cof(mpqs, comp, d2s_class, mode, gfx, canonical).timing; });
}

bool GameData::fades(std::span<const std::string_view> held) const {
    return std::ranges::any_of(held, [&](std::string_view name) { return std::ranges::contains(fade_states, name); });
}

// FUN_00657010 (MonStats2 HDv..S8v): one leading '"' is skipped and any later
// '"' ends the text; the list stops at an empty entry or one longer than 4
// characters, and keeps at most 12 codes. 1.14d's lists hit none of these.
std::vector<std::string> split_variants(std::string_view text) {
    constexpr std::size_t kMaxVariants = 12;
    std::vector<std::string> out;
    if (text.starts_with('"')) text.remove_prefix(1);
    text = text.substr(0, text.find('"'));
    while (out.size() < kMaxVariants) {
        const auto comma = text.find(',');
        const auto entry = text.substr(0, comma);
        if (entry.empty() || entry.size() > 4) break;
        out.emplace_back(entry);
        if (comma == std::string_view::npos) break;
        text.remove_prefix(comma + 1);
    }
    return out;
}

// MonStats2 row by Id.
std::unordered_map<std::string, std::size_t> id_rows(const d2d::txt::Table& table) {
    std::unordered_map<std::string, std::size_t> out;
    for (std::size_t row = 0; row < table.size(); ++row) out.emplace(std::string(table.get(row, "Id")), row);
    return out;
}

// A level's own light (FUN_00474550 via FUN_00619d70 -> FUN_0066bfd0, LevelDefs
// +0x88..+0x8b): when any of Levels.txt
// Intensity / Red / Green / Blue is set its Intensity replaces the day's.
// 0x4ded20: the view's light, the level's own colour first.
int level_light(std::string_view intensity, std::string_view red, std::string_view green, std::string_view blue) {
    auto number = [](std::string_view text) { return std::atoi(std::string(text).c_str()); };
    return number(intensity) || number(red) || number(green) || number(blue) ? number(intensity) : -1;
}

// A MonStats row as a composite: its code, MonStats2 BaseW, layers and flags,
// from the MonStats2 row its MonStatsEx names (the tables aren't row-aligned:
// 734 vs 609 rows).
Npc monster_npc(const GameData& game_data, const d2d::txt::Table& monstats, const d2d::txt::Table& ms2,
                const std::unordered_map<std::string, std::size_t>& ms2_rows, std::size_t row) {
    const auto found = ms2_rows.find(std::string(monstats.get(row, "MonStatsEx")));
    const std::size_t row2 = found == ms2_rows.end() ? row : found->second;
    Npc npc;
    npc.root   = "monsters";
    npc.mode   = "NU";
    npc.code   = std::string(monstats.get(row, "Code"));
    npc.hc_idx = std::atoi(std::string(monstats.get(row, "hcIdx")).c_str());
    npc.id     = std::string(monstats.get(row, "Id"));
    npc.interact = monstats.get(row, "interact") == "1";
    npc.flying = monstats.get(row, "flying") == "1";
    npc.in_town = monstats.get(row, "inTown") == "1";
    npc.base_w = std::string(ms2.get(row2, "BaseW"));
    npc.composite_death = ms2.get(row2, "compositeDeath") == "1";
    npc.size_x = std::atoi(std::string(ms2.get(row2, "SizeX")).c_str());
    npc.size_y = d2d::rules::unit_size_y(int(d2d::rules::UnitType::kMonster), std::atoi(std::string(ms2.get(row2, "SizeY")).c_str()));   // FUN_006205a0
    npc.shape = UnitShape::monster(npc.size_x, (monstats.get(row, "npc") == "1" || npc.in_town) && !npc.interact, npc.flying,
                                   monstats.get(row, "opendoors") == "1");
    npc.light  = std::atoi(std::string(ms2.get(row2, "Light")).c_str());
    npc.light_colour = colour_cells([&](const std::string& column) { return ms2.get(row2, column); }, "light-r", "light-g", "light-b");
    npc.bleed  = std::atoi(std::string(ms2.get(row2, "bleed")).c_str());
    npc.overlay_class = std::atoi(std::string(ms2.get(row2, "OverlayHeight")).c_str()) - 1;
    npc.hit_class = std::atoi(std::string(ms2.get(row2, "HitClass")).c_str());
    npc.trans_lvl = std::atoi(std::string(monstats.get(row, "TransLvl")).c_str());
    npc.no_unique_shift = ms2.get(row2, "noUniqueShift") == "1";
    npc.shadow = ms2.get(row2, "Shadow") == "1";   // FUN_004aedd0: +5 & 0x40 clears unit +0xc4 bit 5, which FUN_00471620 draws no shadow for
    npc.dead_col = ms2.get(row2, "deadCol") == "1";
    npc.height = std::atoi(std::string(ms2.get(row2, "Height")).c_str());
    npc.automap = std::atoi(std::string(ms2.get(row2, "automapCel")).c_str());   // MonStats2 +0x118 (FUN_00458dc0's unit type 1)
    npc.utrans = { std::atoi(std::string(ms2.get(row2, "Utrans")).c_str()), std::atoi(std::string(ms2.get(row2, "Utrans(N)")).c_str()),
                 std::atoi(std::string(ms2.get(row2, "Utrans(H)")).c_str()) };
    if (const auto velocity = monstats.get(row, "Velocity"); !velocity.empty()) npc.velocity = float(std::atoi(std::string(velocity).c_str()));
    const auto ai_name = monstats.get(row, "AI");
    npc.town_ai = ai_name == "Npc" ? TownAi::npc : ai_name == "Towner" ? TownAi::towner : ai_name == "Vendor" ? TownAi::vendor : ai_name == "JarJar" ? TownAi::jarjar
                : ai_name == "Navi" ? TownAi::navi : TownAi::none;
    // MonStats2 +0xf0: mDT..mRN as bits 0..15, a mode's MonMode index (the loader's descriptors, 0x657a09..0x657a55).
    for (std::size_t mode = 0; mode < kMonsterModes.size(); ++mode)
        if (ms2.get(row2, "m" + std::string(kMonsterModes[mode])) == "1") npc.modes |= 1U << mode;
    // Hover name: MonStats' string key, only for units MonStats2 marks
    // selectable (isSel) — not the chicken or the camp's guard rogues,
    // whose name key "Dummy" reads "an evil force".
    // `title` is that name whatever isSel says (an item's "Reanimate as:", FUN_004e4d80's 0x17).
    {
        std::string key(monstats.get(row, "NameStr"));        // 1.14d; "namco" on the CD, which has no NameStr
        if (key.empty()) key = std::string(monstats.get(row, monstats.col("namco")));
        auto name = lookup_string(game_data, key);
        npc.title = name ? u16_to_utf8(*name) : std::move(key);
        if (ms2.get(row2, "isSel") == "1") npc.name = npc.title;
    }
    if (npc.code.empty()) return npc;
    if (npc.base_w.empty()) npc.base_w = "hth";
    for (std::size_t layer = 0; layer < 16; ++layer) {
        if (ms2.get(row2, kLayerCode[layer]) != "1") continue;
        const auto variants = split_variants(ms2.get(row2, kVariant[layer]));
        npc.comp[layer] = variants.empty() || variants[0].empty() ? "lit" : variants[0];
    }
    return npc;
}

// Skills (components/rules/combat/skills.hpp): skillcalc.txt's operand names,
// ItemStatCost's stat names and Skills.txt's rows with their calcs
// compiled, SkillDesc's tab, icon and name. A calc that doesn't compile is
// logged and reads 0.

Spawning start_spawning(const GameData& game_data, int difficulty) {
    Spawning spawning;
    spawning.difficulty = std::clamp(difficulty, 0, 2);
    // FUN_00530930: the regions (FUN_00547d20), the object seed
    // (FUN_00546c60), sunitproxy (FUN_00536070) and quests (FUN_00545d80)
    // each take a step of the game seed, {map seed, 666} with -seed
    // (FUN_0052c280); the regions are made on theirs, levels 1 up.
    spawning.game = d2d::rules::Rng{ game_data.map_seed };
    d2d::rules::Rng region_seed{ spawning.game.next() };
    spawning.objects = d2d::rules::Rng{ spawning.game.next() };   // object_seed()
    spawning.proxy = d2d::rules::Rng{ spawning.game.next() };     // sunitproxy
    spawning.quests = d2d::rules::Rng{ spawning.game.next() };    // the quests' (FUN_00545d80 -> FUN_00650e40: list +0x18)
    spawning.regions.resize(game_data.level_mon.size());
    for (std::size_t id = 1; id < game_data.level_mon.size(); ++id)
        spawning.regions[id] = d2d::rules::monster_region(game_data.monsters, game_data.level_mon[id], spawning.difficulty, region_seed);
    return spawning;
}

namespace {

struct RoomRect { int x, y, width, height; };           // act tiles

// A level's rooms, act tiles, in the order they were made (Level::rooms).
// The camp (a preset level, no generated rooms) as 8x8 rooms, row by row:
// its preset split (FUN_00666680), each put at the head of the level's
// list, as game.exe's (tools/emu drlg.py, level +0x10).
std::vector<RoomRect> room_rects(const Level& level) {
    std::vector<RoomRect> rects;
    if (!level.rooms.empty()) {
        for (const auto& room : level.rooms) rects.push_back({ level.world_x + room.x, level.world_y + room.y, room.width, room.height });
        return rects;
    }
    const int width = level.ds1.width() - 1, height = level.ds1.height() - 1;   // the DS1's last column and row are its edge
    for (int y = 0; y < height; y += 8)
        for (int x = 0; x < width; x += 8)
            rects.push_back({ level.world_x + x, level.world_y + y, std::min(8, width - x), std::min(8, height - y) });
    return rects;
}

std::size_t room_count(const Level& level) {
    return level.rooms.empty() ? std::size_t((level.ds1.width() + 6) / 8) * std::size_t((level.ds1.height() + 6) / 8) : level.rooms.size();
}

// FUN_00642630: the level's first room holding the point, right and bottom edges out (FUN_0066b980).
// game.exe walks its list newest first; rooms don't overlap, so the order doesn't matter.
int room_holding(const std::vector<RoomRect>& rects, const Level& level, float x, float y) {
    const int tile_x = level.world_x + int(std::floor(x)), tile_y = level.world_y + int(std::floor(y));
    for (std::size_t i = 0; i < rects.size(); ++i)
        if (tile_x >= rects[i].x && tile_y >= rects[i].y && tile_x < rects[i].x + rects[i].width && tile_y < rects[i].y + rects[i].height) return int(i);
    return -1;
}

// FUN_0066bc20's test: under 6 tiles apart on both axes.
bool close(const RoomRect& room, const RoomRect& other) {
    const int gap_x = room.x < other.x ? other.x - room.width - room.x : room.x - other.width - other.x;
    const int gap_y = room.y < other.y ? other.y - room.height - room.y : room.y - other.height - other.y;
    return gap_x < 6 && gap_y < 6;
}

struct NearRoom { const Level* level; int room; RoomRect rect; };

// FUN_0066bbc0: a bubble sort moving a room wholly left of or above the
// one before it ahead.
void sort_near(std::vector<NearRoom>& list) {
    for (std::size_t pass = list.size() ? list.size() - 1 : 0; pass > 0; --pass)
        for (std::size_t i = 0; i + 1 < list.size(); ++i) {
            const auto &first = list[i].rect, &second = list[i + 1].rect;
            if (second.x + second.width <= first.x || second.y + second.height <= first.y) std::swap(list[i], list[i + 1]);
        }
}

// A room's near list (room2 +8, FUN_0066c370): its level's rooms close to
// it in the level's list order (newest first), itself included, sorted;
// then, for each vis slot n its flags hold (+0x28 & 0x10 << n, FUN_00667970:
// a wall tile of type 10 / 11 and style n; none in level 0x85), that slot's
// level (FUN_0066c220). Its rooms are tested for the bit of a slot j of its
// own Vis that names this level (FUN_0066be80, list order): for a walk
// across (Warp n -1), each such room close to this one, the first j that
// finds any; for a warp, the first such room, j the k-th slot back with k
// this slot's rank among this level's slots to that level, else the first
// j that finds one (FUN_0066be10 links it). Each append sorts the list
// again (FUN_0066bda0). tools/emu/near_rooms.py (test_room_near --near).
// The flags are every preset room's walk slots (walk_slot_flags), its walls'
// slots, and a plain room's cell's contact slots (FUN_00675770).
std::vector<NearRoom> near_list(const GameData& game_data, const Level& level, int room) {
    const auto rects = room_rects(level);
    const auto& self = rects[std::size_t(room)];
    std::vector<NearRoom> list;
    for (std::size_t i = rects.size(); i-- > 0;)
        if (close(self, rects[i])) list.push_back({ &level, int(i), rects[i] });
    sort_near(list);
    const auto flagged = [](const Level& other) { return other.room_flags.size() == room_count(other); };
    const auto flags = flagged(level) ? level.room_flags[std::size_t(room)] : 0;
    if (flagged(level) && level.id != 0x85)
        for (std::size_t slot = 0; slot < 8; ++slot) {
            // The slot's level is built here as game.exe does (FUN_006424a0).
            const bool warp = level.vis_warp[slot] != -1;
            if (!(flags & (0x10u << slot)) || level.vis[slot] <= 0) continue;
            const Level* other = game_data.level(level.vis[slot]);
            if (!other || !flagged(*other)) continue;
            const auto other_rects = room_rects(*other);
            // FUN_0066be80 on the other level's slot j.
            const auto take = [&](std::size_t back) {
                bool found = false;
                for (std::size_t i = other_rects.size(); i-- > 0;) {
                    if (!(other->room_flags[i] & (0x10u << back))) continue;
                    if (warp) { list.push_back({ other, int(i), other_rects[i] }); sort_near(list); return true; }
                    if (close(self, other_rects[i])) { list.push_back({ other, int(i), other_rects[i] }); sort_near(list); found = true; }
                }
                return found;
            };
            bool done = false;
            if (warp) {
                const auto rank = std::count(level.vis.begin(), level.vis.begin() + std::ptrdiff_t(slot), level.vis[slot]);
                std::ptrdiff_t seen = 0;
                for (std::size_t back = 0; back < 8 && !done; ++back) {
                    if (other->vis[back] != level.id) continue;
                    if (seen++ == rank) { done = take(back); break; }
                }
            }
            for (std::size_t back = 0; back < 8 && !done; ++back)
                if (other->vis[back] == level.id) done = take(back);
        }
    for (const auto& neighbour : level.nearby) {
        // Two levels with flags: the slots' (above), a walk across too.
        if (flagged(level) && flagged(*neighbour.level)) continue;
        const auto other = room_rects(*neighbour.level);
        for (std::size_t i = other.size(); i-- > 0;)
            if (close(self, other[i])) { list.push_back({ neighbour.level, int(i), other[i] }); sort_near(list); }
    }
    for (const auto& warp : level.warps) {
        if (room_holding(rects, level, warp.x, warp.y) != room) continue;
        const Level* destination = game_data.level(warp.destination);
        if (!destination || destination->rooms.empty()) continue;
        if (flagged(level) && flagged(*destination)) continue;                // the flags' (above)
        const auto back = std::ranges::find(destination->warps, level.id, &Level::Warp::destination);
        if (back == destination->warps.end()) continue;
        const auto other = room_rects(*destination);
        if (const int there = room_holding(other, *destination, back->x, back->y); there >= 0) {
            list.push_back({ destination, there, other[std::size_t(there)] });
            sort_near(list);
        }
    }
    return list;
}

// One room coming into play at the spawning's difficulty (FUN_0052d0f0):
// its preset units (FUN_005559a0 → FUN_0054e600), its object groups
// (FUN_00552610), then the room populated (FUN_0054ec90), all on the room1
// seed; the objects it made stamped into the walk grid.
void populate(const GameData& game_data, Spawning& spawning, const Level& level, std::size_t made_index) {
    static constexpr const char* kSfx[3] = { "", "(N)", "(H)" };
    const int difficulty = spawning.difficulty;
    auto& state = spawning.levels[&level];
    // A camp room: no object groups and no population (the object seed
    // stays put); its preset units (FUN_005559a0: the objects, then the
    // monsters, each the room's preset list, the DS1's order reversed)
    // each made (FUN_00555230 → FUN_00552df0) on a step of the game seed,
    // their unit seed. Proven: tools/emu diff_drlg.py game, $LEVELS from 1.
    // Its room seeds come with the first roll on them (keep_camp_seeds).
    if (level.rooms.empty()) {
        if (state.rooms_up.empty()) state.rooms_up.assign(room_count(level), false);
        if (made_index >= state.rooms_up.size() || state.rooms_up[made_index]) return;
        state.rooms_up[made_index] = true;
        auto& room = spawning.populated.emplace_back();
        room.level = &level;
        room.spawns_from = room.spawns_to = state.spawns.size();
        for (const char* root : { "objects", "monsters" })
            for (auto it = level.npcs.rbegin(); it != level.npcs.rend(); ++it)
                if (it->room == int(made_index) && !it->quest && it->root == root) {
                    it->seed = d2d::rules::Rng{ spawning.game.next() };
                    if (it->root == "objects") spawning.number_npc(*it);
                    else room.npcs.push_back(std::size_t(level.npcs.rend() - it) - 1);
                    // Its init's two draws: the look (FUN_005739d0) and the life
                    // (FUN_00573cb0); what the Npc AI thinks on (town_npcs.hpp).
                    // The guard rogues' init draws (up to 11) aren't stepped: AI Idle, they never read
                    // their seed again (Idle only stands 200 frames: monster-ai.md), so none of it shows.
                    if (it->town_ai != TownAi::none) { it->seed.next(); it->seed.next(); }
                }
        return;
    }
    const auto& region = std::size_t(level.id) < spawning.regions.size() ? spawning.regions[std::size_t(level.id)] : d2d::rules::Region{};
    if (state.rooms_up.empty()) {
        state.rooms_up.assign(level.rooms.size(), false);
        level.region[std::size_t(difficulty)].clear();
        for (std::size_t k = 0; k < region.spawns && k < region.types.size(); ++k) level.region[std::size_t(difficulty)].push_back(region.types[k].first);
    }
    if (made_index >= level.rooms.size() || state.rooms_up[made_index] || level.walk.empty()) return;
    state.rooms_up[made_index] = true;
    auto& spawns = state.spawns;
    const std::size_t first = spawns.size();
    const auto& made = level.rooms[made_index];
    auto& level_rw = const_cast<Level&>(level);                 // GameData owns its levels mutable
    const auto npcs_before = level.npcs.size();
    auto stamp_made = [&] {
        for (auto i = npcs_before; i < level_rw.npcs.size(); ++i) stamp_footprint(level_rw, level_rw.npcs[i]);
    };
    // objgroups.cpp's port, game.exe's to the subtile on every difficulty.
    room_objects(game_data, spawning, level, made_index);
    stamp_made();
    // What it made, in the order made: the objects numbered now, the NPCs with the room's spawns.
    auto& room = spawning.populated.emplace_back();
    room.level = &level;
    room.spawns_from = first;
    room.spawns_to = spawns.size();
    for (auto i = npcs_before; i < level.npcs.size(); ++i)
        if (level.npcs[i].root == "objects") spawning.number_npc(level.npcs[i]);
        else room.npcs.push_back(i);
    seed_client_units(level_rw);                                // the new ones, as they're made
    if (spawns.size() > first)
        d2d::log::info("  room ({}, {}) of {} {}: {} monsters", made.x, made.y, level.name, kSfx[difficulty], spawns.size() - first);
}

}  // namespace

int room_of(const Level& level, float x, float y) { return room_holding(room_rects(level), level, x, y); }

// FUN_00552ee0: +1 on the type's counter (a sum of -1 is stored as 1).
void Spawning::number_npc(const Npc& npc) {
    if (npc.unit_id != 0) return;
    if (npc.root == "objects") {
        npc.unit_id = next_object_id++;
        if (next_object_id == 0xffffffffu) next_object_id = 1;
    } else {
        npc.unit_id = std::uint32_t(next_monster_id++);
    }
}

std::optional<d2d::drlg::Outdoor::RoomSeed> level_room(const Level& level, std::size_t index) {
    const auto rects = room_rects(level);
    if (index >= rects.size()) return std::nullopt;
    const auto& rect = rects[index];
    return d2d::drlg::Outdoor::RoomSeed{ .x = rect.x - level.world_x, .y = rect.y - level.world_y, .width = rect.width, .height = rect.height };
}

// The camp's room seeds, kept for the rolls on them: each room's room1 seed (FUN_006422a0: its tile seed
// stepped once more after its tile picks), laid as preset_rooms picks the camp's tiles with the rooms up so far
// (Spawning order) first, as relevel lays a generated level. game.exe lays a room's tiles, and takes its room1
// seed, as it comes up (FUN_0061b190), so the picks of a room coming up later, and its seed, depend on the rooms
// up by then: each call after the first lays the camp again with `order` as it stands and gives the rooms new to
// it theirs; a room already up keeps its stream (its room1 is made). Which rooms were laid is kept by index
// (seeds_laid), not as a prefix of `order`: a retired room leaves `order` (age_live_room), so a prefix
// length would count a room that came up after it as laid.
bool keep_camp_seeds(const GameData& game_data, const Level& level, Spawning::LevelState& state) {
    if (!level.rooms.empty()) return true;
    const auto laid = [&](std::size_t index) { return index >= state.room_seeds.size() || (index < state.seeds_laid.size() && state.seeds_laid[index]); };   // past the camp's rooms: nothing to lay
    if (!state.room_seeds.empty() && std::ranges::all_of(state.order, laid)) return true;
    const auto camp = camp_room1_seeds(game_data, state.order);
    if (!camp) return false;
    const bool first = state.room_seeds.empty();
    if (first) {
        state.room_seeds.assign(room_rects(level).size(), {});
        for (std::size_t index = 0; index < camp->size() && index < state.room_seeds.size(); ++index) state.room_seeds[index] = d2d::rules::Rng{ (*camp)[index] };
    }
    if (state.seeds_laid.size() < state.room_seeds.size()) state.seeds_laid.resize(state.room_seeds.size());
    for (const auto index : state.order) {
        if (laid(index)) continue;
        if (!first && index < camp->size()) state.room_seeds[index] = d2d::rules::Rng{ (*camp)[index] };
        state.seeds_laid[index] = true;
    }
    return true;
}

// The level's own monster of MonStats `row`'s family (FUN_0063ec70): the
// first of the level's list (Levels.bin +0x33 / +0x36: Mon1..10) of that
// BaseId; else up the family's chain (NextInClass, at most its count,
// MonStats +0x4a) while the next's Level is at most MonLvl1Ex + 1. A level
// with no list keeps `row`.
int level_monster(const GameData& game_data, const Level& level, int row) {
    const auto& types = game_data.monsters.types;
    if (row < 0 || std::size_t(row) >= types.size() || std::ranges::none_of(level.mon.mon, [](int mon_row) { return mon_row >= 0; })) return row;
    const int base = types[std::size_t(row)].base;
    if (base < 0 || std::size_t(base) >= types.size()) return row;
    const auto listed = std::ranges::find_if(level.mon.mon, [&](int mon_row) { return mon_row >= 0 && std::size_t(mon_row) < types.size() && types[std::size_t(mon_row)].base == base; });
    if (listed != level.mon.mon.end()) return *listed;
    const int top = std::size_t(level.id) < game_data.area_level.size() ? game_data.area_level[std::size_t(level.id)][0] + 1 : 0;
    int pick = row;
    std::size_t steps = 0;
    for (int next = types[std::size_t(base)].next_in_class; next >= 0 && std::size_t(next) < types.size() && steps < types.size() && types[std::size_t(next)].level[0] <= top;
         next = types[std::size_t(next)].next_in_class, ++steps)
        pick = next;
    return pick;
}

std::uint32_t area_id_at(const GameData& game_data, const Level& level, float from_x, float from_y, float x, float y) {
    const float act_x = x + float(level.world_x), act_y = y + float(level.world_y);
    auto id_in = [&](const Level& holder, int room, const RoomRect& rect) -> std::uint32_t {   // FUN_0066ce30 on that room
        if (act_x < float(rect.x) || act_y < float(rect.y) || act_x >= float(rect.x + rect.width) || act_y >= float(rect.y + rect.height)) return 0;
        if (std::size_t(room) >= holder.room_areas.size() || holder.room_areas[std::size_t(room)].empty()) return 1;   // a whole room (the camp's too)
        const int at_x = int(act_x) - holder.world_x, at_y = int(act_y) - holder.world_y;
        for (const auto& area : holder.room_areas[std::size_t(room)])
            if (at_x >= area.left && at_y >= area.top && at_x < area.right && at_y < area.bottom) return area.id;
        return 0xffffffffu;
    };
    const Level* from_level = &level;
    int from_room = room_of(level, from_x, from_y);
    for (std::size_t k = 0; from_room < 0 && k < level.nearby.size(); ++k) {             // the unit stands next door
        from_level = level.nearby[k].level;
        from_room = room_of(*from_level, from_x - float(level.nearby[k].dx), from_y - float(level.nearby[k].dy));
    }
    if (from_room < 0) return 0;
    if (const auto id = id_in(*from_level, from_room, room_rects(*from_level)[std::size_t(from_room)])) return id;
    for (const auto& near_room : near_list(game_data, *from_level, from_room))
        if (const auto id = id_in(*near_room.level, near_room.room, near_room.rect)) return id;
    return 0;
}

// The near list (room2 +8, FUN_0066c370) of the room holding (x, y) cells:
// each (level, room index) in game.exe's order; empty outside every room.
// 0x65a590: whether a unit's room is in another's.
std::vector<std::pair<const Level*, int>> near_rooms(const GameData& game_data, const Level& level, float x, float y) {
    std::vector<std::pair<const Level*, int>> rooms;
    const int room = room_holding(room_rects(level), level, x, y);
    if (room < 0) return rooms;
    for (const auto& near_room : near_list(game_data, level, room)) rooms.emplace_back(near_room.level, near_room.room);
    return rooms;
}


// Whether a near-list room has come up (Spawning::LevelState::order): room1
// +0 holds null for one whose room1 isn't made, which FUN_00463740 skips. A
// level no rooms are kept for (no state): all count.
static bool room_come_up(const Spawning* spawning, const Level& level, const NearRoom& near_room) {
    if (!spawning || !spawning->levels.contains(&level)) return true;
    const auto found = spawning->levels.find(near_room.level);
    return found != spawning->levels.end() && std::ranges::contains(found->second.order, std::size_t(near_room.room));
}

// Where a missile in the room holding (x, y) cells can be: that room's rect,
// then its near list's, act subtiles {x, y, w, h} (FUN_00463740 over room1
// +0 / +0x24). Empty when no room holds it. With `spawning`, a near room
// counts once it's come up (Spawning::LevelState::order): room1 +0 holds
// null for one whose room1 isn't made, and FUN_00463740 skips it. A level
// no rooms are kept for (no state): all count. The fight, the thinks and the
// client pass the World's.
// A point in no room of `level` but in a neighbour level's (its rooms joined to this one's in the act,
// Level::nearby) is in that room: FUN_00463740 goes on through that room's own near list.
std::vector<std::array<int, 4>> missile_rooms(const GameData& game_data, const Level& level, float x, float y, const Spawning* spawning) {
    const Level* holder = &level;
    int room = room_holding(room_rects(level), level, x, y);
    for (std::size_t index = 0; room < 0 && index < level.nearby.size(); ++index) {
        const auto& neighbour = level.nearby[index];
        room = room_holding(room_rects(*neighbour.level), *neighbour.level, x - float(neighbour.dx), y - float(neighbour.dy));
        if (room >= 0) holder = neighbour.level;
    }
    if (room < 0) return {};
    const auto list = near_list(game_data, *holder, room);
    const auto made = [&](const NearRoom& near_room) { return room_come_up(spawning, *holder, near_room); };
    std::vector<std::array<int, 4>> rects{ { 0, 0, 0, 0 } };
    for (const auto& near_room : list) {
        const std::array<int, 4> rect{ near_room.rect.x * 5, near_room.rect.y * 5, near_room.rect.width * 5, near_room.rect.height * 5 };
        const bool own = near_room.level == holder && near_room.room == room;
        if (own) rects[0] = rect;
        if (own || made(near_room)) rects.push_back(rect);   // FUN_00463740: a null slot of room1 +0 is skipped
    }
    return rects;
}

// FUN_00463740 on room `from` of `level`: (x, y), subtiles off the level's
// origin, in the room's own rect (+0x4c, +0x50, +0x54, +0x58), else the first
// room of its near list holding it (room1 +0, null slots skipped: see
// missile_rooms), whichever level that room belongs to. None when no room does.
std::optional<NearHolder> near_room_holder(const GameData& game_data, const Level& level, std::size_t from, int x, int y, const Spawning* spawning) {
    const auto rects = room_rects(level);
    if (from >= rects.size()) return std::nullopt;
    const int act_x = level.world_x * 5 + x, act_y = level.world_y * 5 + y;
    const auto holds = [&](const RoomRect& rect) { return act_x >= rect.x * 5 && act_y >= rect.y * 5 && act_x < (rect.x + rect.width) * 5 && act_y < (rect.y + rect.height) * 5; };
    if (holds(rects[from])) return NearHolder{ &level, from };
    for (const auto& near_room : near_list(game_data, level, int(from)))
        if (room_come_up(spawning, level, near_room) && holds(near_room.rect)) return NearHolder{ near_room.level, std::size_t(near_room.room) };
    return std::nullopt;
}

// FUN_00554ea0 -> FUN_0064e7b0 -> FUN_0064dea0: the spot search starts in the room holding the
// target (FUN_00554ea0's FUN_00463740 from the caster's room) and asks FUN_00463740 of each subtile
// from the room the last lookup found (ECX = [EBP + 8], rewritten at 0x64e043 and 0x64e13c before the
// collision test, FUN_0064d9b0): a subtile no room holds is skipped. The grid d2d keeps per level reads
// open where no room is (a preset's last DS1 column and row, room_rects; the gaps between a maze's
// rooms), where game.exe has no room at all: without the test a blocked target could slide there.
std::optional<std::pair<int, int>> room_warp_spot(const GameData& game_data, const Level& level, int x, int y, const Spawning* spawning) {
    const float cell_x = (float(x) + 0.5f) / 5, cell_y = (float(y) + 0.5f) / 5;
    const Level* holder = &level;
    int room = room_holding(room_rects(level), level, cell_x, cell_y);
    for (std::size_t index = 0; room < 0 && index < level.nearby.size(); ++index) {
        const auto& neighbour = level.nearby[index];
        room = room_holding(room_rects(*neighbour.level), *neighbour.level, cell_x - float(neighbour.dx), cell_y - float(neighbour.dy));
        if (room >= 0) holder = neighbour.level;
    }
    if (room < 0) return std::nullopt;
    NearHolder current{ holder, std::size_t(room) };
    return level.warp_spot(x, y, [&](int sub_x, int sub_y) {
        const int at_x = sub_x + (level.world_x - current.level->world_x) * 5, at_y = sub_y + (level.world_y - current.level->world_y) * 5;
        const auto found = near_room_holder(game_data, *current.level, current.room, at_x, at_y, spawning);
        if (!found) return false;
        current = *found;
        return true;
    });
}

// A player's Leap start (srvstfunc 40, FUN_005d9d50) asks FUN_005d9ce0 of the
// skill's target point (FUN_0056d2c0) before FUN_005d9a10 pulls it back to
// aurarange: the caster in a room (FUN_00620bb0), the point in that room or
// its near list (FUN_00463740), and that room's level not a town
// (FUN_0061ab00: FUN_006426a0 on its level id, levels 1, 40, 75, 103, 109)
// unless the row's InTown (+5 bit 0). A refusal fails the start.
// 0x4c8350
bool leap_point_open(const GameData& game_data, const Level& level, float from_x, float from_y, int to_x, int to_y, bool skill_in_town,
                     const Spawning* spawning) {
    const int from = room_holding(room_rects(level), level, from_x, from_y);
    if (from < 0) return false;
    const auto holder = near_room_holder(game_data, level, std::size_t(from), to_x, to_y, spawning);
    return holder && (skill_in_town || !d2d::rules::level_ids::is_town(holder->level->id));
}

std::vector<AutomapRoom> automap_rooms(const GameData& game_data, const Level& level, float x, float y) {
    const int room = room_holding(room_rects(level), level, x, y);
    if (room < 0) return {};
    std::vector<AutomapRoom> rooms;
    for (const auto& near_room : near_list(game_data, level, room))
        rooms.push_back({ near_room.level, near_room.room, near_room.rect.x, near_room.rect.y, near_room.rect.width, near_room.rect.height });
    return rooms;
}

// The player at (x, y), cells, in `level`: rooms coming into play round
// the player's room populate, newest first. `arrived`: the player just
// came in, and its own room populates first (FUN_0056cf40). Returns each
// level whose spawns grew, with its first new spawn's index.
std::vector<std::pair<const Level*, std::size_t>> player_moved(const GameData& game_data, Spawning& spawning, const Level& level,
                                                                 float x, float y, bool arrived) {
    std::vector<std::pair<const Level*, std::size_t>> grown;
    auto note = [&](const Level* which, std::size_t from) {
        if (spawning.levels[which].spawns.size() == from) return;
        if (std::ranges::find(grown, which, &std::pair<const Level*, std::size_t>::first) == grown.end()) grown.push_back({ which, from });
    };
    const auto rects = room_rects(level);
    const int room = room_holding(rects, level, x, y);
    if (room < 0 || (&level == spawning.room_level && room == spawning.room && !arrived)) return grown;
    spawning.room_level = &level;
    spawning.room = room;
    auto size_of = [&](const Level* which) { return spawning.levels[which].spawns.size(); };
    // Rooms' tiles and grids come up with their room1 (FUN_0061b190), the
    // arrived room first, then the near list's: the picks and collision of a
    // shared edge depend on which rooms are up already (relevel).
    std::vector<const Level*> moved;
    std::vector<std::pair<const Level*, std::size_t>> batch_from;   // where this move's batch starts in client_order
    auto ring_act = [](int level_id) {
        return std::size_t(std::clamp(d2d::rules::level_ids::act_of(level_id), 0, 4));
    };
    auto bring_up = [&](const Level* which, std::size_t index) {
        auto& state = spawning.levels[which];
        if (state.live.size() != room_count(*which)) state.live.resize(room_count(*which));
        if (state.idle_sweeps.size() != room_count(*which)) state.idle_sweeps.resize(room_count(*which));
        if (index < state.live.size() && state.live[index]) return;
        if (index < state.live.size()) { state.live[index] = true; state.idle_sweeps[index] = 0; }
        auto& order = state.order;
        if (std::ranges::contains(order, index)) return;
        order.push_back(index);
        spawning.room_order.push_back({ which, index });
        auto& client = state.client_order;
        if (!std::ranges::contains(client, index)) {      // FUN_0061b2d0 makes the client's room1: +0x98 counts it, +0x45c back to 5
            auto& act_ring = spawning.client_rings[ring_act(which->id)];
            ++act_ring.made;
            act_ring.countdown = 5;
        }
        auto from = std::ranges::find(batch_from, which, &std::pair<const Level*, std::size_t>::first);
        if (from == batch_from.end()) from = batch_from.insert(batch_from.end(), { which, client.size() });
        client.push_back(index);
        std::sort(client.begin() + std::ptrdiff_t(from->second), client.end());   // the client's batch: made order
        if (!std::ranges::contains(moved, which)) moved.push_back(which);
    };
    auto lay = [&] {
        for (const Level* which : moved) relevel(const_cast<Level&>(*which), spawning.levels[which].order, &game_data, &spawning);   // GameData owns its levels mutable
        moved.clear();
    };
    if (arrived) {                                       // FUN_0056cf40: the room the player lands in, at once
        bring_up(&level, std::size_t(room));
        lay();
        const auto from = size_of(&level);
        populate(game_data, spawning, level, std::size_t(room));
        note(&level, from);
    }
    // FUN_0061b6f0 → FUN_0061b390 (from FUN_00537b50 -> FUN_0061a110, the
    // player's new room): each room of the near list not yet in
    // play gets its room1 (FUN_0061b2d0), made at the head of the act's
    // room list; the next tick populates the list's new rooms from the
    // head (FUN_0052d160, from FUN_0061a180's list head), newest first.
    // FUN_0052d240 may have released a populated room1. Its population bit
    // stays set, so bring_up re-lays the room without rolling presets again
    // (room2 also hands its preset list out once: FUN_00619fd0 -> FUN_0066bfa0, bit 0x4000000).
    std::vector<NearRoom> fresh;
    for (const auto& near_room : near_list(game_data, level, room)) {
        auto& state = spawning.levels[near_room.level];
        if (state.live.size() == room_count(*near_room.level) && state.live[std::size_t(near_room.room)]) continue;
        if (std::ranges::any_of(fresh, [&](const NearRoom& other) { return other.level == near_room.level && other.room == near_room.room; })) continue;
        fresh.push_back(near_room);
    }
    for (const auto& near_room : fresh) bring_up(near_room.level, std::size_t(near_room.room));
    // The client draws further out (drlg.md "Entering a room"): FUN_0061b390 walks the near list three deep, and
    // every room first reached at depth 2 (a near room's near list, whichever level it's of) goes on the act's
    // status-2 list at its tail (FUN_0061bb10 -> FUN_0061b210); the depth-1 rooms leave it for status 1, and a room
    // past depth 2 for status 3. Kept per act (Spawning::client_rings); step_client_ring prunes rooms past depth 2
    // across all players in each active act so one player's move never wipes another's depth-2 rooms.
    {
        const auto first = near_list(game_data, level, room);
        const auto known = [](const std::vector<NearRoom>& rooms, const NearRoom& candidate) {
            return std::ranges::any_of(rooms, [&](const NearRoom& other) { return other.level == candidate.level && other.room == candidate.room; });
        };
        std::vector<NearRoom> ring;
        for (const auto& near_room : first)
            for (const auto& further : near_list(game_data, *near_room.level, near_room.room))
                if (!known(first, further) && !known(ring, further)) ring.push_back(further);
        auto& list = spawning.client_rings[ring_act(level.id)].list;
        std::erase_if(list, [&](const auto& entry) { return known(first, NearRoom{ entry.first, int(entry.second), {} }); });
        for (const auto& further : ring) {
            const std::pair entry{ further.level, std::size_t(further.room) };
            if (!std::ranges::contains(list, entry)) list.push_back(entry);
        }
    }
    lay();
    for (auto it = fresh.rbegin(); it != fresh.rend(); ++it) {
        const auto from = size_of(it->level);
        populate(game_data, spawning, *it->level, std::size_t(it->room));
        note(it->level, from);
    }
    return grown;
}

// FUN_0061b920, once a client frame per active act (FUN_0044c790 -> FUN_0061aa90 -> FUN_0061b920):
// with two or more room1s made since the last frame (+0x98) it only clears the count. Else, each 5th
// frame (+0x45c: 5 with the act's client flag, FUN_00642a00; 7 without, the server's ring, which
// d2d doesn't have), it walks the status-2 list from the cursor (+0x460; the head when
// that room left status 2) and makes the first room without a room1 (FUN_0061b190, which counts +0x98);
// the walk stops once +0x98 is 1, so with one made already only the cursor's room is tried. The cursor
// stays on the room after the last one looked at (past the tail: the list's own node at act +0x278,
// which walks as the head).
void step_client_ring(const GameData& game_data, Spawning& spawning, std::span<const RoomPosition> players) {
    auto step_one = [&](Spawning::ClientRing& ring) {
        if (ring.made >= 2) { ring.made = 0; return; }
        if (--ring.countdown != 0) return;
        ring.countdown = 5;
        auto& list = ring.list;
        if (list.empty()) { ring.made = 0; return; }   // the walk meets only the list's own node (act +0x278)
        std::size_t start = 0;
        if (ring.cursor)
            if (const auto found = std::ranges::find(list, *ring.cursor); found != list.end()) start = std::size_t(found - list.begin());
        std::size_t walk = start;
        do {
            const auto [level, room] = list[walk];
            auto& state = spawning.levels[level];
            if (!std::ranges::contains(state.client_order, room)) {
                state.client_order.push_back(room);
                ++ring.made;
                relevel(const_cast<Level&>(*level), state.order, &game_data, &spawning);   // GameData owns its levels mutable
            }
            walk = (walk + 1) % list.size();
        } while (walk != start && ring.made < 1);
        ring.cursor = list[walk];
        ring.made = 0;
    };
    if (players.empty()) {
        for (auto& ring : spawning.client_rings)
            if (!ring.list.empty() || ring.made > 0) step_one(ring);
        return;
    }
    const auto known = [](const std::vector<NearRoom>& rooms, const NearRoom& candidate) {
        return std::ranges::any_of(rooms, [&](const NearRoom& other) { return other.level == candidate.level && other.room == candidate.room; });
    };
    std::array<bool, 5> active{};
    std::array<std::vector<NearRoom>, 5> depth1;
    for (const auto& player : players) {
        if (!player.level) continue;
        const int room = room_holding(room_rects(*player.level), *player.level, player.cell_x, player.cell_y);
        if (room < 0) continue;
        const auto act = std::size_t(std::clamp(d2d::rules::level_ids::act_of(player.level->id), 0, 4));
        active[act] = true;
        for (const auto& near_room : near_list(game_data, *player.level, room))
            if (!known(depth1[act], near_room)) depth1[act].push_back(near_room);
    }
    for (std::size_t act = 0; act < active.size(); ++act) {
        if (!active[act]) continue;
        std::vector<NearRoom> depth2;
        for (const auto& near_room : depth1[act])
            for (const auto& further : near_list(game_data, *near_room.level, near_room.room))
                if (!known(depth1[act], further) && !known(depth2, further)) depth2.push_back(further);
        auto& ring = spawning.client_rings[act];
        std::erase_if(ring.list, [&](const auto& entry) { return !known(depth2, NearRoom{ entry.first, int(entry.second), {} }); });
        for (const auto& further : depth2) {
            const std::pair entry{ further.level, std::size_t(further.room) };
            if (!std::ranges::contains(ring.list, entry)) ring.list.push_back(entry);
        }
        step_one(ring);
    }
}

// FUN_0052d240: each act's room1 list from its head (FUN_0061a180, next +0x7c), each room aged
// (FUN_0061a790: held while some client sees it, room1 +0x78), and one past 10 sweeps freed
// (FUN_0061a910).
// FUN_0061a3f0 -> FUN_0061ba30 must agree too (room_may_go). A pinned room2 stays (FUN_0061aed0(room, 0)):
// `pins` holds the rooms of the open portal ends (FUN_0056d130, cleared for a town pair by FUN_00535430) and
// the quests' (World::pinned_rooms); a pinned room keeps ageing and goes the sweep after its pin clears. Status: a room not in `held` is past status 1, and a town or the Summit goes only
// while none of its rooms is held.
// ponytail: `pins` is the ends open now (World::pinned_rooms; drlg.md "The pin"), so a room two ends share stays
// pinned when a town pair closes there, where game.exe's one bit per room2 (FUN_0061bac0) clears. Some quest
// pins are not derived (drlg.md "The pin" lists them).
std::vector<std::pair<const Level*, std::size_t>> sweep_idle_rooms(const GameData& game_data, Spawning& spawning,
                                                                    std::span<const RoomPosition> players,
                                                                    std::span<const RoomPosition> pins) {
    std::vector<std::pair<const Level*, std::size_t>> released;
    if (++spawning.room_sweep_frame < 12) return released;
    spawning.room_sweep_frame = 0;
    std::vector<std::pair<const Level*, std::size_t>> held;
    for (const auto& player : players) {
        if (!player.level) continue;
        const int room = room_holding(room_rects(*player.level), *player.level, player.cell_x, player.cell_y);
        if (room < 0) continue;
        for (const auto& near_room : near_list(game_data, *player.level, room)) {
            const std::pair key{ near_room.level, std::size_t(near_room.room) };
            if (!std::ranges::contains(held, key)) held.push_back(key);
        }
    }
    std::vector<std::pair<const Level*, std::size_t>> pinned;
    for (const auto& pin : pins) {
        if (!pin.level) continue;
        if (const int room = room_holding(room_rects(*pin.level), *pin.level, pin.cell_x, pin.cell_y); room >= 0)
            pinned.push_back({ pin.level, std::size_t(room) });
    }
    std::vector<const Level*> changed_levels;
    for (auto& [level, state] : spawning.levels) {
        if (!level || state.live.empty()) continue;
        const bool level_near = std::ranges::any_of(held, [&](const auto& entry) { return entry.first == level; });
        bool changed = false;
        for (std::size_t room = 0; room < state.live.size(); ++room) {
            const bool room_near = std::ranges::contains(held, std::pair{ level, room });
            const bool may_free = room_may_go(level->id, std::ranges::contains(pinned, std::pair{ level, room }), room_near, level_near);
            if (age_live_room(state, room, room_near, may_free)) {
                released.push_back({ level, room });
                std::erase(spawning.room_order, std::pair{ level, room });
                changed = true;
            }
        }
        if (changed) changed_levels.push_back(level);
    }
    // Lay each changed level once, after every retirement: a level's shared
    // edge comes from its neighbours' current lay orders (camp_rooms), so it
    // is laid again too when one of its nearby levels changed.
    for (auto& [level, state] : spawning.levels) {
        if (!level || state.live.empty()) continue;
        const bool stale = std::ranges::contains(changed_levels, level) ||
                           std::ranges::any_of(level->nearby, [&](const Level::Near& near_level) { return std::ranges::contains(changed_levels, near_level.level); });
        if (stale) relevel(const_cast<Level&>(*level), state.order, &game_data, &spawning);
    }
    return released;
}


std::vector<std::pair<std::size_t, std::size_t>> populate_level(const GameData& game_data, Spawning& spawning, const Level& level,
                                                                 const std::vector<std::size_t>& came_up,
                                                                 const std::function<void(std::size_t)>& done) {
    auto& state = spawning.levels[&level];
    for (const auto room : came_up)
        if (!std::ranges::contains(state.order, room)) {
            state.order.push_back(room);
            spawning.room_order.push_back({ &level, room });
        }
    for (std::size_t i = room_count(level); i-- > 0;)    // the rest in list order, oldest first
        if (!std::ranges::contains(state.order, i)) {
            state.order.push_back(i);
            spawning.room_order.push_back({ &level, i });
        }
    relevel(const_cast<Level&>(level), state.order, &game_data, &spawning);     // GameData owns its levels mutable
    std::vector<std::pair<std::size_t, std::size_t>> order;
    for (auto it = state.order.rbegin(); it != state.order.rend(); ++it) order.push_back({ *it, 0 });   // FUN_0052d160: the list, newest first
    for (auto& [room, first] : order) {
        first = spawning.levels[&level].spawns.size();
        populate(game_data, spawning, level, room);
        if (done) done(room);
    }
    return order;
}

// Footprints into the walk grid, centred on each object's subtile, when it
// collides in its start mode (HasCollision0..7): its own FUN_006209d0 bits
// (Npc::stamp: 0x400, a door 0x800 | 0x06, ...; set_footprint). Monsters and
// NPCs aren't stamped here: they move, and their bits are the Crowd's (ai.hpp).
void stamp_footprints(Level& level) {
    for (auto& npc : level.npcs) stamp_footprint(level, npc);
}

void stamp_footprint(Level& level, Npc& npc) {
    if (npc.root != "objects") return;                  // NPCs are units: the Crowd's (ai.hpp)
    set_footprint(level, npc, npc.collision >> mode_index(npc.mode) & 1);
}

// An object's footprint into (solid) or out of the walk grid, leaving the
// subtiles a tile blocks too (FUN_0064de30 / FUN_0064dc00).

// An object's rect (FUN_0064d0d0: its spot less half its size, SizeX x
// SizeY) gets its stamp bits set (FUN_0064cd70) or cleared (FUN_0064cce0).
void set_footprint(const Level& level, const Npc& npc, bool solid) {
    const int walk_width = level.ds1.width() * 5, walk_height = level.ds1.height() * 5;
    if (level.walk.size() != std::size_t(walk_width) * std::size_t(walk_height) || npc.root != "objects") return;
    const int center_x = int(npc.x * 5), center_y = int(npc.y * 5);
    bool changed = false;
    for (int y = center_y - npc.size_y / 2; y < center_y - npc.size_y / 2 + npc.size_y; ++y)
        for (int x = center_x - npc.size_x / 2; x < center_x - npc.size_x / 2 + npc.size_x; ++x) {
            if (x < 0 || y < 0 || x >= walk_width || y >= walk_height) continue;
            auto& cell = level.walk[std::size_t(y) * std::size_t(walk_width) + std::size_t(x)];
            const auto stamped = solid ? std::uint16_t(cell | npc.stamp) : std::uint16_t(cell & ~npc.stamp);
            changed |= stamped != cell;
            cell = stamped;
        }
    if (changed) ++level.footprint_changes;
}

std::uint32_t Level::collision_version() const {
    auto version = footprint_changes + lays + std::uint32_t(nearby.size());
    for (const auto& neighbour : nearby) version += neighbour.level->footprint_changes + neighbour.level->lays;
    return version;
}

int mode_index(std::string_view mode) {
    const auto found = std::ranges::find(kObjectModes, mode);
    return found == kObjectModes.end() ? 0 : int(found - kObjectModes.begin());
}

int monster_mode(std::string_view token, int unknown) {
    const auto found = std::ranges::find(kMonsterModes, token);
    return found == kMonsterModes.end() ? unknown : int(found - kMonsterModes.begin());
}

// A type-2 object at subtile (sx, sy): objects.txt Id `oid` (through
// game.exe's preset table) as an Npc in `into`, rolling a shrine's kind and
// a chest's trap and lock, then (FUN_0054f5d0) a PreOperate object starts
// opened (ON) one time in 14. `rgn`: the game's object seed (FUN_00546fa0).
// The unit flag 0x80 FUN_0054f5d0 checks before the PreOperate roll is
// always clear there: its one caller is unit creation (FUN_00555230 at
// 005553fe) on a unit FUN_00620290 zeroes, and the one write of it
// (0054f406, FUN_0054f370: preset 580) comes after that returns.
std::optional<Npc> object_npc(const GameData& game_data, const d2d::txt::Table& objects, const std::unordered_map<std::string, std::size_t>& obj_row,
                               int level_id, int oid, int spot_x, int spot_y, d2d::rules::Rng& rgn) {
    const auto found = obj_row.find(std::to_string(oid));
    if (oid == 0 || found == obj_row.end()) return std::nullopt;
    const auto row = found->second;
    Npc npc;
    npc.root   = "objects";
    npc.code   = std::string(objects.get(row, "Token"));
    npc.operate_fn = std::atoi(std::string(objects.get(row, "OperateFn")).c_str());
    npc.mode2 = objects.get(row, "Mode2") == "1";
    if (objects.get(row, "Mode1") == "1") npc.op_frames = std::atoi(std::string(objects.get(row, "FrameCnt1")).c_str());
    if (objects.get(row, "InitFn") == "1") {      // a shrine: which one (FUN_0054f9d0; its row kept at data +8, FUN_00621bb0)
        npc.shrine = d2d::rules::roll_shrine(game_data.shrines, std::atoi(std::string(objects.get(row, "Parm0")).c_str()), level_id, rgn);
    }
    if (objects.get(row, "InitFn") == "3" || objects.get(row, "InitFn") == "57") {      // a chest: its trap and lock (FUN_0054fcb0; 57: FUN_0054fd90)
        const auto& area_levels = game_data.area_level;
        const int mlvl1 = std::size_t(level_id) < area_levels.size() ? area_levels[std::size_t(level_id)][3] : 1;
        const auto chest = d2d::rules::roll_chest(mlvl1, objects.get(row, "Lockable") == "1", rgn);
        npc.trap = chest.trap; npc.locked = chest.locked; npc.seed = d2d::rules::Rng{ chest.seed };
        npc.sparkle = objects.get(row, "InitFn") == "57";
        if (npc.locked) if (auto locked_name = lookup_string(game_data, "lockedchest")) npc.name = u16_to_utf8(*locked_name);
    }
    if (objects.get(row, "InitFn") == "2") {      // a trap alone (FUN_0054fbb0)
        const auto& area_levels = game_data.area_level;
        npc.trap = d2d::rules::roll_trap(std::size_t(level_id) < area_levels.size() ? area_levels[std::size_t(level_id)][3] : 1, rgn);
    }
    if (objects.get(row, "InitFn") == "27") npc.trap = rgn.next() % 1000 <= 0x14c ? 3 : 0;   // a goo pile (FUN_0054fc50): trap 3, 333 in 1000
    // The gold placeholder (InitFn 28, FUN_0054f8c0): ON (its first call,
    // FUN_00624690 mode 2), then 1..9 piles at rand(4), rand(4) subtiles
    // off it, where free in its room.
    // Its piles' spots and coins are objgroups.cpp's (ObjectRooms::piles), on the floor by World::drop_new_gold.
    const char* init_mode = nullptr;
    if (objects.get(row, "InitFn") == "28") {
        init_mode = "ON";
        for (int piles = rgn(9) + 1; piles > 0; --piles) { rgn.next(); rgn.next(); }
    }
    // Act 4's (quests-act4.md "Act 4's other objects"): the hell brazier (InitFn 34, FUN_005500f0)
    // lights (mode 1) on an odd step of the object seed; the skeleton spawns (26) take mode 1;
    // the hellfires (22, FUN_0054fb40) mode 2 when objects.txt's +0x141 is set and +0x13f isn't.
    if (objects.get(row, "InitFn") == "34" && (rgn.next() & 1)) init_mode = "OP";
    if (objects.get(row, "InitFn") == "26") init_mode = "OP";
    // The fissures (InitFn 58, FUN_0054fdb0): a step, their first eruption (event 8) that % 250 + 25 frames on
    // (World::fissures plays them).
    if (objects.get(row, "InitFn") == "58") npc.erupts = int(rgn.next() % 250) + 25;
    if (objects.get(row, "InitFn") == "22" && objects.get(row, "Mode2") == "1" && objects.get(row, "Mode0") != "1") init_mode = "ON";
    npc.preoperated = objects.get(row, "PreOperate") == "1" && rgn(14) == 0;
    npc.env_effect = objects.get(row, "EnvEffect") == "1";
    for (std::size_t index = 0; index < npc.parm.size(); ++index) npc.parm[index] = std::atoi(std::string(objects.get(row, "Parm" + std::to_string(index))).c_str());
    npc.base_w = "hth";
    npc.light_colour = colour_cells([&](const std::string& column) { return objects.get(row, column); });
    for (std::size_t mode = 0; mode < 8; ++mode) npc.lit[mode] = std::uint8_t(std::atoi(std::string(objects.get(row, "Lit" + std::to_string(mode))).c_str()));
    // Its start mode: a preset object is made in mode 0 (the DS1 loader, FUN_00665950: drlg ds1_units),
    // as one an object group lays (FUN_00555230); then its InitFn (table 0x731bc0) may set one
    // (FUN_00624690), read in each: 8 (0x5500c0) 2; 10 (FUN_0054f860) 2 outside the town; 12
    // (FUN_0054fe70) and 59 (FUN_0054fe10) 1 from mode 0; 14 (0x5500d0) 1; and 22, 26, 28, 34
    // above. 13 (FUN_00594020) sets 2 only when FUN_00543640 finds no quest record, which a game has. A PreOperate one is ON. Every other
    // InitFn sets none here (1..3, 5, 24, 27, 57, 58: none at all) or sets its quest's (the stones,
    // the Gibbet, the altars, the seals, the portals, ...: their World code). The town's waypoint is
    // on (InitFn 17 activates it where the player has it: game.exe's list, d2d's town rule).
    const int init_fn = std::atoi(std::string(objects.get(row, "InitFn")).c_str());
    if (!init_mode) {
        if (init_fn == 8 || (init_fn == 10 && level_id != d2d::rules::level_ids::kRogueEncampment)) init_mode = "ON";
        else if (init_fn == 12 || init_fn == 14 || init_fn == 59) init_mode = "OP";
        else if (init_fn == 17 && d2d::rules::level_ids::is_town(level_id)) init_mode = "ON";
    }
    const bool lit_mode = npc.preoperated || (init_mode && std::string_view(init_mode) == "ON");
    npc.mode   = init_mode && !npc.preoperated ? init_mode : lit_mode ? "ON" : "NU";
    // Where it blocks walking, by mode (stamp_footprints takes its start mode's).
    npc.object_id = oid;
    npc.name_offset = std::atoi(std::string(objects.get(row, "NameOffset")).c_str());
    npc.automap = std::atoi(std::string(objects.get(row, "AutoMap")).c_str());
    npc.door = objects.get(row, "IsDoor") == "1"; npc.orientation = std::atoi(std::string(objects.get(row, "Orientation")).c_str()); npc.monster_ok = objects.get(row, "MonsterOK") == "1";
    {                                                     // FUN_006209d0
        const bool blocks_vis = objects.get(row, "BlocksVis") == "1", block_missile = objects.get(row, "BlockMissile") == "1";
        const int subclass = std::atoi(std::string(objects.get(row, "SubClass")).c_str());
        npc.shrine_class = (subclass & 1) != 0;
        npc.open_warp = objects.get(row, "OpenWarp") == "1";
        npc.stamp = npc.door ? std::uint16_t(blocks_vis ? 0x806 : block_missile ? 0x804 : 0x400)
                             : std::uint16_t((subclass & 4) ? 0x8000 : block_missile ? 0x404 : 0x400);
    }
    for (std::size_t mode = 0; mode < 8; ++mode) {
        if (objects.get(row, "HasCollision" + std::to_string(mode)) == "1") npc.collision |= std::uint8_t(1u << mode);
        if (objects.get(row, "Selectable" + std::to_string(mode)) == "1") npc.selectable |= std::uint8_t(1u << mode);
        if (objects.get(row, "CycleAnim" + std::to_string(mode)) != "1") npc.cycle &= std::uint8_t(~(1u << mode));
        npc.frames[mode] = std::uint8_t(std::atoi(std::string(objects.get(row, "FrameCnt" + std::to_string(mode))).c_str()));
        npc.loop_from[mode] = std::uint8_t(std::atoi(std::string(objects.get(row, "Start" + std::to_string(mode))).c_str()));
        npc.order[mode] = std::uint8_t(std::atoi(std::string(objects.get(row, "OrderFlag" + std::to_string(mode))).c_str()));
        npc.frame_delta[mode] = std::uint16_t(std::atoi(std::string(objects.get(row, "FrameDelta" + std::to_string(mode))).c_str()));
    }
    // Hover name: objects.txt Name through the string tables, for one Selectable in any mode; the
    // hover takes it in the modes it's Selectable in (Selectable0..7 by the mode it's in, ingame.cpp).
    if (npc.selectable != 0) {
        const std::string key(objects.get(row, "Name"));
        auto name_found = lookup_string(game_data, key);
        npc.name = name_found ? u16_to_utf8(*name_found) : key;
    }
    npc.sync = objects.get(row, "Sync") == "1";
    npc.size_x = std::atoi(std::string(objects.get(row, "SizeX")).c_str());
    npc.size_y = d2d::rules::unit_size_y(int(d2d::rules::UnitType::kObject), std::atoi(std::string(objects.get(row, "SizeY")).c_str()));   // FUN_006205a0
    for (std::size_t layer = 0; layer < 16; ++layer)
        if (objects.get(row, kLayerCode[layer]) == "1") npc.comp[layer] = "lit";
    if (npc.code.empty()) return std::nullopt;
    npc.x = (float(spot_x) + 0.5f) / 5;
    npc.y = (float(spot_y) + 0.5f) / 5;
    return npc;
}

void add_object(const GameData& game_data, const d2d::txt::Table& objects, const std::unordered_map<std::string, std::size_t>& obj_row,
                Level& into, int oid, int spot_x, int spot_y, d2d::rules::Rng& rgn) {
    if (auto npc = object_npc(game_data, objects, obj_row, into.id, oid, spot_x, spot_y, rgn)) into.npcs.push_back(std::move(*npc));
}

// An Animate preset's tiles (Act 4's lava): FUN_0066d440 lists frames 1..n-1 after the room's other tiles, hidden
// (+0x14 | 8: the floor draw at 0x4dee52 skips 0x408), with a record {frames, n, position, speed, next}; the speed
// is its LvlPrest row's +0x24, which no column fills (0x61ec90's field table: Expansion +0x20, SizeX +0x28), so 0:
// 0x50. Each tick (FUN_0066d410 from 0x61aefd) FUN_0066d3b0 hides the shown frame, steps the position by the speed
// mod n << 8 and shows frame position >> 8; every room starts at 0, so all run in step.
// Each frame is a tile of its own in the room's array (FUN_0066d440 makes it past the array's end, unchained:
// FUN_0066def0 / FUN_0066dc50 / FUN_0066df40 with a null link), and the draw (FUN_004de730) walks that array in
// index order, a draw group (flags >> 14 & 7) at a time, so the shown frame draws in its own place, after the
// room's earlier tiles: lay_tiles lists a room's tiles in that order, so a pick draws where it stands, the shown
// frame's own pick (not frame 0's) among them.
// The tick is one client frame, read: FUN_0044c790 (FUN_0061aef0 -> FUN_0066d410) runs once a client frame, and the
// frame's length DAT_0070ef1c is 0x28 ms (set once, never written: FUN_0044efa0 reads it).
// game.exe's floor pass (FUN_004de730) runs room by room over the near list of the player's room (FUN_004646a0),
// each room's floor array (FUN_00619660) in index order for group 1, then again for group 2 (FUN_004de410 per tile).
// world_view's floor pass walks the player's near rooms that way (Level::room_tiles, Level::Pick::group).
// 0x66d750: a new room takes the near ones' frame: all run in step.
const d2d::dt1::Tile* animated_tile(std::span<const Level::Pick> picks, std::size_t index, std::uint32_t elapsed_ms) {
    const auto& pick = picks[index];
    if (pick.frames == 0) return pick.tile;
    const auto showing = std::uint8_t(std::uint64_t(elapsed_ms / 40) * 0x50 / 256 % pick.frames);
    return pick.frame == showing ? pick.tile : nullptr;
}

// A level's tile lookup and collision grid, once its ds1 and dt1s are in.
// The town start, as game.exe picks it on joining: DS1 special walls
// (orientation 10/11) with main index 30..33 become the level's spawn
// list (code at 0x667d09: main 30 sub n -> index n, 31 -> n+5,
// 32 -> 10, 33 -> 11 (town-portal arrival)); a join asks for index 0,
// which matches any of group 0 (indices 0..4) at random
// (FUN_0066ac40), at subtile tile*5+3 (FUN_0061b060), then the nearest
// free spot. The first match is that pick: each Act 1 town DS1 has
// exactly one (test_ds1).
void find_spawn_spots(Level& level) {
    const auto& map = level.ds1;
    auto spot = [&](std::size_t cell) { return std::pair{ (float(cell % std::size_t(map.width())) * 5 + 3 + 0.5f) / 5,
                                                          (float(cell / std::size_t(map.width())) * 5 + 3 + 0.5f) / 5 }; };
    for (const auto& layer : map.walls())
        for (std::size_t i = 0; i < layer.cells.size(); ++i) {
            const auto& tile = layer.cells[i];
            if (tile.wall_type != 10 && tile.wall_type != 11) continue;
            if (tile.style == 30 && tile.sequence <= 4 && level.start.first < 0) level.start = spot(i);
            if (tile.style == 33 && level.portal_spot.first < 0) level.portal_spot = spot(i);   // 33: where town portals open (index 11)
            const int index = tile.style == 30 ? tile.sequence : tile.style == 31 ? tile.sequence + 5 : tile.style == 32 ? 10 : tile.style == 33 ? 11 : -1;
            if (index >= 0 && index < 12 && level.spawn_at[std::size_t(index)].first < 0) level.spawn_at[std::size_t(index)] = spot(i);
        }
}

namespace {

// One cell's picks into the walk grid (finish_level): each stamped tile's
// subtile flags, rows bottom-up, and its word's cell flags.
void walk_cell(Level& level, int cell_x, int cell_y) {
    const int walk_width = level.ds1.width() * 5;
    for (const auto& pick : level.picks[std::size_t(cell_y) * std::size_t(level.ds1.width()) + std::size_t(cell_x)]) {
        if (!pick.stamp) continue;
        if (pick.layer == 1 || pick.layer == 2 || (pick.layer == 0 && pick.orient != 13 && pick.orient != 15))
            for (int k = 0; k < 25; ++k)
                // 0x64c700: the entry's flags on.
                level.walk[std::size_t(cell_y * 5 + 4 - k / 5) * std::size_t(walk_width) + std::size_t(cell_x * 5 + k % 5)] |= pick.stamp->subtile_flags[std::size_t(k)];
        for (int k = 0; k < 25 && pick.cell; ++k) level.walk[std::size_t(cell_y * 5 + k / 5) * std::size_t(walk_width) + std::size_t(cell_x * 5 + k % 5)] |= pick.cell;
    }
}

// A re-picked tile's patch on the walk grid (FUN_0064c860).
void walk_patch(Level& level, const Level::Patch& patch) {
    const int walk_width = level.ds1.width() * 5;
    for (int k = 0; k < 25; ++k) {
        auto& walk_cell = level.walk[std::size_t(patch.y * 5 + 4 - k / 5) * std::size_t(walk_width) + std::size_t(patch.x * 5 + k % 5)];
        // 0x64c580: the old tile's flags off.
        if (patch.old_tile) walk_cell &= std::uint8_t(~patch.old_tile->subtile_flags[std::size_t(k)]);
        if (patch.tile) walk_cell |= patch.tile->subtile_flags[std::size_t(k)];
    }
}

}  // namespace

// The level's tile lookup (each key's first match) and its walk grid: from its picks when it has them, else its DS1.
void finish_level(Level& level) {
    // Populate the (style, seq, type) lookup across all DT1s. First DT1
    // to define a tuple wins — matches how D2's renderer resolves tile
    // priority against its Stack-ordered tileset list. Covers floors,
    // walls, trees, roofs, shadows in one map.
    // A level with no Level::picks keeps the first match, not game.exe's rarity pick:
    // generated levels and the camp (lay_camp_picks) carry the real picks and use those.
    // The camp's stays the first match only when its DT1 list doesn't line up with the
    // preset's (a DT1 the MPQs lack), which game.exe never runs on: a DT1 it can't open
    // fails FUN_00600790's header check (FUN_0060a390, version 7) and the game exits.
    // Each DT1 once: a level laid again keeps its lookup.
    if (level.lookup_dt1s > level.dt1s.size()) level.lookup_dt1s = 0;
    for (std::size_t file = level.lookup_dt1s; file < level.dt1s.size(); ++file)
        for (const auto& tile : level.dt1s[file]->tiles()) level.tile_lookup.try_emplace(tile_key(tile.style, tile.sequence, tile.type), &tile);
    level.lookup_dt1s = level.dt1s.size();
    // Collision grid from the same tiles the renderer draws: floors
    // (type 0) and walls/objects, but not shadows (13) or roofs (15).
    // A tile's 25 DT1 subtile flags OR straight into the grid, rows stored
    // bottom-up: subtile (x, y) takes flag (4 - y) * 5 + x (FUN_0064c4c0,
    // building the room grid in FUN_0064c900). Units stamp their own
    // footprints (load_npcs).
    const auto& map = level.ds1;
    const int walk_width = map.width() * 5;
    level.walk.assign(std::size_t(walk_width) * std::size_t(map.height()) * 5, 0);
    auto stamp_tile = [&](int cell_x, int cell_y, const d2d::dt1::Tile& tile) {
        for (int k = 0; k < 25; ++k)
            level.walk[std::size_t(cell_y * 5 + 4 - k / 5) * std::size_t(walk_width) + std::size_t(cell_x * 5 + k % 5)] |= tile.subtile_flags[std::size_t(k)];
    };
    auto stamp = [&](int cell_x, int cell_y, int style, int seq, int type) {
        const auto found = level.tile_lookup.find(tile_key(style, seq, type));
        if (found != level.tile_lookup.end()) stamp_tile(cell_x, cell_y, *found->second);
    };
    if (!level.picks.empty()) {
        for (int cell_y = 0; cell_y < map.height(); ++cell_y)
            for (int cell_x = 0; cell_x < map.width(); ++cell_x) walk_cell(level, cell_x, cell_y);
        for (const auto& patch : level.patches) walk_patch(level, patch);
        level.tile_walk = level.walk;
        return;
    }
    for (int cell_y = 0; cell_y < map.height(); ++cell_y)
        for (int cell_x = 0; cell_x < map.width(); ++cell_x) {
            const std::size_t off = std::size_t(cell_y) * std::size_t(map.width()) + std::size_t(cell_x);
            // Hidden ones too: game.exe keeps them as tiles (flag 8) that
            // block but aren't drawn (FUN_0064c790) — the camp's river edge.
            for (const auto& layer : map.floors())
                if (layer.cells[off].prop1 & 2) stamp(cell_x, cell_y, layer.cells[off].style, layer.cells[off].sequence, 0);
            for (const auto& layer : map.walls()) {
                const auto& cell = layer.cells[off];
                if (cell.wall_type == 0 || cell.wall_type == 13 || cell.wall_type == 15) continue;
                stamp(cell_x, cell_y, cell.style, cell.sequence, cell.wall_type);
                if (cell.wall_type == 3) stamp(cell_x, cell_y, cell.style, cell.sequence, 4);   // a corner's second tile (FUN_0066e9b0)
            }
        }
    level.tile_walk = level.walk;
}

LevelDt1s load_level_dt1s(const GameData& game_data, Level& level, d2d::mpq::Stack& mpqs, d2d::drlg::OutdoorAssets& assets) {
    LevelDt1s dt1s;
    std::vector<std::shared_ptr<const d2d::dt1::Archive>> parsed;   // held so the loop below finds them
    const auto read_and_parse = [&](const std::string& path) {
        auto bytes = mpqs.try_read(path);
        if (bytes) try { parsed.push_back(game_data.tile_files->parse(path, *bytes)); } catch (const std::exception&) {}   // the loop below warns
        return bytes;
    };
    dt1s.heads = d2d::drlg::load_room_dt1s(assets, read_and_parse, level.type);
    std::vector<std::pair<const d2d::drlg::Dt1File*, std::string>> files;
    for (std::size_t row = 0; row < assets.lvl_types.size(); ++row)   // File 1..32: the row's 60-byte names (FUN_0061eb40)
        if (d2d::drlg::to_int(assets.lvl_types.get(row, "Id"), -1) == level.type)
            for (int i = 0; i < 32; ++i)
                if (dt1s.heads.by_bit[std::size_t(i)]) files.emplace_back(dt1s.heads.by_bit[std::size_t(i)], std::string(assets.lvl_types.get(row, "File " + std::to_string(i + 1))));
    for (std::size_t k = 0; k < 3; ++k)
        if (dt1s.heads.always[k]) files.emplace_back(dt1s.heads.always[k], std::array{ "Act1/Outdoors/Blank.dt1", "Act1/Barracks/InvisWal.dt1", "Act1/Barracks/Warp.dt1" }[k]);
    level.dt1s.reserve(files.size());
    for (const auto& [file_key, file] : files) {
        try {
            auto archive = game_data.tile_files->get(mpqs, R"(data\global\tiles\)" + ds1_path_to_mpq(file));
            if (!archive) continue;
            dt1s.archive[file_key] = archive.get();
            level.dt1s.push_back(std::move(archive));
        } catch (const std::exception& error) { d2d::log::warn("level {}: {}: {}", level.id, file, error.what()); }
    }
    return dt1s;
}

// A level next door's rooms up as camp_rooms laid them (in the laying level's
// tiles), kept while they are the same rooms in the same order.
struct NextDoorLay {
    std::vector<std::size_t> came_up;                   // its rooms up (room indices), as they came up
    std::vector<d2d::drlg::BuiltRoom> rooms;            // laid, list order, shares indexing `rooms`
    std::vector<std::size_t> room_ids;                  // each one's room index in its level
};

// One side's rooms up as relevel last laid them: the server's (Level::picks
// and collision) or the client's (Level::drawn).
struct LaySide {
    std::optional<d2d::drlg::RoomLayer> layer;          // the level's rooms, then those next door
    std::vector<std::size_t> order;                     // the level's up, list indices, as they came up
    std::vector<std::pair<const Level*, std::size_t>> outside;   // each layer room past own(): its level (the camp's: the town), its room
    std::vector<Level::Near> origins;                   // where each one's level sits (camp_rooms)
    std::vector<std::size_t> live;                      // Level::rooms indices whose cells it laid last
};

// Level::lay: a generated level's first lay, which a room not up keeps (its
// cells' picks and walk, its tile lists, room1 seed, floors, areas and
// units, level subtiles), and its rooms up as relevel last laid them.
struct LevelLay {
    const Level* owner = nullptr;                       // a copied Level's isn't its own: that one lays the old way
    std::vector<std::vector<Level::Pick>> picks;
    std::vector<std::uint16_t> walk;
    std::vector<std::array<std::vector<Level::RoomTile>, 2>> room_tiles;
    std::vector<std::uint32_t> room1_seeds;
    std::vector<std::vector<Level::Floor>> room_floors;
    std::vector<std::vector<d2d::drlg::Area>> room_areas;
    std::vector<std::vector<d2d::drlg::Unit>> units;
    // Each cell's room (Level::rooms index): the one holding it, else the
    // first whose far edge row or column it is; -1 none.
    std::vector<int> room_at;
    std::vector<std::vector<std::uint32_t>> cells;      // each room's (room_at)
    std::vector<std::vector<std::uint32_t>> edges;      // each room's edge cells that are another room's
    LaySide server, client;
    std::map<const Level*, std::vector<Spawning::Repick>> repicked;   // as last laid
    std::map<const Level*, NextDoorLay> next_door;      // camp_rooms' lays, kept
    std::map<const Level*, std::uint32_t> nearby_lays;  // each level next door's Level::lays at the last lay
};

// The cells relevel lays again (compose_tiles).
struct LayRegion {
    const LevelLay& lay;
    const std::vector<char>& live;                      // by cell: a room up holds it
    const std::vector<std::size_t>& rooms;              // Level::rooms indices whose cells it lays again
    const std::vector<char>& rooms_up;                  // by Level::rooms index
    const std::vector<char>& dirty;                     // by Level::rooms index: in `rooms`
    bool room_lists;                                    // Level::room_tiles follows this grid (shown())
};

namespace {

// The camp's rooms up (Spawning order) as the level next door finds them:
// game.exe's near list takes the rooms up in the levels next door too
// (FUN_0066c370 → FUN_0066be80), so a Blood Moor room on the camp's edge
// shares the camp's edge tiles (FUN_0066e940) and rolls fewer picks on its
// seed. Laid on the camp's preset (LvlPrest def 1, its file by the Blood
// Moor's side) in the order they came up, in `level`'s tiles, list order.
// Laid without the camp's DT1s or tile seeds: which tiles the level finds is
// all its seeds and picks take, and a cell it finds draws the camp's own
// pick there (next_door_pick).
// Cross-level FUN_0066e940 sharing follows Spawning::room_order: the rooms
// already up are activated between this level's own rooms. Their final tile
// seed and DT1 list stay with BuiltRoom for a later room's re-pick; what this
// level's rooms re-pick of theirs goes back to that level (relevel: its
// LevelState::repicked), `origins` saying whose each room is (null: the camp's).
// Any other level next door (act 3's Travincal on the Causeway): its rooms
// up, laid as it laid them (its seeds, its order), in `level`'s tiles.
// Their own neighbours aren't laid with them: only their far side's tiles,
// which aren't ours.
std::vector<d2d::drlg::BuiltRoom> camp_rooms(const GameData& game_data, const Spawning& spawning, const Level& level,
                                              std::vector<std::size_t>& come_up_steps, std::vector<Level::Near>& origins,
                                              std::vector<std::pair<const Level*, std::size_t>>* ids = nullptr, std::map<const Level*, NextDoorLay>* kept = nullptr) {
    std::vector<d2d::drlg::BuiltRoom> rooms;
    const auto step_of = [&](const Level* which, std::size_t room) {
        const auto found = std::ranges::find(spawning.room_order, std::pair{ which, room });
        return found == spawning.room_order.end() ? spawning.room_order.size() : std::size_t(found - spawning.room_order.begin());
    };
    // One level's rooms up, laid (`lay`) or as `kept` holds them while they're the same rooms in the same order.
    const auto lay_beside = [&](const Level* which, const std::vector<std::size_t>& came_up, const Level::Near& origin, const auto& lay) {
        NextDoorLay fresh;
        NextDoorLay* beside = &fresh;
        if (kept) {
            beside = &(*kept)[which];
            if (beside->came_up != came_up || beside->rooms.empty()) *beside = lay();
        } else {
            fresh = lay();
        }
        const int base = int(rooms.size());               // each level's shares index its own build: re-based into `rooms`
        for (std::size_t index = 0; index < beside->rooms.size(); ++index) {
            d2d::drlg::BuiltRoom room = kept ? beside->rooms[index] : std::move(beside->rooms[index]);   // kept: copied, it stays
            for (auto& share : room.shares) share.owner += base;
            come_up_steps.push_back(step_of(which, beside->room_ids[index]));
            origins.push_back(origin);
            if (ids) ids->emplace_back(which, beside->room_ids[index]);
            rooms.push_back(std::move(room));
        }
    };
    for (const auto& beside : level.nearby) {
        const auto state = spawning.levels.find(beside.level);
        if (beside.level == &game_data.town || !beside.level->assets || state == spawning.levels.end() || state->second.order.empty()) continue;
        const Level& other = *beside.level;
        std::vector<std::size_t> came_up;
        for (const auto room : state->second.order) if (room < other.rooms.size() && !std::ranges::contains(came_up, room)) came_up.push_back(room);
        lay_beside(&other, came_up, beside, [&] {
            NextDoorLay laid{ came_up, {}, {} };
            std::vector<d2d::drlg::Outdoor::RoomSeed> made;   // those, in list order
            std::vector<std::size_t> made_rooms;
            for (std::size_t i = 0; i < other.rooms.size(); ++i)
                if (std::ranges::contains(came_up, i)) { made.push_back(other.rooms[i]); made_rooms.push_back(i); }
            std::vector<std::size_t> order;                   // list indices: the list is newest first
            for (const auto room : came_up) order.push_back(made.size() - 1 - std::size_t(std::ranges::count_if(came_up, [&](std::size_t earlier) { return earlier < room; })));
            std::vector<std::string> notes;
            laid.rooms = d2d::drlg::level_room_tiles(made, other.plain, other.assets->data, other.tile_dt1s.heads, other.id,
                                                     d2d::drlg::warp_slots(*other.assets, other.id), notes, order);
            for (std::size_t index = 0; index < laid.rooms.size(); ++index) {
                auto& room = laid.rooms[index];
                room.x += beside.dx, room.y += beside.dy;
                for (auto& tile : room.tiles) tile.x += beside.dx, tile.y += beside.dy;
                room.seed = nullptr;                          // `made` goes
                laid.room_ids.push_back(made_rooms[made_rooms.size() - 1 - index]);
            }
            return laid;
        });
    }
    const auto& town = game_data.town;
    const auto next_door = std::ranges::find(level.nearby, &town, &Level::Near::level);
    const auto state = spawning.levels.find(&town);
    if (!level.assets || next_door == level.nearby.end() || state == spawning.levels.end() || state->second.order.empty()) return rooms;
    const auto rects = room_rects(town);
    std::vector<std::size_t> came_up;                         // room indices, as they came up
    for (const auto room : state->second.order) if (room < rects.size() && !std::ranges::contains(came_up, room)) came_up.push_back(room);
    // Laid without the camp's DT1s: it re-picks nothing.
    lay_beside(&town, came_up, Level::Near{ nullptr, next_door->dx, next_door->dy }, [&] {
        NextDoorLay laid{ came_up, {}, {} };
        std::vector<d2d::drlg::Outdoor::RoomSeed> made;      // those, in the order made
        for (std::size_t i = 0; i < rects.size(); ++i) {
            if (!std::ranges::contains(came_up, i)) continue;
            auto& room = made.emplace_back();
            room.x = rects[i].x - town.world_x, room.y = rects[i].y - town.world_y, room.width = rects[i].width, room.height = rects[i].height;
            room.kind = 2, room.def = 1, room.file = std::max(0, d2d::drlg::town_file(game_data.layouts.act1_layout)), room.rolled = true;
        }
        std::vector<std::size_t> order;                      // list indices: the list is newest first
        for (const auto room : came_up) order.push_back(made.size() - 1 - std::size_t(std::ranges::count_if(came_up, [&](std::size_t other) { return other < room; })));
        std::vector<std::string> notes;
        laid.rooms = d2d::drlg::level_room_tiles(made, {}, level.assets->data, {}, town.id, d2d::drlg::warp_slots(*level.assets, town.id), notes, order);
        std::vector<std::size_t> made_rooms;
        for (std::size_t index = 0; index < rects.size(); ++index) if (std::ranges::contains(came_up, index)) made_rooms.push_back(index);
        for (std::size_t index = 0; index < laid.rooms.size(); ++index) {
            auto& room = laid.rooms[index];
            room.x += next_door->dx, room.y += next_door->dy;
            for (auto& tile : room.tiles) tile.x += next_door->dx, tile.y += next_door->dy;
            room.seed = nullptr;                             // `made` goes
            laid.room_ids.push_back(made_rooms[made_rooms.size() - 1 - index]);
        }
        return laid;
    });
    return rooms;
}

// A tile of a room next door (camp_rooms: its DT1s aren't this level's) as
// that level's own picks hold it at that cell, same layer, orientation,
// style and sequence: the camp's as lay_camp_picks laid it (tools/emu
// camp_tiles.py), another level's as its relevel did. Null: none there.
const d2d::dt1::Tile* next_door_pick(const Level& level, const d2d::drlg::PlacedTile& tile) {
    const int style = int((tile.word >> 20) & 0x3f), sequence = int((tile.word >> 8) & 0xff);
    for (const auto& beside : level.nearby) {
        const Level& other = *beside.level;
        const int at_x = tile.x - beside.dx, at_y = tile.y - beside.dy;
        if (other.picks.empty() || at_x < 0 || at_y < 0 || at_x >= other.ds1.width() || at_y >= other.ds1.height()) continue;
        for (const auto& pick : other.picks[std::size_t(at_y) * std::size_t(other.ds1.width()) + std::size_t(at_x)])
            if (pick.tile && pick.layer == tile.layer && pick.orient == tile.orient && pick.tile->style == style && pick.tile->sequence == sequence) return pick.tile;
    }
    return nullptr;
}

// game.exe hangs each room's grid record on its room1 (+0x20: FUN_0064c900 sets it with
// FUN_0061a040, the collision code reads it with FUN_0061a010); d2d's rooms write into the
// level's one walk grid, a room's part of it being its rect.
// FUN_0064c900: each room's grid takes, as it comes up (BuiltRoom::step),
// the tiles of the near rooms already up, clipped to its rect (FUN_0064c790,
// FUN_00619df0): a tile past its owner's rect (a maze room's shared edge)
// stamps only if the room it lies in came up after its owner. A later
// room re-picking a shared tile patches the grid it lies in, if that's up
// (FUN_0064c860: old tile's flags off, the new one's on).
// `outside`: the up rooms next door (camp_rooms), after the level's in the result.
// `repicked`: this level's tiles the rooms next door re-picked as they came
// up (their levels' lays): the cell draws the new tile, and its grid takes
// the patch if the room it lies in was up before (FUN_0064c860), else it
// stamps the new tile when it comes up.
// `built` (level_room_tiles' rooms, `made`'s then the rooms next door) into
// the level's picks, patches and room tile lists: every cell, or with a
// `region` only its rooms' cells, a cell of a room not up as its first lay
// had it (lay_up).
void compose_tiles(Level& level, const std::vector<d2d::drlg::Outdoor::RoomSeed>& made, const std::vector<d2d::drlg::BuiltRoom>& built,
                   const std::map<const Level*, std::vector<Spawning::Repick>>* repicked, const LayRegion* region) {
    const auto& dt1s = level.tile_dt1s;
    const auto own = made.size();
    const int width = level.ds1.width(), height = level.ds1.height();
    const auto live = [&](int x, int y) { return !region || region->live[std::size_t(y) * std::size_t(width) + std::size_t(x)]; };
    const bool room_lists = !region || region->room_lists;
    if (!region) {
        level.picks.assign(std::size_t(width) * std::size_t(height), {});
        level.room_tiles.assign(made.size(), {});
    } else {
        for (const auto room : region->rooms)
            for (const auto cell : region->lay.cells[room]) level.picks[cell] = region->live[cell] ? std::vector<Level::Pick>{} : region->lay.picks[cell];
        if (room_lists) {
            // A room up lists its tiles below; one not up keeps its first lay's
            // lists, less a tile on a cell a room up now holds.
            level.room_tiles.resize(made.size());
            for (std::size_t room = 0; room < made.size(); ++room) {
                if (region->rooms_up[room]) { level.room_tiles[room] = {}; continue; }
                const bool laid_near = region->dirty[room] || std::ranges::any_of(region->lay.edges[room], [&](std::uint32_t cell) { return region->dirty[std::size_t(region->lay.room_at[cell])]; });
                if (!laid_near) continue;
                for (std::size_t list = 0; list < 2; ++list) {
                    auto& listed = level.room_tiles[room][list];
                    listed.clear();
                    for (const auto& entry : region->lay.room_tiles[room][list])
                        if (!region->live[entry.cell]) listed.push_back(entry);
                }
            }
        }
    }
    auto step_of = [&](int room) { return int(built[std::size_t(room)].step); };
    auto tile_of = [&](const d2d::drlg::Dt1File* file, int index) -> const d2d::dt1::Tile* {
        const auto found = file ? dt1s.archive.find(file) : dt1s.archive.end();
        return found == dt1s.archive.end() || index < 0 || std::size_t(index) >= found->second->size() ? nullptr : &found->second->tiles()[std::size_t(index)];
    };
    auto holder = [&](std::size_t owner, int x, int y) {
        auto holds = [&](const d2d::drlg::BuiltRoom& candidate) { return x >= candidate.x && y >= candidate.y && x < candidate.x + candidate.width && y < candidate.y + candidate.height; };
        if (holds(built[owner])) return int(owner);
        for (std::size_t k = 0; k < built.size(); ++k)
            if (holds(built[k])) return int(k);
        return -1;
    };
    // FUN_0066db20's tile flags as FUN_0064c790 stamps them (2 / 0x40 / 0x80: 0x10, 0x01, 0x04).
    auto cell_of = [](std::uint32_t word) { return std::uint8_t((word & 0x10000000u ? 0x10 : 0) | (word & 0x20000u ? 0x01 : 0) | (word & 0x10000u ? 0x04 : 0)); };
    struct Share { int step; const d2d::drlg::BuiltRoom::Share* at; };
    std::vector<Share> shares;                          // as the rooms came up
    for (std::size_t k = 0; k < built.size(); ++k)
        for (const auto& share : built[k].shares) shares.push_back({ step_of(int(k)), &share });
    std::ranges::stable_sort(shares, {}, &Share::step);
    std::vector<std::vector<std::vector<std::size_t>>> sharers(built.size());   // each tile's, in `shares` order
    for (std::size_t at = 0; at < shares.size(); ++at) {
        const auto& share = *shares[at].at;
        if (share.owner < 0 || std::size_t(share.owner) >= built.size() || share.tile < 0 || std::size_t(share.tile) >= built[std::size_t(share.owner)].tiles.size()) continue;
        auto& owner_tiles = sharers[std::size_t(share.owner)];
        if (owner_tiles.empty()) owner_tiles.resize(built[std::size_t(share.owner)].tiles.size());
        owner_tiles[std::size_t(share.tile)].push_back(at);
    }
    const std::vector<std::size_t> no_sharers;
    level.patches.clear();
    for (const auto& [step, at] : shares) {
        const auto& tile = built[std::size_t(at->owner)].tiles[std::size_t(at->tile)];
        if (tile.x < 0 || tile.y < 0 || tile.x >= width || tile.y >= height) continue;   // a room next door's, off this level: its walk isn't ours (it wrote past level.walk)
        if (!live(tile.x, tile.y)) continue;
        const int holding = holder(std::size_t(at->owner), tile.x, tile.y);
        if (holding >= 0 && step_of(holding) < step && (at->old_file != at->file || at->old_index != at->index))
            level.patches.push_back({ tile.x, tile.y, tile_of(at->old_file, at->old_index), tile_of(at->file, at->index) });
    }
    // A room's warp records (BuiltRoom::warp_tiles) on its tiles: the normal list as its links stand once every
    // room is laid (the +0x20 walk FUN_0066abe0 does), then the lit ones (flag 8 from the start: FUN_0066e360,
    // FUN_0066e260). {LvlWarp id, lit}, id -1 none.
    std::vector<std::vector<std::pair<int, bool>>> warp_tags(built.size());
    for (std::size_t owner = 0; owner < own; ++owner) {
        const auto& room = built[owner];
        if (room.warp_tiles.empty()) continue;
        auto& tags = warp_tags[owner];
        tags.assign(room.tiles.size(), { -1, false });
        for (const auto& record : room.warp_tiles) {
            std::size_t walked = 0;
            for (int at = record.head; at >= 0 && std::size_t(at) < tags.size() && walked++ < tags.size(); at = room.tiles[std::size_t(at)].next)
                tags[std::size_t(at)] = { record.id, false };
            for (const int lit : record.lit)
                if (lit >= 0 && std::size_t(lit) < tags.size()) tags[std::size_t(lit)] = { record.id, true };
        }
    }
    for (std::size_t owner = 0; owner < built.size(); ++owner)
        for (std::size_t index = 0; index < built[owner].tiles.size(); ++index) {
            const auto& tile = built[owner].tiles[index];
            if (tile.x < 0 || tile.y < 0 || tile.x >= width || tile.y >= height || !live(tile.x, tile.y)) continue;
            auto drawn = tile_of(tile.file, tile.index);
            if (!drawn && owner >= own) drawn = next_door_pick(level, tile);   // a room next door's (camp_rooms): as that level drew it
            if (!drawn && owner >= own)                  // not laid there: the level's first of its kind
                if (const auto found = level.tile_lookup.find(tile_key(int((tile.word >> 20) & 0x3f), int((tile.word >> 8) & 0xff), tile.orient)); found != level.tile_lookup.end()) drawn = found->second;
            if (!drawn) continue;
            // What it was when the room it lies in came up: none if that came up first.
            const int holding = holder(owner, tile.x, tile.y);
            const d2d::dt1::Tile* stamp = holding >= 0 && step_of(int(owner)) > step_of(holding) ? nullptr : drawn;
            std::uint8_t cell = std::uint8_t(cell_of(tile.word) | (tile.layer == 0 && tile.orient >= 8 && tile.orient <= 11 ? 0x10 : 0));   // a door or warp wall is flag 2 too
            const auto group_of = [](std::uint32_t word) { return std::uint8_t(((word >> 18) & 3) + 1); };   // FUN_0066db20: the word's layer + 1
            std::uint8_t group = group_of(tile.word);
            // FUN_0066db20: bit 28 the tile's flag 0x100 (never pops), bit 26 0x20c (0x200: shown in its pop zone alone).
            const auto pops_of = [](std::uint32_t word) {
                return std::uint8_t((word & 0x10000000u ? Level::kPopNever : 0) | (word & 0x4000000u ? Level::kPopShown : 0));
            };
            std::uint8_t pops = pops_of(tile.word);
            bool stamped = false;                                                           // the stamp: the first sharer that changed it
            for (const auto at_index : sharers[owner].empty() ? no_sharers : sharers[owner][index]) {
                const auto& [step, at] = shares[at_index];
                group |= group_of(at->word);                                                // each sharer's layer OR'd in
                pops |= pops_of(at->word);
                if (holding < 0 || step <= step_of(holding)) cell |= cell_of(at->word);
                else if (!stamped && stamp && (at->old_file != at->file || at->old_index != at->index)) { stamp = tile_of(at->old_file, at->old_index); stamped = true; }
            }
            auto& cell_picks = level.picks[std::size_t(tile.y) * std::size_t(width) + std::size_t(tile.x)];
            if (const auto& seed = built[owner].seed; room_lists && owner < own && seed && tile.layer < 2)   // the room's floor / wall list (Level::room_tiles)
                level.room_tiles[std::size_t(seed - made.data())][tile.layer == 1 ? 0 : 1].push_back(
                    { std::uint32_t(tile.y * width + tile.x), std::uint16_t(cell_picks.size()) });
            const auto [warp_id, warp_lit] = index < warp_tags[owner].size() ? warp_tags[owner][index] : std::pair{ -1, false };
            const int warp_room = warp_id >= 0 && built[owner].seed ? int(built[owner].seed - made.data()) : -1;
            cell_picks.push_back(
                { std::uint8_t(tile.layer), std::uint8_t(tile.orient), drawn,
                  (tile.layer != 2 && (tile.word & 0x80000000u) != 0) || (warp_room >= 0 && warp_lit),
                  cell, stamp, Level::never_fades(tile.word, drawn->material_flags), tile.frame, tile.frames, group, tile.layer == 0 ? pops : std::uint8_t(0),
                  std::int16_t(warp_room), std::int16_t(warp_room >= 0 ? warp_id : -1), warp_lit });
        }
    std::vector<const Spawning::Repick*> taken;                 // every level's, in the order the rooms came up
    if (repicked)
        for (const auto& [repicker, list] : *repicked)
            for (const auto& repick : list) taken.push_back(&repick);
    std::ranges::stable_sort(taken, {}, &Spawning::Repick::step);
    for (const auto* const each : taken) {
        const auto& repick = *each;
        if (repick.x < 0 || repick.y < 0 || repick.x >= width || repick.y >= height || !live(repick.x, repick.y)) continue;
        const auto* old_tile = tile_of(repick.old_file, repick.old_index);
        const auto* new_tile = tile_of(repick.file, repick.index);
        if (!old_tile || !new_tile) continue;
        auto& cell_picks = level.picks[std::size_t(repick.y) * std::size_t(width) + std::size_t(repick.x)];
        const auto found = std::ranges::find_if(cell_picks, [&](const Level::Pick& pick) { return pick.layer == repick.layer && pick.tile == old_tile; });
        if (found == cell_picks.end()) continue;                 // this lay holds another tile there: nothing of ours to re-pick
        found->orient = std::uint8_t(repick.orient);            // the merge's orientation (FUN_0066e740)
        found->tile = new_tile;
        found->no_fade = Level::never_fades(repick.word, new_tile->material_flags);
        int holding = -1;                                       // the room of ours it lies in
        for (std::size_t room = 0; room < own && holding < 0; ++room)
            if (const auto& candidate = built[room]; repick.x >= candidate.x && repick.y >= candidate.y && repick.x < candidate.x + candidate.width && repick.y < candidate.y + candidate.height)
                holding = int(room);
        if (holding >= 0 && std::size_t(step_of(holding)) < repick.step) level.patches.push_back({ repick.x, repick.y, old_tile, new_tile });
        else if (found->stamp == old_tile) found->stamp = new_tile;
    }
}

// The level's rooms brought up in `order` (level_room_tiles' list indices,
// empty: list order) into its picks and patches (compose_tiles).
std::vector<d2d::drlg::BuiltRoom> lay_tiles(Level& level, const std::vector<d2d::drlg::Outdoor::RoomSeed>& made,
                                            const std::vector<std::size_t>& order, std::vector<std::string>& notes,
                                            std::vector<d2d::drlg::BuiltRoom> outside = {}, std::size_t up_count = SIZE_MAX,
                                            const std::vector<std::size_t>& come_up_steps = {},
                                            const std::map<const Level*, std::vector<Spawning::Repick>>* repicked = nullptr) {
    const auto& assets = *level.assets;
    auto built = d2d::drlg::level_room_tiles(made, level.plain, assets.data, level.tile_dt1s.heads, level.id, d2d::drlg::warp_slots(assets, level.id), notes,
                                             order, std::move(outside), up_count, come_up_steps);
    compose_tiles(level, made, built, repicked, nullptr);
    return built;
}

// A room's floor tiles in its list's order (room1 +8), the edge tiles it
// shares only when it came up before the room next to it.
std::vector<Level::Floor> floors_of(const d2d::drlg::BuiltRoom& room) {
    std::vector<Level::Floor> floors;
    for (const auto& tile : room.tiles)
        if (tile.layer == 1 && tile.file && tile.index >= 0 && std::size_t(tile.index) < tile.file->tiles.size())
            floors.push_back({ tile.x, tile.y, std::uint16_t(tile.file->tiles[std::size_t(tile.index)].material) });
    return floors;
}

// Its spawn areas (FUN_0061ad50 -> FUN_0066cf30's list): a Logicals room's, else the whole room.
std::vector<d2d::drlg::Area> areas_of(const d2d::drlg::BuiltRoom& room) {
    return room.areas.empty() ? std::vector<d2d::drlg::Area>{ { room.x, room.y, room.x + room.width, room.y + room.height, 1, false } } : room.areas;
}

// LevelLay's cells by room: a room's own, then each cell on a room's far
// edge (its (w+1)x(h+1) slice) that no room holds; and each room's edge
// cells that are another room's.
void index_room_cells(const Level& level, LevelLay& lay) {
    const int width = level.ds1.width(), height = level.ds1.height();
    lay.room_at.assign(std::size_t(width) * std::size_t(height), -1);
    const auto cell_at = [&](int x, int y) { return std::size_t(y) * std::size_t(width) + std::size_t(x); };
    const auto each_cell = [&](const d2d::drlg::Outdoor::RoomSeed& room, int extra, const auto& visit) {
        for (int y = std::max(room.y, 0); y < std::min(room.y + room.height + extra, height); ++y)
            for (int x = std::max(room.x, 0); x < std::min(room.x + room.width + extra, width); ++x) visit(cell_at(x, y));
    };
    for (std::size_t room = 0; room < level.rooms.size(); ++room)
        each_cell(level.rooms[room], 0, [&](std::size_t cell) { if (lay.room_at[cell] < 0) lay.room_at[cell] = int(room); });
    for (std::size_t room = 0; room < level.rooms.size(); ++room)
        each_cell(level.rooms[room], 1, [&](std::size_t cell) { if (lay.room_at[cell] < 0) lay.room_at[cell] = int(room); });
    lay.cells.assign(level.rooms.size(), {});
    for (std::size_t cell = 0; cell < lay.room_at.size(); ++cell)
        if (lay.room_at[cell] >= 0) lay.cells[std::size_t(lay.room_at[cell])].push_back(std::uint32_t(cell));
    lay.edges.assign(level.rooms.size(), {});
    for (std::size_t room = 0; room < level.rooms.size(); ++room)
        each_cell(level.rooms[room], 1, [&](std::size_t cell) { if (lay.room_at[cell] >= 0 && std::size_t(lay.room_at[cell]) != room) lay.edges[room].push_back(std::uint32_t(cell)); });
}

// The rooms next door up (camp_rooms), each with its level and room, its step and where its level sits.
struct NextDoorRooms {
    std::vector<d2d::drlg::BuiltRoom> rooms;            // shares indexing `rooms`
    std::vector<std::size_t> steps;
    std::vector<Level::Near> origins;
    std::vector<std::pair<const Level*, std::size_t>> ids;
};

// `side` brought to the level's rooms up, `order` (list indices, as they
// came up), and the rooms next door up, `next`. When the rooms it holds
// are all still up and every new one came up after them, only the new ones
// are laid, onto it: game.exe's way, a room laid as it comes up against the
// rooms up then (FUN_0061b730). Else all of them again, in their order. A
// room next door keeps its tiles as it was added, as game.exe's do: a fresh
// lay would take the re-picks its own level made since. False: none came
// up or went.
bool sync_side(const Level& level, LaySide& side, const std::vector<std::size_t>& order, const NextDoorRooms& next,
               const Spawning* spawning, std::vector<std::string>& notes) {
    const std::size_t count = level.rooms.size();
    std::vector<std::size_t> steps(order.size());        // each one's place in Spawning::room_order, after them all if not there
    for (std::size_t at = 0; at < order.size(); ++at) {
        if (!spawning) { steps[at] = at; continue; }
        const auto found = std::ranges::find(spawning->room_order, std::pair{ &level, count - 1 - order[at] });
        steps[at] = found == spawning->room_order.end() ? spawning->room_order.size() : std::size_t(found - spawning->room_order.begin());
    }
    std::map<std::pair<const Level*, std::size_t>, std::size_t> next_at;
    for (std::size_t index = 0; index < next.ids.size(); ++index) next_at[next.ids[index]] = index;
    bool again = !side.layer || order.size() < side.order.size() || !std::equal(side.order.begin(), side.order.end(), order.begin());
    if (!again) again = std::ranges::any_of(side.outside, [&](const auto& id) { return !next_at.contains(id); });
    std::vector<std::size_t> added;                      // `next` indices not in the layer yet
    if (!again) {
        for (std::size_t index = 0; index < next.ids.size(); ++index)
            if (!std::ranges::contains(side.outside, next.ids[index])) added.push_back(index);
        std::optional<std::size_t> latest;               // the rooms laid's last step: each new one comes after it
        for (std::size_t at = 0; at < side.order.size(); ++at) latest = std::max(latest.value_or(0), steps[at]);
        for (const auto& id : side.outside) latest = std::max(latest.value_or(0), next.steps[next_at[id]]);
        if (latest) {
            for (std::size_t at = side.order.size(); at < order.size() && !again; ++at) again = steps[at] <= *latest;
            for (const auto index : added) again = again || next.steps[index] <= *latest;
        }
    }
    if (again) {
        auto live = std::move(side.live);                // what it laid last still goes back to the first lay
        side = LaySide{};
        side.live = std::move(live);
        side.layer.emplace(level.rooms, level.plain, level.assets->data, level.tile_dt1s.heads, level.id, d2d::drlg::warp_slots(*level.assets, level.id));
        added.clear();
        for (std::size_t index = 0; index < next.ids.size(); ++index) added.push_back(index);
    }
    auto& layer = *side.layer;
    const std::size_t own = layer.own();
    // Steps counted again (Spawning::room_order loses the rooms swept): the level's rooms take theirs; a room next door
    // keeps its own lay's step (camp_rooms) but comes up by its place in room_order. Before bring_up, which reads them.
    for (std::size_t at = 0; at < order.size(); ++at) layer.rooms()[order[at]].step = steps[at];
    for (std::size_t at = 0; at < side.outside.size(); ++at)
        layer.step_outside(own + at, spawning ? std::optional{ next.steps[next_at[side.outside[at]]] } : std::nullopt);
    const bool changed = again || !added.empty() || order.size() != side.order.size();
    if (changed) {
        std::vector<int> layer_at(next.rooms.size(), -1);   // each room next door's layer index: its shares' owners
        for (std::size_t at = 0; at < side.outside.size(); ++at) layer_at[next_at[side.outside[at]]] = int(own + at);
        for (std::size_t at = 0; at < added.size(); ++at) layer_at[added[at]] = int(own + side.outside.size() + at);
        for (const auto index : added) {
            d2d::drlg::BuiltRoom room = next.rooms[index];
            std::erase_if(room.shares, [&](const auto& share) { return share.owner < 0 || std::size_t(share.owner) >= layer_at.size() || layer_at[std::size_t(share.owner)] < 0; });
            for (auto& share : room.shares) share.owner = layer_at[std::size_t(share.owner)];
            layer.add_outside(std::move(room), spawning ? std::optional{ next.steps[index] } : std::nullopt);
            side.outside.push_back(next.ids[index]);
            side.origins.push_back(next.origins[index]);
        }
        for (std::size_t at = side.order.size(); at < order.size(); ++at) layer.bring_up(order[at], steps[at], true, notes);
        side.order = order;
    }
    return changed;
}

// finish_level's walk grid again over `rooms`' cells: a cell of a room up
// from its picks and the patches on it, any other as the first lay had it.
void walk_rooms(Level& level, const LevelLay& lay, const std::vector<char>& live, const std::vector<std::size_t>& rooms) {
    const int width = level.ds1.width(), walk_width = width * 5;
    if (level.walk.size() != lay.walk.size() || level.tile_walk.size() != lay.walk.size()) return;
    std::vector<char> laid(level.picks.size());
    const auto subtiles = [&](std::uint32_t cell, const auto& visit) {
        const int cell_x = int(cell % std::uint32_t(width)), cell_y = int(cell / std::uint32_t(width));
        for (int row = 0; row < 5; ++row)
            for (int column = 0; column < 5; ++column) visit(std::size_t(cell_y * 5 + row) * std::size_t(walk_width) + std::size_t(cell_x * 5 + column));
    };
    for (const auto room : rooms)
        for (const auto cell : lay.cells[room]) {
            laid[cell] = 1;
            subtiles(cell, [&](std::size_t subtile) { level.walk[subtile] = live[cell] ? std::uint16_t(0) : lay.walk[subtile]; });
            if (live[cell]) walk_cell(level, int(cell % std::uint32_t(width)), int(cell / std::uint32_t(width)));
        }
    for (const auto& patch : level.patches)
        if (const auto cell = std::size_t(patch.y) * std::size_t(width) + std::size_t(patch.x); laid[cell] && live[cell]) walk_patch(level, patch);
    for (const auto room : rooms)
        for (const auto cell : lay.cells[room]) subtiles(cell, [&](std::size_t subtile) { level.tile_walk[subtile] = level.walk[subtile]; });
}

// lay_again for a generated level: each side's rooms up (sync_side) and only
// their cells and those of the rooms up at its last lay composed again
// (compose_tiles, walk_rooms); the rest keep the first lay's.
// ponytail: game.exe has no tiles, collision or units for a room not up;
// d2d's keep their first lay (list order) so arrival spots (nearest_free),
// pathing past the rooms up and the automap work. To match it a room not up
// would block (FUN_0064d4e0's 0x27 off a room), arrival would bring its room
// up before it picks a spot (FUN_0056cf40), and a freed room (sweep_idle_rooms)
// would drop its tiles and come back on a new room1 seed (drlg.md "Rooms
// coming up").
std::vector<const Level*> lay_up(Level& level, const std::vector<std::size_t>& came_up, const GameData* game_data, Spawning* spawning) {
    auto& lay = *level.lay;
    const auto& made = level.rooms;
    const std::size_t count = made.size();
    if (lay.room_at.empty()) index_room_cells(level, lay);
    std::vector<std::size_t> order;                      // list indices: the list is newest first
    std::vector<bool> taken(count);
    for (const auto room : came_up) if (room < count && !taken[count - 1 - room]) { order.push_back(count - 1 - room); taken[count - 1 - room] = true; }
    NextDoorRooms next;
    if (game_data && spawning) next.rooms = camp_rooms(*game_data, *spawning, level, next.steps, next.origins, &next.ids, &lay.next_door);
    // The client's (Level::drawn): each batch in made order, list indices; empty when it's the server's.
    std::vector<std::size_t> client;
    const std::map<const Level*, std::vector<Spawning::Repick>>* repicked = nullptr;   // ours the rooms next door re-picked
    if (spawning)
        if (const auto state = spawning->levels.find(&level); state != spawning->levels.end()) {
            repicked = &state->second.repicked;
            std::vector<bool> client_taken(count);
            for (const auto room : state->second.client_order)
                if (room < count && !client_taken[count - 1 - room]) { client.push_back(count - 1 - room); client_taken[count - 1 - room] = true; }
            if (client == order) client.clear();
        }
    std::vector<std::string> notes;
    const bool drawn_before = !level.drawn.empty(), drawn_after = !client.empty();
    const bool server_new = sync_side(level, lay.server, order, next, spawning, notes);
    const bool client_new = drawn_after ? sync_side(level, lay.client, client, next, spawning, notes) || !drawn_before : drawn_before;
    const std::map<const Level*, std::vector<Spawning::Repick>> no_repicks;
    const auto& repicks = repicked ? *repicked : no_repicks;
    bool nearby_new = repicks != lay.repicked;           // a level next door laid again: its picks, a cell of ours may draw (next_door_pick)
    std::map<const Level*, std::uint32_t> nearby_lays;
    for (const auto& beside : level.nearby) nearby_lays[beside.level] = beside.level->lays;
    for (const auto& [beside, lays] : nearby_lays) nearby_new = nearby_new || !lay.nearby_lays.contains(beside) || lay.nearby_lays.at(beside) != lays;
    if (!server_new && !client_new && !nearby_new) return {};
    const auto start_ms = d2d::log::ms();
    const auto cell_count = lay.room_at.size();
    // A side's rooms to compose: up now, up at its last lay, and `also`.
    struct Cells { std::vector<char> rooms_up, dirty, live; std::vector<std::size_t> rooms; };
    const auto cells_of = [&](const std::vector<std::size_t>& up_list, const std::vector<std::size_t>& before, std::initializer_list<const std::vector<std::size_t>*> also) {
        Cells cells{ std::vector<char>(count), std::vector<char>(count), std::vector<char>(cell_count), {} };
        const auto mark = [&](std::size_t room) { if (room < count && !cells.dirty[room]) { cells.dirty[room] = 1; cells.rooms.push_back(room); } };
        for (const auto list : up_list) { cells.rooms_up[count - 1 - list] = 1; mark(count - 1 - list); }
        for (const auto room : before) mark(room);
        for (const auto* rooms : also)
            for (const auto room : *rooms) mark(room);
        for (std::size_t cell = 0; cell < cell_count; ++cell) cells.live[cell] = lay.room_at[cell] >= 0 && cells.rooms_up[std::size_t(lay.room_at[cell])];
        return cells;
    };
    const auto up_rooms = [&](const std::vector<std::size_t>& up_list) {
        std::vector<std::size_t> rooms;
        for (const auto list : up_list) rooms.push_back(count - 1 - list);
        return rooms;
    };
    const auto& server_rooms = lay.server.layer->rooms();
    const bool walk_new = server_new || nearby_new || (drawn_before && !drawn_after);   // a client-only lay leaves walk alone
    if (walk_new) {
        const std::vector<std::size_t> none;
        const auto server = cells_of(order, lay.server.live, { drawn_before && !drawn_after ? &lay.client.live : &none });   // the client's lists go back to picks
        const LayRegion region{ lay, server.live, server.rooms, server.rooms_up, server.dirty, !drawn_after };
        compose_tiles(level, made, server_rooms, repicked, &region);
        walk_rooms(level, lay, server.live, server.rooms);
        for (const auto room : server.rooms) {           // a room up: as laid; any other: its first lay's
            const auto list = count - 1 - room;
            if (server.rooms_up[room]) {
                level.room1_seeds[room] = server_rooms[list].room1_seed;
                level.room_floors[room] = floors_of(server_rooms[list]);   // FUN_005b2700's water spots
                level.room_areas[room] = areas_of(server_rooms[list]);     // a Logicals room's walls take the near rooms up
            } else {
                level.room1_seeds[room] = lay.room1_seeds[room];
                level.room_floors[room] = lay.room_floors[room];
                level.room_areas[room] = lay.room_areas[room];
            }
        }
        // The units again (list order): a door on a shared edge (FUN_0066d9e0) is the room's that came up to it
        // first, and its rand(3) that room's seed.
        level.units.clear();
        level.unit_rooms.clear();
        for (std::size_t list = 0; list < server_rooms.size(); ++list) {
            const auto& built = server_rooms[list];
            const int room = list < count ? int(count - 1 - list) : -1;
            if (room >= 0 && !server.rooms_up[std::size_t(room)]) {
                for (const auto& unit : lay.units[std::size_t(room)]) { level.units.push_back(unit); level.unit_rooms.push_back(room); }
                continue;
            }
            for (const auto& unit : built.units) {
                level.units.push_back({ unit.type, unit.id, unit.mode, unit.x + built.x * 5, unit.y + built.y * 5, unit.flags, unit.path, unit.actions });
                level.unit_rooms.push_back(room);
            }
        }
        lay.server.live = up_rooms(order);
    }
    if (!drawn_after) {
        level.drawn.clear();
        lay.client = LaySide{};
    } else if (client_new || nearby_new) {               // the client's picks, collision's untouched
        if (!drawn_before) level.drawn = lay.picks;
        const auto client_cells = cells_of(client, lay.client.live, { drawn_before ? &lay.client.live : &lay.server.live });   // the server's lists go to drawn
        const LayRegion region{ lay, client_cells.live, client_cells.rooms, client_cells.rooms_up, client_cells.dirty, true };
        std::swap(level.picks, level.drawn);
        auto server_patches = std::move(level.patches);
        compose_tiles(level, made, lay.client.layer->rooms(), repicked, &region);
        std::swap(level.picks, level.drawn);
        level.patches = std::move(server_patches);
        lay.client.live = up_rooms(client);
    }
    // Theirs our rooms re-picked (a share whose owner is a room next door,
    // FUN_0066e740 -> FUN_0066d820 on that room's seed and DT1s): one tile,
    // so that level's cell changes too.
    std::vector<const Level*> stale;
    if (spawning) {
        const auto& origins = lay.server.origins;
        std::map<const Level*, std::vector<Spawning::Repick>> theirs;
        for (const auto& origin : origins)
            if (origin.level) theirs[origin.level];       // each level next door: none now clears what it had from us
        for (std::size_t room = 0; room < count && room < server_rooms.size(); ++room)
            for (const auto& share : server_rooms[room].shares) {
                if (share.owner < int(count) || std::size_t(share.owner) - count >= origins.size()) continue;
                if (share.old_file == share.file && share.old_index == share.index) continue;
                const auto& origin = origins[std::size_t(share.owner) - count];
                if (!origin.level) continue;
                const auto& tile = server_rooms[std::size_t(share.owner)].tiles[std::size_t(share.tile)];
                theirs[origin.level].push_back({ tile.x - origin.dx, tile.y - origin.dy, tile.layer, tile.orient, tile.word,
                                                 share.old_file, share.old_index, share.file, share.index, server_rooms[room].step });
            }
        for (auto& [beside, list] : theirs) {
            std::ranges::stable_sort(list, {}, &Spawning::Repick::step);
            auto& kept = spawning->levels[beside].repicked[&level];
            if (kept != list) { kept = std::move(list); stale.push_back(beside); }
        }
    }
    level.drawn_laid = std::move(client);
    level.laid_up = order.size();
    level.laid = std::move(order);
    ++level.lays;
    lay.repicked = repicks;
    lay.nearby_lays = std::move(nearby_lays);
    if (walk_new) stamp_footprints(level);   // over an open door's cleared footprint otherwise, until reopen_doors
    d2d::log::info("  {}: rooms laid again ({} ms)", level.name, d2d::log::ms() - start_ms);
    return stale;
}

}  // namespace

// Its rooms brought up, `came_up` (Level::rooms indices; the camp's:
// room_rects indices, its rooms lay_camp_picks kept) in that order: picks,
// patches, the walk grid and the room1 seeds as game.exe's rooms would have
// them, footprints stamped again. A generated level lays each room as it
// comes up, onto the rooms up then (lay_up); the camp's preset is laid
// whole again, the rooms up first and the rest after in list order.
// game.exe's units and warps come out the same in any order (tools/emu
// diff_drlg.py <level> units, rooms in $ORDER), its spawn areas too
// (diff_drlg.py game: the game seed through the monsters); the object
// groups follow as the rooms populate (room_objects, on these seeds).
// The levels next door whose tiles this lay re-picked differently from
// before (their LevelState::repicked, from this level): relevel lays them again.
static std::vector<const Level*> lay_again(Level& level, const std::vector<std::size_t>& came_up, const GameData* game_data, Spawning* spawning) {
    const bool camp = level.rooms.empty();               // the camp's 8x8 rooms (lay_camp_picks), room_rects indices
    const auto& made = camp ? level.preset_split : level.rooms;
    if (!level.assets || made.empty()) return {};
    if (!camp && level.lay && level.lay->owner == &level) return lay_up(level, came_up, game_data, spawning);
    std::vector<std::size_t> outside_steps;
    std::vector<Level::Near> origins;                    // whose each room in `outside` is
    auto outside = game_data && spawning ? camp_rooms(*game_data, *spawning, level, outside_steps, origins) : std::vector<d2d::drlg::BuiltRoom>{};
    const std::size_t count = made.size();
    std::vector<std::size_t> order;                      // list indices: the list is newest first
    std::vector<bool> taken(count);
    for (const auto room : came_up) if (room < count && !taken[count - 1 - room]) { order.push_back(count - 1 - room); taken[count - 1 - room] = true; }
    const std::size_t up_count = order.size();                 // the rest are laid for their tiles; they merge no areas (merge_areas)
    for (std::size_t i = 0; i < count; ++i) if (!taken[i]) order.push_back(i);
    std::vector<std::size_t> come_up_steps(count + outside.size(), spawning ? spawning->room_order.size() : 0);
    if (spawning) {
        for (std::size_t step = 0; step < spawning->room_order.size(); ++step) {
            const auto [which, room] = spawning->room_order[step];
            if (which == &level && room < count) come_up_steps[count - 1 - room] = step;
        }
        std::copy(outside_steps.begin(), outside_steps.end(), come_up_steps.begin() + std::ptrdiff_t(count));
        for (std::size_t step = up_count; step < order.size(); ++step)
            come_up_steps[order[step]] = spawning->room_order.size() + step - up_count;
    } else {
        come_up_steps.clear();
    }
    // The client's (Level::drawn): the same, each batch in made order, list indices; empty when it's the server's.
    std::vector<std::size_t> client;
    if (spawning)
        if (const auto state = spawning->levels.find(&level); state != spawning->levels.end() && !state->second.client_order.empty()) {
            std::vector<bool> client_taken(count);
            for (const auto room : state->second.client_order)
                if (room < count && !client_taken[count - 1 - room]) { client.push_back(count - 1 - room); client_taken[count - 1 - room] = true; }
            for (std::size_t i = 0; i < count; ++i) if (!client_taken[i]) client.push_back(i);
            if (client == order) client.clear();
        }
    if (outside.empty() && up_count == level.laid_up && client == level.drawn_laid
        && (order == level.laid || (level.laid.empty() && std::ranges::is_sorted(order) && order.size() == count))) return {};
    const auto start_ms = d2d::log::ms();
    std::vector<std::string> notes;
    auto client_outside = client.empty() ? std::vector<d2d::drlg::BuiltRoom>{} : outside;   // the next door's rooms don't hang on this level's lay
    const std::map<const Level*, std::vector<Spawning::Repick>>* repicked = nullptr;   // ours the rooms next door re-picked
    if (spawning)
        if (const auto state = spawning->levels.find(&level); state != spawning->levels.end()) repicked = &state->second.repicked;
    const auto built = lay_tiles(level, made, order, notes, std::move(outside), up_count, come_up_steps, repicked);
    // Theirs our rooms re-picked (a share whose owner is a room next door,
    // FUN_0066e740 -> FUN_0066d820 on that room's seed and DT1s): one tile,
    // so that level's cell changes too.
    std::vector<const Level*> stale;
    if (spawning) {
        std::map<const Level*, std::vector<Spawning::Repick>> theirs;
        for (const auto& origin : origins)
            if (origin.level) theirs[origin.level];       // each level next door: none now clears what it had from us
        for (std::size_t room = 0; room < count && room < built.size(); ++room)
            for (const auto& share : built[room].shares) {
                if (share.owner < int(count) || std::size_t(share.owner) - count >= origins.size()) continue;
                if (share.old_file == share.file && share.old_index == share.index) continue;
                const auto& origin = origins[std::size_t(share.owner) - count];
                if (!origin.level) continue;
                const auto& tile = built[std::size_t(share.owner)].tiles[std::size_t(share.tile)];
                theirs[origin.level].push_back({ tile.x - origin.dx, tile.y - origin.dy, tile.layer, tile.orient, tile.word,
                                                 share.old_file, share.old_index, share.file, share.index, built[room].step });
            }
        for (auto& [next, list] : theirs) {
            std::ranges::stable_sort(list, {}, &Spawning::Repick::step);
            auto& kept = spawning->levels[next].repicked[&level];
            if (kept != list) { kept = std::move(list); stale.push_back(next); }
        }
    }
    if (camp && spawning) {
        auto& state = spawning->levels[&level];
        if (state.room_seeds.size() < count) state.room_seeds.resize(count);
        if (state.seeds_laid.size() < count) state.seeds_laid.resize(count);
        for (const auto& room : built)
            if (room.seed) {
                const auto index = std::size_t(room.seed - made.data());
                if (index < count && std::ranges::contains(came_up, index) && !state.seeds_laid[index]) {
                    state.room_seeds[index] = d2d::rules::Rng{ room.room1_seed };
                    state.seeds_laid[index] = true;
                }
            }
    }
    for (const auto& room : built)
        if (room.seed && !camp) {
            level.room1_seeds[std::size_t(room.seed - level.rooms.data())] = room.room1_seed;
            level.room_floors[std::size_t(room.seed - level.rooms.data())] = floors_of(room);   // FUN_005b2700's water spots
            level.room_areas[std::size_t(room.seed - level.rooms.data())] = areas_of(room);     // a Logicals room's walls take the near rooms up
        }
    // The units again: a door on a shared edge (FUN_0066d9e0) is the room's
    // that came up to it first, and its rand(3) that room's seed. The camp's
    // are its DS1's (load_town), whatever the order.
    if (!camp) {
        level.units.clear();
        level.unit_rooms.clear();
        for (const auto& room : built)
            for (const auto& unit : room.units) {
                level.units.push_back({ unit.type, unit.id, unit.mode, unit.x + room.x * 5, unit.y + room.y * 5, unit.flags, unit.path, unit.actions });
                level.unit_rooms.push_back(room.seed ? int(room.seed - level.rooms.data()) : -1);
            }
    }
    finish_level(level);
    level.drawn.clear();
    if (!client.empty()) {                               // the client's picks, collision's untouched
        auto server_picks = std::move(level.picks);
        auto server_patches = std::move(level.patches);
        std::vector<std::string> client_notes;
        lay_tiles(level, made, client, client_notes, std::move(client_outside), up_count, come_up_steps, repicked);
        level.drawn = std::exchange(level.picks, std::move(server_picks));
        level.patches = std::move(server_patches);
    }
    if (camp) level.room_tiles.clear();                  // the automap reads the camp's from preset_rooms, as lay_camp_picks leaves it
    level.drawn_laid = std::move(client);
    level.laid = std::move(order);
    ++level.lays;
    level.laid_up = up_count;
    stamp_footprints(level);
    d2d::log::info("  {}: rooms laid again ({} ms)", level.name, d2d::log::ms() - start_ms);
    return stale;
}

void relevel(Level& level, const std::vector<std::size_t>& came_up, const GameData* game_data, Spawning* spawning) {
    // A level next door laid again for what this one re-picked: its own re-picks of ours don't depend on
    // our picks (camp_rooms lays ours from our seeds), so once is enough.
    for (const Level* next : lay_again(level, came_up, game_data, spawning))
        if (spawning) static_cast<void>(lay_again(const_cast<Level&>(*next), spawning->levels[next].order, game_data, spawning));   // GameData owns its levels mutable
}

// A preset level's (no generated rooms: the towns) rooms laid as game.exe
// splits it (FUN_00666680, 8x8, each at the list's head) and walks each
// (FUN_00666ac0: its (w+1)x(h+1) slice of every floor layer, then every
// wall layer, then the shadow): its 8x8 rooms in split order, with their
// tiles, each picked from GameData::prest_automap_dt1s (none: no picks);
// `assets`: any generated level's (the presets' rows and DS1s).

// A preset level's split as the rooms game.exe makes (FUN_00666680), split order; empty: not a preset level.
static std::vector<d2d::drlg::Outdoor::RoomSeed> preset_made(const GameData& game_data, const Level& level, const d2d::drlg::OutdoorAssets& assets) {
    namespace ids = d2d::rules::level_ids;
    if (!level.rooms.empty()) return {};
    int def = 0;
    for (const auto& [preset_def, preset] : assets.data.presets)
        if (preset.level_id == level.id && (def == 0 || preset_def < def)) def = preset_def;
    if (def == 0) return {};
    const int file = level.id == ids::kRogueEncampment ? std::max(0, d2d::drlg::town_file(game_data.layouts.act1_layout))
                   : level.id == ids::kLutGholein      ? d2d::drlg::lut_gholein_file(game_data.layouts.act2_layout) : 0;
    std::vector<d2d::drlg::Outdoor::RoomSeed> made;
    for (const auto& rect : room_rects(level)) {
        auto& room = made.emplace_back();
        room.x = rect.x - level.world_x, room.y = rect.y - level.world_y, room.width = rect.width, room.height = rect.height;
        room.kind = 2, room.def = def, room.file = file, room.rolled = true;
    }
    return made;
}

// `made`'s rooms with their DRLG room seeds (generate_preset's, by position): the tile picks roll on them.
static void seed_made(std::vector<d2d::drlg::Outdoor::RoomSeed>& made, const std::vector<d2d::drlg::Outdoor::RoomSeed>& generated) {
    for (auto& room : made)
        for (const auto& found : generated)
            if (found.x == room.x && found.y == room.y) room.seed = found.seed, room.seed_high = found.seed_high;
}

// A preset level's DRLG rooms (generate_preset on the map seed): the room seeds (by position, seed_made)
// its tile picks roll on, game.exe's room +0x14 for the walk (FUN_0066d820 on {room +4, 666}).
static std::vector<d2d::drlg::Outdoor::RoomSeed> preset_generated(const GameData& game_data, const d2d::drlg::OutdoorAssets& assets, int level_id) {
    const auto row = d2d::drlg::level_row(assets.levels, level_id);
    if (!row) return {};
    std::vector<std::string> notes;
    const auto [width, height] = d2d::drlg::level_size(assets.levels, *row, game_data.difficulty);
    return d2d::drlg::generate_preset(assets.data, level_id, width, height, d2d::drlg::level_seed(game_data.map_seed, level_id), notes);
}

// The DT1s a preset level's rooms pick from (FUN_0066d820); none for the miniature towns.
static d2d::drlg::RoomDt1s preset_dt1s(const GameData& game_data, const Level& level) {
    const auto found = game_data.layouts.prest_automap_dt1s.find(level.id);
    return found == game_data.layouts.prest_automap_dt1s.end() ? d2d::drlg::RoomDt1s{} : found->second;
}

// The camp's split (room_rects, made order) laid as camp_rooms lays it for
// the level next door, here in the preset level's own tiles. Every word the
// walk takes gets a tile, as game.exe's: FUN_0066e620 adds whatever
// FUN_0066d820 picks, (10, 0, 0) when the word has none. The picks roll on
// each room's DRLG seed (preset_generated), so a key with several rarities
// takes game.exe's tile, as lay_camp_picks draws the camp (list order).
std::vector<d2d::drlg::BuiltRoom> preset_rooms(const GameData& game_data, const Level& level, const d2d::drlg::OutdoorAssets& assets) {
    auto made = preset_made(game_data, level, assets);
    if (made.empty()) return {};
    seed_made(made, preset_generated(game_data, assets, level.id));
    std::vector<std::string> notes;
    auto rooms = d2d::drlg::level_room_tiles(made, {}, assets.data, preset_dt1s(game_data, level), level.id, d2d::drlg::warp_slots(assets, level.id), notes);
    std::ranges::reverse(rooms);                          // the list is newest first: split order
    for (auto& room : rooms) room.seed = nullptr;        // `made` goes
    return rooms;
}

// The preset level's rooms' room1 seeds (FUN_006422a0: the room's tile seed stepped once
// more, after its tile picks) by room_rects index, `generated` the DRLG's rooms (their seeds), the rooms laid as `came_up` (room_rects
// indices, in the order they came up) brought them up, the rest after in list order
// (relevel's order). A room's picks and its share of an edge depend on which are up.
std::vector<std::uint32_t> preset_room1_seeds(const GameData& game_data, const Level& level, const d2d::drlg::OutdoorAssets& assets,
                                              const std::vector<d2d::drlg::Outdoor::RoomSeed>& generated, const std::vector<std::size_t>& came_up) {
    auto made = preset_made(game_data, level, assets);
    seed_made(made, generated);
    const std::size_t count = made.size();
    std::vector<std::size_t> order;                       // list indices: the list is newest first
    std::vector<bool> taken(count);
    for (const auto room : came_up) if (room < count && !taken[count - 1 - room]) { order.push_back(count - 1 - room); taken[count - 1 - room] = true; }
    const std::size_t up_count = order.size();
    for (std::size_t i = 0; i < count; ++i) if (!taken[i]) order.push_back(i);
    std::vector<std::string> notes;
    std::vector<std::uint32_t> seeds(count, 0);
    for (const auto& room : d2d::drlg::level_room_tiles(made, {}, assets.data, preset_dt1s(game_data, level), level.id, d2d::drlg::warp_slots(assets, level.id), notes, order, {}, up_count))
        if (room.seed) seeds[std::size_t(room.seed - made.data())] = room.room1_seed;
    return seeds;
}

// Its rooms brought up (drlg level_room_tiles, proven against game.exe):
// every cell's picked tiles, its warps, then lookup and collision. List
// order, as population brings the whole level up (a player walking in: relevel).
std::size_t set_level_tiles(Level& level, const d2d::drlg::OutdoorAssets& assets, const LevelDt1s& dt1s,
                            const std::vector<d2d::drlg::Outdoor::RoomSeed>& made, const std::vector<d2d::drlg::PlainRoom>& plain,
                            std::vector<std::string>& notes) {
    level.assets = &assets;
    level.tile_dt1s = dt1s;
    level.plain = plain;
    const auto built = lay_tiles(level, made, {}, notes);
    std::size_t placed = 0;
    for (const auto& cell : level.picks) placed += cell.size();
    level.room1_seeds.assign(made.size(), 0);
    level.nopop_rooms.assign(made.size(), false);
    level.room_areas.assign(made.size(), {});
    level.room_floors.assign(made.size(), {});
    for (const auto& room : built)
        if (room.seed) {
            level.room_floors[std::size_t(room.seed - made.data())] = floors_of(room);
            level.room1_seeds[std::size_t(room.seed - made.data())] = room.room1_seed;
            level.room_areas[std::size_t(room.seed - made.data())] = areas_of(room);
            const auto preset = room.seed->kind == 2 ? assets.data.presets.find(room.seed->def) : assets.data.presets.end();
            level.nopop_rooms[std::size_t(room.seed - made.data())] = !room.warps.empty() || (preset != assets.data.presets.end() && !preset->second.populate);
        }
    for (const auto& room : built)                      // a town's spawn tiles (find_spawn_spots' rules)
        for (const auto& spawn : room.spawns) {
            const std::pair spot{ (float(spawn.x) * 5 + 3 + 0.5f) / 5, (float(spawn.y) * 5 + 3 + 0.5f) / 5 };
            if (spawn.index <= 4 && level.start.first < 0) level.start = spot;
            if (spawn.index == 11 && level.portal_spot.first < 0) level.portal_spot = spot;
            if (spawn.index < 12 && level.spawn_at[std::size_t(spawn.index)].first < 0) level.spawn_at[std::size_t(spawn.index)] = spot;
        }
    // FUN_0066ac40 with no tile of the start's group (0..4) counts none and
    // stops at the list's first tile: the Pandemonium Fortress starts at its
    // town-portal tile (style 33), its only one; Harrogath's town portals
    // (index 11, FUN_0056cf40) open at its start tile, its only one.
    for (const auto& room : built)
        for (const auto& spawn : room.spawns) {
            const std::pair spot{ (float(spawn.x) * 5 + 3 + 0.5f) / 5, (float(spawn.y) * 5 + 3 + 0.5f) / 5 };
            if (level.start.first < 0) level.start = spot;
            if (level.portal_spot.first < 0) level.portal_spot = spot;
        }
    for (const auto& room : built)
        for (const auto& unit : room.units) {
            level.units.push_back({ unit.type, unit.id, unit.mode, unit.x + room.x * 5, unit.y + room.y * 5, unit.flags, unit.path, unit.actions });
            level.unit_rooms.push_back(room.seed ? int(room.seed - made.data()) : -1);
        }
    // Warps: the slot's Levels.txt Vis / Warp, LvlWarp's ExitWalk, and the
    // tile unit's spot (FUN_0066e1c0: the slot's LvlWarp Offset).
    const auto slots = d2d::drlg::warp_slots(assets, level.id);
    // 0x800000: a preset room its LvlPrest row doesn't populate (LAB_006666ec),
    // a room with a warp tile, lit or not (FUN_0066e360).
    level.room_flags.assign(made.size(), 0);
    for (std::size_t i = 0; i < made.size(); ++i)
        if (const auto preset = assets.data.presets.find(made[i].def); made[i].kind == 2 && preset != assets.data.presets.end() && !preset->second.populate)
            level.room_flags[i] |= 0x800000;
    // A preset with LvlPrest Pops: its roof-pop zones (FUN_00667970 -> FUN_00666e00, once a preset), each of its
    // rooms pointing at them (room +0x20 -> +8, the preset's zone arrays).
    level.pop_presets.clear();
    level.room_pops.assign(made.size(), -1);
    std::map<std::tuple<int, int, int, int>, int> pop_index;           // (def, file, preset x, preset y)
    for (std::size_t i = 0; i < made.size(); ++i) {
        const auto& room = made[i];
        if (room.kind != 2) continue;
        const auto preset = assets.data.presets.find(room.def);
        if (preset == assets.data.presets.end() || !preset->second.pops || room.file < 0 || room.file >= 6) continue;
        const auto* map = preset->second.maps[std::size_t(room.file)];
        if (!map) continue;
        const auto [slot, added] = pop_index.try_emplace({ room.def, room.file, room.preset_x, room.preset_y }, int(level.pop_presets.size()));
        if (added) level.pop_presets.push_back({ preset->second.pop_pad, d2d::drlg::pop_zones(*map, room.preset_x, room.preset_y) });
        level.room_pops[i] = slot->second;
    }
    for (const auto& room : built) {
        if (room.seed) level.room_flags[std::size_t(room.seed - made.data())] |= (room.warps.empty() ? 0 : 0x800000) | room.vis;
        level.starts.insert(level.starts.end(), room.starts.begin(), room.starts.end());
    }
    // A warp wall alone (the Forgotten Tower's stairs: unflagged words,
    // FUN_0066e260) leaves its unit; its slot is the wall's style
    // (BuiltRoom::wall_warps), one warp a slot.
    // Each with the room that made its unit (made order, -1 none), whose warp record its tiles are on.
    std::vector<std::pair<d2d::drlg::BuiltRoom::Warp, int>> found;
    const auto room_index = [&](const d2d::drlg::BuiltRoom& room) { return room.seed ? int(room.seed - made.data()) : -1; };
    for (const auto& room : built)
        for (const auto& warp : room.warps) found.emplace_back(warp, room_index(room));
    for (const auto& room : built)
        for (const auto& wall : room.wall_warps)
            if (!std::ranges::any_of(found, [&](const auto& entry) { return entry.first.slot == wall.slot; })) found.emplace_back(wall, room_index(room));
    if (const auto row = d2d::drlg::level_row(assets.levels, level.id))
        for (const auto& [warp, warp_room] : found) {
            if (warp.slot < 0 || warp.slot > 7) continue;
            const int destination = d2d::drlg::to_int(assets.levels.get(*row, "Vis" + std::to_string(warp.slot)));
            const int wid = d2d::drlg::to_int(assets.levels.get(*row, "Warp" + std::to_string(warp.slot)), -1);
            if (destination <= 0 || wid < 0) continue;
            // Select and ExitWalk are the room's warp record's row (+0x10, the client's click test FUN_00463ee0
            // through FUN_00619620 -> FUN_0066af80). FUN_0066be10 makes the record with the id's first row, but
            // laying the warp wall (FUN_0066e260 at 0x66e2e7, FUN_0066e360 at 0x66e3c0) calls FUN_0066e160, which
            // swaps a non-'b' row for the wall's own: 'r' for orientation 11, else 'l' (0x66e19c), the first of the
            // id that is 'b' or that one (FUN_0061f310). Act 5's ice caves have an 'l' and an 'r' row an id.
            const std::string_view want = warp.right ? "r" : "l";
            float exit_x = 0, exit_y = 0;
            std::array<int, 4> select{};
            for (std::size_t k = 0; k < assets.lvl_warp.size(); ++k)
                if (const auto direction = assets.lvl_warp.get(k, "Direction");
                    d2d::drlg::to_int(assets.lvl_warp.get(k, "Id"), -1) == wid && (direction == "b" || direction == want)) {
                    exit_x = float(d2d::drlg::to_int(assets.lvl_warp.get(k, "ExitWalkX"))) / 5;
                    exit_y = float(d2d::drlg::to_int(assets.lvl_warp.get(k, "ExitWalkY"))) / 5;
                    for (std::size_t edge = 0; const char* column : { "SelectX", "SelectY", "SelectDX", "SelectDY" }) select[edge++] = d2d::drlg::to_int(assets.lvl_warp.get(k, column));
                    break;
                }
            // The tile unit's spot: a right wall's (orientation 11) takes the 'r' row's Offset (FUN_0066e1c0 ->
            // FUN_0066af50('r')).
            const auto& slot = slots[std::size_t(warp.slot)];
            const int off_x = warp.right ? slot.right_x : slot.off_x, off_y = warp.right ? slot.right_y : slot.off_y;
            int pair = 0;
            for (int k = 0; k < warp.slot; ++k) pair += d2d::drlg::to_int(assets.levels.get(*row, "Vis" + std::to_string(k))) == destination;
            level.warps.push_back({ float(warp.x), float(warp.y), destination, exit_x, exit_y,
                                    (float(warp.x * 5 + off_x) + 0.5f) / 5, (float(warp.y * 5 + off_y) + 0.5f) / 5, warp.slot, pair, select, warp_room, wid, slot.lit });
        }
    // 0x800000 also: a room whose warp leads into a town, the town's room on
    // its near list (FUN_0066bd50, FUN_006426a0) — the Sewers' ways up.
    for (const auto& warp : level.warps)
        if (d2d::rules::level_ids::is_town(warp.destination))
            for (std::size_t i = 0; i < made.size(); ++i)
                if (warp.x >= float(made[i].x) && warp.x < float(made[i].x + made[i].width) && warp.y >= float(made[i].y) && warp.y < float(made[i].y + made[i].height))
                    level.room_flags[i] |= 0x800000;
    finish_level(level);
    // relevel's first lay (lay_up): what a room not up keeps.
    auto lay = std::make_shared<LevelLay>();
    lay->owner = &level;
    lay->picks = level.picks;
    lay->walk = level.tile_walk;
    lay->room_tiles = level.room_tiles;
    lay->room1_seeds = level.room1_seeds;
    lay->room_floors = level.room_floors;
    lay->room_areas = level.room_areas;
    lay->units.assign(made.size(), {});
    for (const auto& room : built)
        if (room.seed)
            for (const auto& unit : room.units)
                lay->units[std::size_t(room.seed - made.data())].push_back({ unit.type, unit.id, unit.mode, unit.x + room.x * 5, unit.y + room.y * 5, unit.flags, unit.path, unit.actions });
    level.lay = std::move(lay);
    return placed;
}

namespace {

// FUN_00667970's first step: 0x10 << n for each Vis slot n with a level and
// Warp -1 (the act's links added, FUN_0066c040 / FUN_0066af30), OR'd into
// every cell of the preset, so every room FUN_00667ed0 makes of it carries
// the level's walk-across slots in its +0x28.
std::uint32_t walk_slot_flags(const d2d::drlg::OutdoorAssets& assets, const GameData& game_data, int id) {
    const auto [vis, warp] = d2d::drlg::level_vis(assets.levels, game_data.layouts.layout_of(id), id);
    std::uint32_t flags = 0;
    for (std::size_t slot = 0; slot < 8; ++slot)
        if (vis[slot] != 0 && warp[slot] == -1) flags |= 0x10u << slot;
    return flags;
}

}  // namespace

// An outdoor level of the act (the Blood Moor): drlg generate_outdoor
// where the act's layout put it, on its level seed.
bool build_outdoor(const GameData& game_data, d2d::mpq::Stack& mpqs, d2d::drlg::OutdoorAssets& assets, Level& level) {
    const auto outdoor_level = d2d::rules::level_ids::act_of(level.id) == 2 ? d2d::drlg::act3_outdoor_level(assets.levels, game_data.layouts.act3_layout, level.id)
                                                                            : d2d::drlg::outdoor_level(assets.levels, game_data.layouts.layout_of(level.id), level.id);
    if (outdoor_level.rect.width == 0) { d2d::log::warn("{}: the layout didn't place it", level.name); return false; }
    const auto dt1s = load_level_dt1s(game_data, level, mpqs, assets);
    assets.data.dt1s = &dt1s.heads;                          // stamps pick their shadows as they go (game.exe's rolls)
    auto outdoor = d2d::drlg::generate_outdoor(assets.data, outdoor_level, d2d::drlg::level_seed(game_data.map_seed, level.id));
    assets.data.dt1s = nullptr;
    auto notes = outdoor.notes;
    level.ds1 = std::move(outdoor.tiles);
    level.world_x = outdoor_level.rect.x;
    level.world_y = outdoor_level.rect.y;
    const auto placed = set_level_tiles(level, assets, dt1s, outdoor.rooms, outdoor.plain, notes);
    for (std::size_t i = 0; i < outdoor.rooms.size(); ++i) {        // a plain room's cell +0x18 (FUN_0067d540): 0x30000 (waypoint), slot bits (contacts); +0x2c 0x80 (a path) is road_rooms
        const auto& room = outdoor.rooms[i];
        const auto cell = std::size_t(room.y / 8) * std::size_t(outdoor.cells_wide) + std::size_t(room.x / 8);
        if (room.kind == 1 && cell < outdoor.g18.size()) level.room_flags[i] |= outdoor.g18[cell] & 0x30ff0;
    }
    // A preset room: the walk slots, and its preset's top-left cell's +0x18
    // value (FUN_006750f0 hands it to FUN_00667ed0) slot bits (contacts).
    const auto walks = walk_slot_flags(assets, game_data, level.id);
    for (std::size_t i = 0; i < outdoor.rooms.size(); ++i) {
        const auto& room = outdoor.rooms[i];
        if (room.kind != 2) continue;
        const auto cell = std::size_t(room.preset_y / 8) * std::size_t(outdoor.cells_wide) + std::size_t(room.preset_x / 8);
        level.room_flags[i] |= walks | (cell < outdoor.g18.size() ? outdoor.g18[cell] & 0xff0 : 0);
    }
    for (const auto& room : outdoor.rooms)
        level.road_rooms.push_back(room.kind == 1 && (outdoor.g2c[std::size_t(room.y / 8 * outdoor.cells_wide + room.x / 8)] & 0x80));
    level.rooms = std::move(outdoor.rooms);
    for (const auto& note : notes) d2d::log::info("  not implemented: {}", note);
    d2d::log::info("  {}: {}x{} tiles at ({}, {}), {} roads, {} tilesets, {} picked tiles, {} warp tiles, map seed {}", level.name,
                   level.ds1.width(), level.ds1.height(), level.world_x, level.world_y, outdoor.roads.size(), level.dt1s.size(), placed,
                   level.warps.size(), game_data.map_seed);
    return true;
}

// A maze or preset level (the caves): drlg generate_maze / generate_preset from its level seed,
// its preset rooms' tiles picked as game.exe picks them. It sits apart
// from the act's outdoor levels; its warps lead out.
bool build_maze(const GameData& game_data, d2d::mpq::Stack& mpqs, d2d::drlg::OutdoorAssets& assets, Level& level, std::size_t row) {
    d2d::drlg::MazeDef maze;
    // FUN_0061f490: the level's first LvlMaze row, which FUN_00673b10 keeps at level +0x14.
    for (std::size_t maze_row = 0; maze_row < assets.lvl_maze.size(); ++maze_row)
        if (d2d::drlg::to_int(assets.lvl_maze.get(maze_row, "Level"), -1) == level.id) {
            for (std::size_t k = 0; k < 3; ++k) maze.rooms[k] = d2d::drlg::to_int(assets.lvl_maze.get(maze_row, std::array{ "Rooms", "Rooms(N)", "Rooms(H)" }[k]));
            maze.width = d2d::drlg::to_int(assets.lvl_maze.get(maze_row, "SizeX"));
            maze.height = d2d::drlg::to_int(assets.lvl_maze.get(maze_row, "SizeY"));
            maze.merge = d2d::drlg::to_int(assets.lvl_maze.get(maze_row, "Merge"));
        }
    maze.type = d2d::drlg::to_int(assets.levels.get(row, "LevelType"));
    { auto act = d2d::drlg::act_seed(game_data.map_seed); const auto tombs = d2d::drlg::roll_act2_tombs(act); maze.boss_tomb = tombs.boss; maze.staff_tomb = tombs.staff; }
    const bool preset_level = d2d::drlg::to_int(assets.levels.get(row, "DrlgType")) == 2;
    if (maze.width == 0 && !preset_level) { d2d::log::warn("{}: no LvlMaze row", level.name); return false; }
    std::vector<std::string> notes;
    const auto [size_x, size_y] = d2d::drlg::level_size(assets.levels, row, game_data.difficulty);
    const auto seed = d2d::drlg::level_seed(game_data.map_seed, level.id);
    int court_file = level.id == d2d::rules::level_ids::kOuterCloister || level.id == d2d::rules::level_ids::kBarracks ? d2d::drlg::courtyard_file(game_data.layouts.act1_layout, d2d::drlg::act_seed(game_data.map_seed)) : -1;
    if (level.id == d2d::rules::level_ids::kLutGholein) court_file = d2d::drlg::lut_gholein_file(game_data.layouts.act2_layout);   // LutW / LutN by the Rocky Waste's side
    const auto [origin_x, origin_y] = d2d::drlg::level_origin(assets.levels, row);
    std::array<int, 4> rect{ origin_x, origin_y, size_x, size_y };
    if (const auto court = d2d::drlg::level_row(assets.levels, d2d::rules::level_ids::kOuterCloister); level.id == d2d::rules::level_ids::kBarracks && court) {   // the Barracks sits beside the Outer Cloister
        auto court_seed = d2d::drlg::level_seed(game_data.map_seed, 27);
        court_file = d2d::drlg::preset_file(assets.data, 27, court_seed, court_file);
        const auto [court_x, court_y] = d2d::drlg::level_origin(assets.levels, *court);
        const auto [court_w, court_h] = d2d::drlg::level_size(assets.levels, *court, game_data.difficulty);
        rect = { court_x, court_y, court_w, court_h };
    }
    if (level.id == d2d::rules::level_ids::kRiverOfFlame)   // FUN_00673320 hangs it under the Chaos Sanctuary
        for (const auto& placement : game_data.layouts.act4_layout)
            if (placement.level == d2d::rules::level_ids::kChaosSanctuary) rect = { placement.x, placement.y, placement.width, placement.height };
    auto made = preset_level ? d2d::drlg::generate_preset(assets.data, level.id, size_x, size_y, seed, notes, court_file)
                             : d2d::drlg::generate_maze(assets.data, maze, level.id, size_x, size_y, seed, game_data.difficulty, notes, court_file, &rect);
    int width = 0, height = 0;
    for (const auto& room : made) { width = std::max(width, room.x + room.width); height = std::max(height, room.y + room.height); }
    level.ds1 = d2d::ds1::Map(width, height, 4, 2);
    level.world_x = rect[0];
    level.world_y = rect[1];
    const auto dt1s = load_level_dt1s(game_data, level, mpqs, assets);
    const auto placed = set_level_tiles(level, assets, dt1s, made, {}, notes);
    const auto walks = walk_slot_flags(assets, game_data, level.id);     // every room is a preset's (FUN_00667970)
    for (auto& flags : level.room_flags) flags |= walks;
    level.rooms = std::move(made);
    for (const auto& note : notes) d2d::log::info("  not implemented: {}", note);
    d2d::log::info("  {}: {}x{} tiles, {} rooms, {} tilesets, {} picked tiles, {} warp tiles", level.name, width, height,
                   level.rooms.size(), level.dt1s.size(), placed, level.warps.size());
    return true;
}

// Level `id` built from the map seed: its tiles and walk grid, warps, the
// objects and NPCs its DS1s place, its sound, automap layer and monster
// columns. On the builder thread; reads GameData's tables only.
std::optional<std::vector<d2d::drlg::Outdoor::RoomSeed>> camp_room_seeds(const GameData& game_data) {
    if (!game_data.builder || !game_data.builder->act1) return std::vector<d2d::drlg::Outdoor::RoomSeed>{};
    std::unique_lock lock(game_data.builder->mutex, std::try_to_lock);
    if (!lock.owns_lock()) return std::nullopt;
    const auto& assets = *game_data.builder->act1;
    const auto row = d2d::drlg::level_row(assets.levels, d2d::rules::level_ids::kRogueEncampment);
    if (!row) return std::vector<d2d::drlg::Outdoor::RoomSeed>{};
    std::vector<std::string> notes;
    const auto [width, height] = d2d::drlg::level_size(assets.levels, *row, game_data.difficulty);
    return d2d::drlg::generate_preset(assets.data, d2d::rules::level_ids::kRogueEncampment, width, height, d2d::drlg::level_seed(game_data.map_seed, d2d::rules::level_ids::kRogueEncampment), notes);
}

// The camp's DRLG rooms (preset_generated): the room seeds its tile picks roll on.
static std::vector<d2d::drlg::Outdoor::RoomSeed> camp_generated(const GameData& game_data, const d2d::drlg::OutdoorAssets& assets) {
    return preset_generated(game_data, assets, d2d::rules::level_ids::kRogueEncampment);
}

// The camp's rooms' room1 seeds (preset_room1_seeds) under the builder's lock, which holds Act 1's tables.
std::optional<std::vector<std::uint32_t>> camp_room1_seeds(const GameData& game_data, const std::vector<std::size_t>& came_up) {
    if (!game_data.builder || !game_data.builder->act1) return std::vector<std::uint32_t>{};
    std::unique_lock lock(game_data.builder->mutex, std::try_to_lock);
    if (!lock.owns_lock()) return std::nullopt;
    const auto& assets = *game_data.builder->act1;
    return preset_room1_seeds(game_data, game_data.town, assets, camp_generated(game_data, assets), came_up);
}

// The camp's tiles as game.exe's rooms pick them: each cell's tile is the rarity pick on its DRLG room's seed
// (FUN_0066d820 through level_room_tiles, rooms up in `came_up` order, the rest in list order), where load_town's first match
// in the DT1s stood.
// The picks, their collision and patches come out as for a generated level (lay_tiles), then finish_level
// lays the walk grid on them. The camp's DT1s are load_town's, its list the preset's by Dt1Mask (kept when the
// two lists differ, a missing file: the first match stays).
// Laid in a given order, the tiles are game.exe's with its rooms up in that order (tools/emu camp_tiles_order.py).
// At load the rooms are laid in list order; game.exe lays each camp room as it comes up (FUN_0061b190), so a
// shared edge's re-pick rolls on whichever room came up later: relevel lays the camp again in Spawning order from
// what this keeps (its rooms, DT1s and assets), as keep_camp_seeds takes the room1 seeds in that order.
void lay_camp_picks(GameData& game_data, const d2d::drlg::OutdoorAssets& assets, const std::vector<std::size_t>& came_up) {
    auto& town = game_data.town;
    const auto heads = game_data.layouts.prest_automap_dt1s.find(town.id);
    if (town.ds1.width() == 0 || heads == game_data.layouts.prest_automap_dt1s.end()) return;
    auto made = preset_made(game_data, town, assets);
    if (made.empty()) return;
    seed_made(made, camp_generated(game_data, assets));
    const auto preset = assets.data.presets.find(made.front().def);
    if (preset == assets.data.presets.end()) return;
    const auto list = d2d::drlg::room_dt1_list(preset->second.dt1_mask, heads->second);
    if (list.size() != town.dt1s.size()) return;
    LevelDt1s dt1s{ heads->second, {} };
    for (std::size_t index = 0; index < list.size(); ++index) dt1s.archive[list[index]] = town.dt1s[index].get();
    town.assets = &assets;                                // lay_tiles reads these three, relevel again later
    town.tile_dt1s = std::move(dt1s);
    town.preset_split = std::move(made);
    const std::size_t count = town.preset_split.size();
    std::vector<std::size_t> order;                       // list indices: the list is newest first
    std::vector<bool> taken(count);
    for (const auto room : came_up) if (room < count && !taken[count - 1 - room]) { order.push_back(count - 1 - room); taken[count - 1 - room] = true; }
    if (!order.empty()) for (std::size_t i = 0; i < count; ++i) if (!taken[i]) order.push_back(i);
    std::vector<std::string> notes;
    const auto built = lay_tiles(town, town.preset_split, order, notes);
    // FUN_00667ed0 -> FUN_00667970: a preset level's split rooms retain the
    // level's Vis/Warp table, its walk-across slots and the warp-wall slots
    // found in each room; FUN_0066c220 reads both tables for the near list.
    std::tie(town.vis, town.vis_warp) = d2d::drlg::level_vis(assets.levels, game_data.layouts.layout_of(town.id), town.id);
    town.room_flags.assign(count, walk_slot_flags(assets, game_data, town.id));
    for (const auto& room : built)
        if (room.seed) town.room_flags[std::size_t(room.seed - town.preset_split.data())] |= room.vis;
    town.room_tiles.clear();
    town.drawn.clear();
    town.drawn_laid.clear();
    town.laid = std::move(order);
    town.laid_up = 0;
    finish_level(town);
}

// Level `id` built from its DS1s or its DRLG: rooms, tiles, preset units,
// the level's sounds and light, Lut Gholein's palace NPCs.
std::unique_ptr<Level> build_level(const GameData& game_data, GameData::LevelBuilder& builder, int id) {
    const auto start_ms = d2d::log::ms();
    std::lock_guard lock(builder.mutex);
    if (!builder.mpqs) builder.mpqs = game_data.mpqs.reopen();
    auto& assets = *builder.act1;
    const auto row = d2d::drlg::level_row(assets.levels, id);
    if (!row) return nullptr;
    auto level = std::make_unique<Level>();
    level->id = id;
    level->type = d2d::drlg::to_int(assets.levels.get(*row, "LevelType"));
    level->name = std::string(assets.levels.get(*row, "LevelName"));
    // Its palette is its Pal's (Levels.bin +2: the loader's field table at 0x61c587), not its act's (+3):
    // on a level change the client compares the two levels' Pal (0x465622) and loads palette\act{Pal+1}
    // (FUN_004fb480). Abaddon, the Pit of Acheron and the Infernal Pit (125-127) have Act 4's (Pal 3).
    level->pal = d2d::drlg::to_int(assets.levels.get(*row, "Pal"));
    // A preset the layout places (the Monastery Gate, DrlgType 2) builds as a preset: its rooms (64x18: an 8x2 row) are the DS1's.
    const bool outdoor = d2d::drlg::to_int(assets.levels.get(*row, "DrlgType")) == 3 &&
                         std::ranges::any_of(game_data.layouts.layout_of(id), [&](const auto& placement) { return placement.level == id; });
    if (!(outdoor ? build_outdoor(game_data, *builder.mpqs, assets, *level) : build_maze(game_data, *builder.mpqs, assets, *level, *row))) return nullptr;
    auto num = [](std::string_view text) { return std::atoi(std::string(text).c_str()); };
    for (std::size_t row_index = 0; row_index < builder.levels.size(); ++row_index) {
        if (num(builder.levels.get(row_index, "Id")) != id) continue;
        auto text = [&](const std::string& column) { return builder.levels.get(row_index, column); };
        level->layer = num(text("Layer"));   // the LevelDefs row's +8 (FUN_0061e470), as the automap reads it
        level->light = level_light(text("Intensity"), text("Red"), text("Green"), text("Blue"));
        level->light_colour = colour_cells(text);
        level->rain = text("Rain") == "1";   // 0x61dba0
        level->mud = text("Mud") == "1";   // 0x61dc20
        level->floor_filter = text("FloorFilter") == "1";
        level->teleport = d2d::drlg::to_int(text("Teleport"), 1);
        level->critters = level_critters(game_data.monsters, text);
        for (std::size_t env_row = 0; env_row < builder.sound_env.size(); ++env_row)
            if (builder.sound_env.get(env_row, "Index") == text("SoundEnv")) {
                level->song = num(builder.sound_env.get(env_row, "Song"));
                level->material = num(builder.sound_env.get(env_row, "Material 1"));
                level->ambience = num(builder.sound_env.get(env_row, "Day Ambience"));
                level->night_ambience = num(builder.sound_env.get(env_row, "Night Ambience"));
                level->day_event = num(builder.sound_env.get(env_row, "Day Event"));
                level->night_event = num(builder.sound_env.get(env_row, "Night Event"));
                level->event_delay = num(builder.sound_env.get(env_row, "Event Delay"));
            }
    }
    if (std::size_t(id) < game_data.level_mon.size()) level->mon = game_data.level_mon[std::size_t(id)];
    // Its preset units (Level::units) come as their rooms populate
    // (populate: objects, and monsters MonStats marks as NPCs, Flavie by the
    // Blood Moor's way in); the rooms' flags now.
    place_objects(game_data, builder, *level);
    // Tristram Cain (monster 0x92): the Gibbet's opening makes him at its
    // x + 3, y + 3 (FUN_00593290); here from the start, hidden till then
    // (World::cain_walk).
    if (const auto gibbet = std::ranges::find_if(level->units, [](const auto& unit) { return unit.type == d2d::rules::unit_type::kObject && unit.id == d2d::rules::object_ids::kGibbet; });
        id == d2d::rules::CainQuest::kTristram && gibbet != level->units.end() && d2d::rules::monster_ids::kCain < int(game_data.mon_bin.size())) {
        auto npc = game_data.mon_npc[game_data.mon_bin[std::size_t(d2d::rules::monster_ids::kCain)]];
        npc.x = (float(gibbet->x) + 0.5f) / 5 + 0.6f;
        npc.y = (float(gibbet->y) + 0.5f) / 5 + 0.6f;
        npc.quest = d2d::rules::CainQuest::kQuest;   // out of the walk grid
        level->npcs.push_back(std::move(npc));
    }
    // Lut Gholein's palace (rules::palace_spots, a2q4.cpp): Jerhyn by object
    // 121, Jerhyn in the palace and the gate guard by object 122, each here
    // at its asked spot (Jerhyn's FUN_00545340 spot round it: size 2 by object
    // 121, size 3 in the palace, mask 0x100, 100 rings) and shown by the World
    // as the quests stand (World::show_palace). Their makes, as the room comes
    // up and the quest allows, are the objects' inits (objgroups.cpp
    // palace_init): the spot tried on the room's seed with the units there,
    // the unit's draws on the game seed.
    for (const auto& unit : level->units) {
        if (id != d2d::rules::level_ids::kLutGholein || unit.type != d2d::rules::unit_type::kObject || (unit.id != 121 && unit.id != 122)) continue;
        auto add = [&](int hc_idx, int at_x, int at_y, int palace, int size) {
            if (std::size_t(hc_idx) >= game_data.mon_bin.size()) return;
            auto npc = game_data.mon_npc[game_data.mon_bin[std::size_t(hc_idx)]];
            if (npc.code.empty()) return;
            if (size > 0)
                if (const auto spot = level->free_area(at_x, at_y, size, 0x100, 100)) std::tie(at_x, at_y) = *spot;
            npc.x = (float(at_x) + 0.5f) / 5;
            npc.y = (float(at_y) + 0.5f) / 5;
            npc.palace = palace;
            level->npcs.push_back(std::move(npc));
        };
        if (unit.id == 121) add(d2d::rules::monster_ids::kJerhyn, unit.x, unit.y, 1, 2);
        else {
            add(d2d::rules::monster_ids::kJerhyn, unit.x - 10, unit.y - 3, 2, 3);
            add(d2d::rules::monster_ids::kJerhyn, unit.x + 15, unit.y - 3, 3, 3);
            add(d2d::rules::monster_ids::kPalaceGuard, unit.x + 1, unit.y, 4, 0);
        }
    }
    level->npc_base = level->npcs.size();
    stamp_footprints(*level);

    d2d::log::info("  {} built ({} ms)", level->name, d2d::log::ms() - start_ms);
    return level;
}

// The levels `id` walks into, no warp between (Levels.txt Vis with Warp -1:
// the Outer Cloister's gate to the Barracks, the Inner Cloister's to the Cathedral).
std::vector<int> walk_links(const GameData& game_data, int id) {
    std::vector<int> out;
    if (!game_data.builder) return out;
    const auto& levels = game_data.builder->levels;
    if (const auto row = d2d::drlg::level_row(levels, id))
        for (int i = 0; i < 8; ++i) {
            const int vis = d2d::drlg::to_int(levels.get(*row, "Vis" + std::to_string(i)));
            if (vis > 0 && d2d::drlg::to_int(levels.get(*row, "Warp" + std::to_string(i))) == -1) out.push_back(vis);
        }
    return out;
}

// A client unit's first seed (FUN_00465fd0 via FUN_00466730, 0x46606a..0x466093): {1, 666}, then, with
// a room at its spot, that room's seed (+0x6c / +0x70) stepped once (FUN_00650e40) and its low word
// as {low, 666}. `room` is a Level::rooms index, -1 none.

// The client builds its rooms with the same DRLG code as the server, so each client room seed
// starts at that room's room1 seed (taken so, not compared on a client). The unit order is the
// level's object order, not the client's packet order.
d2d::rules::Rng client_unit_seed(const Level& level, int room) {
    if (room < 0 || std::size_t(room) >= level.rooms.size()) return d2d::rules::Rng{ 1 };
    const auto start_of = [&](std::size_t index) { return index < level.room1_seeds.size() ? level.room1_seeds[index] : level.rooms[index].seed; };
    if (level.client_rooms.size() != level.rooms.size()) {
        level.client_rooms.clear();
        level.client_room_starts.clear();
        for (std::size_t index = 0; index < level.rooms.size(); ++index) {
            level.client_rooms.emplace_back(start_of(index));
            level.client_room_starts.push_back(start_of(index));
        }
    }
    const auto index = std::size_t(room);
    if (level.client_room_starts[index] != start_of(index)) {   // relevel laid it anew: a new room1, a new stream
        level.client_rooms[index] = d2d::rules::Rng{ start_of(index) };
        level.client_room_starts[index] = start_of(index);
    }
    return d2d::rules::Rng{ level.client_rooms[index].next() };
}

// Each object of the level without one its client seed (its room, else the room at its spot), in the
// level's object order: as the level is built, then as each room's objects are made. A level with no
// room list (a camp) leaves them be: object_frame_delta seeds each from its spot.
void seed_client_units(Level& level) {
    // A camp keeps no room list (its rooms are the DS1's, no room1 seed d2d knows): its objects keep
    // their spot as the seed (object_frame_delta), not one {1, 666} for all.
    if (level.rooms.empty()) return;
    for (auto& npc : level.npcs) {
        if (npc.root != "objects" || npc.client_seeded) continue;
        npc.client_seed = client_unit_seed(level, npc.room >= 0 ? npc.room : room_of(level, npc.x, npc.y));
        npc.client_seeded = true;
    }
}

// A finished build into GameData::levels (nullptr: tried, not built); an act
// level is linked with the act levels already there, both ways, and with the
// levels it walks into.
void install_level(const GameData& game_data, int id, std::unique_ptr<Level> level) {
    auto in_act = [&](int level_id) { return std::ranges::contains(game_data.layouts.layout_of(id), level_id, &d2d::drlg::Placed::level); };
    if (level) {
        const auto walks = walk_links(game_data, id);
        auto linked = [&](int level_id) { return (in_act(id) && in_act(level_id)) || std::ranges::contains(walks, level_id); };
        std::vector<const Level*> others;
        if (game_data.town.ds1.width() > 0 && linked(game_data.town.id)) others.push_back(&game_data.town);
        for (const auto& [level_id, built] : game_data.levels) if (built && linked(level_id)) others.push_back(built.get());
        for (const Level* other_level : others) {
            level->nearby.push_back({ other_level, other_level->world_x - level->world_x, other_level->world_y - level->world_y });
            other_level->nearby.push_back({ level.get(), level->world_x - other_level->world_x, level->world_y - other_level->world_y });
        }
    }
    if (level) seed_client_units(*level);
    if (level && level->assets) std::tie(level->vis, level->vis_warp) = d2d::drlg::level_vis(level->assets->levels, game_data.layouts.layout_of(id), id);
    game_data.levels[id] = std::move(level);
}

std::unique_ptr<Level> finish_job(std::future<std::unique_ptr<Level>>& job, int id) {
    try { return job.get(); }
    catch (const std::exception& error) { d2d::log::warn("level {}: {}", id, error.what()); return nullptr; }
}

void GameData::want_level(int id) const {
    if (!builder || !builder->act1 || id == town.id || levels.contains(id) || builder->jobs.contains(id)
        || !std::ranges::contains(kBuiltLevels, id)) return;
    builder->jobs.emplace(id, std::async(std::launch::async, [this, id] { return build_level(*this, *builder, id); }));
}

void GameData::poll_levels() const {
    if (!builder) return;
    for (auto job = builder->jobs.begin(); job != builder->jobs.end();)
        if (wait_for_level_builds.load() || job->second.wait_for(std::chrono::seconds(0)) == std::future_status::ready) {
            install_level(*this, job->first, finish_job(job->second, job->first));
            job = builder->jobs.erase(job);
        } else ++job;
}

// FUN_00642bb0: the act's level with that id, made (FUN_00642ae0) when there is none.
const Level* GameData::level(int id) const {
    if (id == town.id) return &town;
    if (const auto found = levels.find(id); found != levels.end()) return found->second.get();
    want_level(id);
    const auto job = builder ? builder->jobs.find(id) : decltype(builder->jobs.end()){};
    if (!builder || job == builder->jobs.end()) return nullptr;
    auto level = finish_job(job->second, id);                    // built now, or waited for
    builder->jobs.erase(job);
    install_level(*this, id, std::move(level));
    return levels[id].get();
}

// The levels a player on `l` may reach next: the act's levels touching
// it, and where its warps lead.
void want_nearby(const GameData& game_data, const Level& level) {
    const auto& layout = game_data.layouts.layout_of(level.id);
    const auto placement = std::ranges::find(layout, level.id, &d2d::drlg::Placed::level);
    if (placement != layout.end())
        for (const auto& other_placement : layout)
            if (other_placement.level != level.id && other_placement.x <= placement->x + placement->width && placement->x <= other_placement.x + other_placement.width && other_placement.y <= placement->y + placement->height && placement->y <= other_placement.y + other_placement.height)
                game_data.want_level(other_placement.level);
    for (const auto& warp : level.warps) game_data.want_level(warp.destination);
    for (const int walk : walk_links(game_data, level.id)) game_data.want_level(walk);
}


// A table's 16-bit units as d2d's UTF-8 text (tbl's text_units.hpp): line
// breaks (two-line labels like "Fire\nResistance") and everything from 0x20
// up; the other control units dropped.
std::string u16_to_utf8(std::u16string_view text) {
    std::string out;
    out.reserve(text.size());
    for (const char16_t code_unit : text)
        if (code_unit >= 0x20 || code_unit == '\n') d2d::tbl::append_unit(out, code_unit);
    return out;
}

int direction16(float dx, float dy) {
    const auto& kFromSector = kDir16FromSector;
    const float screen_x = (dx - dy) * (kIsoW / 2), screen_y = (dx + dy) * (kIsoH / 2);
    const float angle = std::atan2(-screen_x, screen_y);                    // 0 = down, + = clockwise
    const int sector = int(std::lround(angle / (2 * 3.14159265f / 16)));
    return kFromSector[std::size_t((sector % 16 + 16) % 16)];
}

// A composite's direction for a 16-direction facing: 0..7 are the eight
// compass points, 8..15 the ones between; an 8-direction composite (town
// NPCs, mercs) takes the neighbouring point for those — clamping them
// made NPCs walk backwards. The neighbour clockwise, as game.exe's 64-step
// table rounds a unit's direction too (FUN_005ff760 -> FUN_00600c90, the
// same as missile_direction: test_game_rules).
std::uint8_t cof_direction(int dir16, int dirs) {
    constexpr int k16to8[16] = { 0, 1, 2, 3, 4, 5, 6, 7, 0, 5, 1, 6, 2, 7, 3, 4 };
    const int dir = dirs == 8 && dir16 >= 0 && dir16 < 16 ? k16to8[dir16] : dir16;
    return std::uint8_t(std::clamp(dir, 0, std::max(dirs - 1, 0)));
}

// A missile's frame in a sprite of `dirs` directions for its 64-step
// facing `dir64` (FUN_00600c90: the table at 0x6e45a0, [log2(dirs) + 1]
// [dir64]; fireball.dcc and firebolt.dcc have 16). The table rounds the
// 64 steps to the nearest of the sprite's own, clockwise from straight
// down, in D2's DCC order for that count (8: S SW W NW N NE E SE; 4 by
// angle; 2's row is all 0). Checked against it for every step and for 1,
// 2, 4, 8, 16 and 32 directions (tools/emu/missile_dirs.py table).
std::uint8_t missile_direction(int dir64, int dirs) {
    if (dirs <= 2) return 0;
    const int step = 64 / std::min(dirs, 64);
    const int sector = ((dir64 & 0x3f) + step / 2) / step % dirs;
    if (dirs == 32) return std::uint8_t(kDir32FromSector[std::size_t(sector)]);
    if (dirs == 16) return std::uint8_t(kDir16FromSector[std::size_t(sector)]);
    if (dirs == 8) return std::uint8_t(kDir16FromSector[std::size_t(sector * 2)]);
    return std::uint8_t(sector);
}

// Loading and building (gamedata.cpp).
// Translate a DS1-embedded tileset path (e.g.
// "\d2\data\global\tiles\act1\town\floor.dt1") into the MPQ path we can hand to Stack::try_read. The
// DS1 files store paths as they were on Blizzard's build box, with a
// leading "\d2\" prefix and forward slashes never — normalize both.
[[nodiscard]] std::string ds1_path_to_mpq(std::string_view path) {
    if (path.size() > 4 && (path.starts_with("\\d2\\") || path.starts_with("/d2/")))
        path.remove_prefix(4);
    else if (!path.empty() && (path[0] == '\\' || path[0] == '/'))
        path.remove_prefix(1);
    std::string out(path);
    for (auto& letter : out) if (letter == '/') letter = '\\';
    return out;
}

// Encode (style, sequence, type) into a single lookup key. Style + sequence
// are DS1-record bytes; type is the DT1 orientation code (0..16 per D2's
// tile-type table). 24 bits × 24 bits × 16 bits comfortably fits u64.
[[nodiscard]] std::uint64_t tile_key(int style, int seq, int type) {
    return (std::uint64_t(std::uint32_t(style)) << 40)
         | (std::uint64_t(std::uint32_t(seq  )) << 16)
         |  std::uint64_t(std::uint16_t(type ));
}

// The weapon class in a monster's COF name (FUN_0064f5b0, its monster case):
// death (DT) and dead (DD) are hth unless MonStats2 compositeDeath
// (FUN_004638a0 bit 0x10, the MonStats2 loader names it at 0x658197); other modes BaseW.
std::string_view cof_weapon_class(const Npc& npc, std::string_view mode) {
    if (npc.root == "monsters" && !npc.composite_death && (mode == "DT" || mode == "DD")) return "hth";   // 0x46f490
    return npc.base_w;
}

// FUN_0061ba30 (ECX room2), asked through FUN_0061a3f0: 0 while flag 0x400000 is set (FUN_0061bac0), or
// room2 +0x44 < 2; a town (FUN_006426a0) or the Arreat Summit (level +0x1d0 == 0x78) also 0 while any
// room of its level (level +0x10, next +0x24) has +0x44 < 2. (Its asserts on act +0x1b4 and
// FUN_00642a00, the server's own state, don't change the answer.)
bool room_may_go(int level_id, bool pinned, bool room_near, bool level_near) {
    if (pinned || room_near) return false;
    return !((d2d::rules::level_ids::is_town(level_id) || level_id == d2d::rules::level_ids::kArreatSummit) && level_near);
}

// One FUN_0061a790 age step as FUN_0052d240 uses it. `rooms_up` deliberately is
// not cleared: room2 keeps the populated bit while room1 is absent.
bool age_live_room(Spawning::LevelState& state, std::size_t room, bool held, bool may_free) {
    if (room >= state.live.size() || !state.live[room]) return false;
    if (state.idle_sweeps.size() != state.live.size()) state.idle_sweeps.resize(state.live.size());
    if (held) { state.idle_sweeps[room] = 0; return false; }
    if (state.idle_sweeps[room] < UINT8_MAX) ++state.idle_sweeps[room];
    if (state.idle_sweeps[room] <= 10 || !may_free) return false;
    state.live[room] = false;
    if (room < state.dying.size()) state.dying[room] = {};
    std::erase(state.order, room);
    std::erase(state.client_order, room);
    return true;
}

// A missile row's own elemental damage in 256ths (FUN_0064b100 /
// FUN_0064b1d0): (EMin + MinELev brackets) plus its EDmgSymPerCalc % of
// that (FUN_00483360), then << HitShift.
int missile_elem(const GameData& game_data, const GameData::MissileInfo& missile, const d2d::rules::CalcEnv& env, int skill_id, int lvl, bool max) {
    int damage = (max ? missile.emax : missile.emin) + d2d::rules::level_bonus(max ? missile.emax_lev : missile.emin_lev, lvl);
    if (const int bonus = missile.edmg_sym.empty() ? 0 : d2d::rules::eval_calc(game_data.skills, missile.edmg_sym, env, skill_id, lvl); bonus != 0)
        damage += int(std::int64_t(damage) * bonus / 100);
    return damage << (missile.hitshift & 31);
}

// Its physical part in 256ths (FUN_0064af20 / FUN_0064aff0): (MinDamage /
// MaxDamage, +0xb0 / +0xb4, + MinLevDam / MaxLevDam brackets) plus its
// DmgSymPerCalc (+0xe0) % of that, then << HitShift (+0x196).
int missile_phys(const GameData& game_data, const GameData::MissileInfo& missile, const d2d::rules::CalcEnv& env, int skill_id, int lvl, bool max) {
    int damage = (max ? missile.max : missile.min) + d2d::rules::level_bonus(max ? missile.max_lev : missile.min_lev, lvl);
    if (const int bonus = missile.dmg_sym.empty() ? 0 : d2d::rules::eval_calc(game_data.skills, missile.dmg_sym, env, skill_id, lvl); bonus != 0)
        damage += int(std::int64_t(damage) * bonus / 100);
    return damage << (missile.hitshift & 31);
}

// The rate object_frame_delta(npc, mode) would give, without drawing: the
// cached one while the unit is in that mode, else the roll its seed makes
// next. A timing query (object_op_ticks) uses it so asking about a mode the
// unit is not in neither changes the animation cache nor steps the seed.
int object_frame_delta_peek(const Npc& npc, std::size_t mode) {
    if (npc.sync) return npc.frame_delta[mode];
    if (npc.client_seeded && npc.client_mode == int(mode)) return npc.client_frame_delta;
    auto seed = npc.client_seeded ? npc.client_seed : d2d::rules::Rng{ std::uint32_t(npc.x * 5) << 16 | std::uint32_t(npc.y * 5) };
    const int delta = npc.frame_delta[mode];
    return std::clamp(seed(delta >> 3) + delta - (delta >> 4), 0, 0x7fff);
}

// The game's object seed: {the game seed's second step, 666}
// (FUN_00546c60, objrgn.cpp; the first step made the monster regions).
d2d::rules::Rng object_seed(std::uint32_t map_seed) {
    d2d::rules::Rng game{ map_seed };
    game.next();
    return d2d::rules::Rng{ game.next() };
}

std::uint32_t GameData::AnimTiming::ms_per_frame() const {
    return 40u * 256u / std::max<std::uint32_t>(speed ? speed : cof_speed, 1);
}

std::uint32_t GameData::AnimTiming::length_ms() const {
    return ms_per_frame() * std::max<std::uint32_t>(frames ? frames : cof_frames, 1);
}

std::uint32_t GameData::AnimTiming::action_ms() const {
    return action >= 0 ? ms_per_frame() * std::uint32_t(action) : length_ms() / 2;
}

bool GameData::shield_code(std::string_view code) const {
    const auto piece = item_pieces.find(std::string(code));
    return piece != item_pieces.end() && piece->second.type == "shie";
}

int GameData::overlay_row(std::string_view name) const {
    if (name.empty()) return -1;
    const auto found = overlays.find(std::string(name));
    if (found == overlays.end()) return -1;
    const auto row = std::ranges::find(overlay_rows, &found->second);
    return row == overlay_rows.end() ? -1 : int(row - overlay_rows.begin());
}

auto GameData::pet_type(std::string_view type) const -> const PetType* {
    const auto found = std::ranges::find(pet_types, type, &PetType::type);
    return found == pet_types.end() ? nullptr : &*found;
}

std::optional<std::u16string_view> lookup_string(const GameData& game_data, std::string_view key) {
    if (auto found = game_data.patch_strings.get(key)) return found;
    if (auto found = game_data.exp_strings.get(key))   return found;
    if (auto found = game_data.strings.get(key))       return found;
    return std::nullopt;
}

std::optional<std::u16string_view> lookup_string(const GameData& game_data, std::uint16_t id) {
    // Numeric IDs are banked, not layered (char-select's 0x58cb = 22731 is
    // expansionstring 2731 "EXPANSION CHARACTER", string.tbl 2731 "Bile"),
    // as FUN_00524a30 reads them: 20000 up expansionstring (0x2b46 with no
    // such table), 10000 up patchstring when it's there, else string.tbl
    // with the id itself (past its count: its 500th, Table::get).
    const auto shown = [](std::optional<std::u16string_view> found) { return found && !found->empty() ? found : std::nullopt; };
    if (id >= 20000) {
        if (!game_data.exp_strings.empty()) return shown(game_data.exp_strings.get(std::uint16_t(id - 20000)));
        id = 0x2b46;
    }
    if (id >= 10000 && game_data.patched) return shown(game_data.patch_strings.get(std::uint16_t(id - 10000)));
    return shown(game_data.strings.get(id));
}

std::string string_id(const GameData& game_data, std::uint16_t id) {
    const auto found = lookup_string(game_data, id);
    return found ? u16_to_utf8(*found) : std::string{};
}

int object_frame_delta(int delta, bool sync, d2d::rules::Rng seed) {
    if (sync) return delta;
    return std::clamp(seed(delta >> 3) + delta - (delta >> 4), 0, 0x7fff);
}

int object_frame_delta(const Npc& npc, std::size_t mode) {
    if (npc.sync) return npc.frame_delta[mode];
    if (!npc.client_seeded) {
        const auto spot = std::uint32_t(npc.x * 5) << 16 | std::uint32_t(npc.y * 5);   // subtiles: never moves
        npc.client_seed = d2d::rules::Rng{ spot };
        npc.client_seeded = true;
    }
    if (npc.client_mode != int(mode)) {
        npc.client_mode = int(mode);
        const int delta = npc.frame_delta[mode];
        npc.client_frame_delta = std::uint16_t(std::clamp(npc.client_seed(delta >> 3) + delta - (delta >> 4), 0, 0x7fff));
    }
    return npc.client_frame_delta;
}

}  // namespace d2d::game
