// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d Vulture (FUN_005f30f0) and VileMother (FUN_005fa010) regressions
// verified against tools/emu/vulture_vilemother_search.py:
// - Vulture checks weak life in 256ths (hp * 256 <= (max_hp * 256 / 100) * aip3) in near rooms.
// - VileMother checks align == 0 before rolling RNG to lay, and counts young in near rooms.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <think_scratch.hpp>
#include <thinks.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct VultureVileCase {
    int kind;
    int searcher_align;
    int max_hp;
    int hp;
    int aip3;
    int dx;
    int dy;
    int cand_mode;
    int self_cand;
    int laid_before;
    int want_found;
    const char* name;
};

constexpr VultureVileCase kCases[] = {
#include "../vulture_vilemother_cases.inc"
};

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

}   // namespace

int main() try {
    constexpr int kNestSkill = 229;
    constexpr int kRowLimit = 0x250;
    constexpr int kVultureRow = 0x6e;
    constexpr int kVileMotherRow = 0x12a;
    constexpr int kVileChildRow = 0x12d;
    constexpr int kHostRow = 0x20;
    constexpr int kOriginSub = 40;

    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.assign(kRowLimit, std::size_t(kRowLimit));
        data.mon_bin[kVileMotherRow] = kVileMotherRow;
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);

        Level level;
        level.id = d2d::rules::level_ids::kBloodMoor;
        level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        level.walk.assign(80 * 80, 0);
        level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 16, .height = 16 });

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        constexpr std::uint32_t kNow = 40000;

        if (row.kind == 0) {
            auto& vulture_type = fixture.monster(kVultureRow, "vulture1");
            vulture_type.ai_name = "Vulture";
            vulture_type.size = 2;
            vulture_type.killable = true;
            vulture_type.can_walk = true;
            vulture_type.velocity = 4;
            vulture_type.diff[0].aidist = 40;
            vulture_type.diff[0].aip = { 0, 0, row.aip3, 0, 0, 0, 0, 0 };

            auto& cand_type = fixture.monster(kHostRow, "host1");
            cand_type.ai_name = "Minion";
            cand_type.size = 2;
            cand_type.killable = true;
            cand_type.can_walk = true;

            std::vector<Monster> pack;
            pack.reserve(2);
            pack.push_back(make_monster(data, kVultureRow, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0));
            pack[0].id = 1;
            pack[0].aware = true;
            pack[0].aloft = true;
            pack[0].ai_state = 10;
            pack[0].ai_state2 = kOriginSub;
            pack[0].ai_state3 = kOriginSub;
            if (row.self_cand) {
                pack[0].stats.hit_points = row.max_hp;
                pack[0].hit_points = row.hp;
            } else {
                pack.push_back(make_monster(data, kHostRow, subtile_center(kOriginSub + row.dx), subtile_center(kOriginSub + row.dy), spawn, 0));
                pack[1].id = 2;
                pack[1].stats.hit_points = row.max_hp;
                pack[1].hit_points = row.cand_mode == 12 ? 0 : row.hp;
                pack[1].mode = row.cand_mode == 12 ? "DD" : "NU";
            }

            std::array<Foe, 1> foes{};
            foes[0].x = subtile_center(kOriginSub + 20);
            foes[0].y = subtile_center(kOriginSub);
            foes[0].size = 2;
            foes[0].alive = true;
            foes[0].life_pct = 100;
            foes[0].threat = 14;

            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool landed = !pack[0].aloft && pack[0].ai_state == -1;
            assert(landed == (row.want_found != 0));
        } else {
            assert(row.kind == 1);
            auto& nest = fixture.skill(kNestSkill, "Nest");
            nest.srvdofunc = d2d::rules::ServerDoFunction::kNest;
            data.mon_seqs["SQ"] = { { "S1", 0, 1 } };

            auto& mother_type = fixture.monster(kVileMotherRow, "vilemother1");
            mother_type.ai_name = "VileMother";
            mother_type.size = 3;
            mother_type.can_walk = true;
            mother_type.velocity = 4;
            mother_type.spawn = "vilechild1";
            mother_type.skill[0] = "Nest";
            mother_type.sk_mode[0] = "SQ";
            mother_type.diff[0].aidist = 40;
            mother_type.diff[0].aip = { 10, 5, 100, 100, 0, 0, 15, 0 };

            auto& child_type = fixture.monster(kVileChildRow, "vilechild1");
            child_type.ai_name = "VileDog";
            child_type.killable = true;
            child_type.can_walk = true;

            std::vector<Monster> pack;
            pack.reserve(2);
            pack.push_back(make_monster(data, kVileMotherRow, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0));
            pack[0].id = 1;
            pack[0].aware = true;
            pack[0].align = row.searcher_align;
            pack[0].ai_state = row.laid_before;

            std::array<Foe, 1> foes{};
            foes[0].x = subtile_center(kOriginSub + 10);
            foes[0].y = subtile_center(kOriginSub);
            foes[0].size = 2;
            foes[0].alive = true;
            foes[0].threat = 14;
            if (row.searcher_align == 2) {
                pack.push_back(make_monster(data, kVileChildRow, foes[0].x, foes[0].y, spawn, 0));
                pack[1].id = 2;
                foes[0].monster = &pack[1];
            }

            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool laid = pack[0].ai_state > row.laid_before;
            assert(laid == (row.want_found != 0));
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    // Fractional life preservation: 75 life vs 149.5 max life (max_life_frac = 128) is not weak at 50%.
    // Its weak one right under it: it comes down beside, off the units there, not on it.
    for (const auto& [max_frac, host_off] : { std::pair{ 128, 5 }, std::pair{ 0, 5 }, std::pair{ 0, 0 } }) {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.assign(kRowLimit, std::size_t(kRowLimit));
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);

        Level level;
        level.id = d2d::rules::level_ids::kBloodMoor;
        level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        level.walk.assign(80 * 80, 0);
        level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 16, .height = 16 });

        auto& vulture_type = fixture.monster(kVultureRow, "vulture1");
        vulture_type.ai_name = "Vulture";
        vulture_type.size = 2;
        vulture_type.killable = true;
        vulture_type.can_walk = true;
        vulture_type.velocity = 4;
        vulture_type.diff[0].aidist = 40;
        vulture_type.diff[0].aip = { 0, 0, 50, 0, 0, 0, 0, 0 };
        data.mon_npc[std::size_t(kVultureRow)].size_x = 2;

        auto& cand_type = fixture.monster(kHostRow, "host1");
        cand_type.ai_name = "Minion";
        cand_type.size = 2;
        cand_type.killable = true;
        cand_type.can_walk = true;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        Crowd crowd;
        std::vector<Missile> shots;
        std::vector<Monster> pack;
        pack.reserve(2);
        pack.push_back(make_monster(data, kVultureRow, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        pack[0].aloft = true;
        pack[0].ai_state = 10;
        pack[0].ai_state2 = kOriginSub;
        pack[0].ai_state3 = kOriginSub;

        pack.push_back(make_monster(data, kHostRow, subtile_center(kOriginSub + host_off), subtile_center(kOriginSub), spawn, 0));
        pack[1].id = 2;
        pack[1].stats.hit_points = 150;
        pack[1].max_life_frac = max_frac;
        pack[1].hit_points = 75;
        crowd.units.push_back(&pack[1].unit);

        std::array<Foe, 1> foes{};
        foes[0].x = subtile_center(kOriginSub + 20);
        foes[0].y = subtile_center(kOriginSub);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].life_pct = 100;
        foes[0].threat = 14;

        monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert((!pack[0].aloft && pack[0].ai_state == -1) == (max_frac == 0));
        assert(max_frac != 0 || !crowd.at(pack[0].unit.x, pack[0].unit.y, pack[0].unit.shape, nullptr));
    }

    // VileMother with state69 = true (align != 0) must not consume the lay RNG roll.
    {
        int state_confused = 0;
        d2d::rules::Rng rng_confused(0x12345), expected(0x12345);
        (void)expected(100);   // only aip[4] rolls; aip[2] lay roll is skipped
        auto no_away = [](int, bool) { return false; };
        ThinkScratch scratch;
        d2d::rules::ThinkIn in_confused{};
        in_confused.aip = { 10, 5, 50, 100, 100, 0, 15, 0 };
        in_confused.dist = 10;
        in_confused.state = &state_confused;
        in_confused.target = true;
        in_confused.in_melee = false;
        in_confused.state69 = true;
        in_confused.lay_ok = true;
        scratch.point(in_confused);
        const auto think_confused = d2d::rules::mon_think("VileMother", in_confused, rng_confused, no_away);
        assert(think_confused.act == d2d::rules::MonAct::walk);
        assert(rng_confused.low == expected.low && rng_confused.high == expected.high);
    }

    std::puts("OK: vulture_vilemother matches Game.exe 1.14d across all 14 oracle cases + RNG conservation");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_vulture_vilemother: %s\n", error.what());
    return 1;
}
