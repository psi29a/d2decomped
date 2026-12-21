// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d second_target / pet_second_foe / pet_nears fidelity:
// - FUN_005ddc30 (mode 6: second_target, Fight::pet_second_foe):
//   - room-list order (FUN_005dce60: highest room_stamp first), including
//     monsters and hostile players interleaved in Fight::pet_second_foe.
//   - candidate mode-only liveness (FUN_005dc970 -> FUN_005541b0: !gone && !DT && !DD,
//     accepts NU with hp == 0, rejects DT/DD with hp > 0, rejects gone).
//   - candidate attackable flag 0x04 (FUN_00451f30).
//   - searcher mode-only liveness in Fight::pet_second_foe.
//   - bounds-checked monster.type against game_data.monsters.types.
// - FUN_005dd0b0 (mode 5: Fight::pet_nears):
//   - searcher mode-only liveness (FUN_005dcf70 -> FUN_005541b0).
//   - candidate mode-only liveness + flag 0x04 (FUN_005dca70).
//   - bounds-checked monster.type (skipping OOB while keeping index alignment).
// Zero-MPQ regression test using d2d::test::TestData.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <outdoor.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct SecondTargetCase {
    int kind;
    int searcher_mode;
    int searcher_gone;
    int town;
    int c0_type;
    int c0_class;
    int c0_mode;
    int c0_gone;
    int c0_flag4;
    int c0_align;
    int c0_dx;
    int c0_stamp;
    int c1_present;
    int c1_type;
    int c1_class;
    int c1_mode;
    int c1_gone;
    int c1_flag4;
    int c1_align;
    int c1_dx;
    int c1_stamp;
    int want_idx;
    int want_gap;
    const char* name;
};

constexpr SecondTargetCase kCases[] = {
#include "../second_target_search_cases.inc"
};

constexpr int kKindSecond = 0;
constexpr int kKindNears = 1;
constexpr std::array<int, 8> kThreats{ 0, 1, 2, 10, 14, 1, 2, 11 };

constexpr int kModeDt = 0;
constexpr int kModeDd = 12;
constexpr int kModePlrDead = 17;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

std::string_view mode_name(int mode) {
    if (mode == kModeDt) return "DT";
    if (mode == kModeDd) return "DD";
    return "NU";
}

d2d::test::TestData make_fixture() {
    d2d::test::TestData fixture;
    fixture.data.monsters.types.resize(kThreats.size());
    fixture.data.mon_npc.resize(kThreats.size());
    fixture.data.mon_bin.resize(kThreats.size());
    for (std::size_t row = 0; row < kThreats.size(); ++row) {
        auto& info = fixture.data.monsters.types[row];
        info.id = "mon" + std::to_string(row);
        info.base = int(row);
        info.size = 1;
        info.threat = kThreats[row];
        fixture.data.mon_npc[row].id = info.id;
        fixture.data.mon_npc[row].shape.size = 1;
        fixture.data.mon_bin[row] = int(row);
    }
    return fixture;
}

Level make_open_level(bool town) {
    Level level;
    level.id = town ? d2d::rules::level_ids::kRogueEncampment : d2d::rules::level_ids::kBloodMoor;
    level.ds1 = d2d::ds1::Map(20, 20, 1, 1);
    level.walk.assign(std::size_t(20 * 5 * 20 * 5), std::uint16_t(0));
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 20, .height = 20 });
    return level;
}

Monster make_cand(const GameData& data, const Level& level, int cls, int mode, int gone, int flag4, int align, int dx, int stamp, int id) {
    Monster mon;
    mon.id = id;
    mon.type = cls;
    mon.mode = mode_name(mode);
    // Test mode-only liveness: NU uses hp=0, DT/DD use hp=100.
    mon.stats.hit_points = 100;
    mon.hit_points = (mode == kModeDt || mode == kModeDd) ? 100 : 0;
    mon.gone = gone != 0;
    mon.killable = flag4 != 0;
    mon.align = align;
    mon.unit.x = subtile_center(10 + dx);
    mon.unit.y = subtile_center(10);
    mon.unit.shape.size = 1;
    mon.unit.room_seen = 0;
    mon.unit.room_level = &level;
    mon.unit.room_stamp = std::uint32_t(stamp);
    if (cls >= 0 && std::size_t(cls) < data.monsters.types.size()) mon.npc = data.mon_npc[std::size_t(cls)];
    return mon;
}

Monster make_searcher(const GameData& data, int mode, int gone) {
    Monster mon;
    mon.id = 1;
    mon.type = 0;
    mon.mode = mode_name(mode);
    mon.stats.hit_points = 100;
    mon.hit_points = (mode == kModeDt || mode == kModeDd) ? 100 : 0;
    mon.gone = gone != 0;
    mon.align = 2;
    mon.path_steps = 5;
    mon.unit.x = subtile_center(10);
    mon.unit.y = subtile_center(10);
    mon.unit.shape.size = 1;
    mon.unit.room_stamp = 1;
    mon.npc = data.mon_npc[0];
    return mon;
}

void run_second_case(const SecondTargetCase& row) {
    if (row.c0_type == 0 && row.c0_mode == kModePlrDead) {
        std::printf("SKIP: %s (Fight::pet_second_foe takes pre-filtered live hostile players)\n", row.name);
        return;
    }
    d2d::test::TestData fixture = make_fixture();
    const Level level = make_open_level(row.town != 0);
    const Crowd crowd;
    World world(&fixture.data, -1, -1);
    world.level = &level;
    auto& fight = world.fight;

    const Monster searcher = make_searcher(fixture.data, row.searcher_mode, row.searcher_gone);
    std::vector<Fight::Hero> owned_players;
    std::vector<Fight::Hero*> player_ptrs;
    std::vector<int> slot_to_cand;
    int player_slot_cand = -1;

    auto add_cand = [&](int cand_idx, int present, int unit_type, int cls, int mode, int gone, int flag4, int align, int dx, int stamp) {
        if (!present) return;
        if (unit_type == 1) {
            slot_to_cand.push_back(cand_idx);
            fight.monsters.push_back(make_cand(fixture.data, level, cls, mode, gone, flag4, align, dx, stamp, 10 + cand_idx));
        } else {
            auto& hero = owned_players.emplace_back();
            hero.player.x = subtile_center(10 + dx);
            hero.player.y = subtile_center(10);
            hero.player.room_stamp = std::uint32_t(stamp);
            player_slot_cand = cand_idx;
        }
    };

    add_cand(0, 1, row.c0_type, row.c0_class, row.c0_mode, row.c0_gone, row.c0_flag4, row.c0_align, row.c0_dx, row.c0_stamp);
    add_cand(1, row.c1_present, row.c1_type, row.c1_class, row.c1_mode, row.c1_gone, row.c1_flag4, row.c1_align, row.c1_dx, row.c1_stamp);
    for (auto& hero : owned_players) player_ptrs.push_back(&hero);

    int pet_gap = -1;
    const int pet_pick = fight.pet_second_foe(searcher, 1, crowd, pet_gap, player_ptrs);
    int mapped_pet = -1;
    if (pet_pick >= 0) {
        if (std::size_t(pet_pick) < fight.monsters.size()) mapped_pet = slot_to_cand[std::size_t(pet_pick)];
        else mapped_pet = player_slot_cand;
    }
    if (mapped_pet != row.want_idx || pet_gap != row.want_gap) {
        std::fprintf(stderr, "FAIL pet_second_foe %s: got (%d, %d), want (%d, %d)\n",
                     row.name, mapped_pet, pet_gap, row.want_idx, row.want_gap);
        assert(false);
    }

    // For monster-only live-searcher cases, verify standalone second_target matches too.
    if (owned_players.empty() && row.searcher_gone == 0 && row.searcher_mode != kModeDt && row.searcher_mode != kModeDd) {
        int st_gap = -1;
        const int st_pick = second_target(fixture.data, level, crowd, searcher.unit, 1, fight.monsters, row.town != 0, st_gap);
        const int mapped_st = st_pick >= 0 ? slot_to_cand[std::size_t(st_pick)] : -1;
        if (mapped_st != row.want_idx || st_gap != row.want_gap) {
            std::fprintf(stderr, "FAIL second_target %s: got (%d, %d), want (%d, %d)\n",
                         row.name, mapped_st, st_gap, row.want_idx, row.want_gap);
            assert(false);
        }
    }
}

void run_nears_case(const SecondTargetCase& row) {
    d2d::test::TestData fixture = make_fixture();
    const Level level = make_open_level(row.town != 0);
    World world(&fixture.data, -1, -1);
    world.level = &level;
    auto& fight = world.fight;

    const Monster searcher = make_searcher(fixture.data, row.searcher_mode, row.searcher_gone);
    fight.monsters.push_back(make_cand(fixture.data, level, row.c0_class, row.c0_mode, row.c0_gone, row.c0_flag4, row.c0_align, row.c0_dx, row.c0_stamp, 10));
    if (row.c1_present)
        fight.monsters.push_back(make_cand(fixture.data, level, row.c1_class, row.c1_mode, row.c1_gone, row.c1_flag4, row.c1_align, row.c1_dx, row.c1_stamp, 11));

    const auto res = fight.pet_nears(searcher, 1, false, true);
    const auto pick = d2d::rules::search_near(res.nears, 2, false);
    const int picked = pick.target >= 0 ? pick.target : pick.second;
    const int got_idx = picked >= 0 ? res.near_of[std::size_t(picked)] : -1;
    const int got_gap = pick.target >= 0 ? pick.best : pick.second_best;
    if (got_idx != row.want_idx || got_gap != row.want_gap) {
        std::fprintf(stderr, "FAIL pet_nears %s: got (%d, %d), want (%d, %d)\n",
                     row.name, got_idx, got_gap, row.want_idx, row.want_gap);
        assert(false);
    }
}

void run_extra_bounds_and_flags() {
    d2d::test::TestData fixture = make_fixture();
    const Level level = make_open_level(false);
    const Crowd crowd;
    World world(&fixture.data, -1, -1);
    world.level = &level;
    auto& fight = world.fight;

    const Monster searcher = make_searcher(fixture.data, 1, 0);
    // OOB monster in pet_nears (ordered=false) must emit a skipped entry and keep index alignment.
    fight.monsters.push_back(make_cand(fixture.data, level, -1, 1, 0, 1, 0, 5, 30, 20));
    fight.monsters.push_back(make_cand(fixture.data, level, 99, 1, 0, 1, 0, 5, 25, 21));
    fight.monsters.push_back(make_cand(fixture.data, level, 2, 1, 0, 1, 0, 10, 10, 22));
    const auto unordered = fight.pet_nears(searcher, 1, false, false);
    assert(unordered.nears.size() == 3);
    assert(unordered.nears[0].skip);
    assert(unordered.nears[1].skip);
    assert(!unordered.nears[2].skip);
    const auto unordered_pick = d2d::rules::search_near(unordered.nears, 2, false);
    assert(unordered_pick.target == 2);

    // Buried, aloft, riding, and rising monsters are rejected by mode_attackable (flag 0x04).
    for (int flag_kind = 0; flag_kind < 4; ++flag_kind) {
        fight.monsters.clear();
        Monster cand = make_cand(fixture.data, level, 2, 1, 0, 1, 0, 10, 10, 30 + flag_kind);
        if (flag_kind == 0) cand.buried = true;
        else if (flag_kind == 1) cand.aloft = true;
        else if (flag_kind == 2) cand.riding = true;
        else cand.rising = true;
        fight.monsters.push_back(std::move(cand));
        int gap = 0;
        const int st_pick = second_target(fixture.data, level, crowd, searcher.unit, 1, fight.monsters, false, gap);
        assert(st_pick == -1 && gap == 0x7fffffff);
        const int pet_pick = fight.pet_second_foe(searcher, 1, crowd, gap);
        assert(pet_pick == -1 && gap == 0x7fffffff);
        const auto near_res = fight.pet_nears(searcher, 1, false, true);
        const auto near_pick = d2d::rules::search_near(near_res.nears, 2, false);
        assert(near_pick.target == -1 && near_pick.second == -1);
    }
}

}  // namespace

int main() try {
    int ran = 0;
    for (const auto& row : kCases) {
        if (row.kind == kKindSecond) run_second_case(row);
        else if (row.kind == kKindNears) run_nears_case(row);
        else assert(false);
        ++ran;
    }
    run_extra_bounds_and_flags();
    std::printf("test_second_target_search: ok (%d oracle cases + extra checks)\n", ran);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_second_target_search: %s\n", error.what());
    return 1;
}
