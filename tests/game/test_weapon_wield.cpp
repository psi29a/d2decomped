// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// How a unit wields its two hands, as tools/emu/weapon_wield.py runs game.exe's FUN_0063d340: `--weapon-wield` reads
// its cases (`unit class first second`, Items ids, -1 empty) and prints each with `| wield`: rules::hands_wield.
// Without arguments: a few hands, and make_fighter's damage pair (a 1or2handed sword's two-hand damage unless a
// Barbarian holds something beside it). Needs the game data; SKIPs without it.

#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <optional>
#include <sstream>
#include <string>
#include <string_view>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

std::optional<d2d::d2s::Item> item_of(const GameData& data, int id) {
    if (id < 0 || std::size_t(id) >= data.rules.item_order.size()) return std::nullopt;
    d2d::d2s::Item item;
    item.code = data.rules.item_order[std::size_t(id)];
    return item;
}

int wield_cases(const GameData& data) {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int unit_type = 0, cls = 0, first = 0, second = 0;
        if (!(fields >> unit_type >> cls >> first >> second)) { std::fprintf(stderr, "malformed case: %s\n", line.c_str()); return 1; }
        const auto first_item = item_of(data, first), second_item = item_of(data, second);
        const bool barbarian = unit_type == 0 && cls == d2d::d2s::kBarbarian;
        std::printf("%s | %d\n", line.c_str(), d2d::rules::hands_wield(data.rules, first_item ? &*first_item : nullptr, second_item ? &*second_item : nullptr, barbarian));
    }
    return 0;
}

int checks(const GameData& data) {
    using d2d::rules::hands_wield;
    d2d::d2s::Item bastard, buckler, axe;
    bastard.code = "bsw"; buckler.code = "buc"; axe.code = "hax";
    assert(hands_wield(data.rules, &bastard, nullptr, false) == 2 && hands_wield(data.rules, &bastard, nullptr, true) == 2);
    assert(hands_wield(data.rules, &bastard, &buckler, true) == 1 && hands_wield(data.rules, &axe, &buckler, false) == -1);
    assert(hands_wield(data.rules, nullptr, nullptr, false) == -1);
    // make_fighter's pair: a Paladin's Bastard Sword swings 2handmindam..2handmaxdam (stats 23 / 24, FUN_0057b420); a
    // Barbarian's beside a buckler mindam..maxdam.
    const auto& base = data.rules.item_base.at("bsw");
    assert(base.min_2h != base.min_1h || base.max_2h != base.max_1h);
    bastard.identified = buckler.identified = true;
    const d2d::rules::StatSum none{};
    d2d::d2s::Stats stats;
    stats.values[d2d::d2s::kLevel] = 30;
    const auto paladin = d2d::rules::make_fighter(data.rules, &bastard, nullptr, none, none, stats, {}, 0, {});
    const auto barbarian = d2d::rules::make_fighter(data.rules, &bastard, &buckler, none, none, stats, {}, 0, {}, nullptr, false, nullptr, true);
    assert(paladin.stat_lo == base.min_2h && paladin.stat_hi == base.max_2h);
    assert(barbarian.stat_lo == base.min_1h && barbarian.stat_hi == base.max_1h);
    // A merc (a monster: FUN_0062a1e0 fails, 0x62a217) beside its shield: the two-hand pair.
    const auto merc = d2d::rules::make_fighter(data.rules, &bastard, &buckler, none, none, stats, {}, 0, {});
    assert(merc.stat_lo == base.min_2h && merc.stat_hi == base.max_2h);
    std::puts("OK: FUN_0063d340's hands, and the damage pair they pick");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    if (argc > 1 && std::string_view(argv[1]) == "--weapon-wield") return wield_cases(*loaded);
    return checks(*loaded);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_weapon_wield: %s\n", error.what());
    return 1;
}
