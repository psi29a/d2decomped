// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d Act 5 unit searches:
// - BaalThrone (FUN_005dc870 via FUN_005dd0b0 mode 3): near_distance < 0x40 and
//   friends() over near rooms.
// - MinionSpawner (FUN_005e2b70 via FUN_005dd0b0 mode 1): counts living near
//   minions / suicide minions (0x1c5 / 0x1cd) with align == 0.
// - SiegeBeast / SiegeTower mount (FUN_005e1720): checks friends() alongside
//   align == 0, BaseId 0x1ec, ride state -1, within reach squared.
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

struct Act5SearchCase {
    int kind;
    int searcher_align;
    int cand_base;
    int cand_align;
    int cand_mode;
    int cand_ai_state;
    int dx;
    int dy;
    int want_found;
    const char* name;
};

constexpr Act5SearchCase kCases[] = {
#include "../act5_search_filters_cases.inc"
};

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

d2d::test::TestData make_fixture(int row_limit, int baal_ce_skill, int spawn_skill) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    data.mon_bin.resize(std::size_t(row_limit));
    for (int idx = 0; idx < row_limit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
    data.monsters.types.resize(std::size_t(row_limit));
    data.mon_npc.resize(std::size_t(row_limit));
    fixture.mon_level(1, 100, 10, 10, 10);

    fixture.skill(baal_ce_skill, "Baal Corpse Explode").srvdofunc = d2d::rules::ServerDoFunction::kBaalCorpseExplode;
    fixture.skill(spawn_skill, "MinionSpawn").srvdofunc = d2d::rules::ServerDoFunction::kMinionSpawner;
    data.mon_seqs["S1"] = { { "S1", 0, 1 } };
    data.mon_seqs["S3"] = { { "S3", 0, 1 } };
    return fixture;
}

}   // namespace

int main() try {
    constexpr int kBaalCeSkill = 285;
    constexpr int kSpawnSkill = 286;
    constexpr int kSpawnerRow = 0x219;
    constexpr int kCandRow = 0x21a;
    constexpr int kTowerRow = 0x21b;
    constexpr int kBaalThroneRow = 0x21e;
    constexpr int kRowLimit = 0x220;
    constexpr int kMapTiles = 50;
    constexpr int kOriginX = 50;
    constexpr int kOriginY = 50;
    constexpr std::uint32_t kNow = 40000;

    Level level;
    level.id = d2d::rules::level_ids::kThroneOfDestruction;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });

    const Crowd crowd;
    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture = make_fixture(kRowLimit, kBaalCeSkill, kSpawnSkill);
        auto& data = fixture.data;

        std::array<Foe, 1> foes{};
        foes[0].x = subtile_center(kOriginX);
        foes[0].y = subtile_center(kOriginY - 10);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;
        foes[0].hostile = row.searcher_align == 2;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;

        auto& cand_type = fixture.monster(kCandRow, "cand_unit", row.cand_base);
        cand_type.size = 1;
        cand_type.can_walk = true;

        if (row.kind == 0) {
            auto& throne_type = fixture.monster(kBaalThroneRow, "baalthrone");
            throne_type.ai_name = "BaalThrone";
            throne_type.size = 3;
            throne_type.diff[0].aip = { 0, 0, 0, 0, 0, 0, 0, 0 };

            Monster self = make_monster(data, kBaalThroneRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;
            self.ai_state2 = 0;
            self.ai_state3 = 0;

            Monster cand = make_monster(data, kCandRow, subtile_center(kOriginX + row.dx), subtile_center(kOriginY + row.dy), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;
            if (row.cand_mode == 12) {
                cand.hit_points = 0;
                cand.mode = "DD";
            }

            std::vector<Monster> pack;
            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));

            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool others_found = (pack[0].ai_state2 & 1) == 0 && pack[0].mode == "NU";
            assert(others_found == (row.want_found != 0));
            if (row.want_found == 0) assert(pack[0].skill == kBaalCeSkill && pack[0].mode == "S3");
        } else if (row.kind == 1) {
            auto& spawner_type = fixture.monster(kSpawnerRow, "minionspawner");
            spawner_type.ai_name = "MinionSpawner";
            spawner_type.skill[0] = "MinionSpawn";
            spawner_type.sk_mode[0] = "S1";
            spawner_type.diff[0].aidist = 40;
            spawner_type.diff[0].aip = { 5, 1, 10, 40, 0, 0, 0, 0 };

            Monster self = make_monster(data, kSpawnerRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;
            self.ai_state = 0;
            self.ai_state2 = 0;

            Monster cand = make_monster(data, kCandRow, subtile_center(kOriginX + row.dx), subtile_center(kOriginY + row.dy), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;
            if (row.cand_mode == 12) {
                cand.hit_points = 0;
                cand.mode = "DD";
            }

            std::vector<Monster> pack;
            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));

            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool counted = pack[0].ai_state2 == 0;
            assert(counted == (row.want_found != 0));
        } else {
            assert(row.kind == 2);
            auto& tower_type = fixture.monster(kTowerRow, "siegetower");
            tower_type.ai_name = "SiegeTower";
            tower_type.diff[0].aidist = 40;
            tower_type.diff[0].aip = { 10, 0, 0, 0, 0, 0, 0, 0 };

            Monster self = make_monster(data, kTowerRow, subtile_center(kOriginX), subtile_center(kOriginY), spawn, 0);
            self.id = 1;
            self.aware = true;
            self.first_sight = true;
            self.align = row.searcher_align;

            Monster cand = make_monster(data, kCandRow, subtile_center(kOriginX + row.dx), subtile_center(kOriginY + row.dy), spawn, 0);
            cand.id = 2;
            cand.align = row.cand_align;
            cand.ai_state = row.cand_ai_state;

            std::vector<Monster> pack;
            pack.push_back(std::move(self));
            pack.push_back(std::move(cand));

            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool mounted = pack[1].ai_state == pack[0].id;
            assert(mounted == (row.want_found != 0));
            if (row.want_found == 0) assert(pack[1].ai_state == row.cand_ai_state);
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    // Multi-room near_order exclusion: units in a non-adjacent room (7 tiles apart, >= 6 tiles)
    // must be ignored by BaalThrone even within 64 subtiles, and by MinionSpawner.
    {
        Level split;
        split.id = d2d::rules::level_ids::kThroneOfDestruction;
        split.ds1 = d2d::ds1::Map(50, 25, 1, 1);
        split.walk.assign(std::size_t(50 * 5 * 25 * 5), 0);
        split.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 20, .height = 20 });
        split.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 27, .y = 0, .width = 20, .height = 20 });

        d2d::test::TestData fixture = make_fixture(kRowLimit, kBaalCeSkill, kSpawnSkill);
        auto& data = fixture.data;
        auto& throne_type = fixture.monster(kBaalThroneRow, "baalthrone");
        throne_type.ai_name = "BaalThrone";
        throne_type.size = 3;
        auto& spawner_type = fixture.monster(kSpawnerRow, "minionspawner");
        spawner_type.ai_name = "MinionSpawner";
        spawner_type.skill[0] = "MinionSpawn";
        spawner_type.sk_mode[0] = "S1";
        spawner_type.diff[0].aidist = 40;
        spawner_type.diff[0].aip = { 5, 1, 10, 40, 0, 0, 0, 0 };
        fixture.monster(kCandRow, "minion1", 0x1c5).can_walk = true;

        std::array<Foe, 1> foes{};
        foes[0].x = subtile_center(50);
        foes[0].y = subtile_center(40);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        std::vector<Missile> shots;

        // 1) BaalThrone at subtile 95 (Room 0) vs living monster at subtile 136 (Room 1, dx = 41 < 64).
        Monster baal = make_monster(data, kBaalThroneRow, subtile_center(95), subtile_center(50), spawn, 0);
        baal.id = 1;
        baal.aware = true;
        baal.ai_state2 = 0;
        baal.ai_state3 = 0;
        Monster far_mon = make_monster(data, kCandRow, subtile_center(136), subtile_center(50), spawn, 0);
        far_mon.id = 2;
        std::vector<Monster> baal_pack;
        baal_pack.push_back(std::move(baal));
        baal_pack.push_back(std::move(far_mon));
        monster_update(data, split, baal_pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, baal_pack);
        assert((baal_pack[0].ai_state2 & 1) != 0 && baal_pack[0].mode == "S3" && baal_pack[0].skill == kBaalCeSkill);

        // 2) MinionSpawner at subtile 50 (Room 0) vs living minion at subtile 140 (Room 1).
        Monster spawner = make_monster(data, kSpawnerRow, subtile_center(50), subtile_center(50), spawn, 0);
        spawner.id = 1;
        spawner.aware = true;
        spawner.first_sight = true;
        spawner.ai_state = 0;
        spawner.ai_state2 = 0;
        Monster far_minion = make_monster(data, kCandRow, subtile_center(140), subtile_center(50), spawn, 0);
        far_minion.id = 2;
        std::vector<Monster> spawner_pack;
        spawner_pack.push_back(std::move(spawner));
        spawner_pack.push_back(std::move(far_minion));
        monster_update(data, split, spawner_pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, spawner_pack);
        assert(spawner_pack[0].ai_state2 == 1);
    }

    std::printf("test_act5_search: ok (%td cases + 2 multi-room)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act5_search: %s\n", error.what());
    return 1;
}
