// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d FUN_005dc380 (near_distance) search callbacks:
// - Non-unique FallenShaman (FUN_005f1440 -> FUN_005dcda0) compares linear
//   near_distance(dx, dy, type_info.size) <= aip4 * aip4.
// - VileMother (FUN_005fa010 -> FUN_005dce10) counts young within
//   near_distance(dx, dy, type_info.size) <= 25.
// - PutridDefiler (FUN_005efa50) checks impregnable hosts within
//   near_distance(dx, dy, type_info.size) <= 25 using the defiler's own size.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <uniques.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct NearSearchCase {
    int kind;
    int dx;
    int dy;
    int searcher_size;
    int candidate_size;
    int aip4;
    int want_hit;
    const char* name;
};

constexpr NearSearchCase kCases[] = {
#include "../ai_near_search_cases.inc"
};

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

}   // namespace

int main() try {
    constexpr int kResurrectSkill = 228;
    constexpr int kNestSkill = 229;
    constexpr int kImpregnateSkill = 300;

    constexpr int kFallenBase = 0x13;
    constexpr int kShamanRow = 0x3a;
    constexpr int kVileMotherRow = 0x12a;
    constexpr int kVileChildRow = 0x12d;
    constexpr int kDefilerRow = 0x222;
    constexpr int kHostRow = 0x230;
    constexpr int kRowLimit = 0x250;

    constexpr int kMapTiles = 60;
    constexpr int kOriginSub = 50;

    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });

    const Crowd crowd;
    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.resize(kRowLimit);
        for (int i = 0; i < kRowLimit; ++i) data.mon_bin[std::size_t(i)] = std::size_t(i);
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);

        auto& resurrect = fixture.skill(kResurrectSkill, "Resurrect");
        resurrect.srvdofunc = d2d::rules::ServerDoFunction(97);
        data.mon_seqs["S1"] = { { "S1", 0, 1 } };
        auto& nest = fixture.skill(kNestSkill, "Nest");
        nest.srvdofunc = d2d::rules::ServerDoFunction::kNest;
        data.mon_seqs["SQ"] = { { "S1", 0, 1 } };
        auto& impregnate = fixture.skill(kImpregnateSkill, "Impregnate");
        impregnate.srvdofunc = d2d::rules::ServerDoFunction::kImpregnate;

        std::array<Foe, 1> foes{};
        foes[0].x = subtile_center(kOriginSub);
        foes[0].y = subtile_center(kOriginSub - 10);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;
        std::vector<Monster> pack;
        constexpr std::uint32_t kNow = 40000;

        if (row.kind == 0) {
            auto& shaman_type = fixture.monster(kShamanRow, "fallenshaman1");
            shaman_type.ai_name = "FallenShaman";
            shaman_type.size = row.searcher_size;
            shaman_type.can_walk = true;
            shaman_type.velocity = 4;
            shaman_type.skill[0] = "Resurrect";
            shaman_type.sk_mode[0] = "S1";
            shaman_type.diff[0].aidist = 40;
            shaman_type.diff[0].aip = { 100, 0, 0, row.aip4, 0, 0, 0, 0 };

            auto& fallen_type = fixture.monster(kFallenBase, "fallen1");
            fallen_type.ai_name = "Fallen";
            fallen_type.size = row.candidate_size;
            fallen_type.can_walk = true;

            Monster shaman = make_monster(data, kShamanRow, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0);
            shaman.id = 1;
            shaman.aware = true;
            shaman.leader = 0;

            Monster corpse = make_monster(data, kFallenBase, subtile_center(kOriginSub + row.dx), subtile_center(kOriginSub + row.dy), spawn, 0);
            corpse.id = 2;
            corpse.leader = 0;
            corpse.hit_points = 0;
            corpse.mode = "DD";

            pack.push_back(std::move(shaman));
            pack.push_back(std::move(corpse));
            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool hit = pack[0].skill == kResurrectSkill;
            assert(hit == (row.want_hit != 0));
        } else if (row.kind == 1) {
            auto& vile_type = fixture.monster(kVileMotherRow, "vilemother1");
            vile_type.ai_name = "VileMother";
            vile_type.size = row.searcher_size;
            vile_type.can_walk = true;
            vile_type.velocity = 4;
            vile_type.spawn = "vilechild1";
            vile_type.skill[0] = "Nest";
            vile_type.sk_mode[0] = "SQ";
            vile_type.diff[0].aidist = 40;
            vile_type.diff[0].aip = { 10, 1, 100, 0, 0, 0, 0, 0 };

            auto& child_type = fixture.monster(kVileChildRow, "vilechild1");
            child_type.ai_name = "VileDog";
            child_type.size = row.candidate_size;
            child_type.can_walk = true;

            Monster mother = make_monster(data, kVileMotherRow, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0);
            mother.id = 1;
            mother.aware = true;

            Monster child = make_monster(data, kVileChildRow, subtile_center(kOriginSub + row.dx), subtile_center(kOriginSub + row.dy), spawn, 0);
            child.id = 2;

            pack.push_back(std::move(mother));
            pack.push_back(std::move(child));
            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            // aip[1] == 1 stops laying when 1 young is counted within near_distance <= 25.
            const bool counted_young = !pack[0].nesting && pack[0].ai_state == 0;
            assert(counted_young == (row.want_hit != 0));
        } else {
            assert(row.kind == 2);
            auto& defiler_type = fixture.monster(kDefilerRow, "putriddefiler1");
            defiler_type.ai_name = "PutridDefiler";
            defiler_type.size = row.searcher_size;
            defiler_type.melee_rng = 0;
            defiler_type.can_walk = true;
            defiler_type.velocity = 4;
            defiler_type.skill[0] = "Impregnate";
            defiler_type.sk_mode[0] = "A1";
            defiler_type.diff[0].aidist = 40;
            defiler_type.diff[0].aip = { 0, 1, 0, 0, 0, 0, 0, 0 };

            auto& host_type = fixture.monster(kHostRow, "host1");
            host_type.ai_name = "Minion";
            host_type.size = row.candidate_size;
            host_type.can_walk = true;

            Monster defiler = make_monster(data, kDefilerRow, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0);
            defiler.id = 1;
            defiler.aware = true;

            Monster host = make_monster(data, kHostRow, subtile_center(kOriginSub + row.dx), subtile_center(kOriginSub + row.dy), spawn, 0);
            host.id = 2;

            pack.push_back(std::move(defiler));
            pack.push_back(std::move(host));
            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool hit = pack[0].mode == "WL";
            assert(hit == (row.want_hit != 0));
            if (row.want_hit == 0) assert(pack[0].mode == "NU");
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    // Unique FallenShaman (FUN_005f1380) keeps squared Euclidean aip4 * aip4 via shaman_corpse_reach.
    {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.resize(kRowLimit);
        for (int i = 0; i < kRowLimit; ++i) data.mon_bin[std::size_t(i)] = std::size_t(i);
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);

        auto& resurrect = fixture.skill(kResurrectSkill, "Resurrect");
        resurrect.srvdofunc = d2d::rules::ServerDoFunction(97);
        data.mon_seqs["S1"] = { { "S1", 0, 1 } };

        auto& shaman_type = fixture.monster(kShamanRow, "fallenshaman1");
        shaman_type.ai_name = "FallenShaman";
        shaman_type.size = 2;
        shaman_type.can_walk = true;
        shaman_type.velocity = 4;
        shaman_type.skill[0] = "Resurrect";
        shaman_type.sk_mode[0] = "S1";
        shaman_type.diff[0].aidist = 40;
        shaman_type.diff[0].aip = { 100, 0, 0, 15, 0, 0, 0, 0 };

        auto& fallen_type = fixture.monster(kFallenBase, "fallen1");
        fallen_type.ai_name = "Fallen";
        fallen_type.size = 2;
        fallen_type.can_walk = true;

        std::array<Foe, 1> foes{};
        foes[0].x = subtile_center(kOriginSub);
        foes[0].y = subtile_center(kOriginSub - 10);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;

        auto run_unique = [&](int dx) {
            Monster unique_shaman = make_monster(data, kShamanRow, subtile_center(kOriginSub), subtile_center(kOriginSub), spawn, 0);
            unique_shaman.id = 1;
            unique_shaman.boss = d2d::rules::Boss::unique;
            unique_shaman.aware = true;
            unique_shaman.first_sight = true;

            Monster corpse = make_monster(data, kFallenBase, subtile_center(kOriginSub + dx), subtile_center(kOriginSub), spawn, 0);
            corpse.id = 2;
            corpse.hit_points = 0;
            corpse.mode = "DD";

            std::vector<Monster> pack;
            pack.push_back(std::move(unique_shaman));
            pack.push_back(std::move(corpse));
            monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
            return pack[0].skill;
        };
        assert(run_unique(15) == kResurrectSkill);
        assert(run_unique(20) != kResurrectSkill);
    }

    std::printf("test_ai_near_search: ok (%td cases)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ai_near_search: %s\n", error.what());
    return 1;
}
