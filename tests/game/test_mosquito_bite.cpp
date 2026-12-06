// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Mosquito's skill against game.exe's (FUN_005cd910, FUN_005cda00), as tools/emu/mosquito_bite.py ran
// them on Skills.txt's Mosquito row (tests/mosquito_bite_cases.inc): the bites a cast makes and each bite's
// record and heal, rules::mosquito_loops / mosquito_bite / mosquito_heal. Then a mosquito1 in melee through
// monster_update: its 26-row sequence bites on row 17 and goes back to row 12 with a row more left (+0x48), so
// at rate 256 it bites three times, whatever its count, each with the mana and stamina drains.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <montypes.hpp>
#include <mosquito.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>
#include <vector>

namespace fs = std::filesystem;

namespace {
// `level seed_low seed_high life max_life caster_id target_id`, then `loops physical poison poison_length mana
// stamina life_after loops_after frame_set`.
constexpr const char* kCases[] = {
#include "mosquito_bite_cases.inc"
};
constexpr int kMosquito = 206;
}   // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = d2d::game::load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    const auto* skill = data->skills.get(kMosquito);
    assert(skill && skill->srvdofunc == d2d::rules::ServerDoFunction::kMosquito);
    static_assert(std::size(kCases) >= 2000);
    int looped = 0;
    for (const char* line : kCases) {
        int level = 0, life = 0, max_life = 0, loops = 0, physical = 0, poison = 0, poison_length = 0, mana = 0, stamina = 0, life_after = 0, loops_after = 0, frame = 0;
        unsigned low = 0, high = 0, caster_id = 0, target_id = 0;
        const int read = std::sscanf(line, "%d %u %u %d %d %u %u %d %d %d %d %d %d %d %d %d", &level, &low, &high, &life, &max_life, &caster_id, &target_id,
                                     &loops, &physical, &poison, &poison_length, &mana, &stamina, &life_after, &loops_after, &frame);
        assert(read == 16);
        d2d::rules::Rng seed;
        seed.low = low; seed.high = high;
        const int bites = d2d::rules::mosquito_loops(data->skills, *skill, level, caster_id, target_id);
        const auto bite = d2d::rules::mosquito_bite(data->skills, *skill, level, seed);
        const int healed = std::min(life + d2d::rules::mosquito_heal(data->skills, *skill, level, bite), max_life);
        // 0x5cdbcc: a count over 1 goes down by one and the row goes back to Param1; else both stay.
        const int bites_left = bites - 1 > 0 ? bites - 1 : bites;
        const int row = bites - 1 > 0 ? skill->par[0] : -1;
        if (bites != loops || bite.physical != physical || bite.poison != poison || bite.poison_length != poison_length || bite.mana != mana
            || bite.stamina != stamina || healed != life_after || bites_left != loops_after || row != frame) {
            std::fprintf(stderr, "mosquito_bite: %s: d2d %d %d %d %d %d %d %d %d %d\n", line, bites, bite.physical, bite.poison, bite.poison_length, bite.mana,
                         bite.stamina, healed, bites_left, row);
            return 1;
        }
        if (row >= 0) ++looped;
    }
    assert(looped > 100);

    const auto class_id = int(data->monsters.by_id.at("mosquito1"));
    auto& row = const_cast<d2d::rules::MonType&>(data->monsters.types[std::size_t(class_id)]);
    row.diff[0].aip[2] = row.diff[0].aip[3] = 100;   // in melee it casts Skill1 every think
    d2d::game::Level level;
    level.id = d2d::rules::level_ids::kSpiderForest;
    level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    level.walk.assign(80 * 80, 0);
    std::array<d2d::game::Foe, 1> foes{};
    foes.front().x = 5.4f; foes.front().y = 5.f;   // two subtiles off: in melee
    const d2d::game::Crowd crowd;
    constexpr std::uint32_t start = 4000, tick_ms = 40;
    d2d::rules::Rng rng{ 7 };
    auto mosquito = d2d::game::make_monster(*data, class_id, 5.f, 5.f, rng, 0);
    mosquito.aware = true;
    mosquito.next_act = start;
    mosquito.set_life_fine(256);
    std::vector<d2d::game::Missile> missiles;
    d2d::game::monster_update(*data, level, mosquito, foes, rng, start, 0.04f, crowd, missiles);
    assert(mosquito.skill == kMosquito && mosquito.mosquito_bites >= 4);
    int end = -1;
    for (int tick = 1; tick <= 60 && end < 0; ++tick) {
        d2d::game::monster_update(*data, level, mosquito, foes, rng, start + std::uint32_t(tick) * tick_ms, 0.04f, crowd, missiles);
        if (mosquito.skill != kMosquito) end = tick;
    }
    const auto& blows = foes.front().blows;
    std::printf("mosquito1: %zu bites, the cast over on tick %d, life %d of %d\n", blows.size(), end, mosquito.life_fine(), mosquito.max_life_fine());
    assert(blows.size() == 3 && end == 29);   // bites on ticks 17, 22 and 27 (9, 5 and 1 rows left, a row more each), the end two on
    assert(std::ranges::all_of(blows, [](const auto& blow) { return blow.mana_drain_fine > 0 && blow.stamina_drain_fine > 0; }));
    assert(mosquito.life_fine() > 256);
    std::puts("mosquito bite: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_mosquito_bite: %s\n", error.what());
    return 1;
}
