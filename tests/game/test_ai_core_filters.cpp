// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock game.exe 1.14d AI filter regressions verified against tools/emu/ai_core_filters.py:
// - impregnable (FUN_005d2140): checks MonStats::BaseId (0x222 putriddefiler1, 0x227 painworm1),
//   state 0x6e (impregnated), and align != 2.
// - war_cry_reach (FUN_00554de0 -> FUN_00650d70): uses d2d::rules::friends(owner.align, ally.align).
// - Leash fallback (FUN_005dcf70 -> FUN_005dccc0): near non-town rooms only, targetable units,
//   and near_distance(dx, dy, foe.size) using the candidate's size.
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <cof_anim.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

struct CoreFilterCase {
    int kind;
    int searcher_align;
    int searcher_size;
    int cand_class;
    int cand_align;
    int cand_size;
    int cand_mode;
    int cand_impregnated;
    int cand_targetable;
    int cand_threat;
    int dx;
    int dy;
    int skip_current;
    int line_clear;
    int want_found;
    const char* name;
};

constexpr CoreFilterCase kCases[] = {
#include "../ai_core_filters_cases.inc"
};

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

std::string wl_timing_key(const Monster& monster) {
    std::string key = monster.npc.root + "/" + monster.npc.code + "/WL/" + std::string(cof_weapon_class(monster.npc, "WL"));
    for (const auto& component : monster.npc.comp) key += "/" + component;
    return key;
}

}   // namespace

int main() try {
    constexpr int kImpregnateSkill = 300;
    constexpr int kShoutSkill = 1;
    constexpr int kRowLimit = 0x250;

    constexpr int kMinionRow = 0x1c5;
    constexpr int kDefiler1Row = 0x222;
    constexpr int kDefiler2Row = 0x223;
    constexpr int kPainworm1Row = 0x227;
    constexpr int kPainworm2Row = 0x228;
    constexpr int kOverseerRow = 0x10;
    constexpr int kSkeletonRow = 0x11;
    constexpr int kLeashCandRow = 0x12;

    std::ptrdiff_t checked = 0;

    for (const auto& row : kCases) {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.assign(kRowLimit, std::size_t(kRowLimit));
        data.mon_bin[kMinionRow] = kMinionRow;
        data.mon_bin[kDefiler1Row] = kDefiler1Row;
        data.mon_bin[kPainworm1Row] = kPainworm1Row;
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        constexpr std::uint32_t kNow = 40000;

        if (row.kind == 0) {
            auto& impregnate = fixture.skill(kImpregnateSkill, "Impregnate");
            impregnate.srvdofunc = d2d::rules::ServerDoFunction::kImpregnate;

            auto& defiler_type = fixture.monster(kDefiler1Row, "putriddefiler1", kDefiler1Row);
            defiler_type.ai_name = "PutridDefiler";
            defiler_type.size = 2;
            defiler_type.melee_rng = 0;
            defiler_type.can_walk = true;
            defiler_type.velocity = 4;
            defiler_type.skill[0] = "Impregnate";
            defiler_type.sk_mode[0] = "A1";
            defiler_type.diff[0].aidist = 40;
            defiler_type.diff[0].aip = { 0, 1, 0, 0, 0, 0, 0, 0 };

            fixture.monster(kMinionRow, "minion1", kMinionRow).ai_name = "Minion";
            fixture.monster(kDefiler2Row, "putriddefiler2", kDefiler1Row).ai_name = "PutridDefiler";
            fixture.monster(kPainworm1Row, "painworm1", kPainworm1Row).ai_name = "Minion";
            fixture.monster(kPainworm2Row, "painworm2", kPainworm1Row).ai_name = "Minion";
            data.monsters.types[std::size_t(row.cand_class)].size = 2;
            data.monsters.types[std::size_t(row.cand_class)].can_walk = true;

            Level level;
            level.id = d2d::rules::level_ids::kBloodMoor;
            level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
            level.walk.assign(80 * 80, 0);
            level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 16, .height = 16 });

            std::array<Foe, 1> foes{};
            foes[0].x = subtile_center(40);
            foes[0].y = subtile_center(30);
            foes[0].size = 2;
            foes[0].alive = true;
            foes[0].threat = 14;

            std::vector<Monster> pack;
            pack.reserve(2);
            pack.push_back(make_monster(data, kDefiler1Row, subtile_center(40), subtile_center(40), spawn, 0));
            pack[0].id = 1;
            pack[0].aware = true;
            pack.push_back(make_monster(data, row.cand_class, subtile_center(50), subtile_center(40), spawn, 0));
            pack[1].id = 2;
            pack[1].align = row.cand_align;
            pack[1].impregnated = row.cand_impregnated != 0;
            if (row.cand_mode == 12) {
                pack[1].hit_points = 0;
                pack[1].mode = "DD";
            }

            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool found = pack[0].mode == "WL";
            assert(found == (row.want_found != 0));
        } else if (row.kind == 1) {
            auto& overseer_type = fixture.monster(kOverseerRow, "overseer1");
            overseer_type.size = 2;
            auto& cry = fixture.skill(kShoutSkill, "Shout");
            cry.srvdofunc = d2d::rules::ServerDoFunction::kWarCry;
            cry.srvmissilea = "shout";
            cry.aurastate = "shout";
            fixture.state("shout");
            auto& shout = data.missiles["shout"];
            shout.name = "shout";
            shout.vel = 10;
            shout.range = 10;
            shout.hit_func = 18;
            shout.size = 1;

            Level level;
            level.id = d2d::rules::level_ids::kBloodyFoothills;
            level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
            level.walk.assign(80 * 80, 0);

            std::vector<Monster> pack;
            pack.reserve(2);
            pack.push_back(make_monster(data, kOverseerRow, 8.1f, 8.1f, spawn, 0));
            pack[0].id = 1;
            pack[0].align = row.searcher_align;
            pack.push_back(make_monster(data, kOverseerRow, 8.5f, 8.1f, spawn, 0));
            pack[1].id = 2;
            pack[1].align = row.cand_align;

            Missile shot;
            shot.info = &shout;
            shot.x = 8.5f;
            shot.y = 8.1f;
            shot.flight.crossed = { { 42, 40 } };
            shot.skill = kShoutSkill;
            shot.level = 1;
            shot.owner = pack[0].id;
            shot.owner_align = pack[0].align;
            shots.push_back(shot);

            war_cry_reach(data, level, shots, pack, kNow);
            const bool buffed = std::ranges::any_of(pack[1].states, [](const Monster::SkillState& held) { return held.skill == kShoutSkill; });
            assert(buffed == (row.want_found != 0));
        } else {
            assert(row.kind == 2);
            data.level_mon.resize(std::size_t(d2d::rules::level_ids::kJailLevel1) + 1);
            data.level_mon[std::size_t(d2d::rules::level_ids::kJailLevel1)].spc_walk = 1;

            auto& skel_type = fixture.monster(kSkeletonRow, "skeleton1");
            skel_type.ai_name = "Skeleton";
            skel_type.size = row.searcher_size;
            skel_type.melee = true;
            skel_type.can_walk = true;
            skel_type.velocity = 4;
            skel_type.diff[0].aidist = 60;
            skel_type.diff[0].aip = { 100, 0, 0, 0, 0, 0, 0, 0 };

            auto& cand_type = fixture.monster(kLeashCandRow, "leashcand");
            cand_type.ai_name = "Skeleton";
            cand_type.size = row.cand_size;
            cand_type.threat = row.cand_threat;
            cand_type.killable = true;
            cand_type.can_walk = true;

            Level level;
            level.id = d2d::rules::level_ids::kJailLevel1;
            level.ds1 = d2d::ds1::Map(32, 32, 1, 1);
            level.walk.assign(160 * 160, 0);
            level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 32, .height = 32 });
            // Vertical wall blocking primary foe at (26, 40) from searcher at (20, 40).
            for (int row_y = 35; row_y <= 45; ++row_y) level.walk[std::size_t(row_y) * 160 + 23] = 0x0001;
            if (!row.line_clear)
                for (int col_x = 0; col_x < 160; ++col_x) level.walk[std::size_t(50) * 160 + std::size_t(col_x)] = 0x0001;

            std::vector<Monster> pack;
            pack.reserve(2);
            pack.push_back(make_monster(data, kSkeletonRow, subtile_center(20), subtile_center(40), spawn, 0));
            pack[0].id = 1;
            pack[0].aware = true;
            pack[0].align = row.searcher_align;
            data.npc_timings[wl_timing_key(pack[0])] = GameData::AnimTiming{ .speed = 256, .frames = 8, .action = 4, .directions = 8 };

            pack.push_back(make_monster(data, kLeashCandRow, subtile_center(20 + row.dy), subtile_center(40 + row.dx), spawn, 0));
            pack[1].id = 2;
            pack[1].align = row.cand_align;
            pack[1].buried = row.cand_targetable == 0;

            std::vector<Foe> foes(row.skip_current ? 1 : 2);
            foes[0].x = subtile_center(26);
            foes[0].y = subtile_center(40);
            foes[0].size = 2;
            foes[0].alive = true;
            foes[0].threat = 14;
            foes[0].id = -2;                                     // a player's (Fight::player_foe_id)
            if (!row.skip_current) {
                foes[1].id = pack[1].id;
                foes[1].x = pack[1].unit.x;
                foes[1].y = pack[1].unit.y;
                foes[1].size = row.cand_size;
                foes[1].alive = true;
                foes[1].threat = row.cand_threat;
                foes[1].monster = &pack[1];
            }

            monster_update(data, level, pack[0], foes, game_rng, kNow, 0.04f, crowd, shots, pack);
            const bool leashed = pack[0].chase == 2;              // its chase names its foe by Foe::id
            assert(leashed == (row.want_found != 0));
        }
        ++checked;
    }
    assert(checked == std::ssize(kCases));

    // Leash near-room checks (FUN_005dcf70 -> FUN_00619790): gap 6 skips Room 1, gap 5 includes Room 1.
    for (const int room1_x : { 14, 13 }) {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.assign(kRowLimit, std::size_t(kRowLimit));
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);
        data.level_mon.resize(std::size_t(d2d::rules::level_ids::kJailLevel1) + 1);
        data.level_mon[std::size_t(d2d::rules::level_ids::kJailLevel1)].spc_walk = 1;

        auto& skel_type = fixture.monster(kSkeletonRow, "skeleton1");
        skel_type.ai_name = "Skeleton";
        skel_type.size = 2;
        skel_type.melee = true;
        skel_type.can_walk = true;
        skel_type.velocity = 4;
        skel_type.diff[0].aidist = 60;
        skel_type.diff[0].aip = { 100, 0, 0, 0, 0, 0, 0, 0 };

        Level level;
        level.id = d2d::rules::level_ids::kJailLevel1;
        level.ds1 = d2d::ds1::Map(32, 32, 1, 1);
        level.walk.assign(160 * 160, 0);
        level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 8, .height = 16 });
        level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = room1_x, .y = 0, .width = 8, .height = 16 });
        for (int row_y = 30; row_y <= 50; ++row_y) level.walk[std::size_t(row_y) * 160 + 30] = 0x0001;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::vector<Monster> pack{ make_monster(data, kSkeletonRow, subtile_center(33), subtile_center(40), spawn, 0) };
        pack[0].id = 1;
        pack[0].aware = true;
        data.npc_timings[wl_timing_key(pack[0])] = GameData::AnimTiming{ .speed = 256, .frames = 8, .action = 4, .directions = 8 };

        std::array<Foe, 2> foes{};
        foes[0].x = subtile_center(27);
        foes[0].y = subtile_center(40);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;
        foes[1].x = subtile_center(72);
        foes[1].y = subtile_center(40);
        foes[1].size = 2;
        foes[1].alive = true;
        foes[1].threat = 14;
        foes[0].id = -2; foes[1].id = -4;                        // two players' (Fight::player_foe_id)
        monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert(pack[0].chase == (room1_x == 13 ? -4 : -1));
    }

    // Leash non-town gate (FUN_005dcf70 -> FUN_0061ab00): town room does not leash, Jail room does.
    for (const bool in_town : { true, false }) {
        d2d::test::TestData fixture;
        auto& data = fixture.data;
        data.mon_bin.assign(kRowLimit, std::size_t(kRowLimit));
        data.monsters.types.resize(kRowLimit);
        data.mon_npc.resize(kRowLimit);
        fixture.mon_level(1, 100, 10, 10, 10);
        const int level_id = in_town ? d2d::rules::level_ids::kRogueEncampment : d2d::rules::level_ids::kJailLevel1;
        data.level_mon.resize(std::size_t(std::max(level_id, d2d::rules::level_ids::kJailLevel1)) + 1);
        data.level_mon[std::size_t(level_id)].spc_walk = 1;

        auto& skel_type = fixture.monster(kSkeletonRow, "skeleton1");
        skel_type.ai_name = "Skeleton";
        skel_type.size = 2;
        skel_type.melee = true;
        skel_type.killable = true;
        skel_type.can_walk = true;
        skel_type.velocity = 4;
        skel_type.diff[0].aidist = 60;
        skel_type.diff[0].aip = { 100, 0, 0, 0, 0, 0, 0, 0 };

        Level level;
        level.id = level_id;
        level.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        level.walk.assign(80 * 80, 0);
        level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 16, .height = 16 });
        for (int row_y = 30; row_y <= 50; ++row_y) level.walk[std::size_t(row_y) * 80 + 30] = 0x0001;

        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng game_rng{ 7 };
        const Crowd crowd;
        std::vector<Missile> shots;
        std::vector<Monster> pack;
        pack.reserve(3);
        pack.push_back(make_monster(data, kSkeletonRow, subtile_center(33), subtile_center(40), spawn, 0));
        pack[0].id = 1;
        pack[0].aware = true;
        data.npc_timings[wl_timing_key(pack[0])] = GameData::AnimTiming{ .speed = 256, .frames = 8, .action = 4, .directions = 8 };
        pack.push_back(make_monster(data, kSkeletonRow, subtile_center(27), subtile_center(40), spawn, 0));
        pack[1].id = 2;
        pack[1].align = 1;
        pack.push_back(make_monster(data, kSkeletonRow, subtile_center(33), subtile_center(60), spawn, 0));
        pack[2].id = 3;
        pack[2].align = 1;

        std::array<Foe, 2> foes{};
        foes[0].x = pack[1].unit.x;
        foes[0].y = pack[1].unit.y;
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;
        foes[0].monster = &pack[1];
        foes[1].x = pack[2].unit.x;
        foes[1].y = pack[2].unit.y;
        foes[1].size = 2;
        foes[1].alive = true;
        foes[1].threat = 14;
        foes[1].monster = &pack[2];
        foes[0].id = pack[1].id; foes[1].id = pack[2].id;
        monster_update(data, level, pack[0], foes, game_rng, 40000, 0.04f, crowd, shots, pack);
        assert(pack[0].chase == (in_town ? -1 : pack[2].id));
    }

    std::puts("OK: ai_core_filters matches Game.exe 1.14d across all 24 oracle cases + far-room/town leash checks");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ai_core_filters: %s\n", error.what());
    return 1;
}
