// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game install_detect mpq
// Sets.txt and SetItems.txt as game.exe 1.14d loads them (FUN_00634dc0): each set item's row with its set,
// its place in it and the set's version, each set's version, item count and bonuses. tools/emu/load_sets.py
// runs game.exe's.
#include "table_dump.hpp"

#include <gamedata.hpp>
#include <mpq.hpp>

#include <cstddef>
#include <cstdio>
#include <exception>
#include <format>
#include <string>
#include <string_view>
#include <vector>

namespace {

#include "load_sets_cases.inc"

std::string shown(std::string_view text) { return text.empty() ? "-" : std::string(text); }

std::vector<std::string> dump(const d2d::game::GameData& data, const d2d::mpq::Stack&) {
    std::vector<std::string> lines;
    const auto& rules = data.rules;
    for (std::size_t row = 0; row < rules.sets.size(); ++row) {
        const auto& item = rules.sets[row];
        const int version = item.set >= 0 ? rules.set_bonuses.at(std::size_t(item.set)).version : 0;
        lines.push_back(std::format("{} item {} set {} place {} version {} lvl {} req {} rarity {} cost {} {} colours {} {} sounds {} {} {} add {} mods {} bonus {}",
                                    item.index, item.code, item.set, item.member, version, item.level, data.set_req.at(row), item.rarity, rules.set_cost.at(row).first,
                                    rules.set_cost[row].second, shown(data.item_colours.set.at(row)), shown(data.item_colours.set_inv.at(row)),
                                    shown(data.set_sounds.at(row).drop), shown(data.set_sounds[row].use), data.set_sounds[row].drop_frame, item.add_func,
                                    d2d::test::mod_text(rules, item.mods, 9), d2d::test::mod_text(rules, item.bonus, 10)));
    }
    for (std::size_t row = 0; row < rules.set_bonuses.size(); ++row) {
        const auto& set = rules.set_bonuses[row];
        lines.push_back(std::format("{} version {} pieces {} partial {} full {}", data.item_names.set_group.at(row), set.version, set.pieces,
                                    d2d::test::mod_text(rules, set.partial, 8), d2d::test::mod_text(rules, set.full, 8)));
    }
    return lines;
}

}  // namespace

int main(int argc, char** argv) try {
    return d2d::test::run_table_test(argc, argv, dump, kTables, kLines, kRealDigest, kRealRows);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_load_sets: %s\n", error.what());
    return 1;
}
