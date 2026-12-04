// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster's Fire / Cold Arrow (MonFireArrow 340, MonColdArrow 341: the cr_archers'): FUN_0064b860's Skill branch puts
// the skill's SrcDam 128 of the archer's own damage (stats 21 / 22 as its A1 set them) in the record with the skill's
// physical, and the row's damage function 1 (FUN_005ad050) moves DmgCalc1's % of the rolled physical into the
// row's EType (FUN_005a9270) before the reduction, on a player or a pet as on anyone.
// Needs the game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <combat.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <monsters.hpp>
#include <points.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <tuple>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    // Cyclone Armor and an Energy Shield cut the record's field, the roll and what the move put in it (FUN_005c87a0,
    // FUN_005ca6c0 on +0x10..+0x24): 10 points rolled and 179 / 256 moved in, all of it taken by a big enough pool.
    {
        constexpr int kField = 10 * 256 + 179;
        d2d::rules::StruckBlow blow;
        blow.damage = 10; blow.elemental = 10; blow.sum = kField;
        blow.parts[0] = { .raw = 10, .dealt = 10, .fine = kField, .moved = 179 };
        auto shielded = blow;
        int pool = 100000;
        std::vector<d2d::rules::StruckBlow> armored{ blow };
        const int cut = d2d::rules::absorb_blows(armored, pool, true);
        assert(cut == kField);
        assert(armored[0].parts[0].fine == 0);
        d2d::rules::EnergyShield shield{ .pct = 100, .per16 = 16, .mana = std::int64_t(1) << 40 };
        std::vector<d2d::rules::StruckBlow> drained{ shielded };
        d2d::rules::energy_shield_blows(drained, shield);
        assert(shield.absorbed == kField && drained[0].parts[0].fine == 0);
    }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    for (const auto& [skill_name, row, element] : { std::tuple{ "MonFireArrow", "firearrow", 0 }, std::tuple{ "MonColdArrow", "coldarrow", 2 } }) {
        const auto& carried = *data->skills.get(data->skills.by_name.at(skill_name));
        Monster archer;
        archer.mode = "A1";
        archer.stats.a1_min = 10;
        archer.stats.a1_max = 10;
        std::vector<Missile> made;
        andariel_missile(*data, archer, row, 1, 0, 0, made, 3, &carried);
        assert(made.size() == 1);
        const auto& stats = made.back().src;
        assert(stats.a2_min == 10 && stats.a2_max == 10);              // the archer's A1 at SrcDam 128 / 128, the skill no physical of its own
        assert(stats.move_type == element && stats.move_pct > 0);
        // The same rolls with and without the move: the physical loses what the element gains (no resistance here).
        auto unmoved = stats;
        unmoved.move_pct = 0;
        d2d::rules::Fighter defender;
        d2d::rules::Rng first(11), second(11);
        const auto moved_blow = d2d::rules::monster_blow(defender, 10, d2d::rules::Motion::standing, stats, true, first, true, true);
        const auto plain_blow = d2d::rules::monster_blow(defender, 10, d2d::rules::Motion::standing, unmoved, true, second, true, true);
        const int moved = d2d::rules::mul_div(10 << 8, stats.move_pct, 100);
        std::printf("%s: %d%% of 10 moved (%d / 256) into element %d\n", skill_name, stats.move_pct, moved, element);
        assert(moved > 0);
        assert(plain_blow.physical_fine - moved_blow.physical_fine == moved);
        assert(moved_blow.element_fine[std::size_t(element)] - plain_blow.element_fine[std::size_t(element)] == moved);
    }
    std::puts("monster arrow move ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_arrow_move: %s\n", error.what());
    return 1;
}
