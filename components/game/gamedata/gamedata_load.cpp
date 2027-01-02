// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for gamedata_load.hpp: GameData from the MPQs.
#include "gamedata_load.hpp"

#include "cof_anim.hpp"
#include "function_ids.hpp"
#include "gamedata.hpp"
#include "language.hpp"
#include "level.hpp"
#include "log.hpp"
#include "tile_files.hpp"

#include <bin_table.hpp>
#include <combat.hpp>
#include <compcode.hpp>
#include <cube.hpp>
#include <d2s_items.hpp>
#include <drlg.hpp>
#include <drops.hpp>
#include <dt1.hpp>
#include <font_map.hpp>
#include <install.hpp>
#include <item_gen.hpp>
#include <level_builder.hpp>
#include <level_ids.hpp>
#include <mon_equip.hpp>
#include <monster_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <mpq.hpp>
#include <obj_preset.hpp>
#include <object_ids.hpp>
#include <outdoor_data.hpp>
#include <rules.hpp>
#include <shatter.hpp>
#include <shrines.hpp>
#include <skills.hpp>
#include <sound_ids.hpp>
#include <tbl.hpp>
#include <txt.hpp>
#include <warp_label.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <charconv>
#include <climits>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <exception>
#include <filesystem>
#include <format>
#include <map>
#include <memory>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <tuple>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

// The rows a missile's client function takes by number, not by a column of its own: hit 3's debris
// (CltHitSubMissile2..3, FUN_004cc790), hit 19's impacts (CltHitSubMissile1..2, 0x4cfc80), hit 31's melt by its own
// row (FUN_004d14a0: 0x158 from 0x110, else 0x159) and do 36's fall (FUN_004d7400: 0x2a, 0x16c).
template <class IdOf>
std::vector<int> client_rows(const GameData::MissileInfo& info, IdOf&& id_of) {
    if (info.clt_do == 35) return { 0x162 };
    if (info.clt_do == 36) return { 0x2a, 0x16c };
    if (info.clt_do == 42) return { 0x17c, 0x17e };
    if (info.clt_do == 29) return { 312, 313, 314 };
    if (info.clt_do == 33) return { 351 };
    if (info.clt_do == 38) return { 374 };
    if (info.clt_do == 40) return { 377 };
    if (info.clt_do == 54) return { 532, 597, 615, 616 };
    if (info.clt_do == 61) return { 416, 422 };
    if (info.clt_do == 62) return { 607, 608, 609, 610, 611, 285, 618, 617 };
    if (info.clt_do == 64) return { 626, 631, 632, 633, 634, 635, 636, 637 };
    if (info.clt_do == 66) return { 635, 636, 637 };
    if (info.clt_hit == 9) return { 204 };
    if (info.clt_hit == 37) return { 349 };
    if (info.clt_hit == 38) return { 352 };
    if (info.clt_hit == 42) return { 375 };
    if (info.clt_hit == 43) return { 376, 373 };
    if (info.clt_hit == 39) return { info.id + 1, info.id + 2 };
    if (info.clt_hit == 41) return { 0x16d, 0x16e };
    if (info.clt_hit == 48) return { 0x58, 0x59, 0x1a1 };
    if (info.clt_hit == 31) return { info.id == 0x110 ? 0x158 : 0x159 };
    if (info.clt_hit != 3 && info.clt_hit != 19) return {};
    const std::size_t from = info.clt_hit == 3 ? 1 : 0;
    const int first = id_of(info.clt_hit_sub_names[from]), last = id_of(info.clt_hit_sub_names[from + 1]);
    std::vector<int> rows;
    if (first >= 0) rows.push_back(first);
    for (int row = first + 1; first >= 0 && row <= last; ++row) rows.push_back(row);
    return rows;
}

// A calc column read as the number it is (every 1.14d row of misc's len, calc1..3 and spelldesccalc is one):
// the one constant game.exe folds it to (FUN_006c1ae0), as read from a .bin's bytes (txtbin) or the text.
int calc_number(std::string_view text) {
    d2d::rules::CalcNames items;
    items.items = true;
    const auto calc = d2d::rules::compile_calc(text, items);
    if (calc.code.size() == 1 && calc.code[0].opcode == d2d::rules::Calc::Const) return calc.code[0].operand1;
    return std::atoi(std::string(text).c_str());
}

// Load one DS1 + every DT1 it references (silently skips missing ones —
// some rogue-camp DS1s reference .tg1 tile-group files, which aren't
// present in 1.14d). Fills the town's ds1, dt1s, tile_lookup and walk
// grid; place_act1 calls it.
void load_town(GameData& game_data, d2d::mpq::Stack& mpqs, const char* ds1_path) {
    auto bytes = mpqs.try_read(ds1_path);
    if (!bytes) {
        d2d::log::warn("world: {} not found — placeholder mode", ds1_path);
        return;
    }
    game_data.town.id = 1;
    game_data.town.ds1 = d2d::ds1::Map(*bytes);
    // Its DT1s as game.exe lists a preset room's (FUN_0066f240): LvlTypes 1's
    // files by LvlPrest 1's Dt1Mask, then Blank, InvisWal, Warp — never the
    // DS1's own list (townN1's names .tg1 files that don't exist).
    std::vector<std::string> files;
    auto table = [&](const char* name) {
        auto table_bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + name + ".txt");
        return table_bytes ? d2d::txt::Table(*table_bytes, false, std::string(name) + ".txt") : d2d::txt::Table{};
    };
    const auto types = table("LvlTypes"), prest = table("LvlPrest");
    std::uint32_t mask = 0;
    for (std::size_t row = 0; row < prest.size(); ++row)
        if (prest.get(row, "Def") == "1") mask = std::uint32_t(std::atoll(std::string(prest.get(row, "Dt1Mask")).c_str()));
    for (std::size_t row = 0; row < prest.size(); ++row)            // the AI's line-of-sight rule (ai.cpp think)
        if (const int def = std::atoi(std::string(prest.get(row, "Def")).c_str()); def >= 0 && prest.get(row, "Outdoors") == "1") {
            if (std::size_t(def) >= game_data.prest_outdoors.size()) game_data.prest_outdoors.resize(std::size_t(def) + 1);
            game_data.prest_outdoors[std::size_t(def)] = true;
        }
    for (std::size_t row = 0; row < prest.size(); ++row)            // the automap's whole presets (automap_whole)
        if (const int level_id = std::atoi(std::string(prest.get(row, "LevelId")).c_str()); level_id > 0 && prest.get(row, "AutoMap") == "1")
            game_data.prest_automap.insert(level_id);
    for (std::size_t row = 0; row < types.size(); ++row)
        if (types.get(row, "Id") == "1")
            for (int i = 0; i < 32; ++i)
                if (const auto file = types.get(row, "File " + std::to_string(i + 1)); mask >> i & 1 && file != "0" && !file.empty())
                    files.push_back("data/global/tiles/" + std::string(file));
    for (const char* file : { "Act1/Outdoors/Blank.dt1", "Act1/Barracks/InvisWal.dt1", "Act1/Barracks/Warp.dt1" })
        files.push_back(std::string("data/global/tiles/") + file);
    game_data.town.dt1s.reserve(files.size());
    for (const auto& file : files) {
        const auto mpq_path = ds1_path_to_mpq(file);
        try {
            if (auto archive = game_data.tile_files->get(mpqs, mpq_path)) game_data.town.dt1s.push_back(std::move(archive));
        } catch (const std::exception& error) {
            d2d::log::warn("world: {}: {}", mpq_path, error.what());
        }
    }
    finish_level(game_data.town);
    find_spawn_spots(game_data.town);
    const auto& map = game_data.town.ds1;
    d2d::log::info("  World: {} {}x{}, {} of {} tilesets, {} tiles", ds1_path, map.width(), map.height(),
                   game_data.town.dt1s.size(), files.size(), game_data.town.tile_lookup.size());
}

// Act 1's layout from the map seed picks the town's DS1 (the side the
// Blood Moor went) and where both sit.
void place_act1(GameData& game_data, d2d::mpq::Stack& mpqs, const d2d::drlg::OutdoorAssets& act1, std::uint32_t map_seed) {
    game_data.map_seed = map_seed;
    const auto layout = d2d::drlg::act1_from_map_seed(d2d::drlg::level_defs(act1.levels, game_data.difficulty), map_seed);
    static constexpr std::array<const char*, 4> kTown = { R"(data\global\tiles\ACT1\TOWN\townN1.ds1)",
                                                           R"(data\global\tiles\ACT1\TOWN\townE1.ds1)",
                                                           R"(data\global\tiles\ACT1\TOWN\townS1.ds1)",
                                                           R"(data\global\tiles\ACT1\TOWN\townW1.ds1)" };
    load_town(game_data, mpqs, kTown[std::size_t(std::max(0, d2d::drlg::town_file(layout)))]);
    for (const auto& placement : layout)
        if (placement.level == 1) { game_data.town.world_x = placement.x; game_data.town.world_y = placement.y; }
    game_data.layouts.act1_layout = layout;
    // Each act's layout, as FUN_00678ad0 picks it by act.
    game_data.layouts.act2_layout = d2d::drlg::act2_layout(d2d::drlg::level_defs(act1.levels, game_data.difficulty), d2d::drlg::act_seed(map_seed));
    game_data.layouts.act3_layout = d2d::drlg::act3_layout(d2d::drlg::level_defs(act1.levels, game_data.difficulty), d2d::drlg::act_seed(map_seed));
    game_data.layouts.act4_layout = d2d::drlg::act4_layout(d2d::drlg::level_defs(act1.levels, game_data.difficulty), d2d::drlg::act_seed(map_seed));
    game_data.layouts.act5_layout = d2d::drlg::act5_layout(d2d::drlg::level_defs(act1.levels, game_data.difficulty), d2d::drlg::act_seed(map_seed));
}

// Monster tables (MonStats, MonStats2, MonLvl), unique names and mods, and
// every level's Levels.txt monster columns (components/rules/monsters/monsters.hpp).
void load_monsters(GameData& game_data, const d2d::mpq::Stack& mpqs) {
    auto txt = [&](const char* name) {
        auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + name + ".txt");
        return bytes ? d2d::txt::Table(*bytes, false, std::string(name) + ".txt") : d2d::txt::Table{};
    };
    const auto monstats = txt("MonStats"), ms2 = txt("MonStats2"), monlvl = txt("MonLvl"), levels_table = txt("Levels"), objgroup = txt("objgroup"), objects = txt("objects");
    for (std::size_t row_index = 0; row_index < objects.size(); ++row_index) game_data.obj_subclass.push_back(std::uint8_t(std::atoi(std::string(objects.get(row_index, "SubClass")).c_str())));
    // expfield.d2 (FUN_0066a700 reads it, FUN_0066a2b0 keeps it): a step-toward-centre direction table past a
    // 10-byte header whose width (+2) and height (+6) are both 256 in 1.14d.
    if (auto bytes = mpqs.try_read(R"(data\global\expfield.d2)"); bytes && bytes->size() >= 10 + 0x10000) {
        const auto* field = reinterpret_cast<const std::uint8_t*>(bytes->data()) + 10;
        game_data.field.assign(field, field + 0x10000);
    }
    if (monstats.size() == 0 || ms2.size() == 0) return;
    // objgroup.txt by Offset (0..132 in 1.14d): a rare column outside 0..N
    // still gets a slot, so we size by max Offset + 1.
    if (objgroup.size() > 0) {
        auto offset_num = [&](std::string_view text) { return std::atoi(std::string(text).c_str()); };
        int max_offset = 0;
        for (std::size_t row_index = 0; row_index < objgroup.size(); ++row_index) max_offset = std::max(max_offset, offset_num(objgroup.get(row_index, "Offset")));
        game_data.obj_groups.assign(std::size_t(max_offset) + 1, {});
        for (std::size_t row_index = 0; row_index < objgroup.size(); ++row_index) {
            const int off = offset_num(objgroup.get(row_index, "Offset"));
            if (off < 0 || off > max_offset) continue;
            auto& group = game_data.obj_groups[std::size_t(off)];
            for (int i = 0; i < 8; ++i) {
                group.id[std::size_t(i)]      = offset_num(objgroup.get(row_index, "ID" + std::to_string(i)));
                group.density[std::size_t(i)] = std::uint8_t(offset_num(objgroup.get(row_index, "DENSITY" + std::to_string(i))));
                group.weight[std::size_t(i)]  = std::uint8_t(offset_num(objgroup.get(row_index, "PROB" + std::to_string(i))));
            }
        }
    }
    const auto ms2_rows = id_rows(ms2);
    const auto monprop = txt("MonProp");
    const auto monprop_rows = id_rows(monprop);
    auto num = [](std::string_view text) { return std::atoi(std::string(text).c_str()); };
    auto& monsters = game_data.monsters;
    // An Id names the row at its place among the distinct Ids, as game.exe's
    // compiled tables resolve them: after MonStats' second cr_lancer8 every
    // later Id lands one row early (docs/research/re/bugs.md).
    for (std::size_t row = 0; row < monstats.size(); ++row) monsters.by_id.emplace(std::string(monstats.get(row, "Id")), int(monsters.by_id.size()));
    auto row = [&](std::string_view id) { return id.empty() ? -1 : monsters.row(std::string(id)); };
    static constexpr const char* kSfx[3] = { "", "(N)", "(H)" };
    monsters.types.resize(monstats.size());
    game_data.mon_npc.resize(monstats.size());
    for (std::size_t row_index = 0; row_index < monstats.size(); ++row_index) {
        auto& type_info = monsters.types[row_index];
        auto text = [&](const std::string& column) { return monstats.get(row_index, column); };
        type_info.id = text("Id"); type_info.code = text("Code"); type_info.name_key = text("NameStr"); type_info.ai_name = text("AI");
        type_info.desc_key = text("DescStr");
        type_info.base = row(text("BaseId")); type_info.next_in_class = row(text("NextInClass"));
        type_info.min_grp = num(text("MinGrp")); type_info.max_grp = num(text("MaxGrp"));
        type_info.party_min = num(text("PartyMin")); type_info.party_max = num(text("PartyMax"));
        type_info.sparse = num(text("sparsePopulate")); type_info.rarity = num(text("Rarity"));
        type_info.tc_quest_id = num(text("TCQuestId")); type_info.tc_quest_cp = num(text("TCQuestCP"));
        type_info.no_ratio = text("noRatio") == "1"; type_info.death_dmg = text("deathDmg") == "1"; type_info.never_count = text("neverCount") == "1";
        type_info.generic_spawn = text("genericSpawn") == "1"; type_info.set_boss = text("SetBoss") == "1"; type_info.boss_xfer = text("BossXfer") == "1";
        type_info.boss_column = text("boss") == "1"; type_info.prime_evil = text("primeevil") == "1"; type_info.crit = num(text("Crit"));
        type_info.tc_fixed = type_info.no_ratio || type_info.boss_column;
        type_info.minion = { row(text("minion1")), row(text("minion2")) };
        type_info.place_spawn = text("placespawn") == "1" ? row(text("spawn")) : -1;
        type_info.velocity = num(text("Velocity")); type_info.run = num(text("Run"));
        type_info.spawnable = text("isSpawn") == "1"; type_info.ranged = text("rangedtype") == "1"; type_info.killable = text("killable") == "1"; type_info.melee = text("isMelee") == "1"; type_info.no_multishot = text("nomultishot") == "1"; type_info.open_doors = text("opendoors") == "1"; type_info.zoo = text("zoo") == "1";
        type_info.align = num(text("Align"));
        type_info.no_shield_block = text("NoShldBlock") == "1";
        type_info.miss_a1 = text("MissA1"); type_info.miss_a2 = text("MissA2"); type_info.miss_s1 = text("MissS1"); type_info.miss_c = text("MissC");
        for (std::size_t skill = 0; skill < type_info.skill.size(); ++skill) { type_info.skill[skill] = text("Skill" + std::to_string(skill + 1)); type_info.sk_mode[skill] = text("Sk" + std::to_string(skill + 1) + "mode");
                                                   type_info.sk_lvl[skill] = num(text("Sk" + std::to_string(skill + 1) + "lvl")); }
        type_info.trans_lvl = num(text("TransLvl"));
        type_info.spawn = text("spawn"); type_info.spawn_mode = text("spawnmode"); type_info.spawn_x = num(text("spawnx")); type_info.spawn_y = num(text("spawny"));
        type_info.undead = text("hUndead") == "1" || text("lUndead") == "1"; type_info.low_undead = text("lUndead") == "1"; type_info.demon = text("demon") == "1";
        for (int element = 0; element < 3; ++element) {
            static constexpr std::array<std::string_view, 5> kEl = { "fire", "ltng", "cold", "pois", "mag" };
            const std::string element_prefix = "El" + std::to_string(element + 1);
            type_info.el_mode[std::size_t(element)] = text(element_prefix + "Mode");
            const auto type = text(element_prefix + "Type");                  // frze counts as cold; burn isn't damage here (-2), rand -3
            const auto element_type = std::ranges::find(kEl, type == "frze" ? std::string_view("cold") : type);
            type_info.el_type[std::size_t(element)] = element_type != kEl.end() ? int(element_type - kEl.begin()) : type.empty() ? -1 : type == "rand" ? -3
                                                    : type == "life" ? d2d::rules::kElLifeDrain : type == "mana" ? d2d::rules::kElManaDrain
                                                    : type == "stam" ? d2d::rules::kElStaminaDrain : type == "stun" ? d2d::rules::kElStun : -2;
        }
        type_info.sound = text("MonSound");
        type_info.usound = text("UMonSound");
        type_info.threat = num(text("threat")); type_info.switch_ai = text("switchai") == "1"; type_info.damage_regen = num(text("damageregen")); type_info.interact = text("interact") == "1";
        type_info.no_aura = text("noaura") == "1";
        type_info.montype = text("MonType");
        if (const auto found = monprop_rows.find(std::string(text("MonProp"))); found != monprop_rows.end())
            for (int difficulty = 0; difficulty < 3; ++difficulty)
                for (int slot = 1; slot <= 6; ++slot) {
                    const std::string x = std::to_string(slot) + (difficulty ? std::string(" ") + kSfx[difficulty] : std::string());
                    auto column = [&](const char* name) { return monprop.get(found->second, name + x); };
                    if (column("prop").empty()) break;                    // FUN_00573cb0 stops at the first prop below 0
                    type_info.props[std::size_t(difficulty)].push_back({ std::string(column("prop")), std::string(column("par")),
                                                                         num(column("min")), num(column("max")), num(column("chance")) });
                }
        for (int difficulty = 0; difficulty < 3; ++difficulty) {
            const std::string x = kSfx[difficulty];
            auto& per_difficulty = type_info.diff[std::size_t(difficulty)];
            type_info.level[std::size_t(difficulty)] = num(text("Level" + x));
            per_difficulty = { num(text("MinHP" + x)), num(text("MaxHP" + x)), num(text("AC" + x)), num(text("Exp" + x)),
                  num(text("A1MinD" + x)), num(text("A1MaxD" + x)), num(text("A1TH" + x)),
                  num(text("A2MinD" + x)), num(text("A2MaxD" + x)), num(text("A2TH" + x)),
                  num(text("aidel" + x)), num(text("aidist" + x)), {}, std::string(text("TreasureClass1" + x)) };
            for (int i = 0; i < 8; ++i) per_difficulty.aip[std::size_t(i)] = num(text("aip" + std::to_string(i + 1) + x));
            per_difficulty.s1_min = num(text("S1MinD" + x)); per_difficulty.s1_max = num(text("S1MaxD" + x)); per_difficulty.s1_th = num(text("S1TH" + x));
            static constexpr const char* kRes[6] = { "ResDm", "ResMa", "ResFi", "ResLi", "ResCo", "ResPo" };
            for (int i = 0; i < 6; ++i) per_difficulty.res[std::size_t(i)] = num(text(kRes[i] + x));
            per_difficulty.to_block = num(text("ToBlock" + x));
            type_info.tc_champion[std::size_t(difficulty)] = text("TreasureClass2" + x);
            type_info.tc_unique[std::size_t(difficulty)] = text("TreasureClass3" + x);
            type_info.tc_quest[std::size_t(difficulty)] = text("TreasureClass4" + x);
            per_difficulty.drain = num(text("Drain" + x));   // empty: 0, no leech (FUN_0057c420 stops at 0)
            per_difficulty.cold_effect = num(text("coldeffect" + x));
            for (int element = 0; element < 3; ++element) {
                const std::string element_prefix = "El" + std::to_string(element + 1);
                per_difficulty.elements[std::size_t(element)] = { num(text(element_prefix + "Pct" + x)), num(text(element_prefix + "MinD" + x)), num(text(element_prefix + "MaxD" + x)), num(text(element_prefix + "Dur" + x)) };
            }
        }
        const auto found = ms2_rows.find(std::string(text("MonStatsEx")));
        if (found != ms2_rows.end()) {
            const auto monstats2_row = found->second;
            type_info.size = std::max(num(ms2.get(monstats2_row, "SizeX")), 1); type_info.footprint = num(ms2.get(monstats2_row, "SizeX")) > 0; type_info.melee_rng = num(ms2.get(monstats2_row, "MeleeRng"));
            type_info.base_w = ms2.get(monstats2_row, "BaseW");
            type_info.can_block = ms2.get(monstats2_row, "mBL") == "1";
            type_info.can_walk = ms2.get(monstats2_row, "mWL") == "1"; type_info.can_swing = ms2.get(monstats2_row, "mA1") == "1";
            type_info.can_get_hit = ms2.get(monstats2_row, "mGH") == "1"; type_info.height = num(ms2.get(monstats2_row, "Height"));
            type_info.can_knock_back = ms2.get(monstats2_row, "mKB") == "1";
            type_info.al_sel = ms2.get(monstats2_row, "alSel") == "1"; type_info.no_sel = ms2.get(monstats2_row, "noSel") == "1"; type_info.shift_sel = ms2.get(monstats2_row, "shiftSel") == "1";
            type_info.corpse_sel = ms2.get(monstats2_row, "corpseSel") == "1";
            type_info.soft = ms2.get(monstats2_row, "soft") == "1";
            type_info.revive = ms2.get(monstats2_row, "revive") == "1";
            type_info.critter = ms2.get(monstats2_row, "critter") == "1";
            type_info.small = ms2.get(monstats2_row, "small") == "1"; type_info.large = ms2.get(monstats2_row, "large") == "1";
            type_info.is_att = ms2.get(monstats2_row, "isAtt") == "1";
            type_info.inert = ms2.get(monstats2_row, "inert") == "1";
            type_info.hit_class = num(ms2.get(monstats2_row, "HitClass"));
            type_info.pieces = num(ms2.get(monstats2_row, "TotalPieces"));
            type_info.inferno_len = num(ms2.get(monstats2_row, "InfernoLen"));
            type_info.spawn_col = num(ms2.get(monstats2_row, "spawnCol"));
            for (std::size_t layer = 0; layer < 16; ++layer) {
                auto variants = split_variants(ms2.get(monstats2_row, kVariant[layer]));
                type_info.choices[layer] = std::uint8_t(variants.size());
                if (ms2.get(monstats2_row, kLayerCode[layer]) == "1") type_info.parts[layer] = std::move(variants);
            }
        }
        game_data.mon_npc[row_index] = monster_npc(game_data, monstats, ms2, ms2_rows, row_index);
    }
    // MonLvl: the LoD columns (L-*); normal matches the classic ones.
    for (std::size_t row_index = 0; row_index < monlvl.size(); ++row_index) {
        const int level = num(monlvl.get(row_index, "Level"));
        if (level < 0 || level > 200) continue;
        if (std::size_t(level) >= monsters.lvl.size()) monsters.lvl.resize(std::size_t(level) + 1);
        auto& level_row = monsters.lvl[std::size_t(level)];
        for (int difficulty = 0; difficulty < 3; ++difficulty) {
            const std::string x = kSfx[difficulty];
            level_row.armor_class[std::size_t(difficulty)] = num(monlvl.get(row_index, "L-AC" + x)); level_row.to_hit[std::size_t(difficulty)] = num(monlvl.get(row_index, "L-TH" + x));
            level_row.hit_points[std::size_t(difficulty)] = num(monlvl.get(row_index, "L-HP" + x)); level_row.damage[std::size_t(difficulty)] = num(monlvl.get(row_index, "L-DM" + x));
            level_row.experience[std::size_t(difficulty)] = num(monlvl.get(row_index, "L-XP" + x));
        }
    }
    // MonSounds.txt.
    const auto snd = txt("MonSounds");
    for (std::size_t row_index = 0; row_index < snd.size(); ++row_index) {
        auto id = [&](const char* column) { const auto found = game_data.sound_index.find(std::string(snd.get(row_index, column))); return found == game_data.sound_index.end() ? 0 : found->second; };
        auto number = [&](const char* column) { return num(snd.get(row_index, column)); };
        GameData::MonSound sounds{ { id("Attack1"), id("Attack2") }, { id("Weapon1"), id("Weapon2") }, { number("Att1Del"), number("Att2Del") },
                           { number("Wea1Del"), number("Wea2Del") }, { number("Att1Prb"), number("Att2Prb") }, id("HitSound"), id("DeathSound"),
                           number("HitDelay"), number("DeaDelay") };
        sounds.skill = { id("Skill1"), id("Skill2"), id("Skill3"), id("Skill4") };
        sounds.neutral = id("Neutral"); sounds.neutral_time = number("NeuTime"); sounds.init = id("Init");
        sounds.taunt = id("Taunt"); sounds.flee = id("Flee");
        sounds.footstep = id("Footstep"); sounds.footstep_layer = id("FootstepLayer");
        sounds.fs_count = number("FsCnt"); sounds.fs_offset = number("FsOff"); sounds.fs_chance = number("FsPrb");
        game_data.mon_sounds.emplace(std::string(snd.get(row_index, "Id")), sounds);
    }
    // Missiles.txt, the rows monsters and skills fire.
    const auto missiles_table = txt("Missiles"), skills_table = txt("Skills");
    std::unordered_set<std::string> skill_missiles;
    for (std::size_t row_index = 0; row_index < skills_table.size(); ++row_index) {
        skill_missiles.emplace(skills_table.get(row_index, "srvmissile"));
        skill_missiles.emplace(skills_table.get(row_index, "CltMissile"));
        for (const char* column : { "srvmissilea", "srvmissileb", "srvmissilec", "cltmissilea", "cltmissileb", "cltmissilec", "cltmissiled" }) skill_missiles.emplace(skills_table.get(row_index, column));
        const auto srvdofunc = d2d::rules::ServerDoFunction(num(skills_table.get(row_index, "srvdofunc")));
        if (const std::string missile_name(skills_table.get(row_index, "srvmissilea"));
            (srvdofunc == d2d::rules::ServerDoFunction::kVariantMissile || srvdofunc == d2d::rules::ServerDoFunction::kDoomKnightMissile) && !missile_name.empty())   // necromage1..4, undeadmissile1..4
            for (char digit = '2'; digit <= '4'; ++digit) skill_missiles.emplace(missile_name.substr(0, missile_name.size() - 1) + digit);
    }
    // SkillDesc's (descmissile1..3: the rows its tooltips show).
    if (const auto skill_desc = txt("SkillDesc"); skill_desc.size() > 0)
        for (std::size_t row_index = 0; row_index < skill_desc.size(); ++row_index)
            for (const char* column : { "descmissile1", "descmissile2", "descmissile3" }) skill_missiles.emplace(skill_desc.get(row_index, column));
    // A monster's MissS1 / MissC rows (the Council's S1, the Wills o' the Wisp's casts: FUN_0063e6b0's mode
    // fields), fired as its MissA1 / MissA2 are (the first pass below takes those).
    for (const auto& type_info : monsters.types)
        for (const auto* fired : { &type_info.miss_s1, &type_info.miss_c })
            if (!fired->empty()) skill_missiles.emplace(*fired);
    // Thrown weapons' rows (weapons.txt missiletype: Missiles.txt Id), for
    // Double Throw.
    std::unordered_multimap<int, std::string> thrown_ids;   // every code: several share a missiletype (tax, 9ta, 7ta)
    {
        const auto weapons_table = txt("weapons");
        for (std::size_t row_index = 0; row_index < weapons_table.size(); ++row_index)
            if (const int id = num(weapons_table.get(row_index, "missiletype")); id > 0) thrown_ids.emplace(id, std::string(weapons_table.get(row_index, "code")));
        for (std::size_t row_index = 0; row_index < missiles_table.size(); ++row_index)
            if (const auto found = thrown_ids.find(num(missiles_table.get(row_index, "Id"))); found != thrown_ids.end()) skill_missiles.emplace(missiles_table.get(row_index, "Missile"));
        for (const auto& [id, code] : thrown_ids)
            for (std::size_t row_index = 0; row_index < missiles_table.size(); ++row_index)
                if (num(missiles_table.get(row_index, "Id")) == id) game_data.thrown[code] = std::string(missiles_table.get(row_index, "Missile"));
    }
    // A monster's own (its pass took MissA1, MissA2 and MissS1), a chest trap's, a unique's mods', a shattered death's
    // ice (FUN_004afc10), and the rows game.exe makes by number: the rogue merc's arrow, the Den's light beams, the
    // Cairn Stones' dip (0x46aee0), the compelling orb's break (FUN_005dfee0), the deaths' (the questcomplete hook
    // 0x4ad2f0 and its makers; FUN_0058c8d0 an Ancient's) and a curse's centre (FUN_004f3530).
    for (const auto& type_info : monsters.types)
        for (const auto* fired : { &type_info.miss_a1, &type_info.miss_a2 }) skill_missiles.emplace(*fired);
    for (const auto name : d2d::rules::kTrapMissile) skill_missiles.emplace(name);
    for (const auto name : d2d::rules::kBossMissile) skill_missiles.emplace(name);
    for (const auto name : d2d::rules::kShatterRows) skill_missiles.emplace(name);
    for (const char* name : { "arrow", "denofevillight", "cairnstones", "orbmist", "radamentdeath", "radamenthandofgod", "mephistodeathcontrol", "mephistofirewallmaker",
                              "mephistoholedelay", "mephistodonotdraw", "ancient death center", "ancient death cloud", "towermist", "towerchestspawner",
                              "brdeathcontrol", "brdeathspirits1", "brdeathsmokes1", "durieldeathcontrol", "queendeathcenter", "izual control", "cursecenter",
                              "blood1", "blood2", "bigblood1", "bigblood2", "explodingarrowexp", "fireexplosion", "baalteleport", "catapultchargedball on", "catapult spike ball on", "catapult cold ball on",
                              "catapult plague ball on", "catapult meteor ball on", "hellmeteorball", "hellmeteorup", "hellmeteorlaunch1", "hellmeteorlaunch2", "hfcontrol", "nehlithakcontrol", "nihlithak1", "baalfx control", "worldstone shake", "anya center", "overseercontrol", "taintedsuncontrol", "andycontrol0" })
        skill_missiles.emplace(name);
    skill_missiles.erase("");
    std::map<int, std::string> missile_names;           // Id -> Missile
    std::unordered_map<std::string, int> missile_ids;
    for (std::size_t row_index = 0; row_index < missiles_table.size(); ++row_index) {
        const std::string name(missiles_table.get(row_index, "Missile"));
        const int id = num(missiles_table.get(row_index, "Id"));
        missile_names.emplace(id, name);
        missile_ids.emplace(name, id);
    }
    const auto id_of = [&](const std::string& name) { const auto found = missile_ids.find(name); return found == missile_ids.end() ? -1 : found->second; };
    // FUN_005cb0c0 (do 85) fires srvmissilea's row + the caster's TransLvl, whatever row that is.
    for (std::size_t row_index = 0; row_index < skills_table.size(); ++row_index) {
        if (d2d::rules::ServerDoFunction(num(skills_table.get(row_index, "srvdofunc"))) != d2d::rules::ServerDoFunction::kTransMissile) continue;
        const int base = id_of(std::string(skills_table.get(row_index, "srvmissilea")));
        for (const auto& type_info : monsters.types)
            if (base >= 0 && std::ranges::contains(type_info.skill, skills_table.get(row_index, "skill")))
                if (const auto found = missile_names.find(base + type_info.trans_lvl); found != missile_names.end()) skill_missiles.emplace(found->second);
    }
    // cltactivefunc 89 (FUN_004f0f30, the druid's walking vines, on Skills.txt row 294): cltmissilec or the row after it, by number.
    if (constexpr std::size_t kVineAttack = 294; skills_table.size() > kVineAttack)
        if (const auto next = missile_names.find(id_of(std::string(skills_table.get(kVineAttack, "cltmissilec"))) + 1); next != missile_names.end())
            skill_missiles.emplace(next->second);
    // and the rows those name in turn, to a fixed point: every sub, hit and explosion column, the server's and the
    // client's, and the ones a client function takes by number (client do 13's between CltSubMissile1 and 2: blizzard1..4;
    // client_rows).
    for (bool more = true; more;) {
        more = false;
        for (std::size_t row_index = 0; row_index < missiles_table.size(); ++row_index) {
            if (!skill_missiles.contains(std::string(missiles_table.get(row_index, "Missile")))) continue;
            const auto cell = [&](const char* column) { return std::string(missiles_table.get(row_index, column)); };
            for (const char* column : { "ExplosionMissile", "SubMissile1", "SubMissile2", "SubMissile3", "HitSubMissile1", "HitSubMissile2", "HitSubMissile3", "HitSubMissile4",
                                        "CltSubMissile1", "CltSubMissile2", "CltSubMissile3", "CltHitSubMissile1", "CltHitSubMissile2", "CltHitSubMissile3", "CltHitSubMissile4" })
                if (const auto name = cell(column); !name.empty()) more |= skill_missiles.emplace(name).second;
            GameData::MissileInfo by_number;
            by_number.id = num(cell("Id")); by_number.clt_do = num(cell("pCltDoFunc")); by_number.clt_hit = num(cell("pCltHitFunc"));
            for (std::size_t slot = 0; slot < by_number.clt_hit_sub_names.size(); ++slot) by_number.clt_hit_sub_names[slot] = cell(("CltHitSubMissile" + std::to_string(slot + 1)).c_str());
            auto numbered = client_rows(by_number, id_of);
            if (const int from = id_of(cell("CltSubMissile1")); from >= 0)
                for (int number = from; number <= id_of(cell("CltSubMissile2")); ++number) numbered.push_back(number);
            for (const int number : numbered)
                if (const auto found = missile_names.find(number); found != missile_names.end()) more |= skill_missiles.emplace(found->second).second;
        }
    }
    for (std::size_t row_index = 0; row_index < missiles_table.size(); ++row_index) {
        auto number = [&](const std::string& column) { return num(missiles_table.get(row_index, column)); };
        const std::string name(missiles_table.get(row_index, "Missile"));
        if (!skill_missiles.contains(name)) continue;
        GameData::MissileInfo missile_info;
        missile_info.name = name;
        missile_info.id = number("Id");
        missile_info.size = number("Size");
        missile_info.vel_lev = number("VelLev"); missile_info.max_vel = number("MaxVel"); missile_info.accel = number("Accel"); missile_info.activate = number("Activate");
        missile_info.vel = number("Vel"); missile_info.range = number("Range"); missile_info.src_damage = number("SrcDamage"); missile_info.half_2h_src = number("Half2HSrc") != 0; missile_info.min = number("MinDamage"); missile_info.max = number("MaxDamage");
        missile_info.anim_speed = std::max(number("AnimSpeed"), 1); missile_info.anim_len = std::max(number("AnimLen"), 1); missile_info.trans = number("Trans"); missile_info.light = number("Light"); missile_info.flicker = number("Flicker");
        missile_info.light_colour = colour_cells([&](const std::string& column) { return missiles_table.get(row_index, column); });
        missile_info.skill = missiles_table.get(row_index, "Skill"); missile_info.lev_range = number("LevRange"); missile_info.hit_func = number("pSrvHitFunc"); missile_info.hit_par1 = number("sHitPar1");
        missile_info.prog_overlay = missiles_table.get(row_index, "ProgOverlay");
        missile_info.to_hit = number("ToHit") == 1; missile_info.collide_kill = number("CollideKill") == 1; missile_info.pierce = number("Pierce") == 1; missile_info.return_fire = number("ReturnFire") == 1;
        missile_info.collide_friend = number("CollideFriend") == 1; missile_info.no_multishot = number("NoMultiShot") == 1; missile_info.src_miss_dmg = number("SrcMissDmg"); missile_info.can_slow = number("CanSlow") == 1; missile_info.client_col = number("ClientCol") == 1;
        missile_info.clt_do = number("pCltDoFunc"); missile_info.srv_do = number("pSrvDoFunc"); missile_info.param1 = number("Param1"); missile_info.param2 = number("Param2"); missile_info.param3 = number("Param3"); missile_info.param4 = number("Param4"); missile_info.hit_par2 = number("sHitPar2"); missile_info.dmg_func = number("pSrvDmgFunc"); missile_info.dmg_par1 = number("dParam1"); missile_info.dmg_par2 = number("dParam2");
        missile_info.dmg_calc_text = missiles_table.get(row_index, "DmgCalc1");
        missile_info.damage_rate = number("DamageRate");
        missile_info.hit_par3 = number("sHitPar3");
        missile_info.param5 = number("Param5");
        for (std::size_t slot = 0; slot < missile_info.clt_params.size(); ++slot) missile_info.clt_params[slot] = number("CltParam" + std::to_string(slot + 1));
        for (std::size_t slot = 0; slot < missile_info.clt_hit_pars.size(); ++slot) missile_info.clt_hit_pars[slot] = number("cHitPar" + std::to_string(slot + 1));
        missile_info.sub_loop = number("SubLoop"); missile_info.sub_start = number("SubStart"); missile_info.sub_stop = number("SubStop"); missile_info.loop_anim = number("LoopAnim");
        missile_info.next_hit = number("NextHit") == 1; missile_info.next_delay = number("NextDelay"); missile_info.last_collide = number("LastCollide") == 1;
        missile_info.missile_skill = number("MissileSkill") == 1;
        missile_info.sub = missiles_table.get(row_index, "SubMissile1"); missile_info.sub2 = missiles_table.get(row_index, "SubMissile2"); missile_info.hit_sub = missiles_table.get(row_index, "HitSubMissile1");
        missile_info.clt_sub = missiles_table.get(row_index, "CltSubMissile1"); missile_info.init_steps = number("InitSteps");
        missile_info.clt_sub2 = missiles_table.get(row_index, "CltSubMissile2"); missile_info.clt_sub3 = missiles_table.get(row_index, "CltSubMissile3");
        missile_info.rand_start = number("RandStart");
        missile_info.clt_hit = number("pCltHitFunc");
        for (std::size_t slot = 0; slot < missile_info.clt_hit_sub_names.size(); ++slot)
            missile_info.clt_hit_sub_names[slot] = missiles_table.get(row_index, "CltHitSubMissile" + std::to_string(slot + 1));
        missile_info.explosion_name = missiles_table.get(row_index, "ExplosionMissile"); missile_info.always_explode = number("AlwaysExplode") == 1;
        missile_info.result_flags = number("ResultFlags");
        static constexpr std::array<std::string_view, 6> kEl = { "fire", "ltng", "cold", "pois", "mag", "frze" };
        if (const auto element = std::ranges::find(kEl, missiles_table.get(row_index, "EType")); element != kEl.end()) missile_info.etype = *element == "frze" ? 2 : int(element - kEl.begin());
        // ElemTypes.txt's Code column in row order (its row 0, None, has none).
        static constexpr std::array<std::string_view, 13> kElemCodes = { "", "fire", "ltng", "mag", "cold", "pois", "life", "mana", "stam", "stun", "rand", "burn", "frze" };
        if (const auto code = std::ranges::find(kElemCodes, missiles_table.get(row_index, "EType")); code != kElemCodes.end()) missile_info.elem_code = int(code - kElemCodes.begin());
        missile_info.emin = number("EMin"); missile_info.emax = number("Emax"); missile_info.hitshift = number("HitShift"); missile_info.hit_class = number("HitClass");
        missile_info.apply_mastery = number("ApplyMastery") != 0;
        for (auto [column, into] : { std::pair{ "TravelSound", &missile_info.travel_sound }, std::pair{ "HitSound", &missile_info.hit_sound },
                                    std::pair{ "ProgSound", &missile_info.prog_sound } })
            if (const auto found = game_data.sound_index.find(std::string(missiles_table.get(row_index, column))); found != game_data.sound_index.end()) *into = found->second;
 missile_info.elen = number("ELen"); missile_info.dmg_sym_text = missiles_table.get(row_index, "DmgSymPerCalc"); missile_info.edmg_sym_text = missiles_table.get(row_index, "EDmgSymPerCalc"); missile_info.hit_calc_text = missiles_table.get(row_index, "SHitCalc1"); missile_info.srv_calc_text = missiles_table.get(row_index, "SrvCalc1"); missile_info.clt_calc_text = missiles_table.get(row_index, "CltCalc1");
        for (int i = 0; i < 5; ++i) {
            missile_info.emin_lev[std::size_t(i)] = number("MinELev" + std::to_string(i + 1));
            missile_info.emax_lev[std::size_t(i)] = number("MaxELev" + std::to_string(i + 1));
            missile_info.min_lev[std::size_t(i)] = number("MinLevDam" + std::to_string(i + 1));
            missile_info.max_lev[std::size_t(i)] = number("MaxLevDam" + std::to_string(i + 1));
        }
        for (int i = 0; i < 3; ++i) missile_info.elen_lev[std::size_t(i)] = number("ELevLen" + std::to_string(i + 1));
        missile_info.cel_file = missiles_table.get(row_index, "CelFile");
        game_data.missiles.emplace(name, std::move(missile_info));
    }
    for (auto& [name, missile_info] : game_data.missiles)
        for (auto [wanted, into] : { std::pair{ &missile_info.explosion_name, &missile_info.explosion }, std::pair{ &missile_info.sub, &missile_info.subs[0] },
                                  std::pair{ &missile_info.sub2, &missile_info.subs[1] }, std::pair{ &missile_info.hit_sub, &missile_info.hit_sub_info },
                                  std::pair{ &missile_info.clt_sub, &missile_info.clt_sub_info }, std::pair{ &missile_info.clt_sub2, &missile_info.clt_sub2_info },
                                  std::pair{ &missile_info.clt_sub3, &missile_info.clt_sub3_info },
                                  std::pair{ &missile_info.clt_hit_sub_names[0], &missile_info.clt_hit_subs[0] },
                                  std::pair{ &missile_info.clt_hit_sub_names[1], &missile_info.clt_hit_subs[1] },
                                  std::pair{ &missile_info.clt_hit_sub_names[2], &missile_info.clt_hit_subs[2] },
                                  std::pair{ &missile_info.clt_hit_sub_names[3], &missile_info.clt_hit_subs[3] } })
            if (const auto found = game_data.missiles.find(*wanted); found != game_data.missiles.end()) *into = &found->second;
    std::unordered_map<int, const GameData::MissileInfo*> loaded_by_id;
    for (const auto& [name, missile_info] : game_data.missiles) loaded_by_id.emplace(missile_info.id, &missile_info);
    for (auto& [name, missile_info] : game_data.missiles) {
        const int from = id_of(missile_info.clt_sub), last = std::max(id_of(missile_info.clt_sub2), from);
        for (int row_id = std::max(from, 0); from >= 0 && row_id <= last; ++row_id) {
            const auto found = loaded_by_id.find(row_id);
            missile_info.clt_sub_rows.push_back(found == loaded_by_id.end() ? nullptr : found->second);
        }
        for (const int row_id : client_rows(missile_info, id_of))
            if (const auto found = loaded_by_id.find(row_id); found != loaded_by_id.end()) missile_info.clt_rows.push_back(found->second);
    }
    // SuperUniques.txt: name (string key), Class, minions. Replaceable and
    // EClass are never read by game.exe (docs/research/re/superuniques.md).
    std::vector<std::size_t> ms_bin;                    // game.exe's MonStats rows: without the Expansion row
    for (std::size_t row_index = 0; row_index < monstats.size(); ++row_index) if (monstats.get(row_index, "Id") != "Expansion") ms_bin.push_back(row_index);
    if (const auto superuniques_table = txt("SuperUniques"); superuniques_table.size() > 0)
        for (std::size_t row_index = 0; row_index < superuniques_table.size(); ++row_index) {
            if (superuniques_table.get(row_index, "Superunique") == "Expansion") continue;
            const std::string key(superuniques_table.get(row_index, "Name"));
            const auto found = lookup_string(game_data, key);
            std::vector<int> mods;
            for (const char* column : { "Mod1", "Mod2", "Mod3" }) if (const int mod = num(superuniques_table.get(row_index, column)); mod > 0) mods.push_back(mod);
            game_data.superuniques.push_back({ found ? u16_to_utf8(*found) : key, row(superuniques_table.get(row_index, "Class")), num(superuniques_table.get(row_index, "MinGrp")),
                                           num(superuniques_table.get(row_index, "MaxGrp")), std::move(mods),
                                           { std::string(superuniques_table.get(row_index, "TC")), std::string(superuniques_table.get(row_index, "TC(N)")), std::string(superuniques_table.get(row_index, "TC(H)")) },
                                           { num(superuniques_table.get(row_index, "Utrans")), num(superuniques_table.get(row_index, "Utrans(N)")), num(superuniques_table.get(row_index, "Utrans(H)")) },
                                           num(superuniques_table.get(row_index, "AutoPos")) != 0, num(superuniques_table.get(row_index, "Stacks")) != 0,
                                           std::string(superuniques_table.get(row_index, "MonSound")) });
        }

    // Random unique names: UniquePrefix / Suffix / Appellation (Name: a
    // string key) and the two formats the client builds them with.
    for (auto [file, index] : { std::pair{ "UniquePrefix", 0 }, std::pair{ "UniqueSuffix", 1 }, std::pair{ "UniqueAppellation", 2 } }) {
        const auto table = txt(file);
        for (std::size_t row_index = 0; row_index < table.size(); ++row_index) {
            const std::string key(table.get(row_index, "Name"));
            if (key.empty() || key == "Expansion") continue;
            const auto found = lookup_string(game_data, key);
            game_data.unique_names[std::size_t(index)].push_back(found ? u16_to_utf8(*found) : key);
        }
    }
    for (int i = 0; i < 2; ++i)
        if (const auto found = lookup_string(game_data, std::uint16_t(0x6b9 + i))) game_data.unique_formats[std::size_t(i)] = u16_to_utf8(*found);

    // MonUMod.txt: champion / unique mods and the constants column.
    if (const auto umod_table = txt("MonUMod"); umod_table.size() > 0)
        for (std::size_t row_index = 0; row_index < umod_table.size(); ++row_index) {
            if (umod_table.get(row_index, "uniquemod") == "Expansion") continue;
            auto number = [&](const char* column) { return num(umod_table.get(row_index, column)); };
            const int id = number("id");
            if (id >= 0 && id < 34) game_data.umods.constants[std::size_t(id)] = number("constants");
            game_data.umods.rows.push_back({ id, number("enabled") == 1, number("champion") == 1, number("fPick"), std::string(umod_table.get(row_index, "exclude1")),
                                         std::string(umod_table.get(row_index, "exclude2")), { number("cpick"), number("cpick (N)"), number("cpick (H)") },
                                         { number("upick"), number("upick (N)"), number("upick (H)") } });
        }

    // Every level's Levels.txt monster columns, by Id: their regions roll
    // one after another (rules::monster_region).
    for (std::size_t row_index = 0; row_index < levels_table.size(); ++row_index) {
        auto text = [&](const std::string& column) { return levels_table.get(row_index, column); };
        const int id = num(text("Id"));
        if (id <= 0 || id > 1000) continue;
        if (std::size_t(id) >= game_data.level_mon.size()) game_data.level_mon.resize(std::size_t(id) + 1);
        auto& level_mon = game_data.level_mon[std::size_t(id)];
        level_mon.density = { num(text("MonDen")), num(text("MonDen(N)")), num(text("MonDen(H)")) };
        level_mon.umin = { num(text("MonUMin")), num(text("MonUMin(N)")), num(text("MonUMin(H)")) };
        level_mon.umax = { num(text("MonUMax")), num(text("MonUMax(N)")), num(text("MonUMax(H)")) };
        level_mon.wander = text("MonWndr") == "1";
        level_mon.spc_walk = num(text("MonSpcWalk"));
        level_mon.ranged_first = text("rangedspawn") == "1";
        level_mon.num_mon = num(text("NumMon"));
        for (int i = 1; i <= 25; ++i) {
            if (const int monstats_row = row(text("mon" + std::to_string(i))); monstats_row >= 0) level_mon.mon.push_back(monstats_row);
            if (const int monstats_row = row(text("nmon" + std::to_string(i))); monstats_row >= 0) level_mon.nmon.push_back(monstats_row);
            if (const int monstats_row = row(text("umon" + std::to_string(i))); monstats_row >= 0) level_mon.umon.push_back(monstats_row);
        }
        for (int i = 0; i < 8; ++i) {
            level_mon.obj_group[std::size_t(i)] = std::uint8_t(num(text("ObjGrp" + std::to_string(i))));
            level_mon.obj_prob[std::size_t(i)]  = std::uint8_t(num(text("ObjPrb" + std::to_string(i))));
        }
    }

    game_data.mon_bin = std::move(ms_bin);
    game_data.mon_is_npc.resize(monstats.size());
    for (std::size_t row_index = 0; row_index < monstats.size(); ++row_index) game_data.mon_is_npc[row_index] = monstats.get(row_index, "npc") == "1";
    // FUN_00659e60: a row's monster by Id (-1 unknown), a blank code "    ",
    // the slots by BodyLocs code, a slot whose code isn't an item cleared;
    // MonStats +0x2a its monster's first row.
    game_data.mon_equip.clear();
    game_data.mon_equip_first.assign(monstats.size(), -1);
    if (const auto equip = txt("MonEquip"); equip.size() > 0)
        for (std::size_t row_index = 0; row_index < equip.size(); ++row_index) {
            d2d::rules::MonEquipRow equip_row;
            const auto found = game_data.monsters.by_id.find(std::string(equip.get(row_index, "monster")));
            equip_row.monster = found == game_data.monsters.by_id.end() ? -1 : found->second;
            equip_row.level = std::atoi(std::string(equip.get(row_index, "level")).c_str());
            equip_row.oninit = std::atoi(std::string(equip.get(row_index, "oninit")).c_str()) != 0;
            for (std::size_t slot = 0; slot < 3; ++slot) {
                const std::string number = std::to_string(slot + 1);
                if (const auto code = equip.get(row_index, "item" + number); !code.empty()) equip_row.item[slot] = (std::string(code) + "    ").substr(0, 4);
                equip_row.loc[slot] = d2d::rules::body_slot(equip.get(row_index, "loc" + number));
                equip_row.quality[slot] = std::atoi(std::string(equip.get(row_index, "mod" + number)).c_str());
                if (const auto code = equip.get(row_index, "item" + number); !code.empty() && !game_data.rules.item_info.contains(std::string(code.substr(0, code.find_last_not_of(' ') + 1)))) {
                    equip_row.item[slot] = std::string(d2d::rules::kOwnersItem);
                    equip_row.loc[slot] = 0;
                }
            }
            if (equip_row.monster >= 0 && std::size_t(equip_row.monster) < game_data.mon_equip_first.size() && game_data.mon_equip_first[std::size_t(equip_row.monster)] < 0)
                game_data.mon_equip_first[std::size_t(equip_row.monster)] = int(game_data.mon_equip.size());
            game_data.mon_equip.push_back(std::move(equip_row));
        }
    if (!game_data.superuniques.empty()) d2d::log::info("  not implemented: unique mods 14, 34 (none random; 24, 40 and 41 are never applied)");
    // FUN_00650f00, row by row: each MonStats row's walk / run animation base from its BaseId row's AnimData
    // records (FUN_0066a9b0: the default weapon class; none: the default record's 0x100).
    auto& mon_types = game_data.monsters.types;
    const auto speed_of = [&](std::size_t base_row, std::string_view mode) {
        const auto& npc = game_data.mon_npc[base_row];
        std::string name = npc.code + std::string(mode) + std::string(cof_weapon_class(npc, mode));
        for (auto& letter : name) letter = char(std::toupper(static_cast<unsigned char>(letter)));
        const auto anim = game_data.anim_data.find(name);
        return anim != game_data.anim_data.end() ? int(anim->second.speed) : 0x100;
    };
    for (std::size_t mon_row = 0; mon_row < mon_types.size() && mon_row < game_data.mon_npc.size(); ++mon_row) {
        const int listed = mon_types[mon_row].base;
        const std::size_t base = listed >= 0 && std::size_t(listed) < mon_types.size() ? std::size_t(listed) : mon_row;
        mon_types[mon_row].walk_base = d2d::rules::monster_walk_base(base == mon_row, speed_of(base, "WL"), mon_types[mon_row].velocity, mon_types[base].velocity);
        const int start = mon_row < 0x19a ? mon_types[base].walk_base / 2 : speed_of(base, "RN");
        mon_types[mon_row].run_base = d2d::rules::monster_run_base(base == mon_row, start, mon_types[mon_row].run, mon_types[base].run);
    }
}

// Skills.txt's rows (FUN_00613f80's columns) and the tables read with them.
void load_skills(GameData& game_data, const d2d::mpq::Stack& mpqs) {
    auto txt = [&](const char* name) {
        auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + name + ".txt");
        return bytes ? d2d::txt::Table(*bytes, false, std::string(name) + ".txt") : d2d::txt::Table{};
    };
    const auto skill_calc = txt("skillcalc"), isc = txt("ItemStatCost"), skills_table = txt("Skills"), skill_desc = txt("SkillDesc");
    if (skills_table.size() == 0) return;
    auto& skill_tables = game_data.skills;
    auto num = [](std::string_view text) { return std::atoi(std::string(text).c_str()); };
    for (std::size_t row = 0; row < skill_calc.size(); ++row) skill_tables.names.operands.emplace_back(skill_calc.get(row, "code"));
    for (std::size_t row = 0; row < isc.size(); ++row) skill_tables.names.stats.emplace(std::string(isc.get(row, "Stat")), num(isc.get(row, "ID")));
    {                                                              // miss()'s names: misscalc.txt operands, Missiles.txt rows by Id
        const auto miss_calc = txt("misscalc"), missiles_table = txt("Missiles");
        for (std::size_t row = 0; row < miss_calc.size(); ++row) skill_tables.names.miss_operands.emplace_back(miss_calc.get(row, "code"));
        for (std::size_t row = 0; row < missiles_table.size(); ++row)
            if (!missiles_table.get(row, "Id").empty()) skill_tables.names.missiles.emplace(std::string(missiles_table.get(row, "Missile")), num(missiles_table.get(row, "Id")));
    }
    for (std::size_t row = 0; row < skills_table.size(); ++row) {
        const int id = num(skills_table.get(row, "Id"));
        if (id < 0 || skills_table.get(row, "Id").empty()) continue;
        skill_tables.names.skills.emplace(std::string(skills_table.get(row, "skill")), id);
        skill_tables.by_name.emplace(std::string(skills_table.get(row, "skill")), id);
    }
    std::unordered_map<std::string, std::size_t> desc_row;
    for (std::size_t row = 0; row < skill_desc.size(); ++row) desc_row.emplace(std::string(skill_desc.get(row, "skilldesc")), row);
    int calcs = 0;
    std::vector<std::string> bad;
    for (std::size_t row = 0; row < skills_table.size(); ++row) {
        const int id = num(skills_table.get(row, "Id"));
        if (id < 0 || skills_table.get(row, "Id").empty()) continue;
        if (std::size_t(id) >= skill_tables.rows.size()) skill_tables.rows.resize(std::size_t(id) + 1);
        auto& skill_row = skill_tables.rows[std::size_t(id)];
        auto text = [&](const std::string& column) { return skills_table.get(row, column); };
        auto number = [&](const std::string& column) { return num(text(column)); };
        auto calc = [&](const std::string& column) {
            d2d::rules::Calc out;
            if (const auto expression = text(column); !expression.empty()) {
                std::string err;
                out = d2d::rules::compile_calc(expression, skill_tables.names, &err);
                ++calcs;
                if (!err.empty()) bad.push_back(std::string(text("skill")) + " " + column + ": " + err);
            }
            return out;
        };
        skill_row.id = id;
        skill_row.name = text("skill"); skill_row.cls = text("charclass"); skill_row.desc = text("skilldesc");
        skill_row.srvstfunc = d2d::rules::ServerStartFunction(number("srvstfunc")); skill_row.srvdofunc = d2d::rules::ServerDoFunction(number("srvdofunc"));
        skill_row.anim = text("anim"); skill_row.range = text("range"); skill_row.itypea1 = text("itypea1");
        for (std::size_t k = 0; k < 3; ++k) { skill_row.itype_a[k] = text("itypea" + std::to_string(k + 1)); skill_row.itype_b[k] = text("itypeb" + std::to_string(k + 1)); }
        for (std::size_t k = 0; k < 2; ++k) { skill_row.etype_a[k] = text("etypea" + std::to_string(k + 1)); skill_row.etype_b[k] = text("etypeb" + std::to_string(k + 1)); } skill_row.monanim = text("monanim");
        skill_row.aitype = number("aitype"); skill_row.attack_rank = number("attackrank"); skill_row.aibonus = number("aibonus"); skill_row.delay = calc("delay"); skill_row.progressive = text("progressive") == "1";
        skill_row.leftskill = text("leftskill") == "1"; skill_row.passive = text("passive") == "1"; skill_row.aura = text("aura") == "1";
        skill_row.use_attack_rate = text("UseAttackRate") == "1"; skill_row.in_town = text("InTown") == "1"; skill_row.attack_no_mana = text("AttackNoMana") == "1";
        skill_row.warp = text("warp") == "1";
        skill_row.line_of_sight = number("lineofsight");
        skill_row.item_check_start = text("ItemCheckStart") == "1";
        skill_row.restrict_form = number("restrict");
        for (std::size_t slot = 0; slot < 3; ++slot) skill_row.restrict_states[slot] = text("State" + std::to_string(slot + 1));
        skill_row.reqlevel = std::max(number("reqlevel"), 1); if (number("maxlvl") > 0) skill_row.maxlvl = number("maxlvl");
        skill_row.mana = number("mana"); skill_row.lvlmana = number("lvlmana"); skill_row.manashift = number("manashift"); skill_row.minmana = number("minmana"); skill_row.startmana = number("startmana");
        skill_row.tohit = number("ToHit"); skill_row.levtohit = number("LevToHit"); skill_row.tohit_calc = calc("ToHitCalc");
        for (int i = 0; i < 4; ++i) skill_row.calc[std::size_t(i)] = calc("calc" + std::to_string(i + 1));
        for (int i = 0; i < 8; ++i) skill_row.par[std::size_t(i)] = number("Param" + std::to_string(i + 1));
        const auto sound = [&](const std::string& column) { const auto found = game_data.sound_index.find(std::string(text(column))); return found == game_data.sound_index.end() ? 0 : found->second; };
        skill_row.st_sound = sound("stsound"); skill_row.st_sound_class = sound("stsoundclass"); skill_row.item_cast_sound = sound("ItemCastSound");
        skill_row.do_sound = sound("dosound"); skill_row.tgt_sound = sound("tgtsound"); skill_row.prg_sound = sound("prgsound"); skill_row.clt_st_func = number("cltstfunc");
        skill_row.do_sound_a = sound("dosound a"); skill_row.do_sound_b = sound("dosound b"); skill_row.clt_do_func = number("cltdofunc");
        skill_row.clt_missile = text("cltmissile");
        skill_row.clt_missile_d = text("cltmissiled");
        for (std::size_t i = 0; i < 3; ++i) {
            skill_row.clt_missile_abc[i] = text("cltmissile" + std::string(1, char('a' + i)));
            skill_row.clt_calc[i] = calc("cltcalc" + std::to_string(i + 1));
        }
        for (std::size_t prg = 0; prg < skill_row.clt_prg_func.size(); ++prg) skill_row.clt_prg_func[prg] = number("cltprgfunc" + std::to_string(prg + 1));
        skill_row.st_sound_delay = text("stsounddelay") == "1"; skill_row.weapon_sound = text("weaponsnd") == "1"; skill_row.interrupt = text("interrupt") == "1";
        skill_row.immediate = text("immediate") == "1";
        skill_row.st_success_only = text("stsuccessonly") == "1";   // FUN_004c6140: a failed cltstfunc mutes the start
        skill_row.hit_class = number("HitClass"); skill_row.hitshift = number("HitShift"); skill_row.srcdam = text("SrcDam").empty() ? 128 : number("SrcDam"); skill_row.srcdam_raw = number("SrcDam");
        skill_row.weapsel = number("weapsel");
        skill_row.kick = text("Kick") == "1";
        skill_row.lob = number("lob") != 0; skill_row.decquant = number("decquant") != 0; skill_row.noammo = number("noammo") != 0; skill_row.srvmissile = text("srvmissile"); skill_row.srvmissilea = text("srvmissilea"); skill_row.perdelay = number("perdelay"); skill_row.perdelay_calc = calc("perdelay");
        skill_row.summon = text("summon"); skill_row.summode = text("summode"); skill_row.pettype = text("pettype"); skill_row.petmax = calc("petmax"); skill_row.sumumod = number("sumumod"); skill_row.target_ally = text("TargetAlly") == "1"; skill_row.target_corpse = text("TargetCorpse") == "1"; skill_row.target_pet = text("TargetPet") == "1"; skill_row.use_mana_on_do = text("usemanaondo") == "1"; skill_row.select_proc = number("SelectProc"); skill_row.targetable_only = text("TargetableOnly") == "1"; skill_row.search_enemy_xy = text("SearchEnemyXY") == "1"; skill_row.search_enemy_near = text("SearchEnemyNear") == "1"; skill_row.search_open_xy = text("SearchOpenXY") == "1";
        for (int i = 0; i < 5; ++i) {
            skill_row.sumskill[std::size_t(i)] = text("sumskill" + std::to_string(i + 1));
            skill_row.sumsk_calc[std::size_t(i)] = calc("sumsk" + std::to_string(i + 1) + "calc");
        }
        skill_row.result_flags = number("ResultFlags");
        static constexpr std::array<std::string_view, 6> kEl = { "fire", "ltng", "cold", "pois", "mag", "stun" };
        const auto element = std::ranges::find(kEl, text("EType"));
        skill_row.etype = element == kEl.end() ? -1 : int(element - kEl.begin());
        skill_row.emin = number("EMin"); skill_row.emax = number("EMax"); skill_row.elen = number("ELen");
        skill_row.mindam = number("MinDam"); skill_row.maxdam = number("MaxDam");
        for (int i = 0; i < 5; ++i) {
            const auto suffix = std::to_string(i + 1);
            skill_row.emin_lev[std::size_t(i)] = number("EMinLev" + suffix); skill_row.emax_lev[std::size_t(i)] = number("EMaxLev" + suffix);
            skill_row.mindam_lev[std::size_t(i)] = number("MinLevDam" + suffix); skill_row.maxdam_lev[std::size_t(i)] = number("MaxLevDam" + suffix);
            if (const auto found = skill_tables.names.stats.find(std::string(text("passivestat" + suffix))); found != skill_tables.names.stats.end())
                skill_row.passive_stat[std::size_t(i)] = found->second;
            skill_row.passive_calc[std::size_t(i)] = calc("passivecalc" + suffix);
        }
        skill_row.passive_state = std::string(text("passivestate"));
        skill_row.passive_itype = std::string(text("passiveitype"));
        for (int i = 0; i < 3; ++i) skill_row.elen_lev[std::size_t(i)] = number("ELevLen" + std::to_string(i + 1));
        for (int i = 0; i < 6; ++i) {
            skill_row.aura_calc[std::size_t(i)] = calc("aurastatcalc" + std::to_string(i + 1));
            if (const auto found = skill_tables.names.stats.find(std::string(text("aurastat" + std::to_string(i + 1)))); found != skill_tables.names.stats.end())
                skill_row.aurastat[std::size_t(i)] = found->second;
        }
        skill_row.auralen = calc("auralencalc"); skill_row.aurarange = calc("aurarangecalc"); skill_row.aura_filter = std::uint32_t(number("aurafilter"));
        skill_row.item_effect = number("ItemEffect"); skill_row.item_target = number("ItemTarget"); skill_row.item_tgt_do = number("ItemTgtDo") != 0;
        skill_row.srvoverlay = text("srvoverlay"); skill_row.cast_overlay = text("castoverlay"); skill_row.item_cast_overlay = text("ItemCastOverlay");
        skill_row.prg_overlay = text("prgoverlay");
        skill_row.aurastate = text("aurastate"); skill_row.auratarget = text("auratargetstate");
        for (std::size_t event = 0; event < 3; ++event) {
            skill_row.aura_event[event] = text("auraevent" + std::to_string(event + 1));
            skill_row.aura_event_func[event] = number("auraeventfunc" + std::to_string(event + 1));
        }
        skill_row.prgdam = number("prgdam"); skill_row.seqnum = number("seqnum"); skill_row.seqinput = number("seqinput"); skill_row.seqtrans = text("seqtrans");
        for (int i = 0; i < 3; ++i) {
            skill_row.prgfunc[std::size_t(i)] = d2d::rules::ServerDoFunction(number("srvprgfunc" + std::to_string(i + 1)));
            skill_row.prgcalc[std::size_t(i)] = calc("prgcalc" + std::to_string(i + 1));
        }
        skill_row.prgstack = text("prgstack") == "1";
        skill_row.finishing = text("finishing") == "1";
        skill_row.srvmissileb = text("srvmissileb"); skill_row.srvmissilec = text("srvmissilec");
        skill_row.edmg_sym = calc("EDmgSymPerCalc"); skill_row.elen_sym = calc("ELenSymPerCalc"); skill_row.dmg_sym = calc("DmgSymPerCalc");
        for (std::size_t class_index = 0; class_index < 7; ++class_index)
            if (skill_row.cls == d2d::rules::kClassCode[class_index]) skill_tables.class_ids[class_index].push_back(id);
        if (const auto found = desc_row.find(skill_row.desc); found != desc_row.end()) {
            skill_row.page = num(skill_desc.get(found->second, "SkillPage"));
            skill_row.list_row = num(skill_desc.get(found->second, "ListRow"));
            skill_row.list_pos = num(skill_desc.get(found->second, "ListPool"));
            skill_row.icon = num(skill_desc.get(found->second, "IconCel"));
            skill_row.str_name = skill_desc.get(found->second, "str name");
            skill_row.str_alt = skill_desc.get(found->second, "str alt");
            skill_row.descdam = num(skill_desc.get(found->second, "descdam"));
            skill_row.descatt = num(skill_desc.get(found->second, "descatt"));
            skill_row.str_long = skill_desc.get(found->second, "str long");
            skill_row.str_short = skill_desc.get(found->second, "str short");
            skill_row.str_mana = skill_desc.get(found->second, "str mana");
            for (std::size_t slot = 0; slot < 3; ++slot) skill_row.desc_missile[slot] = skill_desc.get(found->second, "descmissile" + std::to_string(slot + 1));
            const auto desc_calc = [&](const std::string& column, d2d::rules::Calc& into) {
                if (const auto expression = skill_desc.get(found->second, column); !expression.empty()) {
                    std::string err;
                    into = d2d::rules::compile_calc(expression, skill_tables.names, &err);
                    ++calcs;
                    if (!err.empty()) bad.push_back(std::string(text("skill")) + " " + column + ": " + err);
                }
            };
            desc_calc("ddam calc1", skill_row.ddam_calc1);
            desc_calc("ddam calc2", skill_row.ddam_calc2);
            skill_row.described = true;
            for (std::size_t charges = 0; charges < 3; ++charges) {
                const auto prefix = "p" + std::to_string(charges + 1) + "dm";
                desc_calc(prefix + "min", skill_row.prg_dmg_min[charges]);
                desc_calc(prefix + "max", skill_row.prg_dmg_max[charges]);
                const auto prg_element = std::ranges::find(kEl, skill_desc.get(found->second, prefix + "elem"));
                skill_row.prg_dmg_elem[charges] = prg_element == kEl.end() || prg_element - kEl.begin() >= 5 ? -1 : int(prg_element - kEl.begin());
            }
            for (std::size_t line = 0; line < skill_row.desc_lines.size(); ++line) {
                const auto [prefix, line_number] = line < 6 ? std::pair{ std::string("desc"), line + 1 } : line < 10 ? std::pair{ std::string("dsc2"), line - 5 } : std::pair{ std::string("dsc3"), line - 9 };
                const auto suffix = std::to_string(line_number);
                auto& desc_line = skill_row.desc_lines[line];
                desc_line.func = num(skill_desc.get(found->second, prefix + "line" + suffix));
                if (desc_line.func == 0) continue;
                desc_line.text_a = skill_desc.get(found->second, prefix + "texta" + suffix);
                desc_line.text_b = skill_desc.get(found->second, prefix + "textb" + suffix);
                desc_calc(prefix + "calca" + suffix, desc_line.calc_a);
                desc_calc(prefix + "calcb" + suffix, desc_line.calc_b);
            }
        }
    }
    for (auto& [name, missile_info] : game_data.missiles)      // a missile's synergy calcs name skills
        if (!missile_info.dmg_sym_text.empty()) {
            std::string err;
            missile_info.dmg_sym = d2d::rules::compile_calc(missile_info.dmg_sym_text, skill_tables.names, &err);
            ++calcs;
            if (!err.empty()) bad.push_back(name + " DmgSymPerCalc: " + err);
        }
    for (auto& [name, missile_info] : game_data.missiles)
        if (!missile_info.edmg_sym_text.empty()) {
            std::string err;
            missile_info.edmg_sym = d2d::rules::compile_calc(missile_info.edmg_sym_text, skill_tables.names, &err);
            ++calcs;
            if (!err.empty()) bad.push_back(name + " EDmgSymPerCalc: " + err);
        }
    for (auto& [name, missile_info] : game_data.missiles)
        if (!missile_info.hit_calc_text.empty()) {
            std::string err;
            missile_info.hit_calc = d2d::rules::compile_calc(missile_info.hit_calc_text, skill_tables.names, &err);
            ++calcs;
            if (!err.empty()) bad.push_back(name + " SHitCalc1: " + err);
        }
    for (auto& [name, missile_info] : game_data.missiles)
        if (!missile_info.srv_calc_text.empty()) {
            std::string err;
            missile_info.srv_calc = d2d::rules::compile_calc(missile_info.srv_calc_text, skill_tables.names, &err);
            ++calcs;
            if (!err.empty()) bad.push_back(name + " SrvCalc1: " + err);
        }
    for (auto& [name, missile_info] : game_data.missiles)
        if (missile_info.clt_do == 3 && !missile_info.clt_calc_text.empty()) {
            std::string err;
            missile_info.clt_calc = d2d::rules::compile_calc(missile_info.clt_calc_text, skill_tables.names, &err);
            ++calcs;
            if (!err.empty()) bad.push_back(name + " CltCalc1: " + err);
        }
    for (auto& [name, missile_info] : game_data.missiles)
        if (!missile_info.dmg_calc_text.empty()) {
            const auto& operands = skill_tables.names.miss_operands;
            const auto operand = std::ranges::find(operands, missile_info.dmg_calc_text);
            ++calcs;
            if (operand != operands.end()) missile_info.dmg_calc = int(operand - operands.begin());
            else if (missile_info.dmg_calc_text.starts_with('#')) {   // read from Missiles.bin: its one misscalc operand
                d2d::rules::CalcNames by_misscalc;
                by_misscalc.operands = operands;
                by_misscalc.miss_operands = operands;
                const auto decoded = d2d::rules::compile_calc(missile_info.dmg_calc_text, by_misscalc);
                if (decoded.code.size() == 1 && decoded.code[0].opcode == d2d::rules::Calc::Operand) missile_info.dmg_calc = decoded.code[0].operand1;
                else bad.push_back(name + " DmgCalc1: " + missile_info.dmg_calc_text);
            } else bad.push_back(name + " DmgCalc1: " + missile_info.dmg_calc_text);
        }
    for (auto& [name, missile_info] : game_data.missiles) {
        if (missile_info.missile_skill) continue;
        if (missile_info.skill.empty()) { missile_info.weapon_share = missile_info.src_damage & 0xff; continue; }
        const auto found = skill_tables.by_name.find(missile_info.skill);
        const auto* row = found != skill_tables.by_name.end() ? skill_tables.get(found->second) : nullptr;
        missile_info.weapon_share = row && (missile_info.src_damage & 0xff) != 0xff ? row->srcdam_raw & 0xff : 0;
    }
    d2d::log::info("  Skills: {} rows, {} calcs, {} unreadable", skill_tables.rows.size(), calcs, bad.size());
    for (const auto& failed : bad) d2d::log::info("  not implemented: calc {}", failed);
    // FUN_005c9480 (do 18) -> FUN_005c6dc0: a self state takes its skill's passivestats too, Fade's stat 181.
    for (const auto& skill : game_data.skills.rows)
        if (skill.srvdofunc == d2d::rules::ServerDoFunction::kSelfState && std::ranges::contains(skill.passive_stat, int(d2d::d2s::kFade)))
            game_data.fade_states.push_back(skill.aurastate);
}

// Act 1 town NPCs from the DS1's type-1 objects: id -> MonPreset.txt
// (Act 1 rows) Place -> MonStats row (by Id) -> its MonStatsEx's MonStats2
// row (monster_npc).
// Positions are in subtiles; a unit stands at its subtile's centre.
// Other towns come in through ds1_units. Every camp monster is made in mode
// 1 (NU) and its place_* markers make nothing: game.exe's populate of the
// camp (FUN_0052d0f0) makes the same 13, checked at seed 0x1234.
void load_npcs(GameData& game_data, const d2d::mpq::Stack& mpqs) {
    auto txt = [&](const char* name) {
        auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + name + ".txt");
        return bytes ? d2d::txt::Table(*bytes, false, std::string(name) + ".txt") : d2d::txt::Table{};
    };
    const auto preset = txt("MonPreset"), monstats = txt("MonStats"), ms2 = txt("MonStats2");
    if (preset.size() == 0 || ms2.size() == 0) return;
    std::vector<std::size_t> act1;
    for (std::size_t row = 0; row < preset.size(); ++row)
        if (preset.get(row, "Act") == "1") act1.push_back(row);
    const auto ms2_row = id_rows(ms2), ms_row = id_rows(monstats);
    auto monster = [&](std::size_t row) { return monster_npc(game_data, monstats, ms2, ms2_row, row); };
    for (const auto& object : game_data.town.ds1.objects()) {
        if (object.type != d2d::rules::unit_type::kMonster || object.id < 0 || std::size_t(object.id) >= act1.size()) continue;
        const std::string place(preset.get(act1[std::size_t(object.id)], "Place"));
        const auto found = ms_row.find(place);
        if (found == ms_row.end()) continue;            // place_* markers etc.
        // FUN_0054e490: a critter (MonStats2 flag 0xd: the camp's chickens) is never made.
        if (const auto ex_row = ms2_row.find(std::string(monstats.get(found->second, "MonStatsEx"))); ex_row != ms2_row.end() && ms2.get(ex_row->second, "critter") == "1") continue;
        auto npc = monster(found->second);
        if (npc.code.empty()) continue;
        npc.x = (float(object.x) + 0.5f) / 5;
        npc.y = (float(object.y) + 0.5f) / 5;
        for (const auto& point : object.path) {
            npc.path.emplace_back((float(point.x) + 0.5f) / 5, (float(point.y) + 0.5f) / 5);
            npc.actions.push_back(point.action);
        }
        game_data.town.npcs.push_back(std::move(npc));
    }

    // Mercenaries: hireling.txt (LoD rows, Version 100) by Id -> the MonStats
    // row whose hcIdx is its Class; name keys run from NameFirst.
    if (const auto hire = txt("hireling"); hire.size() > 0) {
        std::unordered_map<std::string, int> hire_desc;                 // hiredesc.txt's Code: its row
        if (const auto descs = txt("hiredesc"); descs.size() > 0)
            for (std::size_t row_index = 0; row_index < descs.size(); ++row_index) hire_desc.emplace(std::string(descs.get(row_index, "Code")), int(row_index));
        std::unordered_map<int, std::size_t> by_hc;
        for (std::size_t row_index = 0; row_index < monstats.size(); ++row_index) by_hc.emplace(std::atoi(std::string(monstats.get(row_index, "hcIdx")).c_str()), row_index);
        for (std::size_t row_index = 0; row_index < hire.size(); ++row_index) {
            if (hire.get(row_index, "Version") != "100") continue;
            const int id = std::atoi(std::string(hire.get(row_index, "Id")).c_str());
            const auto found = by_hc.find(std::atoi(std::string(hire.get(row_index, "Class")).c_str()));
            if (found == by_hc.end() || game_data.mercs.contains(id)) continue;
            auto npc = monster(found->second);
            if (npc.code.empty()) continue;
            const auto desc = hire_desc.find(std::string(hire.get(row_index, "HireDesc")));
            game_data.mercs.emplace(id, GameData::Merc{ std::move(npc), std::string(hire.get(row_index, "NameFirst")), desc != hire_desc.end() ? desc->second : 0 });
        }
    }
    game_data.mon_seqs.clear();                               // loaded again with the rest: not twice over
    if (const auto sequences = txt("MonSeq"); sequences.size() > 0)
        for (std::size_t row_index = 0; row_index < sequences.size(); ++row_index)
            game_data.mon_seqs[std::string(sequences.get(row_index, "sequence"))].push_back(
                { std::string(sequences.get(row_index, "mode")), std::atoi(std::string(sequences.get(row_index, "frame")).c_str()),
                  std::atoi(std::string(sequences.get(row_index, "event")).c_str()) });

    // Type-2 objects: id -> objects.txt Id through game.exe's own preset
    // table (obj_preset.hpp), then that row's Token and layer flags. Start
    // mode: mode 0 as made, then what its InitFn sets (add_object).
    const auto objects = txt("objects");
    // Shrines.txt, and each level's area level (chests' treasure class).
    const auto shr = txt("Shrines"), lvs = txt("Levels");
    auto num = [](std::string_view text) { return std::atoi(std::string(text).c_str()); };
    for (std::size_t row_index = 0; row_index < shr.size(); ++row_index) {
        auto number = [&](const char* column) { return num(shr.get(row_index, column)); };
        game_data.shrines.push_back({ number("Code"), number("Arg0"), number("Arg1"), number("Duration in frames"), number("reset time in minutes"), number("effectclass"), number("LevelMin") });
    }
    for (std::size_t row_index = 0; row_index < lvs.size(); ++row_index) {
        const int id = num(lvs.get(row_index, "Id"));
        if (id < 0 || id > 1000) continue;
        if (std::size_t(id) >= game_data.area_level.size()) game_data.area_level.resize(std::size_t(id) + 1);
        game_data.level_quest.resize(std::max(game_data.level_quest.size(), std::size_t(id) + 1));
        game_data.level_quest[std::size_t(id)] = { num(lvs.get(row_index, "QuestFlag")), num(lvs.get(row_index, "QuestFlagEx")) };
        game_data.area_level[std::size_t(id)] = { num(lvs.get(row_index, "MonLvl1Ex")), num(lvs.get(row_index, "MonLvl2Ex")), num(lvs.get(row_index, "MonLvl3Ex")), num(lvs.get(row_index, "MonLvl1")) };
    }
    std::unordered_map<std::string, std::size_t> obj_row;
    for (std::size_t row_index = 0; row_index < objects.size(); ++row_index) obj_row.emplace(std::string(objects.get(row_index, "Id")), row_index);
    auto rgn = object_seed(game_data.map_seed);
    auto add = [&](Level& into, int oid, int spot_x, int spot_y) { add_object(game_data, objects, obj_row, into, oid, spot_x, spot_y, rgn); };
    {                                               // a chest trap's fires (5 / 7: objects 162 and 160)
        Level tmp;
        add(tmp, 162, 0, 0);
        add(tmp, 160, 0, 0);
        for (std::size_t k = 0; k < tmp.npcs.size() && k < 2; ++k) game_data.trap_fires[k] = std::move(tmp.npcs[k]);
        Level glow_level;
        add(glow_level, 131, 0, 0);                           // the afterglow (InitFn 59, FUN_005bd390): plays mode 1
        if (!glow_level.npcs.empty()) { game_data.afterglow = std::move(glow_level.npcs[0]); game_data.afterglow.mode = "OP"; }
        d2d::rules::Rng river_seed{ 0 };                      // none of the three rolls (InitFn 0, no PreOperate)
        for (std::size_t step = 0; step < game_data.river_objects.size(); ++step)
            if (auto river = object_npc(game_data, objects, obj_row, d2d::rules::level_ids::kRogueEncampment, d2d::rules::object_ids::kRiver1 + int(step), 0, 0, river_seed))
                game_data.river_objects[step] = std::move(*river);
        // Each look on its own: a row missing from objects.txt loses only that one.
        const auto portal = [&](int oid, Npc& look) { Level one; add(one, oid, 0, 0); if (!one.npcs.empty()) look = std::move(one.npcs[0]); };
        portal(59, game_data.town_portal);                    // the town portal
        portal(60, game_data.red_portal);                     // the permanent (red) one
        portal(100, game_data.duriel_portal);                 // the true tomb's way down (FUN_0059d870)
        portal(189, game_data.cain_portal);                   // Cain's
    }
    for (const auto& object : game_data.town.ds1.objects())
        if (object.type == d2d::rules::unit_type::kObject && object.id >= 0 && object.id < 150) add(game_data.town, kObjPreset[0][std::size_t(object.id)], object.x, object.y);   // act 1

    // What a level build reads later (build_level).
    if (game_data.builder) {
        game_data.builder->objects = objects;
        game_data.builder->obj_row = std::move(obj_row);
        game_data.builder->levels = lvs;
        game_data.builder->sound_env = txt("SoundEnviron");
    }

    // Each unit's camp room (8x8 tiles, row by row, the DS1's edge column
    // left out), where it's made as the room populates (populate).
    for (auto& npc : game_data.town.npcs) npc.room = int(npc.y) / 8 * ((game_data.town.ds1.width() + 6) / 8) + int(npc.x) / 8;
    stamp_footprints(game_data.town);

    // Deckard Cain (cain5, hcIdx 265 = 0x109, whose menu has "identify
    // items"), in camp once Act 1 quest 4 is done. Every way he comes (the
    // rescue, FUN_005944f0; a join with the quest done, FUN_00597030; the
    // way into town, FUN_00596de0) makes him at the camp's "cain start
    // position" (object 385, DS1 preset 110: its InitFn 54, FUN_005940e0,
    // keeps its x / y at +0x84 / +0x88). FUN_00592960 finds a size-2 spot
    // there (FUN_00545340(2, 0x100, .., 100) at 0x5929fe), then makes him
    // within 5 of it (FUN_005b2f20 at 0x592a2e).
    // The radius-5 placement on the room's seed and its retries run as he
    // comes (World::place_camp_cain); this is the free spot they start from.
    // A camp without the object keeps the town start + 3 subtiles (game.exe makes none).
    const auto cain_start = std::ranges::find_if(game_data.town.ds1.objects(), [](const auto& object) {
        return object.type == d2d::rules::unit_type::kObject && object.id >= 0 && object.id < 150
            && kObjPreset[0][std::size_t(object.id)] == d2d::rules::object_ids::kCainStart;
    });
    for (std::size_t row_index = 0; row_index < monstats.size() && game_data.town.start.first >= 0; ++row_index) {
        if (monstats.get(row_index, "hcIdx") != std::to_string(d2d::rules::monster_ids::kCampCain)) continue;
        auto npc = monster(row_index);
        if (npc.code.empty()) break;
        npc.quest = 4;
        if (cain_start != game_data.town.ds1.objects().end()) {
            int spot_x = cain_start->x, spot_y = cain_start->y;
            if (const auto spot = game_data.town.free_area(spot_x, spot_y, 2, 0x100, 100)) std::tie(spot_x, spot_y) = *spot;
            npc.x = (float(spot_x) + 0.5f) / 5;
            npc.y = (float(spot_y) + 0.5f) / 5;
        } else {
            std::tie(npc.x, npc.y) = game_data.town.nearest_free(game_data.town.start.first + 0.6f, game_data.town.start.second + 0.6f);
        }
        game_data.town.npcs.push_back(std::move(npc));
        break;
    }
}

// Excel tables + the derived composite data: the component table and each
// class's starting-gear appearance (CharStats.txt item1..: "rarm" item in
// the right hand, a "larm" shield on the shield layer; body parts "lit").
void load_tables(GameData& game_data, const d2d::mpq::Stack& mpqs) {
    auto txt = [&](const char* name) {
        auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + name + ".txt");
        return bytes ? d2d::txt::Table(*bytes, false, std::string(name) + ".txt") : d2d::txt::Table{};
    };
    const auto types = txt("ItemTypes"), weapons = txt("weapons"), armor = txt("armor"),
               misc = txt("misc"), charstats = txt("CharStats");
    if (types.size() == 0 || weapons.size() == 0) return;
    game_data.comp = d2d::compcode::build(types, weapons, armor, misc);
    game_data.item_pieces = d2d::compcode::pieces(weapons, armor, misc);
    auto col = [&](const char* name, const char* column, bool all) {
        std::vector<std::string> values;
        if (auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + name + ".txt")) {
            const d2d::txt::Table table(*bytes, all, std::string(name) + ".txt");
            for (std::size_t row = 0; row < table.size(); ++row) values.emplace_back(table.get(row, column));
        }
        return values;
    };
    game_data.item_colours = { col("Colors", "Code", false), col("UniqueItems", "chrtransform", false), col("SetItems", "chrtransform", false),
                           col("MagicPrefix", "transformcolor", true), col("MagicSuffix", "transformcolor", true), col("AutoMagic", "transformcolor", true),
                           d2d::compcode::gem_colours(types, misc, txt("gems")), col("UniqueItems", "invtransform", false),
                           col("SetItems", "invtransform", false) };
    int transform = 1;
    for (const char* name : { "grey", "grey2", "gold", "brown", "greybrown", "invgrey", "invgrey2", "invgreybrown" })   // 0x600b80
        // 0x505470, 0x505550, 0x6009c0
        if (auto bytes = mpqs.try_read(std::string(R"(data\global\items\palette\)") + name + ".dat"); bytes && bytes->size() >= 21 * 256) {
            const auto* colormap = reinterpret_cast<const std::uint8_t*>(bytes->data());
            game_data.colormaps[std::size_t(transform++)].assign(colormap, colormap + 21 * 256);
        } else ++transform;
    game_data.item_types.emplace(types);
    std::unordered_map<std::string, int> overlay_by_name;   // the first row of each name, "null" files too
    if (const auto overlay_table = txt("Overlay"); overlay_table.size() > 0)
        for (std::size_t row = 0; row < overlay_table.size(); ++row) {
            auto number = [&](const char* column) { return std::atoi(std::string(overlay_table.get(row, column)).c_str()); };
            GameData::OverlayInfo overlay;
            overlay.file = std::string(overlay_table.get(row, "Filename"));
            overlay.frames = std::max(number("Frames"), 1); overlay.x = number("Xoffset"); overlay.y = number("Yoffset"); overlay.rate = number("AnimRate");
            overlay.trans = number("Trans"); overlay.radius = number("Radius"); overlay.init_radius = number("InitRadius"); overlay.light_colour = { std::uint8_t(number("Red")), std::uint8_t(number("Green")), std::uint8_t(number("Blue")) }; overlay.predraw = number("PreDraw") != 0;
            overlay.height = { number("Height1"), number("Height2"), number("Height3"), number("Height4") };
            const auto [kept, fresh] = game_data.overlays.emplace(std::string(overlay_table.get(row, "overlay")), std::move(overlay));
            game_data.overlay_rows.push_back(!fresh || kept->second.file.empty() || kept->second.file == "null" ? nullptr : &kept->second);
            game_data.overlay_timing.push_back({ std::max(number("Frames"), 1), number("AnimRate"), number("1ofN") });
            if (fresh) overlay_by_name.emplace(kept->first, int(row));
        }
    auto overlay = [&](std::string_view name) -> const GameData::OverlayInfo* {
        const auto found = game_data.overlays.find(std::string(name));
        return found == game_data.overlays.end() || found->second.file.empty() || found->second.file == "null" ? nullptr : &found->second;
    };
    // A mod's param as FUN_006336a0 looks it up once no skill has it: a MonType row, then a States one.
    const auto param_rows = [&](const d2d::txt::Table& table, const char* column) {
        for (std::size_t row = 0; row < table.size(); ++row)
            if (const auto name = table.get(row, column); !name.empty()) game_data.rules.param_row.emplace(d2d::rules::lower_case(name), int(row));
    };
    param_rows(txt("MonType"), "type");
    param_rows(txt("States"), "state");
    struct StateSounds { std::string state, on, off; };
    std::vector<StateSounds> state_sounds;     // resolved once Sounds.txt is in, below
    if (const auto states_table = txt("States"); states_table.size() > 0)
        for (std::size_t row = 0; row < states_table.size(); ++row) {
            GameData::StateInfo state;
            const auto shift = states_table.get(row, "colorshift");
            state.shift = shift.empty() ? -1 : std::atoi(std::string(shift).c_str());
            state.pri = std::atoi(std::string(states_table.get(row, "colorpri")).c_str());
            state.group = std::atoi(std::string(states_table.get(row, "group")).c_str());
            state.curse = states_table.get(row, "curse") == "1";
            state.remhit = states_table.get(row, "remhit") == "1";
            state.restrict_form = states_table.get(row, "restrict") == "1";
            state.melee_only = states_table.get(row, "meleeonly") == "1";   // FUN_00618100's descriptor: bit 0x26 (0x61842d)
            state.row = int(row);
            state.aura = states_table.get(row, "aura") == "1";
            state.plr_stay_death = states_table.get(row, "plrstaydeath") == "1";
            state.mon_stay_death = states_table.get(row, "monstaydeath") == "1";
            state.boss_stay_death = states_table.get(row, "bossstaydeath") == "1";
            for (int k = 0; k < 4; ++k) state.over[std::size_t(k)] = overlay(states_table.get(row, ("overlay" + std::to_string(k + 1)).c_str()));
            state.cast = overlay(states_table.get(row, "castoverlay"));
            for (int k = 0; k < 5; ++k)
                if (const auto found = overlay_by_name.find(std::string(states_table.get(row, k < 4 ? ("overlay" + std::to_string(k + 1)).c_str() : "castoverlay")));
                    found != overlay_by_name.end())
                    state.rows[std::size_t(k)] = found->second;
            state.gfx_type = std::atoi(std::string(states_table.get(row, "gfxtype")).c_str());
            state.set_func = std::atoi(std::string(states_table.get(row, "setfunc")).c_str());
            state.rem_func = std::atoi(std::string(states_table.get(row, "remfunc")).c_str());
            state.gfx_class = std::atoi(std::string(states_table.get(row, "gfxclass")).c_str());
            state_sounds.push_back({ std::string(states_table.get(row, "state")), std::string(states_table.get(row, "onsound")), std::string(states_table.get(row, "offsound")) });
            for (const auto& [bit, blue, red] : { std::tuple{ d2d::rules::kPanelDefense, "armblue", "armred" }, std::tuple{ d2d::rules::kPanelFire, "rfblue", "rfred" },
                                                  std::tuple{ d2d::rules::kPanelCold, "rcblue", "rcred" }, std::tuple{ d2d::rules::kPanelLightning, "rlblue", "rlred" },
                                                  std::tuple{ d2d::rules::kPanelPoison, "rpblue", "rpred" }, std::tuple{ d2d::rules::kPanelAttack, "attblue", "attred" },
                                                  std::tuple{ d2d::rules::kPanelDamage, "damblue", "damred" } }) {
                if (states_table.get(row, blue) == "1") state.panel_blue |= bit;
                if (states_table.get(row, red) == "1") state.panel_red |= bit;
            }
            state.item_type = std::string(states_table.get(row, "itemtype"));
            const std::string trans(states_table.get(row, "itemtrans"));
            for (std::size_t colour = 0; colour < game_data.item_colours.codes.size(); ++colour) if (!trans.empty() && game_data.item_colours.codes[colour] == trans) state.item_colour = int(colour);
            // FUN_00618100 builds the list with FUN_00611dc0: each row whose flags (+0x10) have bit 16, disguise (its descriptor at 0x6183d5).
            if (states_table.get(row, "disguise") == "1") game_data.disguise_rows.push_back(int(row));
            game_data.state_names.emplace_back(states_table.get(row, "state"));
            game_data.states.emplace(std::string(states_table.get(row, "state")), std::move(state));
        }
    if (auto bytes = mpqs.try_read(R"(data\global\palette\ACT1\Pal.pl2)"); bytes && bytes->size() >= 0x53500 + 111 * 256) {
        const auto* shifts = reinterpret_cast<const std::uint8_t*>(bytes->data()) + 0x53500;
        game_data.colour_shifts.assign(shifts, shifts + 111 * 256);
    }

    // Char panel: next-level experience (row "<level>", same for every
    // class) and the expansion's resistance penalty per difficulty.
    // A cell that isn't a number reads as 0, as every other table's here (std::atoi), rather than
    // throwing out of the whole load: a modded table's blank or text cell stopped it before the
    // monsters loaded, and the game ran on with half its data (Sentry issue 164755631).
    // A level past kMaxExperienceRow, or one that isn't a number in range, is skipped, so a bad one can't size
    // the tables. `whole` says whether the cell held a number (std::from_chars: an overflow is no number, not UB).
    constexpr std::size_t kMaxExperienceRow = 255;
    auto whole = [](std::string_view text) -> std::optional<long long> {
        while (!text.empty() && (text.front() == ' ' || text.front() == '\t')) text.remove_prefix(1);
        if (text.starts_with('+')) text.remove_prefix(1);
        long long value = 0;
        if (std::from_chars(text.data(), text.data() + text.size(), value).ec != std::errc{}) return std::nullopt;
        return value;
    };
    auto cell = [&](std::string_view text) { return whole(text).value_or(0); };
    auto int_cell = [&](std::string_view text) { return int(std::clamp<long long>(cell(text), INT_MIN, INT_MAX)); };
    if (const auto experience_table = txt("experience"); experience_table.size() > 0) {
        for (std::size_t row = 0; row < experience_table.size(); ++row) {
            if (const auto level_text = experience_table.get(row, "Level"); !level_text.empty() && level_text[0] >= '0' && level_text[0] <= '9') {
                const auto parsed = whole(level_text);
                if (!parsed || *parsed > std::int64_t(kMaxExperienceRow)) continue;
                const auto level = std::size_t(*parsed);
                if (level >= game_data.exp_next.size()) game_data.exp_next.resize(level + 1, -1);
                game_data.exp_next[level] = cell(experience_table.get(row, "Amazon"));
                if (level >= game_data.exp_ratio.size()) game_data.exp_ratio.resize(level + 1, 0);
                game_data.exp_ratio[level] = int_cell(experience_table.get(row, "ExpRatio"));
            } else if (level_text == "MaxLvl") {
                // ExpRatio: any number (0, or one past 31, doesn't scale: rules::exp_ratio_apply); the level only a
                // positive one, as its 0 would award no kill experience. Else the default stays.
                if (const auto shift = whole(experience_table.get(row, "ExpRatio")))
                    game_data.exp_ratio_shift = int(std::clamp<long long>(*shift, INT_MIN, INT_MAX));
                else d2d::log::warn("Experience.txt MaxLvl: ExpRatio isn't a number; using {}", game_data.exp_ratio_shift);
                if (const auto most = whole(experience_table.get(row, "Amazon")); most && *most > 0)
                    game_data.max_level = int(std::min<long long>(*most, kMaxExperienceRow));
                else d2d::log::warn("Experience.txt MaxLvl: Amazon isn't a positive level; using {}", game_data.max_level);
            }
        }
        d2d::rules::fill_exp_gaps(game_data.exp_next);
    }
    if (const auto pet_table = txt("PetType"); pet_table.size() > 0)
        for (std::size_t row = 0; row < pet_table.size(); ++row) {
            GameData::PetType pet;
            pet.type = std::string(pet_table.get(row, "pet type"));
            const auto get = [&](const std::string& column) { return std::string(pet_table.get(row, column)); };
            pet.automap = get("automap") == "1";
            pet.unsummon = get("unsummon") == "1";
            pet.warp = get("warp") == "1";
            pet.range = get("range") == "1";
            pet.group = std::atoi(get("group").c_str());
            pet.base_max = std::atoi(get("basemax").c_str());
            pet.draw_life = get("drawhp") == "1";
            pet.icon_type = std::atoi(get("icontype").c_str());
            pet.name = get("name");
            pet.base_icon = get("baseicon");
            for (std::size_t i = 0; i < pet.class_icons.size(); ++i)
                pet.class_icons[i] = { get("mclass" + std::to_string(i + 1)).empty() ? -1 : std::atoi(get("mclass" + std::to_string(i + 1)).c_str()),
                                       get("micon" + std::to_string(i + 1)) };
            game_data.pet_types.push_back(std::move(pet));
        }
    if (const auto difficulty_table = txt("DifficultyLevels"); difficulty_table.size() >= 3)
        for (std::size_t row = 0; row < 3; ++row) {
            game_data.resist_penalty[row] = cell(difficulty_table.get(row, "ResistPenalty"));
            game_data.cold_divisor[row] = std::atoi(std::string(difficulty_table.get(row, "MonsterColdDivisor")).c_str());
            game_data.static_field_min[row] = std::atoi(std::string(difficulty_table.get(row, "StaticFieldMin")).c_str());
            game_data.curse_divisor[row] = std::atoi(std::string(difficulty_table.get(row, "AiCurseDivisor")).c_str());
            game_data.freeze_divisor[row] = std::atoi(std::string(difficulty_table.get(row, "MonsterFreezeDivisor")).c_str());
            game_data.life_steal_divisor[row] = std::atoi(std::string(difficulty_table.get(row, "LifeStealDivisor")).c_str());
            game_data.mana_steal_divisor[row] = std::atoi(std::string(difficulty_table.get(row, "ManaStealDivisor")).c_str());
            game_data.hireling_boss_pct[row] = std::atoi(std::string(difficulty_table.get(row, "HireableBossDamagePercent")).c_str());
        }

    // Items. ItemStatCost.txt only exists in the 1.14d patch data.
    if (const auto isc = txt("ItemStatCost"); isc.size() > 0) {
        game_data.item_tables = d2d::d2s::ItemTables::from(isc, armor, weapons, misc, &types);
        game_data.item_tables->max_level = game_data.max_level;
    }
    for (const auto* table : { &weapons, &armor, &misc })
        for (std::size_t row = 0; row < table->size(); ++row)
            game_data.rules.item_info[std::string(table->get(row, "code"))] = {
                std::string(table->get(row, "invfile")),
                std::max(1, std::atoi(std::string(table->get(row, "invwidth")).c_str())),
                std::max(1, std::atoi(std::string(table->get(row, "invheight")).c_str())),
                std::string(table->get(row, "namestr")), std::string(table->get(row, "type")),
                table == &armor ? 1 : table == &weapons ? 2 : 0,
                table == &armor && !table->get(row, "belt").empty() ? std::atoi(std::string(table->get(row, "belt")).c_str()) : -1,
                table == &weapons && table->get(row, "2handed") == "1", table == &weapons && table->get(row, "1or2handed") == "1",
                std::atoi(std::string(table->get(row, "reqstr")).c_str()), std::atoi(std::string(table->get(row, "reqdex")).c_str()),
                std::atoi(std::string(table->get(row, "levelreq")).c_str()), std::string(table->get(row, "flippyfile")),
                std::string(table->get(row, "dropsound")), std::atoi(std::string(table->get(row, "dropsfxframe")).c_str()),
                std::string(table->get(row, "usesound")),
                table == &weapons ? std::atoi(std::string(table->get(row, "rangeadder")).c_str()) : 0,
                std::string(table->get(row, "uniqueinvfile")), std::string(table->get(row, table->col("setinvfile"))),   // misc.txt has no setinvfile
                table->get(row, "transparent") == "1" ? std::atoi(std::string(table->get(row, "transtbl")).c_str()) : -1 };
    std::vector<std::string> type_order;
    for (std::size_t row = 0; row < types.size(); ++row) {
        const std::string code(types.get(row, "Code"));
        type_order.push_back(code);
        game_data.rules.types[code] = {
            { std::string(types.get(row, "Equiv1")), std::string(types.get(row, "Equiv2")) },
            { d2d::rules::body_slot(types.get(row, "BodyLoc1")), d2d::rules::body_slot(types.get(row, "BodyLoc2")) },
            std::string(types.get(row, "Class")), types.get(row, "Beltable") == "1",
            types.get(row, "Magic") == "1", types.get(row, "Rare") == "1", types.get(row, "Normal") == "1",
            types.get(row, "TreasureClass") == "1", std::atoi(std::string(types.get(row, "Rarity")).c_str()) };
        auto& item_type = game_data.rules.types[code];
        item_type.throwable = types.get(row, "Throwable") == "1";
        item_type.reload = std::atoi(std::string(types.get(row, "Reload")).c_str()) != 0;
        item_type.reequip = std::atoi(std::string(types.get(row, "ReEquip")).c_str()) != 0;
        item_type.repair = types.get(row, "Repair") == "1";
        item_type.shoots = std::string(types.get(row, "Shoots"));
        item_type.quiver = std::string(types.get(row, "Quiver"));
        const auto page = types.get(row, "StorePage");
        item_type.store_page = page == "armo" ? 0 : page == "weap" ? 1 : page == "misc" ? 3 : -1;
        item_type.autostack = types.get(row, "AutoStack") == "1";
        item_type.max_sock = { std::atoi(std::string(types.get(row, "MaxSock1")).c_str()), std::atoi(std::string(types.get(row, "MaxSock25")).c_str()),
                               std::atoi(std::string(types.get(row, "MaxSock40")).c_str()) };
        static constexpr std::string_view kStaffCls[] = { "ama", "sor", "nec", "pal", "bar", "dru", "ass" };
        item_type.staff_mods = int(std::ranges::find(kStaffCls, types.get(row, "StaffMods")) - std::begin(kStaffCls));
        item_type.var_inv_gfx = std::atoi(std::string(types.get(row, "VarInvGfx")).c_str());
    }
    // The hover text's columns (GameData::ItemDesc).
    for (const auto* table : { &weapons, &armor, &misc })
        for (std::size_t row = 0; row < table->size(); ++row) {
            auto number = [&](const char* column) { return std::atoi(std::string(table->get(row, column)).c_str()); };
            static constexpr std::pair<std::string_view, int> kSpellStat[] = { { "hitpoints", 6 }, { "mana", 8 }, { "manarecovery", 26 }, { "hpregen", 74 } };
            auto& desc = game_data.item_desc[std::string(table->get(row, "code"))];
            desc.wclass = std::string(table->get(row, "wclass"));
            if (table == &weapons) desc.dam = { number("mindam"), number("maxdam"), number("2handmindam"), number("2handmaxdam"), number("minmisdam"), number("maxmisdam") };
            desc.nodurability = number("nodurability") != 0;
            if (table != &misc) continue;
            desc.spell_desc = number("spelldesc");
            desc.spell_str = std::string(table->get(row, "spelldescstr"));
            desc.spell_calc = calc_number(table->get(row, "spelldesccalc"));   // a calc (type 0x19, +0xb8); every 1.14d row is a plain number (20..320)
            for (const auto& [name, id] : kSpellStat) if (table->get(row, "stat1") == name) desc.spell_stat = id;
        }
    {
        static constexpr const char* kVendorCol[17] = { "Akara", "Gheed", "Charsi", "Fara", "Lysander", "Drognan",
            "Hralti", "Alkor", "Ormus", "Elzix", "Asheara", "Cain", "Halbu", "Jamella", "Malah", "Larzuk", "Drehya" };
        std::vector<d2d::rules::AutoBase> auto_bases;   // the auto classes' candidates, items-table order
        for (const auto* table : { &weapons, &armor, &misc })
            for (std::size_t row = 0; row < table->size(); ++row)
                if (table->get(row, "spawnable") == "1" && std::atoi(std::string(table->get(row, "quest")).c_str()) == 0)
                    auto_bases.push_back({ std::string(table->get(row, "code")), std::string(table->get(row, "type")), std::string(table->get(row, "type2")),
                                           std::atoi(std::string(table->get(row, "level")).c_str()) });
        for (const auto* table : { &weapons, &armor, &misc })                  // Items table order (the vendors' lists, FUN_00536d50)
            for (std::size_t row = 0; row < table->size(); ++row) {
                const std::string code(table->get(row, "code"));
                auto number = [&](const std::string& column) { return std::atoi(std::string(table->get(row, column)).c_str()); };
                const bool two = table == &weapons && table->get(row, "2handed") == "1" && table->get(row, "1or2handed") != "1";
                game_data.rules.item_base[code] = { table == &armor ? number("minac") : 0, table == &armor ? number("maxac") : 0, number("cost"),
                                          // armor.txt's first mindam/maxdam: a shield's smite, boots' kick damage
                                          table == &misc ? 0 : number(two ? "2handmindam" : "mindam"),
                                          table == &misc ? 0 : number(two ? "2handmaxdam" : "maxdam"),
                                          table == &misc ? 0 : d2d::rules::stat_bonus_percent(number("StrBonus")),
                                          table == &misc ? 0 : d2d::rules::stat_bonus_percent(number("DexBonus")),
                                          table == &misc ? 0 : number("speed"), table == &armor ? number("block") : 0,
                                          table->get(row, "stackable") == "1", number("level"),
                                          table == &misc ? 0 : number("durability"), number("gamble cost"), number("minstack"), number("maxstack"),
                                          std::string(table->get(row, "normcode")), std::string(table->get(row, "ubercode")),
                                          std::string(table->get(row, "ultracode")), std::string(table->get(row, "BetterGem")),
                                          number("bitfield1"), number("quest"), number("unique") > 0, number("spawnstack"),
                                          table == &misc ? 0 : number("rarity") };
                auto& base = game_data.rules.item_base[code];
                if (table == &weapons) { base.min_misdam = number("minmisdam"); base.max_misdam = number("maxmisdam"); }
                base.gem_sockets = number("gemsockets");
                base.gem_apply_type = number("gemapplytype");   // Items +0x13e (FUN_00629a00)
                // Items +0x13c (FUN_0062a180, a hitclass.txt row); armor.txt and misc.txt have no such column: 0.
                base.hit_class = table == &weapons ? d2d::rules::sound_ids::hit_class(table->get(row, "hit class")) : 0;
                if (table == &weapons) base.wclass = std::string(table->get(row, "wclass"));
                if (table == &weapons) base.wclass2 = std::string(table->get(row, "2handedwclass"));
                base.component = number("component");
                base.light = number("lightradius");
                base.auto_prefix = table == &misc ? 0 : number("auto prefix");
                base.nightmare_upgrade = std::string(table->get(row, "NightmareUpgrade"));
                base.hell_upgrade = std::string(table->get(row, "HellUpgrade"));
                base.magic_lvl = table == &misc ? 0 : number("magic lvl");
                base.has_inv = table->get(row, "hasinv") == "1";
                base.no_durability = table->get(row, "nodurability") == "1";
                base.useable = table->get(row, "useable") == "1";
                base.quest_diff = table->get(row, "questdiffcheck") == "1";
                base.max_1h = table == &misc ? 0 : number("maxdam");
                base.max_2h = table == &weapons ? number("2handmaxdam") : 0;
                base.min_1h = table == &misc ? 0 : number("mindam");
                base.min_2h = table == &weapons ? number("2handmindam") : 0;
                base.spawnable = table->get(row, "spawnable") == "1";
                base.skip_name = table->get(row, "SkipName") == "1";
                base.nameable = table->get(row, "Nameable") == "1";
                base.version = number("version");
                base.type2 = std::string(table->get(row, "type2"));
                base.qnt_warning = number("qntwarning");
                game_data.rules.item_order.push_back(code);
                if (table != &misc && table->get(row, "spawnable") == "1" && number("quest") == 0)
                    game_data.rules.stand_bases[table == &weapons ? 1 : 0].push_back(code);
                if (table->get(row, "spawnable") != "1") continue;
                for (std::size_t vendor = 0; vendor < 17; ++vendor) {
                    const std::string vendor_name = kVendorCol[vendor];
                    d2d::rules::VendorItem vendor_item{ code, number(vendor_name + "Min"), number(vendor_name + "Max"), number(vendor_name + "MagicMin"), number(vendor_name + "MagicMax"),
                                          number(vendor_name + "MagicLvl"), table->get(row, "PermStoreItem") == "1", number("level"), number("version"),
                                          (number("bitfield1") & 1) != 0 };
                    if (vendor_item.max > 0 || vendor_item.magic_max > 0) game_data.rules.vendor_items[vendor].push_back(std::move(vendor_item));
                }
            }
        // Potions (misc.txt stat1/calc1, stat2/calc2, len), autobelt.
        std::unordered_map<std::string, int> isc_ids;
        if (const auto isc = txt("ItemStatCost"); isc.size() > 0)
            for (std::size_t row = 0; row < isc.size(); ++row) isc_ids.emplace(std::string(isc.get(row, "Stat")), std::atoi(std::string(isc.get(row, "ID")).c_str()));
        // misc.txt's state, cstate1/2, stat1..3 (ItemStatCost), calc1..3 and len,
        // the calcs compiled by FUN_00631530 (FUN_006315d0's columns +0x98..+0xb0).
        d2d::rules::CalcNames item_calc_names;
        item_calc_names.stats = isc_ids;
        item_calc_names.items = true;
        for (std::size_t row = 0; row < misc.size(); ++row) {
            auto number = [&](const std::string& column) { return std::atoi(std::string(misc.get(row, column)).c_str()); };
            if (number("autobelt")) if (const auto base = game_data.rules.item_base.find(std::string(misc.get(row, "code"))); base != game_data.rules.item_base.end()) base->second.autobelt = true;
            if (number("multibuy")) if (const auto base = game_data.rules.item_base.find(std::string(misc.get(row, "code"))); base != game_data.rules.item_base.end()) base->second.multibuy = true;
            const auto stat1 = misc.get(row, "stat1"), stat2 = misc.get(row, "stat2");
            d2d::rules::Tables::Potion potion{ 0, 0, calc_number(misc.get(row, "len")) };
            if (misc.get(row, "pSpell") == "6") {                  // a state: the ones it clears (cstate1/2), its own's stats
                auto& spell = game_data.state_spells[std::string(misc.get(row, "code"))];
                spell.ends = { std::string(misc.get(row, "cstate1")), std::string(misc.get(row, "cstate2")) };
                spell.state = std::string(misc.get(row, "state"));
                spell.length = d2d::rules::compile_calc(misc.get(row, "len"), item_calc_names);
                for (const char* slot : { "1", "2", "3" })
                    if (const auto found = isc_ids.find(std::string(misc.get(row, std::string("stat") + slot))); found != isc_ids.end())
                        spell.stats.emplace_back(found->second, d2d::rules::compile_calc(misc.get(row, std::string("calc") + slot), item_calc_names));
            }
            else if (stat1 == "hpregen") potion.life = calc_number(misc.get(row, "calc1"));
            else if (stat1 == "manarecovery") potion.mana = calc_number(misc.get(row, "calc1"));
            else if (stat1 == "staminarecoverybonus") potion.stamina = calc_number(misc.get(row, "calc1"));
            else if (stat1 == "hitpoints" && stat2 == "mana") { potion.life = calc_number(misc.get(row, "calc1")); potion.mana = calc_number(misc.get(row, "calc2")); potion.percent = true; }
            else continue;
            game_data.rules.potions.emplace(std::string(misc.get(row, "code")), potion);
        }
        // Drops: TreasureClassEx (FUN_006547d0; entries under Prob 1 dropped),
        // ItemRatio (FUN_00637910: the highest Version per class / uber), auto classes.
        const auto tcx = txt("TreasureClassEx");
        std::string last_name;
        int last_group = 0;
        for (std::size_t row = 0; row < tcx.size(); ++row) {
            auto number = [&](const std::string& column) { return std::atoi(std::string(tcx.get(row, column)).c_str()); };
            d2d::rules::TreasureClass treasure_class{ number("Picks") ? number("Picks") : 1, number("NoDrop"), { number("Unique"), number("Set"), number("Rare"), number("Magic") }, {},
                                                      number("group"), number("level"), {} };
            for (int i = 1; i <= 10; ++i) {
                const auto entry = d2d::rules::treasure_entry(std::string(tcx.get(row, "Item" + std::to_string(i))));
                if (!entry.code.empty() && number("Prob" + std::to_string(i)) >= 1) {
                    treasure_class.items.emplace_back(entry.code, number("Prob" + std::to_string(i)));
                    treasure_class.entry_flags.push_back(entry.flags);
                    treasure_class.entry_index.push_back(entry.index);
                }
            }
            std::string name(tcx.get(row, "Treasure Class"));
            if (last_group != 0 && treasure_class.group == last_group) game_data.rules.treasure[last_name].next = name;
            last_name = name;
            last_group = treasure_class.group;
            game_data.rules.treasure.emplace(std::move(name), std::move(treasure_class));
        }
        const auto ratio = txt("ItemRatio");
        std::array<int, 4> ratio_version{ -1, -1, -1, -1 };
        for (std::size_t row = 0; row < ratio.size(); ++row) {
            auto number = [&](const std::string& column) { return std::atoi(std::string(ratio.get(row, column)).c_str()); };
            const auto which = std::size_t((number("Class Specific") ? 2 : 0) + (number("Uber") ? 1 : 0));
            if (number("Version") <= 0) {                                   // FUN_00637910(.., 0): the last Version 0 row of the pair
                auto& old_rows = game_data.rules.quality_ratio_classic[which];
                old_rows[0] = { number("Unique"), number("UniqueDivisor"), number("UniqueMin") };
                old_rows[1] = { number("Set"), number("SetDivisor"), number("SetMin") };
                old_rows[2] = { number("Rare"), number("RareDivisor"), number("RareMin") };
                old_rows[3] = { number("Magic"), number("MagicDivisor"), number("MagicMin") };
                old_rows[4] = { number("HiQuality"), number("HiQualityDivisor"), 0 };
                old_rows[5] = { number("Normal"), number("NormalDivisor"), 0 };
                game_data.rules.has_classic_ratio[which] = true;
            }
            if (number("Version") > 100 || number("Version") < ratio_version[which]) continue;
            ratio_version[which] = number("Version");
            auto& ratios = game_data.rules.quality_ratio[which];
            ratios[0] = { number("Unique"), number("UniqueDivisor"), number("UniqueMin") };
            ratios[1] = { number("Set"), number("SetDivisor"), number("SetMin") };
            ratios[2] = { number("Rare"), number("RareDivisor"), number("RareMin") };
            ratios[3] = { number("Magic"), number("MagicDivisor"), number("MagicMin") };
            ratios[4] = { number("HiQuality"), number("HiQualityDivisor"), 0 };
            ratios[5] = { number("Normal"), number("NormalDivisor"), 0 };
        }
        d2d::rules::add_auto_treasure(game_data.rules, type_order, auto_bases);
    }
    auto keys = [&](const char* file_name, const char* column, bool all) {
        std::vector<std::string> values;
        if (auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + file_name + ".txt")) {
            const d2d::txt::Table table(*bytes, all, std::string(file_name) + ".txt");
            for (std::size_t row = 0; row < table.size(); ++row) values.emplace_back(table.get(row, column));
        }
        return values;
    };
    if (auto bytes = mpqs.try_read(R"(data\global\excel\ItemStatCost.txt)")) {
        const d2d::txt::Table table(*bytes, false, "ItemStatCost.txt");
        auto num = [&](std::size_t row_index, const char* column) { return std::atoi(std::string(table.get(row_index, column)).c_str()); };
        for (std::size_t row = 0; row < table.size(); ++row) {
            const auto id = std::size_t(num(row, "ID"));
            if (id >= game_data.stat_desc.size()) game_data.stat_desc.resize(id + 1);
            game_data.stat_desc[id] = { num(row, "descpriority"), num(row, "descfunc"), num(row, "descval"),
                                    num(row, "op"), num(row, "op param"), num(row, "dgrp"), num(row, "dgrpfunc"),
                                    num(row, "dgrpval"),
                                    std::string(table.get(row, "descstrpos")), std::string(table.get(row, "descstrneg")),
                                    std::string(table.get(row, "descstr2")), std::string(table.get(row, "dgrpstrpos")),
                                    std::string(table.get(row, "dgrpstrneg")), std::string(table.get(row, "dgrpstr2")),
                                    num(row, "Send Bits"), num(row, "Send Param Bits") };
            if (id >= game_data.rules.stat_cost.size()) game_data.rules.stat_cost.resize(id + 1);
            game_data.rules.stat_cost[id] = { num(row, "Multiply"), num(row, "Add"), num(row, "Encode") };
        }
    }
    {
        // Socket bonuses: gems.txt mods -> Properties.txt funcs -> stats.
        // The funcs gems and runes use: 1 / 2 / 3 / 8 value (Pul's ac%,
        // Shael's swing2 / balance2 / block2), 15 / 16 min / max, 17 param,
        // 5 / 6 / 7 min / max / % damage, 20 indestructible (Zod).
        std::unordered_map<std::string, int> stat_id;
        if (auto bytes = mpqs.try_read(R"(data\global\excel\ItemStatCost.txt)")) {
            const d2d::txt::Table table(*bytes, false, "ItemStatCost.txt");
            for (std::size_t row = 0; row < table.size(); ++row)
                stat_id[std::string(table.get(row, "Stat"))] = std::atoi(std::string(table.get(row, "ID")).c_str());
        }
        std::unordered_map<std::string, std::vector<std::pair<int, int>>> prop;   // code -> (func, stat)
        const auto properties_table = txt("Properties");
        for (std::size_t row = 0; row < properties_table.size(); ++row)
            for (int i = 1; i <= 7; ++i) {
                const int func = std::atoi(std::string(properties_table.get(row, "func" + std::to_string(i))).c_str());
                if (!func) continue;
                const auto found = stat_id.find(std::string(properties_table.get(row, "stat" + std::to_string(i))));
                prop[std::string(properties_table.get(row, "code"))].emplace_back(func, found == stat_id.end() ? -1 : found->second);
                game_data.rules.properties[d2d::rules::lower_case(properties_table.get(row, "code"))].push_back(
                    { func, found == stat_id.end() ? -1 : found->second,
                      std::atoi(std::string(properties_table.get(row, "val" + std::to_string(i))).c_str()) });
            }
        const auto gems_table = txt("gems");
        for (std::size_t row = 0; row < gems_table.size(); ++row)
            if (const auto letter = gems_table.get(row, "letter"); !letter.empty()) game_data.gem_letters[std::string(gems_table.get(row, "code"))] = std::string(letter);
        static constexpr const char* kSlot[3] = { "weaponMod", "helmMod", "shieldMod" };
        for (std::size_t row = 0; row < gems_table.size(); ++row)
            for (int k = 0; k < 3; ++k)
                for (int mod = 1; mod <= 3; ++mod) {
                    const std::string pre = std::string(kSlot[k]) + std::to_string(mod);
                    const auto found = prop.find(std::string(gems_table.get(row, pre + "Code")));
                    if (found == prop.end()) continue;
                    auto num = [&](const char* column) { return std::atoi(std::string(gems_table.get(row, pre + column)).c_str()); };
                    const int par = num("Param"), minimum = num("Min"), maximum = num("Max");
                    auto& out = game_data.rules.gem_props[std::string(gems_table.get(row, "code"))][std::size_t(k)];
                    for (auto [func, stat] : found->second) {
                        switch (func) {
                            case 1: case 2: case 3: case 8: if (stat >= 0) out.push_back({ stat, par, minimum }); break;
                            case 20: out.push_back({ d2d::d2s::kIndestructible, 0, 1 }); break;
                            case 15: if (stat >= 0) out.push_back({ stat, 0, minimum }); break;
                            case 16: if (stat >= 0) out.push_back({ stat, 0, maximum }); break;
                            case 17: if (stat >= 0) out.push_back({ stat, 0, par }); break;
                            case 5: out.push_back({ d2d::d2s::kMinDamage, 0, minimum }); break;
                            case 6: out.push_back({ d2d::d2s::kMaxDamage, 0, maximum }); break;
                            case 7: out.push_back({ d2d::d2s::kMaxDamagePercent, 0, minimum }); out.push_back({ d2d::d2s::kMinDamagePercent, 0, minimum }); break;
                            default: break;
                        }
                    }
                }
    }
    {
        std::unordered_map<std::string, std::string> desc_name;     // SkillDesc key -> "str name"
        if (auto bytes = mpqs.try_read(R"(data\global\excel\SkillDesc.txt)")) {
            const d2d::txt::Table table(*bytes, false, "SkillDesc.txt");
            for (std::size_t row = 0; row < table.size(); ++row)
                desc_name[std::string(table.get(row, "skilldesc"))] = std::string(table.get(row, "str name"));
        }
        static constexpr std::string_view kCls[] = { "ama", "sor", "nec", "pal", "bar", "dru", "ass" };
        if (auto bytes = mpqs.try_read(R"(data\global\excel\skills.txt)")) {
            const d2d::txt::Table table(*bytes, false, "skills.txt");
            for (std::size_t row = 0; row < table.size(); ++row) {
                const auto id = std::size_t(std::atoi(std::string(table.get(row, "Id")).c_str()));
                if (id >= game_data.skill_name.size()) { game_data.skill_name.resize(id + 1); game_data.skill_class.resize(id + 1, -1); }
                game_data.skill_name[id] = desc_name[std::string(table.get(row, "skilldesc"))];
                game_data.rules.skill_id[std::string(table.get(row, "skill"))] = int(id);
                const auto class_code = table.get(row, "charclass");
                for (int class_index = 0; class_index < 7; ++class_index) if (class_code == kCls[class_index]) {
                    game_data.skill_class[id] = class_index;
                    if (game_data.rules.class_first_skill[std::size_t(class_index)] == 0) game_data.rules.class_first_skill[std::size_t(class_index)] = int(id);
                }
                if (id >= game_data.rules.skill_itype.size()) game_data.rules.skill_itype.resize(id + 1);
                game_data.rules.skill_itype[id] = std::string(table.get(row, "itypea1"));
                if (id >= game_data.rules.skill_levels.size()) game_data.rules.skill_levels.resize(id + 1);
                game_data.rules.skill_levels[id] = { std::atoi(std::string(table.get(row, "reqlevel")).c_str()), std::atoi(std::string(table.get(row, "maxlvl")).c_str()) };
                if (id >= game_data.rules.skill_costs.size()) game_data.rules.skill_costs.resize(id + 1);
                game_data.rules.skill_costs[id] = { std::atoi(std::string(table.get(row, "cost mult")).c_str()), std::atoi(std::string(table.get(row, "cost add")).c_str()) };
            }
        }
        const auto charstats_table = txt("CharStats");
        for (std::size_t row = 0; row < std::min<std::size_t>(charstats_table.size(), 7); ++row) {
            if (const auto walk = std::atoi(std::string(charstats_table.get(row, "WalkVelocity")).c_str()); walk > 0) game_data.walk_velocity[row] = walk;
            if (const auto run = std::atoi(std::string(charstats_table.get(row, "RunVelocity")).c_str()); run > 0) game_data.run_velocity[row] = run;
            game_data.run_drain[row] = std::atoi(std::string(charstats_table.get(row, "RunDrain")).c_str());
        }
        for (std::size_t row = 0; row < std::min<std::size_t>(charstats_table.size(), 7); ++row)
            game_data.class_strs[row] = { std::string(charstats_table.get(row, "StrAllSkills")),
                                    { std::string(charstats_table.get(row, "StrSkillTab1")), std::string(charstats_table.get(row, "StrSkillTab2")),
                                      std::string(charstats_table.get(row, "StrSkillTab3")) },
                                    std::string(charstats_table.get(row, "StrClassOnly")) };
    }
    // animdata.d2: blocks of u32 count + count * 160-byte records
    // {char name[8], u32 frames/dir, u32 speed, u8 events[144]}.
    if (auto bytes = mpqs.try_read(R"(data\global\animdata.d2)"))
        for (std::size_t at = 0; at + 4 <= bytes->size();) {
            std::uint32_t count; std::memcpy(&count, bytes->data() + at, 4); at += 4;
            for (std::uint32_t i = 0; i < count && at + 160 <= bytes->size(); ++i, at += 160) {
                std::string name(reinterpret_cast<const char*>(bytes->data() + at), 8);
                name.resize(std::strlen(name.c_str()));
                // 0x66a8f0, 0x66aa80: a record found by name, its first frame with an event.
                for (auto& letter : name) letter = char(std::toupper(letter));
                GameData::AnimInfo anim;
                std::memcpy(&anim.frames, bytes->data() + at + 8, 4);
                std::memcpy(&anim.speed, bytes->data() + at + 12, 4);
                for (std::uint32_t frame = 0; frame < anim.frames && frame < 144 && anim.action < 0; ++frame)
                    if (std::to_integer<int>(bytes->data()[at + 16 + frame]) != 0) anim.action = int(frame);
                game_data.anim_data.emplace(std::move(name), anim);
            }
        }
    // belts.txt's 640x480 rows, then its 800x600 ones (FUN_00660cb0: row + 7 x the resolution flag).
    if (const auto belts_table = txt("belts"); belts_table.size() >= 14)
        for (std::size_t row = 0; row < 14; ++row) {
            const std::size_t belt_index = row % 7;
            auto& belt = (row < 7 ? game_data.small_screen : static_cast<ScreenLayouts&>(game_data)).belts[belt_index];   // 0x660d10
            belt.boxes = std::clamp(std::atoi(std::string(belts_table.get(row, "numboxes")).c_str()), 0, 16);
            for (int i = 0; i < belt.boxes; ++i)
                for (int k = 0; k < 4; ++k) {
                    static constexpr const char* kSide[4] = { "left", "right", "top", "bottom" };
                    belt.box[std::size_t(i)][std::size_t(k)] = std::atoi(std::string(
                        belts_table.get(row, "box" + std::to_string(i + 1) + kSide[k])).c_str());
                }
        }
    {
        const auto levels_table = txt("Levels");
        for (std::size_t row = 0; row < levels_table.size(); ++row)
            if (levels_table.get(row, "Id") == "1") game_data.town.type = std::atoi(std::string(levels_table.get(row, "LevelType")).c_str());
        for (std::size_t row = 0; row < levels_table.size(); ++row) {
            const int id = std::atoi(std::string(levels_table.get(row, "Id")).c_str());
            game_data.level_names[id] = std::string(levels_table.get(row, "LevelName"));
            // Its text, as the Levels.txt load keeps it at row +0x16e (FUN_0061c540: FUN_00524e20 on the key at
            // +0xf5, 0x61da7e..0x61daac): "Hell2" is the Pit of Acheron. A key no table holds stays itself.
            const auto title = lookup_string(game_data, levels_table.get(row, "LevelName"));
            game_data.level_titles[id] = title ? u16_to_utf8(*title) : std::string(levels_table.get(row, "LevelName"));
            game_data.level_warp_names[id] = std::string(levels_table.get(row, "LevelWarp"));
        }
        // The Den's own pair (FUN_00453e70, 0x453e90 / 0x453e9a): 0x13b7 "Cave Level 1", 0x13b8 "Den of Evil".
        for (const bool open : { false, true }) {
            const auto text = lookup_string(game_data, std::uint16_t(open ? d2d::rules::kDenOpenName : d2d::rules::kDenClosedName));
            game_data.den_titles[std::size_t(open)] = text ? u16_to_utf8(*text) : std::string{};
        }
        for (std::size_t row = 0; row < levels_table.size(); ++row) {
            const auto waypoint = levels_table.get(row, "Waypoint");   // 0x660d90
            const int act = std::atoi(std::string(levels_table.get(row, "Act")).c_str());
            if (waypoint.empty() || waypoint == "255" || act < 0 || act > 4) continue;
            game_data.waypoint_levels[std::size_t(act)].push_back({ std::atoi(std::string(waypoint).c_str()),
                std::atoi(std::string(levels_table.get(row, "Id")).c_str()), std::string(levels_table.get(row, "LevelName")) });
        }
        for (auto& act_levels : game_data.waypoint_levels) std::ranges::sort(act_levels, {}, &GameData::WaypointLevel::waypoint);
    }
    // The Rogue Encampment (Levels.txt Id 1): automap Layer,
    // and SoundEnv -> SoundEnviron Song / Day Ambience (Sounds.txt indices).
    {
        const auto levels_table = txt("Levels"), sound_env = txt("SoundEnviron");
        for (std::size_t row = 0; row < levels_table.size(); ++row) {
            const auto id = levels_table.get(row, "Id");
            Level* into = id == "1" ? &game_data.town : nullptr;     // the others: build_level
            if (!into) continue;
            into->name = std::string(levels_table.get(row, "LevelName"));
            into->layer = std::atoi(std::string(levels_table.get(row, "Layer")).c_str());
            into->light = level_light(levels_table.get(row, "Intensity"), levels_table.get(row, "Red"), levels_table.get(row, "Green"), levels_table.get(row, "Blue"));
            into->light_colour = colour_cells([&](const std::string& column) { return levels_table.get(row, column); });
            into->rain = levels_table.get(row, "Rain") == "1";
            into->floor_filter = levels_table.get(row, "FloorFilter") == "1";
            const auto env = levels_table.get(row, "SoundEnv");
            for (std::size_t env_row = 0; env_row < sound_env.size(); ++env_row)
                if (sound_env.get(env_row, "Index") == env) {
                    into->song = std::atoi(std::string(sound_env.get(env_row, "Song")).c_str());
                    into->material = std::atoi(std::string(sound_env.get(env_row, "Material 1")).c_str());
                    into->ambience = std::atoi(std::string(sound_env.get(env_row, "Day Ambience")).c_str());
                    into->night_ambience = std::atoi(std::string(sound_env.get(env_row, "Night Ambience")).c_str());
                    into->day_event = std::atoi(std::string(sound_env.get(env_row, "Day Event")).c_str());
                    into->night_event = std::atoi(std::string(sound_env.get(env_row, "Night Event")).c_str());
                    into->event_delay = std::atoi(std::string(sound_env.get(env_row, "Event Delay")).c_str());
                }
        }
    }
    if (const auto sounds_table = txt("Sounds"); sounds_table.size() > 0)
        for (std::size_t row = 0; row < sounds_table.size(); ++row) {
            const int index = std::atoi(std::string(sounds_table.get(row, "Index")).c_str());
            if (index < 0 || index > 20000) continue;
            if (std::size_t(index) >= game_data.sounds.size()) game_data.sounds.resize(std::size_t(index) + 1);
            game_data.sounds[std::size_t(index)] = { std::string(sounds_table.get(row, "FileName")),
                                             std::atoi(std::string(sounds_table.get(row, "Volume")).c_str()),
                                             sounds_table.get(row, "Loop") == "1", sounds_table.get(row, "Music Vol") == "1",
                                             std::atoi(std::string(sounds_table.get(row, "Fade In")).c_str()),
                                             std::atoi(std::string(sounds_table.get(row, "Fade Out")).c_str()),
                                             std::atoi(std::string(sounds_table.get(row, "Group Size")).c_str()),
                                             { std::atoi(std::string(sounds_table.get(row, "Block 1")).c_str()), std::atoi(std::string(sounds_table.get(row, "Block 2")).c_str()),
                                               std::atoi(std::string(sounds_table.get(row, "Block 3")).c_str()) },
                                             std::atoi(std::string(sounds_table.get(row, "Falloff")).c_str()), sounds_table.get(row, "Tracking") == "1",
                                             sounds_table.get(row, "Defer Inst") == "1", sounds_table.get(row, "Stop Inst") == "1",
                                             sounds_table.get(row, "Solo") == "1",
                                             std::atoi(std::string(sounds_table.get(row, "Compound")).c_str()),
                                             std::atoi(std::string(sounds_table.get(row, "Priority")).c_str()), index,
                                             sounds_table.get(row, "Stereo") == "1" };
            game_data.sound_index.emplace(std::string(sounds_table.get(row, "Sound")), index);
        }
    // A group's members point at its first row (record +0x60, set at load; LAB_004822d3 walks them).
    for (std::size_t first = 0; first < game_data.sounds.size(); ++first)
        for (int k = 1; k < game_data.sounds[first].group && first + std::size_t(k) < game_data.sounds.size(); ++k)
            game_data.sounds[first + std::size_t(k)].group_base = int(first);
    for (const auto& names : state_sounds)
        if (const auto state = game_data.states.find(names.state); state != game_data.states.end())
            for (auto [name, into] : { std::pair{ &names.on, &state->second.on_sound }, std::pair{ &names.off, &state->second.off_sound } })
                if (const auto found = game_data.sound_index.find(*name); found != game_data.sound_index.end()) *into = found->second;
    auto& item_names = game_data.item_names;
    item_names.unique   = keys("UniqueItems", "index", false);
    item_names.set      = keys("SetItems", "index", false);
    item_names.set_group = keys("Sets", "name", false);
    item_names.prefix   = keys("MagicPrefix", "Name", true);
    {
        auto pairs = [&](const char* file_name, const char* mul, const char* add, bool all) {
            std::vector<std::pair<int, int>> values;
            if (auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + file_name + ".txt")) {
                const d2d::txt::Table table(*bytes, all, std::string(file_name) + ".txt");
                for (std::size_t row = 0; row < table.size(); ++row)
                    values.emplace_back(std::atoi(std::string(table.get(row, mul)).c_str()), std::atoi(std::string(table.get(row, add)).c_str()));
            }
            return values;
        };
        game_data.rules.prefix_cost = pairs("MagicPrefix", "multiply", "add", true);
        game_data.rules.suffix_cost = pairs("MagicSuffix", "multiply", "add", true);
        game_data.rules.automagic_cost = pairs("AutoMagic", "multiply", "add", true);
        game_data.rules.unique_cost = pairs("UniqueItems", "cost mult", "cost add", false);
        game_data.rules.set_cost    = pairs("SetItems", "cost mult", "cost add", false);
        for (const auto& [target, file_name, column, all] : { std::tuple{ &game_data.prefix_req, "MagicPrefix", "levelreq", true },
                                                          std::tuple{ &game_data.suffix_req, "MagicSuffix", "levelreq", true },
                                                          std::tuple{ &game_data.automagic_req, "AutoMagic", "levelreq", true },
                                                          std::tuple{ &game_data.unique_req, "UniqueItems", "lvl req", false },
                                                          std::tuple{ &game_data.set_req, "SetItems", "lvl req", false } })
            for (const auto& level : pairs(file_name, column, column, all)) target->push_back(level.first);
        for (const auto& [target, file_name] : { std::pair{ &game_data.prefix_class_req, "MagicPrefix" }, std::pair{ &game_data.suffix_class_req, "MagicSuffix" },
                                                   std::pair{ &game_data.automagic_class_req, "AutoMagic" } })
            if (auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + file_name + ".txt")) {
                static constexpr std::array<std::string_view, 7> kClassCodes = { "ama", "sor", "nec", "pal", "bar", "dru", "ass" };
                const d2d::txt::Table table(*bytes, true, std::string(file_name) + ".txt");
                for (std::size_t row = 0; row < table.size(); ++row) {
                    const auto found = std::ranges::find(kClassCodes, table.get(row, "class"));
                    target->emplace_back(found == kClassCodes.end() ? -1 : int(found - kClassCodes.begin()), std::atoi(std::string(table.get(row, "classlevelreq")).c_str()));
                }
            }
        for (const auto& [target, file_name] : { std::pair{ &game_data.unique_sounds, "UniqueItems" }, std::pair{ &game_data.set_sounds, "SetItems" } })
            if (auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + file_name + ".txt")) {
                const d2d::txt::Table table(*bytes, false, std::string(file_name) + ".txt");
                for (std::size_t row = 0; row < table.size(); ++row)
                    target->push_back({ std::string(table.get(row, "dropsound")), std::string(table.get(row, "usesound")), std::atoi(std::string(table.get(row, "dropsfxframe")).c_str()) });
            }
        // Item generation (components/rules generate_item / gamble_item).
        auto num = [](std::string_view text) { return std::atoi(std::string(text).c_str()); };
        auto affixes = [&](const char* file_name) {
            std::vector<d2d::rules::Affix> values;
            if (auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + file_name + ".txt")) {
                const d2d::txt::Table table(*bytes, true, std::string(file_name) + ".txt");                 // raw rows = the save's affix IDs
                for (std::size_t row = 0; row < table.size(); ++row) {
                    d2d::rules::Affix affix{ std::string(table.get(row, "Name")), num(table.get(row, "level")), num(table.get(row, "maxlevel")),
                                         num(table.get(row, "group")), num(table.get(row, "frequency")),
                                         table.get(row, "spawnable") == "1", table.get(row, "rare") == "1", {}, {}, {} };
                    affix.version = num(table.get(row, "version"));
                    static constexpr std::array<std::string_view, 7> kClassCodes = { "ama", "sor", "nec", "pal", "bar", "dru", "ass" };
                    if (const auto found_class = std::ranges::find(kClassCodes, table.get(row, "classspecific")); found_class != kClassCodes.end())
                        affix.class_specific = int(found_class - kClassCodes.begin());
                    // Type codes as game.exe compiles them (four characters, space
                    // padded): MagicSuffix "of Nova Shield"'s "ring " is a ring,
                    // MagicPrefix "Burning"'s "staff" a staf.
                    auto type_code = [](std::string_view text) {
                        text = text.substr(0, 4);
                        while (!text.empty() && text.back() == ' ') text.remove_suffix(1);
                        return std::string(text);
                    };
                    for (int i = 1; i <= 7; ++i)
                        if (const auto item_type = type_code(table.get(row, "itype" + std::to_string(i))); !item_type.empty()) affix.itypes.emplace_back(item_type);
                    for (int i = 1; i <= 5; ++i)
                        if (const auto excluded_type = type_code(table.get(row, "etype" + std::to_string(i))); !excluded_type.empty()) affix.etypes.emplace_back(excluded_type);
                    for (int i = 1; i <= 3; ++i) {
                        const auto mod_prefix = "mod" + std::to_string(i);
                        if (const auto mod_code = table.get(row, mod_prefix + "code"); !mod_code.empty())
                            affix.mods.push_back({ std::string(mod_code), std::string(table.get(row, mod_prefix + "param")),
                                               num(table.get(row, mod_prefix + "min")), num(table.get(row, mod_prefix + "max")) });
                    }
                    values.push_back(std::move(affix));
                }
            }
            return values;
        };
        game_data.rules.prefixes = affixes("MagicPrefix");
        game_data.rules.suffixes = affixes("MagicSuffix");
        game_data.rules.automagic = affixes("AutoMagic");
        if (auto bytes = mpqs.try_read(R"(data\global\excel\QualityItems.txt)")) {
            const d2d::txt::Table table(*bytes, false, "QualityItems.txt");
            static constexpr const char* kFits[10] = { "armor", "weapon", "shield", "scepter", "wand", "staff", "bow", "boots", "gloves", "belt" };
            for (std::size_t row = 0; row < table.size(); ++row) {
                d2d::rules::Tables::Superior superior;
                for (std::size_t k = 0; k < 10; ++k) superior.fits[k] = table.get(row, kFits[k]) == "1";
                for (int i = 1; i <= 2; ++i) {
                    const auto mod_prefix = "mod" + std::to_string(i);
                    if (const auto mod_code = table.get(row, mod_prefix + "code"); !mod_code.empty())
                        superior.mods.push_back({ std::string(mod_code), std::string(table.get(row, mod_prefix + "param")),
                                                  num(table.get(row, mod_prefix + "min")), num(table.get(row, mod_prefix + "max")) });
                }
                game_data.rules.superior.push_back(std::move(superior));
            }
        }
        const auto set_names = keys("Sets", "index", false);
        auto specials = [&](const char* file_name, const char* code_col, int props) {
            std::vector<d2d::rules::Special> values;
            if (auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + file_name + ".txt")) {
                const d2d::txt::Table table(*bytes, false, std::string(file_name) + ".txt");
                for (std::size_t row = 0; row < table.size(); ++row) {
                    d2d::rules::Special special{ std::string(table.get(row, code_col)), num(table.get(row, "lvl")), num(table.get(row, "rarity")),
                                            code_col[0] == 'c' ? table.get(row, "enabled") == "1" : true, {} };
                    for (int i = 1; i <= props; ++i) {
                        const auto suffix = std::to_string(i);
                        if (const auto prop_code = table.get(row, "prop" + suffix); !prop_code.empty())
                            special.mods.push_back({ std::string(prop_code), std::string(table.get(row, "par" + suffix)),
                                                num(table.get(row, "min" + suffix)), num(table.get(row, "max" + suffix)) });
                    }
                    if (code_col[0] == 'i') {                  // a set's bonuses, aprop1a..aprop5b (FUN_0065fec0 kind 4)
                        for (int i = 1; i <= 5; ++i)
                            for (const char* side : { "a", "b" }) {
                                const auto suffix = std::to_string(i) + side;
                                special.bonus.push_back({ std::string(table.get(row, "aprop" + suffix)), std::string(table.get(row, "apar" + suffix)),
                                                     num(table.get(row, "amin" + suffix)), num(table.get(row, "amax" + suffix)) });
                            }
                        special.add_func = num(table.get(row, "add func"));
                        special.bonus_apart = special.add_func != 0;
                    }
                    // ladder, nolimit, carry1 and version are UniqueItems' columns (FUN_006342b0's list), set is
                    // SetItems' (FUN_00634dc0's): read by name in their own table, blank in the other.
                    const bool uniques = code_col[0] == 'c';
                    const auto own = [&](const char* column, bool owned) { return owned ? table.get(row, column) : table.get(row, table.col(column)); };
                    special.ladder = own("ladder", uniques) == "1";
                    special.index = std::string(table.get(row, "index"));
                    special.nolimit = own("nolimit", uniques) == "1";
                    special.carry1 = own("carry1", uniques) == "1";
                    special.version = num(own("version", uniques));
                    if (const auto set_row = std::ranges::find(set_names, own("set", !uniques)); set_row != set_names.end() && code_col[0] == 'i')
                        special.set = int(set_row - set_names.begin());
                    values.push_back(std::move(special));
                }
            }
            return values;
        };
        game_data.rules.uniques = specials("UniqueItems", "code", 12);
        game_data.rules.sets = specials("SetItems", "item", 9);
        // A TreasureClassEx cell that's no item code (under 5 letters) and no
        // class names a unique, then a set, by its index (FUN_00654440: the
        // name tables 0x96c850 / 0x96c844): flag 1 / 2, the row as the entry's
        // index (+0xa) and the row's base code as its item (ROP's Annihilus).
        for (auto& [class_name, treasure_class] : game_data.rules.treasure)
            for (std::size_t entry = 0; entry < treasure_class.items.size(); ++entry) {
                auto& code = treasure_class.items[entry].first;
                if ((code.size() < 5 && game_data.rules.item_info.contains(code)) || game_data.rules.treasure.contains(code) || code.starts_with("gld")) continue;
                for (const auto& [list, flag] : { std::pair{ &game_data.rules.uniques, 1 }, std::pair{ &game_data.rules.sets, 2 } }) {
                    const auto named = std::ranges::find(*list, code, &d2d::rules::Special::index);
                    if (named == list->end()) continue;
                    treasure_class.entry_flags[entry] |= flag;
                    treasure_class.entry_index[entry] = int(named - list->begin());
                    code = named->code;
                    break;
                }
            }
        {
            std::unordered_map<int, int> members;   // the loader's running count per set (at most 6)
            for (auto& set_item : game_data.rules.sets)
                if (set_item.set >= 0 && members[set_item.set] < 6) set_item.member = members[set_item.set]++;
        }
        // The Cube's recipes (FUN_00669130's columns, cube.md).
        if (auto bytes = mpqs.try_read(R"(data\global\excel\cubemain.txt)")) {
            const d2d::txt::Table cube(*bytes, false, "cubemain.txt");
            static constexpr std::array<std::string_view, 7> kClasses{ "ama", "sor", "nec", "pal", "bar", "dru", "ass" };
            for (std::size_t row = 0; row < cube.size(); ++row) {
                d2d::rules::CubeRecipe recipe;
                recipe.description = std::string(cube.get(row, "description"));
                recipe.enabled = num(cube.get(row, "enabled")) != 0;
                recipe.ladder = num(cube.get(row, "ladder")) != 0;
                recipe.min_diff = num(cube.get(row, "min diff"));
                recipe.op = num(cube.get(row, "op"));
                recipe.param = num(cube.get(row, "param"));
                recipe.value = num(cube.get(row, "value"));
                const auto cls = std::ranges::find(kClasses, cube.get(row, "class"));
                recipe.cls = cls == kClasses.end() ? -1 : int(cls - kClasses.begin());
                recipe.numinputs = num(cube.get(row, "numinputs"));
                recipe.version = num(cube.get(row, "version"));
                for (std::size_t input = 0; input < 7; ++input)
                    recipe.inputs[input] = d2d::rules::compile_cube_input(game_data.rules, cube.get(row, "input " + std::to_string(input + 1)));
                for (std::size_t output = 0; output < 3; ++output) {
                    const std::string prefix = output == 0 ? "" : output == 1 ? "b " : "c ";
                    auto& made = recipe.outputs[output];
                    made = d2d::rules::compile_cube_output(game_data.rules, cube.get(row, output == 0 ? std::string("output") : "output " + std::string(1, char('a' + output))));
                    if (const auto level = cube.get(row, prefix + "lvl"); !level.empty()) made.lvl = num(level);
                    if (const auto level = cube.get(row, prefix + "plvl"); !level.empty()) made.plvl = num(level);
                    if (const auto level = cube.get(row, prefix + "ilvl"); !level.empty()) made.ilvl = num(level);
                    for (int mod = 1; mod <= 5; ++mod) {
                        const std::string column = prefix + "mod " + std::to_string(mod);
                        if (const auto code = cube.get(row, column); !code.empty())
                            made.mods.push_back({ { std::string(code), std::string(cube.get(row, column + " param")), num(cube.get(row, column + " min")), num(cube.get(row, column + " max")) },
                                                  num(cube.get(row, column + " chance")) });
                    }
                }
                game_data.cube_recipes.push_back(std::move(recipe));
            }
        }
        if (const auto sets_table = txt("Sets"); sets_table.size() > 0) {
            for (std::size_t row = 0; row < sets_table.size(); ++row) {
                auto mod = [&](const std::string& code, const std::string& param, const std::string& low, const std::string& high) {
                    return d2d::rules::Mod{ std::string(sets_table.get(row, code)), std::string(sets_table.get(row, param)),
                                            num(sets_table.get(row, low)), num(sets_table.get(row, high)) };
                };
                d2d::rules::SetBonus bonus;
                bonus.version = num(sets_table.get(row, "version"));
                for (int count = 2; count <= 5; ++count)
                    for (const char* side : { "a", "b" }) {
                        const auto suffix = std::to_string(count) + side;
                        bonus.partial.push_back(mod("PCode" + suffix, "PParam" + suffix, "PMin" + suffix, "PMax" + suffix));
                    }
                for (int index = 1; index <= 8; ++index) {
                    const auto suffix = std::to_string(index);
                    bonus.full.push_back(mod("FCode" + suffix, "FParam" + suffix, "FMin" + suffix, "FMax" + suffix));
                }
                game_data.rules.set_bonuses.push_back(std::move(bonus));
            }
            for (const auto& set_item : game_data.rules.sets)
                if (set_item.set >= 0 && std::size_t(set_item.set) < game_data.rules.set_bonuses.size()) ++game_data.rules.set_bonuses[std::size_t(set_item.set)].pieces;
        }
        // Every row, "Expansion" and blank ones too, as item_names.rare_pre /
        // rare_suf: a rolled ID names the row the hover shows (FUN_00633f40's one list).
        game_data.rules.rare_prefixes = int(keys("RarePrefix", "name", true).size());
        game_data.rules.rare_suffixes = int(keys("RareSuffix", "name", true).size());
        for (const auto& [file_name, names] : { std::pair{ "RarePrefix", &game_data.rules.rare_prefix_names }, std::pair{ "RareSuffix", &game_data.rules.rare_suffix_names } })
            if (const auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + file_name + ".txt")) {
                const d2d::txt::Table table(*bytes, true);
                for (std::size_t row = 0; row < table.size(); ++row) {
                    auto& name = names->emplace_back();
                    for (int index = 1; index <= 7; ++index)
                        if (const std::string code(table.get(row, ("itype" + std::to_string(index)).c_str())); !code.empty()) name.itypes.push_back(code);
                    for (int index = 1; index <= 4; ++index)
                        if (const std::string code(table.get(row, ("etype" + std::to_string(index)).c_str())); !code.empty()) name.etypes.push_back(code);
                }
            }
        game_data.rules.gamble = keys("gamble", "code", false);
        if (const auto hireling_table = txt("hireling"); hireling_table.size() > 0)
            for (std::size_t row = 0; row < hireling_table.size(); ++row) {
                auto number = [&](const char* column) { return num(hireling_table.get(row, column)); };
                const std::string first(hireling_table.get(row, "NameFirst")), last(hireling_table.get(row, "NameLast"));
                const int names = first.size() >= 2 && last.size() >= 2
                    ? std::atoi(last.substr(last.size() - 2).c_str()) - std::atoi(first.substr(first.size() - 2).c_str()) + 1 : 1;
                game_data.rules.hirelings.push_back({ number("Version"), number("Id"), number("Class"), number("Act"), number("Difficulty"), number("Level"),
                    number("Gold"), number("Exp/Lvl"), number("HP"), number("HP/Lvl"), number("Defense"), number("Def/Lvl"), number("Str"), number("Str/Lvl"),
                    number("Dex"), number("Dex/Lvl"), number("Dmg-Min"), number("Dmg-Max"), number("Dmg/Lvl"), std::max(1, names),
                    number("AR"), number("AR/Lvl"), number("Resist"), number("Resist/Lvl"), number("DefaultChance") });
                auto& hireling = game_data.rules.hirelings.back();
                for (std::size_t k = 0; k < hireling.skills.size(); ++k) {
                    auto column = [&](const char* name) { return std::format("{}{}", name, k + 1); };
                    hireling.skills[k] = { std::string(hireling_table.get(row, column("Skill"))), number(column("Mode").c_str()), number(column("Chance").c_str()),
                                           number(column("ChancePerLvl").c_str()), number(column("Level").c_str()), number(column("LvlPerLvl").c_str()) };
                }
            }
        if (const auto difficulty_table = txt("DifficultyLevels"); difficulty_table.size() >= 3)
            for (std::size_t row = 0; row < 3; ++row)
                game_data.rules.gamble_rates[row] = { num(difficulty_table.get(row, "GambleRare")), num(difficulty_table.get(row, "GambleSet")),
                                                num(difficulty_table.get(row, "GambleUnique")), num(difficulty_table.get(row, "GambleUber")),
                                                num(difficulty_table.get(row, "GambleUltra")) };
        if (auto bytes = mpqs.try_read(R"(data\global\excel\books.txt)")) {
            const d2d::txt::Table table(*bytes, false, "books.txt");
            for (std::size_t row = 0; row < table.size(); ++row) {
                game_data.rules.books.emplace_back(table.get(row, "ScrollSpellCode"), table.get(row, "BookSpellCode"));
                const auto skill_of = [&](const char* column) {
                    const auto found = game_data.rules.skill_id.find(std::string(table.get(row, column)));
                    return found != game_data.rules.skill_id.end() ? found->second : -1;
                };
                game_data.rules.book_skills.emplace_back(skill_of("ScrollSkill"), skill_of("BookSkill"));
                if (const std::string code(table.get(row, "BookSpellCode")); !code.empty())
                    game_data.rules.book_charge_cost[code] = std::atoi(std::string(table.get(row, "CostPerCharge")).c_str());
            }
        }
        if (auto bytes = mpqs.try_read(R"(data\global\excel\npc.txt)")) {
            const d2d::txt::Table table(*bytes, false, "npc.txt");
            for (std::size_t row = 0; row < table.size(); ++row) {
                auto number = [&](const char* column) { return std::atoi(std::string(table.get(row, column)).c_str()); };
                // The columns are the vendor's side: "sell mult" is what the
                // player pays, "buy mult" what the vendor pays for theirs.
                // Live on a 1.14d host (Akara, Den of Evil done, 14% reduced
                // prices): mp1 (cost 60) cost 47 = 60 * 922 / 1024 - 14%.
                d2d::rules::NpcPrice prices{ number("sell mult"), number("buy mult"), number("rep mult"),
                                   { number("questflag A"), number("questflag B"), number("questflag C") },
                                   { number("questsellmult A"), number("questsellmult B"), number("questsellmult C") },
                                   { number("questbuymult A"), number("questbuymult B"), number("questbuymult C") },
                                   { number("questrepmult A"), number("questrepmult B"), number("questrepmult C") },
                                   { number("max buy"), number("max buy (N)"), number("max buy (H)") } };
                game_data.rules.npc_prices[std::string(table.get(row, "npc"))] = prices;
            }
        }
    }
    item_names.suffix   = keys("MagicSuffix", "Name", true);
    item_names.rare_pre = keys("RarePrefix", "name", true);
    item_names.rare_suf = keys("RareSuffix", "name", true);
    {
        // Runes.txt "RunewordN" rows sorted by N (80 and 96 don't exist);
        // the save's ID is that rank + 27.
        std::vector<std::pair<int, std::string>> runewords;
        for (const auto& key : keys("Runes", "Name", false))
            if (key.starts_with("Runeword")) runewords.emplace_back(std::atoi(key.c_str() + 8), key);
        std::ranges::sort(runewords);
        for (auto& [number, key] : runewords) item_names.runeword.push_back(std::move(key));
        if (auto bytes = mpqs.try_read(R"(data\global\excel\Runes.txt)")) {
            const d2d::txt::Table table(*bytes, false, "Runes.txt");
            for (std::size_t row = 0; row < table.size(); ++row) {
                d2d::rules::Tables::Runeword runeword;
                runeword.name = std::string(table.get(row, "Name"));
                runeword.complete = table.get(row, "complete") == "1";
                runeword.ladder = table.get(row, "server") == "1";
                for (int i = 1; i <= 6; ++i)
                    if (const auto code = table.get(row, "itype" + std::to_string(i)); !code.empty()) runeword.itypes.emplace_back(code);
                for (int i = 1; i <= 3; ++i)
                    if (const auto code = table.get(row, "etype" + std::to_string(i)); !code.empty()) runeword.etypes.emplace_back(code);
                for (int i = 1; i <= 6; ++i)
                    if (const auto code = table.get(row, "Rune" + std::to_string(i)); !code.empty()) runeword.runes.emplace_back(code);
                for (int i = 1; i <= 7; ++i) {
                    const auto mod = "T1Code" + std::to_string(i);
                    if (const auto code = table.get(row, mod); !code.empty())
                        runeword.mods.push_back({ std::string(code), std::string(table.get(row, "T1Param" + std::to_string(i))),
                                                  std::atoi(std::string(table.get(row, "T1Min" + std::to_string(i))).c_str()),
                                                  std::atoi(std::string(table.get(row, "T1Max" + std::to_string(i))).c_str()) });
                }
                const auto rank = std::ranges::find(item_names.runeword, runeword.name) - item_names.runeword.begin();
                runeword.save_id = runeword.name == "Runeword22" ? 2718 : std::size_t(rank) < item_names.runeword.size() ? int(rank) + 27 : -1;
                game_data.rules.runewords.push_back(std::move(runeword));
            }
        }
    }
    // inventory.txt: the 640x480 layouts, then the "...2" rows, the 800x600 ones (FUN_0065c1f0: record + 0x10 x the
    // resolution flag).
    const auto inv = txt("inventory");
    struct InvRows {
        std::array<const char*, 7> classes;
        const char *bank, *big_bank, *cube, *trade_theirs, *trade_ours, *hireling;
    };
    static constexpr InvRows kSmallRows{ { "Amazon", "Sorceress", "Necromancer", "Paladin", "Barbarian", "Druid", "Assassin" },
                                         "Bank Page 1", "Big Bank Page 1", "Transmogrify Box Page 1", "Trade Page 1", "Trade Page 2", "Hireling" };
    static constexpr InvRows kLargeRows{ { "Amazon2", "Sorceress2", "Necromancer2", "Paladin2", "Barbarian2", "Druid2", "Assassin2" },
                                         "Bank Page2", "Big Bank Page2", "Transmogrify Box2", "Trade Page 1-2", "Trade Page 2-2", "Hireling2" };
    static constexpr const char* kSlotCol[11] = {
        nullptr, "head", "neck", "torso", "rArm", "lArm", "rHand", "lHand", "belt", "feet", "gloves" };
    const auto load_screen = [&](ScreenLayouts& screen, const InvRows& names) {
        for (std::size_t row = 0; row < inv.size(); ++row) {
            const auto cls = inv.get(row, "class");
            auto num = [&](const std::string& column) { return std::atoi(std::string(inv.get(row, column)).c_str()); };
            auto grid = [&](ScreenLayouts::InvLayout& layout) {
                layout.grid_x = num("gridLeft"); layout.grid_y = num("gridTop");
                layout.cols = num("gridX"); layout.rows = num("gridY");
                layout.box_w = num("gridBoxWidth"); layout.box_h = num("gridBoxHeight");
            };
            if (cls == names.big_bank) grid(screen.stash_layout[1]);
            else if (cls == names.bank) grid(screen.stash_layout[0]);
            else if (cls == names.cube) grid(screen.cube_layout);
            else if (cls == names.trade_theirs) grid(screen.trade_layout[0]);
            else if (cls == names.trade_ours) grid(screen.trade_layout[1]);
            else if (cls == names.hireling) {
                for (auto slot = std::size_t(d2d::d2s::body_location::kFirst); slot <= std::size_t(d2d::d2s::body_location::kLast); ++slot) {
                    const std::string column = kSlotCol[slot];
                    const int left = num(column + "Left"), top = num(column + "Top");
                    if (left >= 0 && top >= 0) screen.merc_layout.slots[slot] = { left, top, num(column + "Width"), num(column + "Height") };
                }
            } else if (const auto found = std::ranges::find(names.classes, cls); found != names.classes.end()) {
                auto& layout = screen.inv_layout[std::size_t(found - names.classes.begin())];
                layout.panel_x = num("invLeft"); layout.panel_y = num("invTop");   // 0x65c180
                grid(layout);
                for (auto slot = std::size_t(d2d::d2s::body_location::kFirst); slot <= std::size_t(d2d::d2s::body_location::kLast); ++slot) {
                    const std::string column = kSlotCol[slot];
                    // 0x65c270
                    layout.slots[slot] = { num(column + "Left"), num(column + "Top"), num(column + "Width"), num(column + "Height") };
                }
            }
        }
    };
    load_screen(game_data.small_screen, kSmallRows);
    load_screen(game_data, kLargeRows);
    auto index_of = [&](std::string_view code) {
        for (std::size_t i = 1; i < game_data.comp.size(); ++i)
            if (game_data.comp[i].code == code) return std::uint8_t(i);
        return std::uint8_t(0xff);
    };
    // Class skills: Skills.txt rows by charclass, in file order (the save's
    // 30 "if" bytes), joined with SkillDesc.txt for the tree.
    {
        const auto skills = txt("skills"), desc = txt("skilldesc");
        std::unordered_map<std::string, std::size_t> desc_row;
        for (std::size_t row = 0; row < desc.size(); ++row) desc_row[std::string(desc.get(row, "skilldesc"))] = row;
        auto num = [](std::string_view text) { return std::atoi(std::string(text).c_str()); };
        for (std::size_t class_index = 0; class_index < 7; ++class_index) {
            auto& list = game_data.rules.class_skills[class_index];
            std::vector<std::string> names;
            for (std::size_t row = 0; row < skills.size(); ++row) {
                if (skills.get(row, "charclass") != d2d::rules::kClassCode[class_index]) continue;   // 0x645080
                d2d::rules::ClassSkill class_skill;
                class_skill.req_level = std::max(1, num(skills.get(row, "reqlevel")));
                class_skill.in_game = num(skills.get(row, "InGame")) != 0;
                class_skill.req_stat = { num(skills.get(row, "reqstr")), num(skills.get(row, "reqint")), num(skills.get(row, "reqdex")), num(skills.get(row, "reqvit")) };
                if (const int max_level = num(skills.get(row, "maxlvl")); max_level > 0) class_skill.max_level = max_level;
                if (const auto found = desc_row.find(std::string(skills.get(row, "skilldesc"))); found != desc_row.end()) {
                    class_skill.page = num(desc.get(found->second, "SkillPage"));
                    class_skill.row = num(desc.get(found->second, "SkillRow"));
                    class_skill.col = num(desc.get(found->second, "SkillColumn"));
                    class_skill.icon = num(desc.get(found->second, "IconCel"));
                    class_skill.name = std::string(desc.get(found->second, "str name"));
                }
                names.emplace_back(skills.get(row, "skill"));
                list.push_back(std::move(class_skill));
            }
            // reqskill1..3 name skills of the same class.
            std::size_t skill_index = 0;
            for (std::size_t row = 0; row < skills.size(); ++row) {
                if (skills.get(row, "charclass") != d2d::rules::kClassCode[class_index]) continue;
                for (int req_index = 0; req_index < 3; ++req_index) {
                    const auto want = skills.get(row, "reqskill" + std::to_string(req_index + 1));
                    if (const auto found = std::ranges::find(names, want); !want.empty() && found != names.end())
                        list[skill_index].req[std::size_t(req_index)] = int(found - names.begin());
                }
                ++skill_index;
            }
        }
    }
    for (std::size_t class_index = 0; class_index < 7 && class_index < charstats.size(); ++class_index) {
        auto per = [&](const char* column) { return std::atoi(std::string(charstats.get(class_index, column)).c_str()); };
        game_data.class_gains[class_index] = { per("LifePerVitality"), per("StaminaPerVitality"), per("ManaPerMagic"),
                                 per("LifePerLevel"), per("StaminaPerLevel"), per("ManaPerLevel"),
                                 per("StatPerLevel"), per("ToHitFactor"), per("BlockFactor"), per("ManaRegen") };
        auto& start = game_data.class_start[class_index];
        start = { per("str"), per("dex"), per("int"), per("vit"), per("stamina"), per("hpadd"), {}, std::string(charstats.get(class_index, "StartSkill")) };
        for (int i = 1; i <= 10; ++i)
            if (std::string name(charstats.get(class_index, "Skill " + std::to_string(i))); !name.empty()) start.skills.push_back(std::move(name));
        for (int i = 1; i <= 10; ++i)
            if (const std::string code(charstats.get(class_index, "item" + std::to_string(i))); !code.empty() && code != "0")
                start.items.push_back({ code, std::string(charstats.get(class_index, "item" + std::to_string(i) + "loc")),
                                     std::atoi(std::string(charstats.get(class_index, "item" + std::to_string(i) + "count")).c_str()) });
        auto& gear = game_data.starting_gear[class_index];
        gear.fill(0xff);
        for (int layer : { 1, 2, 3, 4, 8, 9 }) gear[std::size_t(layer)] = 1;   // TR LG RA LA S1 S2 = lit
        for (int i = 1; i <= 10; ++i) {
            const auto item = charstats.get(class_index, "item" + std::to_string(i));
            const auto loc  = charstats.get(class_index, "item" + std::to_string(i) + "loc");
            const auto idx  = index_of(item);
            if (idx == 0xff) continue;
            if (loc == "rarm") gear[5] = idx;
            else if (loc == "larm") gear[game_data.comp[idx].armor ? 7 : 6] = idx;
        }
    }
}

// Decision 3 (install-detect.md): a structural look at the patch layer,
// no hash list. 1.14d's tables have these row counts (txt::Table, the
// "Expansion" separators dropped); a modded patch_d2.mpq (more uniques,
// runewords, recipes) or an older one differs. Warns, doesn't refuse.
void check_patch_layer(const d2d::mpq::Stack& mpqs) {
    static constexpr std::pair<const char*, std::size_t> kRows[] = {
        { R"(data\global\excel\ItemStatCost.txt)", 359 },
        { R"(data\global\excel\UniqueItems.txt)", 401 },
        { R"(data\global\excel\CubeMain.txt)", 151 },
    };
    for (const auto& [path, rows] : kRows) {
        const auto bytes = mpqs.try_read(path);
        const std::size_t count = bytes ? d2d::txt::Table(*bytes).size() : 0;
        if (count != rows)
            d2d::log::warn("patch layer doesn't look like 1.14d: {} has {} rows, 1.14d's has {} (a mod, or another version)",
                           path, count, rows);
    }
}

}  // namespace

namespace {

// game.exe reads each compiled table from its .bin (0x744308 is 1; table-loaders.md "Reading a .bin back"): every
// one d2d has game.exe's column list for (txtbin, 1.14d's) is read back over its .txt and served as that .txt
// (mpq::Stack::overlay), so what reads the .txt gets the .bin's values, as game.exe does. A table that won't
// read back keeps its .txt.
void serve_bin_tables(GameData& game_data) {
    const auto start_ms = d2d::log::ms();
    auto& mpqs = game_data.mpqs;
    const auto file = [&](std::string_view path) { return mpqs.try_read(path); };
    const auto excel = [](std::string_view name, std::string_view kind) { return std::format(R"(data\global\excel\{}.{})", name, kind); };
    d2d::txtbin::Sources sources;
    try {
        sources = d2d::txtbin::build_sources(file);
    } catch (const std::exception& error) {                    // a mod's .bin that won't read: the .txt, as before
        d2d::log::warn("the .bin tables: {}; the .txt tables are read instead", error.what());
        return;
    }
    sources.string_id = [&](std::string_view key) -> std::optional<std::uint16_t> {   // FUN_00524d30's order
        if (const auto id = game_data.patch_strings.id(key)) return std::uint16_t(*id + 10000);
        if (const auto id = game_data.exp_strings.id(key)) return std::uint16_t(*id + 20000);
        return game_data.strings.id(key);
    };
    sources.string_key = [&](std::uint16_t id) -> std::optional<std::string> {
        const auto& table = id >= 20000 ? game_data.exp_strings : id >= 10000 ? game_data.patch_strings : game_data.strings;
        const auto key = table.key(std::uint16_t(id >= 20000 ? id - 20000 : id >= 10000 ? id - 10000 : id));
        return key ? std::optional<std::string>(std::string(*key)) : std::nullopt;
    };
    std::deque<std::vector<std::byte>> bins;                   // their bytes stay put while the Bins point at them
    std::vector<std::pair<std::string, std::vector<d2d::txtbin::Bin>>> by_txt;   // Levels.txt: levels, then leveldefs
    for (const auto& spec : d2d::txtbin::tables()) {
        auto bin = file(excel(spec.name, "bin"));
        if (!bin) continue;
        const auto& bytes = bins.emplace_back(std::move(*bin));
        const std::string txt_name(d2d::txtbin::txt_name(spec.name));
        auto found = std::ranges::find(by_txt, txt_name, &std::pair<std::string, std::vector<d2d::txtbin::Bin>>::first);
        if (found == by_txt.end()) found = by_txt.insert(by_txt.end(), { txt_name, {} });
        found->second.push_back({ bytes, &spec });
    }
    std::unordered_map<std::string, std::vector<std::byte>> served;
    for (const auto& [name, table_bins] : by_txt) {
        const auto txt = file(excel(name, "txt"));
        if (!txt) continue;
        try {
            served.emplace(excel(name, "txt"), d2d::txtbin::to_txt(d2d::txtbin::read(table_bins, d2d::txtbin::as_written(*txt, name), sources, name)));
        } catch (const std::exception& error) {
            d2d::log::warn("{}.bin: {}; its .txt is read instead", name, error.what());
        }
    }
    mpqs.overlay(served);
    d2d::log::info("  Tables: {} read from their .bin ({} ms)", served.size(), d2d::log::ms() - start_ms);
}

}  // namespace

std::optional<GameData> open_game_data(const fs::path& data_dir, const fs::path& patch_installer, bool tile_pixels, bool direct, bool txt) {
    // MPQ names match case-insensitively (D2DATA.MPQ in Wine prefixes and
    // Linux copies); the install is read in place, never renamed.
    auto find = [&](std::string_view name) { return d2d::install::find_file(data_dir, name); };
    const auto d2data = find("d2data.mpq");
    if (!d2data && !direct) {
        d2d::log::error("open_game_data: no d2data.mpq in {}", data_dir.string());
        return std::nullopt;
    }
    const auto start_ms = d2d::log::ms();
    try {
        d2d::log::info("Initializing MPQs:");
        d2d::mpq::Stack mpqs;
        auto push = [&](const fs::path& path) {
            mpqs.push(path);
            d2d::log::info("  Loading: {} {} bytes", path.filename().string(), fs::file_size(path));
        };
        // -direct: Storm's open (FUN_00419980; FUN_004192f0 opens what the search finds, a loose
        // file or an archive member, the rest StormLib's) takes flag bit 0 from
        // DAT_00779058, the switch's byte (+0x204) as FUN_00406870 sets it,
        // and its search (FUN_00417f10) then looks for <game folder>\<name>
        // (FUN_00415b00) before the first archive's own entries: a D2
        // archive's +0x114 is 0 (FUN_00517299 opens with flags 2 or 3).
        // So a loose file wins over every MPQ, the patch included.
        // switches.md "-direct and -txt".
        // With -direct FUN_004fab90 returns 1 whatever its archives did
        // (0x4fac3f: DAT_0074c82c), so the game starts on loose files alone.
        if (direct) {
            mpqs.push_directory(data_dir);
            d2d::log::info("  Loading: loose files under {} first (-direct)", data_dir.string());
        }
        // 1.14d's patch layer ranks above everything (game.exe opens
        // patch_d2.mpq at priority 5000, its highest: FUN_004fab90,
        // mpq-archives.md "Priority scheme"). An explicit patch (d2d.cfg `patch =`, which
        // the launcher sets for a non-1.14d install) wins over the install's
        // own patch_d2.mpq, which may be stale (1.13c, 1.14b). Then
        // LODPatch_114d.exe dropped next to the MPQs, then patch_d2.mpq.
        // A `.mpq` patch is a plain archive (a VirtualStore patch_d2.mpq),
        // anything else Blizzard's installer.
        bool patched = false;
        auto push_patch = [&](const fs::path& path) {
            try {
                std::string extension = path.extension().string();
                for (auto& letter : extension) letter = char(std::tolower(static_cast<unsigned char>(letter)));
                if (extension == ".mpq") push(path);
                else {
                    mpqs.push_installer(path);
                    d2d::log::info("  Loading: {} (1.14d patch installer)", path.string());
                }
                patched = true;
            }
            catch (const std::exception& error) { d2d::log::warn("{}", error.what()); }
        };
        if (!patch_installer.empty()) {
            if (fs::exists(patch_installer)) push_patch(patch_installer);
            else d2d::log::warn("patch {} not found", patch_installer.string());
        }
        // On a 1.14d install both are 1.14d; an older one (1.13 and earlier)
        // keeps a stale patch_d2.mpq that the installer is meant to replace.
        if (!patched)
            if (const auto installer = find("LODPatch_114d.exe")) push_patch(*installer);
        if (!patched)
            if (const auto patch = find("patch_d2.mpq")) push_patch(*patch);
        if (!patched)
            d2d::log::warn("no 1.14d patch data (patch_d2.mpq or LODPatch_114d.exe): "
                           "using CD-era tables and strings");
        // Required: the expansion, the game data, and the character
        // animations (d2char.mpq) — Stack lookup is priority-ordered so
        // later pushes rank lower. Missing or unreadable, there's no game,
        // but under -direct (the loose files stand in for them).
        const auto required = [&](std::string_view name) {
            const auto path = find(name);
            try {
                if (!path) throw std::runtime_error(std::format("no {} in {}", name, data_dir.string()));
                push(*path);
            } catch (const std::exception& error) {
                if (!direct) throw;
                d2d::log::warn("{}; -direct reads loose files in its place", error.what());
            }
        };
        required("d2exp.mpq");
        required("d2data.mpq");
        required("d2char.mpq");
        // Sounds: expansion speech, speech, effects (Sounds.txt paths). Not
        // needed to play: one that's missing or won't open goes unheard.
        // (Music and videos are opened where they're played: Audio, main.)
        for (const char* name : { "d2xtalk.mpq", "d2speech.mpq", "d2sfx.mpq" })
            if (const auto path = find(name)) {
                try { push(*path); }
                catch (const std::exception& error) { d2d::log::warn("{}; its sounds are skipped", error.what()); }
            }
        for (const char* name : { "d2xtalk.mpq", "d2speech.mpq", "d2sfx.mpq", "d2xmusic.mpq", "d2music.mpq", "d2xvideo.mpq", "d2video.mpq" })
            if (!find(name)) d2d::log::warn("no {} in {}; its sounds or videos are skipped", name, data_dir.string());
        if (patched) check_patch_layer(mpqs);

        GameData game_data;
        game_data.tile_files = std::make_shared<TileFiles>(tile_pixels ? d2d::dt1::Pixels::decode : d2d::dt1::Pixels::skip);
        {
            const auto use = mpqs.try_read(R"(data\local\use)");
            game_data.language = language_id(use && !use->empty() ? std::optional((*use)[0]) : std::nullopt);
        }
        // FUN_005259c0: string.tbl, patchstring.tbl and expansionstring.tbl
        // from data\local\lng\<code>\ (no fallback folder). Lookups go
        // patch → expansion → base.
        const auto map_bytes = mpqs.try_read(std::format(R"(data\local\font\{}\default.map)", language_font_map_folder(game_data.language)));
        const std::optional<d2d::tbl::FontMap> font_map = map_bytes ? d2d::tbl::FontMap::read(*map_bytes) : std::nullopt;
        const auto strings = [&](std::string_view file) -> d2d::tbl::Table {
            const auto bytes = mpqs.try_read(std::format(R"(data\local\LNG\{}\{})", language_code(game_data.language), file));
            if (!bytes) return {};
            return d2d::tbl::Table(*bytes, font_map ? &*font_map : nullptr);
        };
        game_data.strings = strings("string.tbl");
        game_data.patch_strings = strings("patchstring.tbl");
        game_data.exp_strings = strings("expansionstring.tbl");
        d2d::log::info("Language {} ({}), font folder {}", game_data.language,
                       language_code(game_data.language), language_font_folder(game_data.language));
        d2d::log::info("Opened the MPQs and strings ({} ms)", d2d::log::ms() - start_ms);
        game_data.patched = patched;
        game_data.direct = direct;
        game_data.data_dir = data_dir;
        game_data.mpqs = std::move(mpqs);
        if (patched && !txt) serve_bin_tables(game_data);
        return game_data;
    } catch (const std::exception& error) {
        d2d::log::error("open_game_data: {}", error.what());
        return std::nullopt;
    }
}

namespace {

struct BlankColumn {
    std::string_view file, column;
    std::uint32_t loader;   // the game.exe function whose column list names it
};
constexpr BlankColumn kBlankColumns[] = {
#include "blank_columns.inc"
};

// A column game.exe's loader asks 1.14d's table for and the table lacks
// (blank_columns.inc) reads blank in game.exe too: only the others warn.
void report_missed_columns(GameData& game_data, const d2d::txt::ColumnAudit& audit) {
    for (const auto& miss : audit.missed()) {
        const bool blank_in_game_exe = std::ranges::any_of(kBlankColumns, [&](const BlankColumn& blank) {
            return blank.file == miss.file && blank.column == miss.column;
        });
        if (blank_in_game_exe || std::ranges::contains(game_data.missed_columns, miss)) continue;
        d2d::log::warn("{}: no column \"{}\"; read as blank", miss.file, miss.column);
        game_data.missed_columns.push_back(miss);
    }
}

}  // namespace

void load_game_tables(GameData& game_data, const d2d::mpq::Stack& mpqs) {
    const d2d::txt::ColumnAudit audit;
    load_tables(game_data, mpqs);
    report_missed_columns(game_data, audit);
    // One past a bound only does nothing (1.14d's own Skills cltstfunc 82 does): the rest is a mod's to fix.
    game_data.function_id_problems = check_function_ids([&](std::string_view file) {
        return mpqs.try_read(std::string(R"(data\global\excel\)") + std::string(file));
    });
    for (const auto& problem : game_data.function_id_problems) {
        const auto line = std::format("{} row {} ({}): {} {}: {}", problem.file, problem.row, problem.row_name, problem.column, problem.id,
                                      describe(problem.effect));
        if (problem.effect == FunctionIdProblem::Effect::runs_nothing) d2d::log::info("{}", line);
        else d2d::log::warn("{}", line);
    }
}

void load_game_world(GameData& game_data, d2d::mpq::Stack& mpqs, std::uint32_t map_seed) {
    const auto start_ms = d2d::log::ms();
    const d2d::txt::ColumnAudit audit;
    auto act1 = std::make_unique<d2d::drlg::OutdoorAssets>();
    d2d::drlg::load_outdoor_assets(*act1, [&](const std::string& path) { return mpqs.try_read(path); });
    place_act1(game_data, mpqs, *act1, map_seed);
    for (const int level_id : game_data.prest_automap)               // the DT1s preset_rooms picks from
        if (!std::ranges::contains(d2d::rules::level_ids::kMiniatureTowns, level_id))
            if (const auto row = d2d::drlg::level_row(act1->levels, level_id))
                game_data.layouts.prest_automap_dt1s[level_id] = d2d::drlg::load_room_dt1s(
                    *act1, [&](const std::string& path) { return mpqs.try_read(path); }, d2d::drlg::to_int(act1->levels.get(*row, "LevelType")));
    lay_camp_picks(game_data, *act1);
    // The other levels build when they're first wanted (GameData::level).
    game_data.builder = std::make_shared<GameData::LevelBuilder>();
    game_data.builder->act1 = std::move(act1);
    load_npcs(game_data, mpqs);
    seed_client_units(game_data.town);
    load_monsters(game_data, mpqs);
    // The camp's critters: Levels.txt names them by MonStats Id, known only now.
    for (std::size_t row = 0; row < game_data.builder->levels.size(); ++row)
        if (game_data.builder->levels.get(row, "Id") == "1")
            game_data.town.critters = level_critters(game_data.monsters, [&](const std::string& column) { return game_data.builder->levels.get(row, column); });
    load_skills(game_data, mpqs);
    report_missed_columns(game_data, audit);
    d2d::log::info("Loading game data... done ({} ms)", d2d::log::ms() - start_ms);
    d2d::log::info("  Items: {}; sounds: {}; town NPCs/objects: {}",
                   game_data.item_tables ? "tables loaded" : "no item tables",
                   game_data.sounds.size(), game_data.town.npcs.size());
}

std::optional<GameData> load_game_data(const fs::path& data_dir, const fs::path& patch_installer, std::uint32_t map_seed,
                                       bool tile_pixels) {
    auto game_data = open_game_data(data_dir, patch_installer, tile_pixels);
    if (!game_data) return std::nullopt;
    try {
        load_game_tables(*game_data, game_data->mpqs);
        load_game_world(*game_data, game_data->mpqs, map_seed);
    } catch (const std::exception& error) {
        d2d::log::error("load_game_data: {}", error.what());
        return std::nullopt;
    }
    return game_data;
}

// A new game's seed and difficulty (the mazes' room counts, LvlMaze Rooms(N) / Rooms(H)).
void set_map_seed(GameData& game_data, std::uint32_t seed, int difficulty, std::optional<std::uint32_t> game_seed) {
    game_data.game_seed = game_seed;                    // a kept map's too
    if ((seed == game_data.map_seed && difficulty == game_data.difficulty) || !game_data.builder || !game_data.builder->act1) return;
    for (auto& [id, job] : game_data.builder->jobs) job.wait();
    game_data.builder->jobs.clear();
    game_data.difficulty = difficulty;                  // the builds read it (build_maze): after they're done
    game_data.levels.clear();
    const Level& old = game_data.town;
    Level town;
    town.id = old.id;
    town.name = old.name;
    town.type = old.type;
    town.layer = old.layer;
    town.song = old.song;
    town.ambience = old.ambience;
    town.material = old.material;
    town.night_ambience = old.night_ambience;
    town.day_event = old.day_event;
    town.night_event = old.night_event;
    town.event_delay = old.event_delay;
    town.light_colour = old.light_colour;
    town.light = old.light;
    town.rain = old.rain;
    town.mud = old.mud;
    town.floor_filter = old.floor_filter;
    town.critters = old.critters;
    game_data.town = std::move(town);
    place_act1(game_data, game_data.mpqs, *game_data.builder->act1, seed);
    lay_camp_picks(game_data, *game_data.builder->act1);
    game_data.shrines.clear();                          // load_npcs reads Shrines.txt again
    load_npcs(game_data, game_data.mpqs);
    seed_client_units(game_data.town);
    want_nearby(game_data, game_data.town);
    d2d::log::info("map seed {:#x}: {}", seed, game_data.town.ds1.width() ? "act 1 laid out" : "no town");
}

}  // namespace d2d::game
