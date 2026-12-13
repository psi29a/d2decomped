// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Monster Resurrect / Resurrect2 corpse collision gates:
// - Think gate FUN_005fd470 (0x5fd4b3..0x5fd506, TgtPlaceCheck): checks
//   FUN_0064d910 at the corpse's subtile with its collision pattern and
//   hardcoded mask 0x3c01 (terrain 0x0c01 + regular units 0x1000 + merc/pet 0x2000),
//   even for flying corpses whose own path mask omits 0x2000.
// - Cast gate FUN_005ccb10 (srvdofunc 97): sets caster flag 0x40 (seq_once) once
//   the corpse is resolved, then re-checks usable corpse and FUN_0064d910(0x3c01)
//   before calling FUN_005cc960 to raise it.
// Zero-MPQ regression test using d2d::test::TestData and tools/emu/resurrect_place.py cases.

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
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
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

constexpr const char* kOracleCases[] = {
#include "../resurrect_place_cases.inc"
};

struct OracleCase {
    std::string kind;
    int has_target = 0;
    int dead = 0;
    int used_or_hide = 0;
    int in_room = 0;
    int pattern = 0;
    int blocker_kind = 0;
    int want_ok = 0;
    int want_once = 0;
};

constexpr int kShamanRow = 0;
constexpr int kCorpseRow = 1;
constexpr int kResurrectSkill = 228;
constexpr int kMapTiles = 16;
constexpr int kMapSubtiles = kMapTiles * 5;
constexpr int kCasterX = 10;
constexpr int kCasterY = 25;
constexpr int kCorpseX = 25;
constexpr int kCorpseY = 25;

float sub_centre(int sub) { return (float(sub) + 0.5f) / 5.f; }

OracleCase parse_case(const char* text) {
    OracleCase row;
    std::istringstream fields{ text };
    const bool ok = bool(fields >> row.kind) && d2d::test::read_in(fields, row.has_target, 0, 1)
                 && d2d::test::read_in(fields, row.dead, 0, 1) && d2d::test::read_in(fields, row.used_or_hide, 0, 1)
                 && d2d::test::read_in(fields, row.in_room, 0, 1) && d2d::test::read_in(fields, row.pattern, 0, 2)
                 && d2d::test::read_in(fields, row.blocker_kind, 0, 7) && d2d::test::read_in(fields, row.want_ok, 0, 1)
                 && d2d::test::read_in(fields, row.want_once, 0, 1);
    assert(ok);
    return row;
}

Level make_level() {
    Level level;
    level.id = d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapSubtiles) * std::size_t(kMapSubtiles), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

void build_fixture(d2d::test::TestData& fixture, int pattern, bool flying) {
    auto& data = fixture.data;
    data.mon_bin.resize(2);
    data.mon_bin[0] = 0;
    data.mon_bin[1] = 1;
    data.monsters.types.resize(2);
    data.mon_npc.resize(2);
    fixture.mon_level(1, 100, 10, 10, 10);

    auto& resurrect = fixture.skill(kResurrectSkill, "Resurrect");
    resurrect.srvdofunc = d2d::rules::ServerDoFunction(97);
    data.mon_seqs["S1"] = { { "S1", 0, 0 }, { "S1", 1, 1 }, { "S1", 2, 0 }, { "S1", 3, 0 } };

    auto& shaman = fixture.monster(kShamanRow, "fallenshaman1");
    shaman.ai_name = "FallenShaman";
    shaman.size = 2;
    shaman.killable = true;
    shaman.can_walk = true;
    shaman.velocity = 4;
    shaman.skill[0] = "Resurrect";
    shaman.sk_mode[0] = "S1";
    shaman.diff[0].aidist = 80;
    shaman.diff[0].aip = { 100, 0, 0, 30, 0, 0, 0, 0 };
    data.mon_npc[kShamanRow].shape = UnitShape::monster(2, false, false, false);

    const int size = pattern == 0 ? 0 : pattern == 2 ? 3 : 2;
    auto& body = fixture.monster(kCorpseRow, "fallen1");
    body.base = 0;
    body.ai_name = "Fallen";
    body.size = size;
    body.killable = true;
    body.can_walk = !flying;
    data.mon_npc[kCorpseRow].shape = UnitShape::monster(size, false, flying, false);
}

void apply_blocker(Level& level, Crowd& crowd, UnitState& blocker, const UnitState* corpse_unit, int blocker_kind) {
    switch (blocker_kind) {
    case 1:
        level.walk[std::size_t(kCorpseY) * kMapSubtiles + std::size_t(kCorpseX)] = 0x0400;
        break;
    case 2:
        level.walk[std::size_t(kCorpseY) * kMapSubtiles + std::size_t(kCorpseX + 1)] = 0x0400;
        break;
    case 3:
        level.walk[std::size_t(kCorpseY + 1) * kMapSubtiles + std::size_t(kCorpseX + 1)] = 0x0400;
        break;
    case 4:
        blocker = UnitState{ .x = Fine::centre(kCorpseX), .y = Fine::centre(kCorpseY),
                             .shape = UnitShape::monster(2, false, false, false) };
        crowd.units.push_back(&blocker);
        break;
    case 5:
        blocker = UnitState{ .x = Fine::centre(kCorpseX), .y = Fine::centre(kCorpseY),
                             .shape = UnitShape::monster(2, true, false, false) };
        crowd.units.push_back(&blocker);
        break;
    case 6:
        blocker = UnitState{ .x = Fine::centre(kCorpseX + 1), .y = Fine::centre(kCorpseY + 1),
                             .shape = UnitShape::monster(2, true, false, false) };
        crowd.units.push_back(&blocker);
        break;
    case 7:
        if (corpse_unit) crowd.units.push_back(corpse_unit);
        break;
    default:
        break;
    }
}

}   // namespace

int main() try {
    std::ptrdiff_t checked = 0;

    for (const char* text : kOracleCases) {
        const OracleCase row = parse_case(text);
        for (const bool flying : { false, true }) {
            d2d::test::TestData fixture;
            build_fixture(fixture, row.pattern, flying);
            const auto& data = fixture.data;
            Level level = make_level();
            Crowd crowd;
            UnitState blocker;
            std::vector<Missile> shots;
            d2d::rules::Rng rng(7);
            d2d::rules::Rng spawn(0x5eed);

            std::vector<Monster> pack;
            pack.push_back(make_monster(data, kShamanRow, sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0));
            pack[0].id = 1;
            pack[0].leader = 0;
            pack[0].aware = true;
            pack[0].first_sight = true;
            if (row.has_target) {
                const float corpse_x = row.in_room ? sub_centre(kCorpseX) : -1.f;
                const float corpse_y = row.in_room ? sub_centre(kCorpseY) : -1.f;
                pack.push_back(make_monster(data, kCorpseRow, corpse_x, corpse_y, spawn, 0));
                pack[1].id = 2;
                pack[1].leader = 0;
                if (row.dead) {
                    pack[1].hit_points = 0;
                    pack[1].mode = "DD";
                }
                pack[1].corpse_used = row.used_or_hide != 0;
            }
            apply_blocker(level, crowd, blocker, row.has_target ? &pack[1].unit : nullptr, row.blocker_kind);

            std::array<Foe, 1> foes{};
            foes[0].x = sub_centre(kCasterX);
            foes[0].y = sub_centre(kCasterY - 10);
            foes[0].size = 2;
            foes[0].alive = true;
            foes[0].threat = 14;

            if (row.kind == "tgt") {
                monster_update(data, level, pack[0], foes, rng, 40000, 0.04f, crowd, shots, pack);
                const bool started = pack[0].skill == kResurrectSkill;
                if (started != (row.want_ok != 0))
                    std::fprintf(stderr, "tgt mismatch (%s, flying=%d): started=%d skill=%d mode=%s\n", text, int(flying), int(started), pack[0].skill, std::string(pack[0].mode).c_str());
                assert(started == (row.want_ok != 0));
            } else {
                pack[0].skill = kResurrectSkill;
                pack[0].skill_unit = row.has_target ? 1 : -1;
                pack[0].seq_done = 0;
                pack[0].seq_once = false;
                pack[0].unit.mode_ms = 0;
                pack[0].mode = "S1";
                monster_update(data, level, pack[0], foes, rng, 80, 0.04f, crowd, shots, pack);
                const bool raised = row.has_target && pack[1].alive() && pack[1].no_exp && pack[1].no_drop
                                    && pack[1].hit_points == pack[1].stats.hit_points;
                const bool once = pack[0].seq_once;
                if (raised != (row.want_ok != 0) || once != (row.want_once != 0))
                    std::fprintf(stderr, "srvdo mismatch (%s, flying=%d): raised=%d once=%d\n", text, int(flying), int(raised), int(once));
                assert(raised == (row.want_ok != 0));
                assert(once == (row.want_once != 0));
            }
            ++checked;
        }
    }

    // Live-occupancy refresh (CodeRabbit review on PR #1077): stale pointers in
    // `crowd` to pack monsters that died later in the same frame do not block,
    // same-frame raised pack monsters added after `crowd` was built do block,
    // and non-pack units + active `crowd.held` leap landing marks are preserved.
    {
        d2d::test::TestData fixture;
        build_fixture(fixture, 1, false);
        const auto& data = fixture.data;
        Level level = make_level();
        std::array<Foe, 1> foes{};
        foes[0].x = sub_centre(kCasterX);
        foes[0].y = sub_centre(kCasterY - 10);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].threat = 14;
        std::vector<Missile> shots;

        auto make_pair = [&](d2d::rules::Rng& spawn) {
            std::vector<Monster> pack{ make_monster(data, kShamanRow, sub_centre(kCasterX), sub_centre(kCasterY), spawn, 0),
                                       make_monster(data, kCorpseRow, sub_centre(kCorpseX), sub_centre(kCorpseY), spawn, 0),
                                       make_monster(data, kCorpseRow, sub_centre(kCorpseX), sub_centre(kCorpseY), spawn, 0) };
            pack[0].id = 1; pack[0].leader = 0; pack[0].aware = true; pack[0].first_sight = true;
            pack[1].id = 2; pack[1].leader = 0; pack[1].hit_points = 0; pack[1].mode = "DD";
            pack[2].id = 3; pack[2].leader = 0;
            return pack;
        };

        // 1. Stale dead monster retained in `crowd` must NOT block think or cast.
        for (int phase = 0; phase < 2; ++phase) {
            d2d::rules::Rng spawn{ 1 };
            d2d::rules::Rng rng{ 1 };
            auto pack = make_pair(spawn);
            pack[2].hit_points = 0;
            pack[2].mode = "DT";
            Crowd crowd;
            crowd.units.push_back(&pack[0].unit);
            crowd.units.push_back(&pack[2].unit);
            if (phase == 0) {
                monster_update(data, level, pack[0], foes, rng, 40000, 0.04f, crowd, shots, pack);
                assert(pack[0].skill == kResurrectSkill);
            } else {
                pack[0].skill = kResurrectSkill;
                pack[0].skill_unit = 1;
                pack[0].seq_done = 0;
                pack[0].seq_once = false;
                pack[0].unit.mode_ms = 0;
                pack[0].mode = "S1";
                monster_update(data, level, pack[0], foes, rng, 80, 0.04f, crowd, shots, pack);
                assert(pack[1].alive());
                assert(pack[0].seq_once);
            }
            ++checked;
        }

        // 2. Monster raised earlier in the same frame (in `pack`, absent from `crowd`) MUST block think and cast.
        for (int phase = 0; phase < 2; ++phase) {
            d2d::rules::Rng spawn{ 1 };
            d2d::rules::Rng rng{ 1 };
            auto pack = make_pair(spawn);
            pack[2].mode = "NU";
            Crowd crowd;
            crowd.units.push_back(&pack[0].unit);
            if (phase == 0) {
                monster_update(data, level, pack[0], foes, rng, 40000, 0.04f, crowd, shots, pack);
                assert(pack[0].skill != kResurrectSkill);
            } else {
                pack[0].skill = kResurrectSkill;
                pack[0].skill_unit = 1;
                pack[0].seq_done = 0;
                pack[0].seq_once = false;
                pack[0].unit.mode_ms = 0;
                pack[0].mode = "S1";
                monster_update(data, level, pack[0], foes, rng, 80, 0.04f, crowd, shots, pack);
                assert(!pack[1].alive());
                assert(pack[0].seq_once);
            }
            ++checked;
        }

        // 3. Non-pack live unit (`0x2000` merc) and active `crowd.held` leap landing mark are preserved.
        {
            d2d::rules::Rng spawn{ 1 };
            d2d::rules::Rng rng{ 1 };
            auto pack = make_pair(spawn);
            pack[2].hit_points = 0;
            pack[2].mode = "DD";
            UnitState merc{ .x = Fine::centre(kCorpseX), .y = Fine::centre(kCorpseY),
                            .shape = UnitShape::monster(2, true, false, false) };
            Crowd crowd;
            crowd.units.push_back(&pack[0].unit);
            crowd.units.push_back(&merc);
            auto arm_cast = [&] {
                pack[0].skill = kResurrectSkill;
                pack[0].skill_unit = 1;
                pack[0].seq_done = 0;
                pack[0].seq_once = false;
                pack[0].unit.mode_ms = 0;
                pack[0].mode = "S1";
            };
            arm_cast();
            monster_update(data, level, pack[0], foes, rng, 80, 0.04f, crowd, shots, pack);
            assert(!pack[1].alive());
            ++checked;

            crowd.units.pop_back();
            UnitState leap_mark{ .x = Fine::centre(kCorpseX), .y = Fine::centre(kCorpseY),
                                 .shape = UnitShape::monster(2, false, false, false) };
            bool leaping = true;
            crowd.held.emplace_back(&leap_mark, &leaping);
            arm_cast();
            monster_update(data, level, pack[0], foes, rng, 80, 0.04f, crowd, shots, pack);
            assert(!pack[1].alive());
            ++checked;

            leaping = false;
            arm_cast();
            monster_update(data, level, pack[0], foes, rng, 80, 0.04f, crowd, shots, pack);
            assert(pack[1].alive());
            ++checked;
        }
    }

    std::printf("test_resurrect_place: %td assertions passed (flying and non-flying corpses)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_resurrect_place: %s\n", error.what());
    return 1;
}
