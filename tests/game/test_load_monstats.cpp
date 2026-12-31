// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game install_detect mpq
// MonStats.txt as game.exe 1.14d loads it (FUN_00651210), column by column as rules::MonType has it:
// tools/emu/load_monstats.py runs game.exe's and says what isn't compared. The made-up cells go into the
// user's own MonStats.txt when the test runs, as their names need the other tables' rows.
#include "table_dump.hpp"

#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <monsters/montypes.hpp>
#include <mpq.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <exception>
#include <format>
#include <iterator>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {

using d2d::game::GameData;
using d2d::rules::MonType;
using d2d::test::Files;

#include "load_monstats_cases.inc"

std::string named(std::string_view text) { return text.empty() ? "-" : d2d::test::lower_case(text); }

// The string id game.exe has for a key (FUN_00524d30's banks: patchstring, expansionstring, string), 0x1506 for none.
int string_number(const GameData& data, const std::string& key) {
    if (const auto id = data.patch_strings.id(key)) return *id + 10000;
    if (const auto id = data.exp_strings.id(key)) return *id + 20000;
    return data.strings.id(key).value_or(0x1506);
}

int skill_row(const GameData& data, const std::string& name) {
    const auto found = data.skills.by_name.find(name);
    return found == data.skills.by_name.end() ? -1 : found->second;
}

std::string names_line(const GameData& data, std::size_t row, const MonType& type) {
    std::string props;
    for (const auto& list : type.props) {
        std::string codes;
        for (const auto& prop : list) codes += (codes.empty() ? "" : "+") + d2d::test::lower_case(prop.code);
        props += (codes.empty() ? "-" : codes) + " ";
    }
    return std::format("names {} code {} base {} next {} string {:x} label {:x} sound {} boss {} type {} props {}ai {} spawn {} {} {} minions {} {} missiles {} {} {} {}",
                       row, type.code, type.base, type.next_in_class, string_number(data, type.name_key), string_number(data, type.desc_key), named(type.sound),
                       named(type.usound), named(type.montype), props, named(type.ai_name), data.monsters.row(type.spawn), type.place_spawn,
                       type.spawn_mode.empty() ? "-" : type.spawn_mode, type.minion[0], type.minion[1], named(type.miss_a1), named(type.miss_a2),
                       named(type.miss_s1), named(type.miss_c));
}

std::string flags_line(const GameData& data, std::size_t row, const MonType& type) {
    std::string line = std::format("flags {} ", row);
    for (const bool flag : { type.spawnable, type.melee, type.no_ratio, type.open_doors, type.boss_column, type.prime_evil, bool(data.mon_is_npc.at(row)),
                             type.interact, data.mon_npc.at(row).in_town, type.low_undead, type.undead, type.demon, data.mon_npc.at(row).flying, type.killable, type.switch_ai, type.no_multishot, type.never_count,
                             type.death_dmg, type.zoo, type.no_shield_block, type.no_aura, type.ranged })
        line += flag ? '1' : '0';
    return line;
}

std::string numbers_line(std::size_t row, const MonType& type) {
    std::string line = std::format("numbers {}", row);
    for (const int number : { type.party_min, type.party_max, type.rarity, type.min_grp, type.max_grp, type.sparse, type.velocity, type.run, type.align,
                              type.trans_lvl, type.threat, type.tc_quest_id, type.tc_quest_cp, type.crit, type.damage_regen, type.spawn_x, type.spawn_y })
        line += std::format(" {}", number);
    return line + std::format(" moves {} {}", type.walk_base, type.run_base);
}

std::string element_name(int kind) {
    static constexpr std::array<std::string_view, 9> kKinds{ "fire", "ltng", "cold", "pois", "mag", "life", "mana", "stam", "stun" };
    if (kind >= 0) return std::string(kKinds.at(std::size_t(kind)));
    return kind == -1 ? "-" : kind == -3 ? "rand" : "other";
}

std::string skills_line(const GameData& data, std::size_t row, const MonType& type) {
    std::string line = std::format("skills {}", row);
    for (std::size_t slot = 0; slot < type.skill.size(); ++slot) {
        const int skill = skill_row(data, type.skill[slot]);
        const std::string& mode = type.sk_mode[slot];
        const std::string shown = skill < 0 ? "-" : data.mon_seqs.contains(mode) ? d2d::test::lower_case(mode)
                                : std::string(d2d::game::kMonsterModes.at(std::size_t(d2d::game::monster_mode(mode))));
        line += std::format(" {}/{}/{}", skill, shown, type.sk_lvl[slot]);
    }
    line += " elements";
    for (std::size_t slot = 0; slot < type.el_mode.size(); ++slot)
        line += std::format(" {}/{}", type.el_mode[slot].empty() ? "-" : type.el_mode[slot], element_name(type.el_type[slot]));
    return line;
}

std::string difficulty_line(std::size_t row, const MonType& type, std::size_t difficulty) {
    static constexpr std::array<std::string_view, 3> kWords{ "easy", "nightmare", "hell" };
    const auto& cells = type.diff.at(difficulty);
    std::vector<int> numbers{ type.level.at(difficulty), cells.min_hp, cells.max_hp, cells.armor_class, cells.exp, cells.a1_min, cells.a1_max, cells.a1_th,
                              cells.a2_min, cells.a2_max, cells.a2_th, cells.s1_min, cells.s1_max, cells.s1_th, cells.aidel, cells.aidist };
    numbers.insert(numbers.end(), cells.aip.begin(), cells.aip.end());
    numbers.insert(numbers.end(), cells.res.begin(), cells.res.end());
    for (const int number : { cells.to_block, cells.drain, cells.cold_effect }) numbers.push_back(number);
    for (const auto& element : cells.elements)
        for (const int number : { element.pct, element.min, element.max, element.dur }) numbers.push_back(number);
    std::string line = std::format("{} {}", kWords.at(difficulty), row);
    for (const int number : numbers) line += std::format(" {}", number);
    return line + std::format(" treasure {}, {}, {}, {}", named(cells.treasure_class), named(type.tc_champion[difficulty]), named(type.tc_unique[difficulty]),
                              named(type.tc_quest[difficulty]));
}

// d2d's lines for the user's own table, or with `made` for the rows it changes.
std::optional<std::vector<std::string>> loaded(bool txt, const Files& made) {
    auto data = d2d::test::open_real(txt);
    if (!data || !data->patched) return std::nullopt;
    std::vector<std::string> wanted;
    if (!made.empty()) {
        const auto path = d2d::test::excel_path("MonStats");
        const auto rows = d2d::test::txt_rows(made.at(path));
        for (std::size_t row = 1; row < rows.size(); ++row) wanted.push_back(rows[row].front());
        Files files;
        files[path] = d2d::test::merged(data->mpqs.read(path), made.at(path));
        data->mpqs.overlay(files);
    }
    d2d::game::load_game_tables(*data, data->mpqs);
    d2d::game::load_game_world(*data, data->mpqs, 1);
    std::vector<std::string> lines;
    const auto& types = data->monsters.types;
    for (std::size_t row = 0; row < types.size(); ++row) {
        if (!wanted.empty() && !std::ranges::contains(wanted, types[row].id)) continue;
        lines.push_back(names_line(*data, row, types[row]));
        lines.push_back(flags_line(*data, row, types[row]));
        lines.push_back(numbers_line(row, types[row]));
        lines.push_back(skills_line(*data, row, types[row]));
        for (std::size_t difficulty = 0; difficulty < 3; ++difficulty) lines.push_back(difficulty_line(row, types[row], difficulty));
    }
    return lines;
}

// A names line but for its NameStr's id.
std::string without_name(std::string line) {
    const auto from = line.find(" string "), until = line.find(" label ");
    assert(from != std::string::npos && until > from);
    return line.erase(from, until - from);
}

int run(int argc, char** argv) {
    if (argc == 2 && std::strcmp(argv[1], "real") == 0) {
        const auto lines = loaded(false, {});
        if (!lines) throw std::runtime_error("no 1.14d game data (D2_MPQ_DIR)");
        d2d::test::print_lines(*lines);
        return 0;
    }
    const auto changed = loaded(true, d2d::test::made_files(kTables));
    if (!changed) {
        std::printf("SKIP: the 1.14d monsters need D2_MPQ_DIR and the patch\n");
        return 77;
    }
    for (std::size_t row = 0; row < changed->size() && row < std::size(kLines); ++row)
        if ((*changed)[row] != kLines[row]) std::printf("d2d      %s\ngame.exe %s\n", (*changed)[row].c_str(), kLines[row]);
    assert(std::ranges::equal(*changed, kLines));
    const auto real = loaded(false, {}), from_txt = loaded(true, {});
    assert(real && from_txt);
    std::printf("%zu lines: %s\n", real->size(), d2d::test::digest(*real).c_str());
    assert(real->size() == kRealRows);
    assert(d2d::test::digest(*real) == kRealDigest);
    // The .txt's are the same but for one NameStr (table-loaders.md, row 707).
    assert(from_txt->size() == real->size());
    for (std::size_t row = 0; row < real->size(); ++row) assert((*real)[row] == (*from_txt)[row] || ((*real)[row].starts_with("names 707 ") && without_name((*real)[row]) == without_name((*from_txt)[row])));
    std::printf("OK: %zu made-up lines and %zu real ones as game.exe loads them\n", std::size(kLines), real->size());
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    return run(argc, argv);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_load_monstats: %s\n", error.what());
    return 1;
}
