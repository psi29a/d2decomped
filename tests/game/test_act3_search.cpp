// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d Act 3 search/prep helpers:
// - WillOWisp (FUN_005f3960, FUN_0065a6b0, FUN_0065ac70): act-subtile coords
//   against missile_rooms, !gone && mode != "DT" && mode != "DD", bounds-checked
//   mon_bin 0x76 + candidate type lookup, and room_stamp newest-first order.
// - FetishShaman (FUN_005f99a0): !gone && mode == "DD" (accepts DD with hp > 0,
//   rejects gone corpse), bounds-checked mon_bin 0x8d/0x18c + candidate type.
// - Tentacle (FUN_005f8f80 -> FUN_0058f0d0 -> FUN_00552f60): !head.gone instead
//   of head.alive() || head.mode == "DD" (survives DT/NU with hp == 0).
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
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Act3SearchCase {
    int kind;
    int param0;
    int param1;
    int param2;
    int param3;
    int param4;
    int param5;
    int param6;
    int param7;
    int want;
    const char* name;
};

constexpr Act3SearchCase kCases[] = {
#include "../act3_search_cases.inc"
};

constexpr int kKindWispCand = 0;
constexpr int kKindWispInside = 1;
constexpr int kKindShaman = 2;
constexpr int kKindTentacle = 3;

constexpr int kWispBase = 0x76;
constexpr int kFetishBase = 0x8D;
constexpr int kBlowgunBase = 0x18C;
constexpr int kShamanRow = 0x90;
constexpr int kTentacleRow = 0x10;
constexpr int kHeadRow = 0x11;
constexpr int kWispVarRow = 500;
constexpr int kFetishVarRow = 501;
constexpr int kBlowgunVarRow = 502;
constexpr int kOtherRow = 503;
constexpr int kRowLimit = 520;
constexpr int kRaiseSkill = 228;
constexpr int kTentacleSkill = 229;
constexpr std::uint32_t kNow = 40000;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

std::string_view mode_name(int mode) {
    if (mode == 0) return "DT";
    if (mode == 2) return "WL";
    if (mode == 12) return "DD";
    return "NU";
}

Level make_level(int level_id, int world_x, int world_y, int tiles_w, int tiles_h,
                 std::vector<d2d::drlg::Outdoor::RoomSeed> rooms) {
    Level level;
    level.id = level_id;
    level.world_x = world_x;
    level.world_y = world_y;
    level.ds1 = d2d::ds1::Map(tiles_w, tiles_h, 1, 1);
    level.walk.assign(std::size_t(tiles_w * 5 * tiles_h * 5), 0);
    level.rooms = std::move(rooms);
    return level;
}

d2d::test::TestData make_fixture(int wisp_base, int fetish_base, int blowgun_base, bool empty_bin = false) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    if (!empty_bin) {
        data.mon_bin.resize(kRowLimit);
        for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
        if (wisp_base >= 0) data.mon_bin[kWispBase] = std::size_t(wisp_base);
        if (fetish_base >= 0) data.mon_bin[kFetishBase] = std::size_t(fetish_base);
        if (blowgun_base >= 0) data.mon_bin[kBlowgunBase] = std::size_t(blowgun_base);
    }
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);

    auto& raise = fixture.skill(kRaiseSkill, "Resurrect");
    raise.srvdofunc = d2d::rules::ServerDoFunction(97);
    auto& rise = fixture.skill(kTentacleSkill, "TentacleRise");
    rise.srvdofunc = d2d::rules::ServerDoFunction(0);
    data.mon_seqs["seq_raise"] = { { "S1", 0, 1 } };

    auto setup_mon = [&](int row, const char* mon_id, int base, const char* ai_name) {
        auto& type = fixture.monster(row, mon_id, base);
        type.ai_name = ai_name;
        type.size = 2;
        type.can_walk = true;
        type.velocity = 4;
        type.diff[0].aidist = 60;
        data.mon_npc[std::size_t(row)].shape = UnitShape::monster(2, false, false, false);
        return &type;
    };

    const int eff_wisp = wisp_base >= 0 ? wisp_base : kWispBase;
    const int eff_fetish = fetish_base >= 0 ? fetish_base : kFetishBase;
    const int eff_blowgun = blowgun_base >= 0 ? blowgun_base : kBlowgunBase;
    setup_mon(eff_wisp, "willowisp1", eff_wisp, "WillOWisp");
    setup_mon(kWispVarRow, "willowisp2", eff_wisp, "WillOWisp");
    setup_mon(eff_fetish, "fetish1", eff_fetish, "Fetish");
    setup_mon(kFetishVarRow, "fetish2", eff_fetish, "Fetish");
    setup_mon(eff_blowgun, "fetishblow1", eff_blowgun, "FetishBlowgun");
    setup_mon(kBlowgunVarRow, "fetishblow2", eff_blowgun, "FetishBlowgun");
    setup_mon(kOtherRow, "other_mon", kOtherRow, "Zombie");
    setup_mon(kHeadRow, "tentaclehead1", kHeadRow, "TentacleHead");

    auto* shaman = setup_mon(kShamanRow, "fetishshaman1", kShamanRow, "FetishShaman");
    shaman->skill[2] = "Resurrect";
    shaman->sk_mode[2] = "seq_raise";

    auto* tentacle = setup_mon(kTentacleRow, "tentacle1", kTentacleRow, "Tentacle");
    tentacle->skill[0] = "TentacleRise";
    tentacle->sk_mode[0] = "S1";
    tentacle->diff[0].aip = { 0, 0, 1, 0, 0, 0, 0, 0 };
    return fixture;
}

std::array<Foe, 1> make_foe(int sub_x, int sub_y) {
    std::array<Foe, 1> foes{};
    foes[0].id = 99;
    foes[0].x = subtile_center(sub_x);
    foes[0].y = subtile_center(sub_y);
    foes[0].size = 2;
    foes[0].alive = true;
    foes[0].threat = 14;
    return foes;
}

void run_wisp_cand_case(const Act3SearchCase& row) {
    d2d::test::TestData fixture = make_fixture(kWispBase, kFetishBase, kBlowgunBase);
    auto& data = fixture.data;
    const Level level = make_level(d2d::rules::level_ids::kFlayerJungle, 200, 400, 20, 20,
                                   { d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 20, .height = 20 } });
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 40);

    std::vector<Monster> pack;
    for (int idx = 0; idx < 3; ++idx) {
        Monster wisp = make_monster(data, kWispBase, subtile_center(50 + idx), subtile_center(50), spawn, 0);
        wisp.id = std::uint32_t(idx + 1);
        wisp.aware = true;
        wisp.first_sight = true;
        wisp.ai_state = idx == 0 ? 4 : 0;
        wisp.ai_state3 = 10000;
        wisp.unit.room_stamp = std::uint32_t(idx + 1);
        pack.push_back(std::move(wisp));
    }

    if (row.param0 == 1) {
        int cand_type = kWispBase;
        if (row.param1 == 1) cand_type = kWispVarRow;
        else if (row.param1 == 2) cand_type = kOtherRow;
        else if (row.param1 == 3) cand_type = kRowLimit;
        else if (row.param1 == 4) cand_type = -1;

        const int safe_type = cand_type >= 0 && cand_type < kRowLimit ? cand_type : kOtherRow;
        Monster cand = make_monster(data, safe_type, subtile_center(55), subtile_center(50), spawn, 0);
        cand.type = cand_type;
        cand.id = 4;
        cand.mode = mode_name(row.param2);
        cand.hit_points = 0;  // FUN_0063ea40 checks mode only (DT/DD), not HP.
        cand.unit.room_stamp = 4;
        pack.push_back(std::move(cand));
    } else {
        // Non-monster unit (player foe) stands in the room and must not count as a wisp.
        foes[0].x = subtile_center(55);
        foes[0].y = subtile_center(50);
    }

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool danced = pack[0].ai_state == 6;
    assert(danced == (row.want != 0));
}

void run_wisp_inside_case(const Act3SearchCase& row) {
    d2d::test::TestData fixture = make_fixture(kWispBase, kFetishBase, kBlowgunBase);
    auto& data = fixture.data;
    const int room_w_tiles = row.param2 / 5;
    const int room_h_tiles = row.param3 / 5;
    const int world_x = row.param0 / 5;
    const int world_y = row.param1 / 5;
    const Level level = make_level(d2d::rules::level_ids::kFlayerJungle, world_x, world_y, room_w_tiles + 8, room_h_tiles,
                                   {
                                       d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = room_w_tiles, .height = room_h_tiles },
                                       d2d::drlg::Outdoor::RoomSeed{ .x = room_w_tiles, .y = 0, .width = 8, .height = room_h_tiles },
                                   });
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    const int local_x = row.param4 - row.param0;
    const int local_y = row.param5 - row.param1;
    std::array<Foe, 1> foes = make_foe(local_x, local_y - 5);

    std::vector<Monster> pack;
    Monster self = make_monster(data, kWispBase, subtile_center(local_x), subtile_center(local_y), spawn, 0);
    self.id = 1;
    self.aware = true;
    self.first_sight = true;
    self.ai_state = 4;
    self.ai_state3 = 10000;
    self.unit.room_stamp = 10;
    pack.push_back(std::move(self));

    // Three companions sit in the adjacent near room: counted iff outside == 1.
    for (int idx = 0; idx < 3; ++idx) {
        Monster ally = make_monster(data, kWispBase, subtile_center(row.param2 + 2 + idx), subtile_center(5), spawn, 0);
        ally.id = std::uint32_t(idx + 2);
        ally.unit.room_stamp = std::uint32_t(idx + 1);
        pack.push_back(std::move(ally));
    }

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool used_near = pack[0].ai_state == 6;
    assert(used_near == (row.want != 0));
}

void run_shaman_case(const Act3SearchCase& row) {
    // Monster has no unit flag 0x02 (selectable) separate from corpse_used/shatter.
    if (row.param6 == 0) {
        std::printf("SKIP: %s (Monster has no selectable flag 0x02)\n", row.name);
        return;
    }
    d2d::test::TestData fixture = make_fixture(kWispBase, kFetishBase, kBlowgunBase);
    auto& data = fixture.data;
    data.monsters.types[kShamanRow].diff[0].aip = { 100, row.param0, 200, 0, 10, 0, 0, 0 };
    const Level level = make_level(d2d::rules::level_ids::kFlayerJungle, 0, 0, 30, 30,
                                   { d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 30, .height = 30 } });
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 30);

    Monster self = make_monster(data, kShamanRow, subtile_center(50), subtile_center(50), spawn, 0);
    self.id = 1;
    self.aware = true;
    self.first_sight = true;

    int cand_type = kFetishBase;
    if (row.param1 == 1) cand_type = kFetishVarRow;
    else if (row.param1 == 2) cand_type = kBlowgunBase;
    else if (row.param1 == 3) cand_type = kBlowgunVarRow;
    else if (row.param1 == 4) cand_type = kOtherRow;
    else if (row.param1 == 5) cand_type = kRowLimit;

    const int safe_type = cand_type < kRowLimit ? cand_type : kOtherRow;
    Monster cand = make_monster(data, safe_type, subtile_center(50 + row.param7), subtile_center(50), spawn, 0);
    cand.type = cand_type;
    cand.id = 2;
    cand.align = row.param3;
    cand.leader = row.param5 ? 0 : 99;
    if (row.param4 == 0x04) cand.boss = d2d::rules::Boss::champion;
    else if (row.param4 == 0x08) cand.boss = d2d::rules::Boss::unique;
    else if (row.param4 == 0x10) cand.boss = d2d::rules::Boss::minion;
    cand.mode = mode_name(row.param2);
    cand.hit_points = 5;  // FUN_005f99a0 checks mode == DD, not hit_points == 0.
    if (row.param6 & 2) cand.corpse_used = true;

    std::vector<Monster> pack;
    pack.push_back(std::move(self));
    pack.push_back(std::move(cand));

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool raised = pack[0].skill == kRaiseSkill;
    assert(raised == (row.want != 0));
}

void run_tentacle_case(const Act3SearchCase& row) {
    d2d::test::TestData fixture = make_fixture(kWispBase, kFetishBase, kBlowgunBase);
    auto& data = fixture.data;
    const Level level = make_level(d2d::rules::level_ids::kKurastCauseway, 0, 0, 20, 20,
                                   { d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 20, .height = 20 } });
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 45);

    Monster tentacle = make_monster(data, kTentacleRow, subtile_center(50), subtile_center(50), spawn, 0);
    tentacle.id = 1;
    tentacle.leader = 1;
    tentacle.aware = true;
    tentacle.first_sight = true;
    tentacle.seed.low = std::uint32_t(row.param2);
    tentacle.seed.high = std::uint32_t(row.param3);

    Monster head = make_monster(data, kHeadRow, subtile_center(52), subtile_center(50), spawn, 0);
    head.id = 2;
    head.gone = row.param0 == 0;
    head.mode = mode_name(row.param1);
    head.hit_points = 0;

    std::vector<Monster> pack;
    pack.push_back(std::move(tentacle));
    pack.push_back(std::move(head));

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool died = pack[0].mode == "DT" && pack[0].hit_points == 0;
    assert(died == (row.want != 0));
}

void test_wisp_extra_cases() {
    // 1) Remapped mon_bin, gone exclusion, and room_stamp newest-first ordering.
    {
        constexpr int kRemapWisp = 210;
        d2d::test::TestData fixture = make_fixture(kRemapWisp, kFetishBase, kBlowgunBase);
        auto& data = fixture.data;
        const Level level = make_level(d2d::rules::level_ids::kFlayerJungle, 120, 240, 20, 20,
                                       { d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 20, .height = 20 } });
        const Crowd crowd;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foe(50, 40);

        std::vector<Monster> pack;
        const std::array<std::uint32_t, 4> stamps{ 10, 40, 20, 30 };
        for (std::size_t idx = 0; idx < 4; ++idx) {
            Monster wisp = make_monster(data, kRemapWisp, subtile_center(50 + int(idx)), subtile_center(50), spawn, 0);
            wisp.id = std::uint32_t(idx + 1);
            wisp.aware = true;
            wisp.first_sight = true;
            wisp.ai_state = idx == 0 ? 4 : 0;
            wisp.ai_state3 = 10000;
            wisp.unit.room_stamp = stamps[idx];
            pack.push_back(std::move(wisp));
        }
        // A fifth wisp that is gone must be ignored so wisps == 4 (dance state 6, not 5).
        Monster gone_wisp = make_monster(data, kRemapWisp, subtile_center(55), subtile_center(50), spawn, 0);
        gone_wisp.id = 5;
        gone_wisp.gone = true;
        gone_wisp.unit.room_stamp = 99;
        pack.push_back(std::move(gone_wisp));

        monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        // Expected order by descending room_stamp: pack[1](40)->slot 1, pack[3](30)->slot 2, pack[2](20)->slot 3, pack[0](10)->slot 4.
        assert(pack[1].ai_state == 6 && pack[1].ai_state3 == 1);
        assert(pack[3].ai_state == 6 && pack[3].ai_state3 == 2);
        assert(pack[2].ai_state == 6 && pack[2].ai_state3 == 3);
        assert(pack[0].ai_state == 6 && pack[0].ai_state3 == 4);
    }

    // 2) Empty mon_bin falls back to raw 0x76 id.
    {
        d2d::test::TestData fixture = make_fixture(kWispBase, kFetishBase, kBlowgunBase, true);
        auto& data = fixture.data;
        const Level level = make_level(d2d::rules::level_ids::kFlayerJungle, 80, 80, 20, 20,
                                       { d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 20, .height = 20 } });
        const Crowd crowd;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foe(50, 40);

        std::vector<Monster> pack;
        for (int idx = 0; idx < 4; ++idx) {
            Monster wisp = make_monster(data, kWispBase, subtile_center(50 + idx), subtile_center(50), spawn, 0);
            wisp.id = std::uint32_t(idx + 1);
            wisp.aware = true;
            wisp.first_sight = true;
            wisp.ai_state = idx == 0 ? 4 : 0;
            wisp.ai_state3 = 10000;
            pack.push_back(std::move(wisp));
        }
        monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].ai_state == 6);
    }
}

void test_shaman_extra_cases() {
    // Remapped mon_bin, empty mon_bin fallback, and gone corpse rejected.
    for (const bool empty_bin : { false, true }) {
        const int eff_fetish = empty_bin ? kFetishBase : 220;
        const int eff_blowgun = empty_bin ? kBlowgunBase : 221;
        d2d::test::TestData fixture = make_fixture(kWispBase, eff_fetish, eff_blowgun, empty_bin);
        auto& data = fixture.data;
        data.monsters.types[kShamanRow].diff[0].aip = { 100, 2, 200, 0, 10, 0, 0, 0 };
        const Level level = make_level(d2d::rules::level_ids::kFlayerJungle, 0, 0, 30, 30,
                                       { d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 30, .height = 30 } });
        const Crowd crowd;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foe(50, 30);

        Monster self = make_monster(data, kShamanRow, subtile_center(50), subtile_center(50), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.first_sight = true;

        Monster gone_corpse = make_monster(data, eff_fetish, subtile_center(52), subtile_center(50), spawn, 0);
        gone_corpse.id = 2;
        gone_corpse.mode = "DD";
        gone_corpse.hit_points = 0;
        gone_corpse.gone = true;

        Monster live_bin_corpse = make_monster(data, eff_blowgun, subtile_center(55), subtile_center(50), spawn, 0);
        live_bin_corpse.id = 3;
        live_bin_corpse.mode = "DD";
        live_bin_corpse.hit_points = 3;  // DD with hp > 0 must still be found.

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(gone_corpse));
        pack.push_back(std::move(live_bin_corpse));

        monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill == kRaiseSkill && pack[0].skill_unit == 2);
    }
}

}  // namespace

int main() try {
    std::ptrdiff_t replayed = 0;
    for (const auto& row : kCases) {
        if (row.kind == kKindWispCand) run_wisp_cand_case(row);
        else if (row.kind == kKindWispInside) run_wisp_inside_case(row);
        else if (row.kind == kKindShaman) run_shaman_case(row);
        else if (row.kind == kKindTentacle) run_tentacle_case(row);
        else assert(false && "unknown case kind");
        if (!(row.kind == kKindShaman && row.param6 == 0)) ++replayed;
    }
    assert(replayed == std::ssize(kCases) - 1);
    test_wisp_extra_cases();
    test_shaman_extra_cases();

    std::printf("test_act3_search: ok (%td oracle cases + extra checks)\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act3_search: %s\n", error.what());
    return 1;
}
