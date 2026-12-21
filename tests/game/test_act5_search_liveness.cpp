// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d Act 5 search/liveness helpers:
// - Nihlathak (FUN_0056e370 -> FUN_00645680, FUN_004638a0, FUN_0065aa40):
//   !gone && mode == "DD" (accepts DD with hp > 0, skips gone corpse) and
//   bounds-checked other.type before reading corpse_sel.
// - MinionSpawner (FUN_005e2b70 -> FUN_0063ea40, FUN_00463860): mode-only
//   liveness (!gone && !DT && !DD) and bounds-checked mon_bin 0x1c5/0x1cd.
// - SiegeBeast / SiegeTower (FUN_005e1720, FUN_00552fd0, FUN_005541b0):
//   mode-only liveness, !gone bound rider, bounds-checked mon_bin 0x1ec.
// - Imp (FUN_005e2ff0, FUN_005e2d80, FUN_00552f60, FUN_005541b0): bounds-checked
//   mon_bin[0x1ec + k], !gone mount/rider lookups, mode-only mount dead check.
// - BaalThrone (FUN_005dc870 -> FUN_005541b0): mode-only living-friend check.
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
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Act5LivenessCase {
    int kind;
    int param0;
    int param1;
    int param2;
    int param3;
    int param4;
    int param5;
    int param6;
    int want;
    int want2;
    const char* name;
};

constexpr Act5LivenessCase kCases[] = {
#include "../act5_search_liveness_cases.inc"
};

constexpr int kKindNihl = 0;
constexpr int kKindSpawner = 1;
constexpr int kKindMount = 2;
constexpr int kKindBaal = 3;
constexpr int kKindBound = 4;

constexpr int kMinionBase = 0x1C5;
constexpr int kSuicideBase = 0x1CD;
constexpr int kImpBase = 0x1EC;
constexpr int kMinionVarRow = 520;
constexpr int kSuicideVarRow = 521;
constexpr int kImpVarRow = 522;
constexpr int kOtherRow = 523;
constexpr int kCorpseSelRow = 524;
constexpr int kNoCorpseSelRow = 525;
constexpr int kNihlRow = 526;
constexpr int kSpawnerRow = 527;
constexpr int kTowerRow = 528;
constexpr int kBaalRow = 529;
constexpr int kRowLimit = 540;

constexpr int kCeSkill = 280;
constexpr int kBaalCeSkill = 285;
constexpr int kSpawnSkill = 286;
constexpr int kImpTpSkill = 287;
constexpr std::uint32_t kNow = 40000;

float subtile_center(int sub) { return (float(sub) + 0.5f) / 5.f; }

std::string_view mode_name(int mode) {
    if (mode == 0) return "DT";
    if (mode == 2) return "WL";
    if (mode == 12) return "DD";
    return "NU";
}

Level make_open_level(int level_id) {
    Level level;
    level.id = level_id;
    level.ds1 = d2d::ds1::Map(50, 50, 1, 1);
    level.walk.assign(std::size_t(50 * 5 * 50 * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = 50, .height = 50 });
    return level;
}

d2d::test::TestData make_fixture(int minion_base, int suicide_base, int imp_base, bool empty_bin = false) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    if (!empty_bin) {
        data.mon_bin.resize(kRowLimit);
        for (int idx = 0; idx < kRowLimit; ++idx) data.mon_bin[std::size_t(idx)] = std::size_t(idx);
        if (minion_base >= 0) data.mon_bin[kMinionBase] = std::size_t(minion_base);
        if (suicide_base >= 0) data.mon_bin[kSuicideBase] = std::size_t(suicide_base);
        if (imp_base >= 0) data.mon_bin[kImpBase] = std::size_t(imp_base);
    }
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);

    fixture.skill(kCeSkill, "CorpseExplosion").srvdofunc = d2d::rules::ServerDoFunction::kCorpseExplosion;
    fixture.skill(kBaalCeSkill, "Baal Corpse Explode").srvdofunc = d2d::rules::ServerDoFunction::kBaalCorpseExplode;
    fixture.skill(kSpawnSkill, "MinionSpawn").srvdofunc = d2d::rules::ServerDoFunction::kMinionSpawner;
    fixture.skill(kImpTpSkill, "ImpTeleport").srvdofunc = d2d::rules::ServerDoFunction::kImpTeleport;
    data.mon_seqs["S1"] = { { "S1", 0, 1 } };
    data.mon_seqs["S3"] = { { "S3", 0, 1 } };

    auto setup_mon = [&](int row, const char* mon_id, int base, const char* ai_name, int size = 1) {
        auto& type = fixture.monster(row, mon_id, base);
        type.ai_name = ai_name;
        type.size = size;
        type.can_walk = true;
        type.velocity = 4;
        type.diff[0].aidist = 80;
        data.mon_npc[std::size_t(row)].shape = UnitShape::monster(size, false, false, false);
        return &type;
    };

    const int eff_minion = minion_base >= 0 ? minion_base : kMinionBase;
    const int eff_suicide = suicide_base >= 0 ? suicide_base : kSuicideBase;
    const int eff_imp = imp_base >= 0 ? imp_base : kImpBase;
    setup_mon(eff_minion, "minion1", eff_minion, "Minion");
    setup_mon(kMinionVarRow, "minion2", eff_minion, "Minion");
    setup_mon(eff_suicide, "suicideminion1", eff_suicide, "SuicideMinion");
    setup_mon(kSuicideVarRow, "suicideminion2", eff_suicide, "SuicideMinion");
    auto* imp_type = setup_mon(eff_imp, "imp1", eff_imp, "Imp");
    imp_type->skill[0] = "ImpTeleport";
    imp_type->sk_mode[0] = "S1";
    setup_mon(kImpVarRow, "imp2", eff_imp, "Imp");
    setup_mon(kOtherRow, "other_mon", kOtherRow, "Zombie", 3);
    setup_mon(kCorpseSelRow, "corpse_sel", kCorpseSelRow, "Zombie")->corpse_sel = true;
    setup_mon(kNoCorpseSelRow, "no_corpse_sel", kNoCorpseSelRow, "Zombie")->corpse_sel = false;

    auto* nihl = setup_mon(kNihlRow, "nihlathakboss", kNihlRow, "Nihlathak", 2);
    nihl->skill[2] = "CorpseExplosion";
    nihl->sk_mode[2] = "S1";
    nihl->diff[0].aip = { 0, 0, 100, 0, 0, 0, 0, 0 };

    auto* spawner = setup_mon(kSpawnerRow, "minionspawner", kSpawnerRow, "MinionSpawner", 2);
    spawner->skill[0] = "MinionSpawn";
    spawner->sk_mode[0] = "S1";
    spawner->diff[0].aip = { 5, 1, 10, 40, 0, 0, 0, 0 };

    auto* tower = setup_mon(kTowerRow, "barricadetower", kTowerRow, "SiegeTower", 3);
    tower->diff[0].aip = { 10, 0, 0, 0, 0, 0, 0, 0 };

    auto* baal = setup_mon(kBaalRow, "baalthrone", kBaalRow, "BaalThrone", 3);
    baal->skill[0] = "Baal Corpse Explode";
    baal->sk_mode[0] = "S1";
    baal->diff[0].aip = { 0, 0, 0, 0, 0, 0, 0, 0 };
    return fixture;
}

std::array<Foe, 1> make_foe(int sub_x, int sub_y, int searcher_align = 0) {
    std::array<Foe, 1> foes{};
    foes[0].id = 99;
    foes[0].x = subtile_center(sub_x);
    foes[0].y = subtile_center(sub_y);
    foes[0].size = 2;
    foes[0].alive = true;
    foes[0].threat = 14;
    foes[0].hostile = searcher_align == 2;
    return foes;
}

void run_nihl_case(const Act5LivenessCase& row, const Level& level) {
    d2d::test::TestData fixture = make_fixture(kMinionBase, kSuicideBase, kImpBase);
    auto& data = fixture.data;
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 35);

    Monster self = make_monster(data, kNihlRow, subtile_center(50), subtile_center(50), spawn, 0);
    self.id = 1;
    self.aware = true;
    self.first_sight = true;

    int cand_type = kCorpseSelRow;
    if (row.param0 == 1) cand_type = kNoCorpseSelRow;
    else if (row.param0 == 2) cand_type = kRowLimit;
    else if (row.param0 == 3) cand_type = -1;

    const int safe_type = cand_type >= 0 && cand_type < kRowLimit ? cand_type : kOtherRow;
    Monster cand = make_monster(data, safe_type, subtile_center(50 + row.param3), subtile_center(50 + row.param4), spawn, 0);
    cand.type = cand_type;
    cand.id = 2;
    cand.mode = mode_name(row.param1);
    cand.hit_points = 5;  // DD with hit_points > 0 must still be found.
    if (row.param2) cand.corpse_used = true;

    std::vector<Monster> pack;
    pack.push_back(std::move(self));
    pack.push_back(std::move(cand));

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool exploded = pack[0].skill == kCeSkill;
    assert(exploded == (row.want != 0));
}

void run_spawner_case(const Act5LivenessCase& row, const Level& level) {
    d2d::test::TestData fixture = make_fixture(kMinionBase, kSuicideBase, kImpBase);
    auto& data = fixture.data;
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 40);

    Monster self = make_monster(data, kSpawnerRow, subtile_center(50), subtile_center(50), spawn, 0);
    self.id = 1;
    self.aware = true;
    self.first_sight = true;

    int cand_type = kMinionBase;
    if (row.param0 == 1) cand_type = kMinionVarRow;
    else if (row.param0 == 2) cand_type = kSuicideBase;
    else if (row.param0 == 3) cand_type = kSuicideVarRow;
    else if (row.param0 == 4) cand_type = kOtherRow;
    else if (row.param0 == 5) cand_type = kRowLimit;

    const int safe_type = cand_type < kRowLimit ? cand_type : kOtherRow;
    Monster cand = make_monster(data, safe_type, subtile_center(55), subtile_center(50), spawn, 0);
    cand.type = cand_type;
    cand.id = 2;
    cand.mode = mode_name(row.param1);
    cand.align = row.param2;
    // Invert HP relative to mode to verify mode-only liveness (FUN_0063ea40).
    cand.hit_points = (row.param1 == 0 || row.param1 == 12) ? 10 : 0;

    std::vector<Monster> pack;
    pack.push_back(std::move(self));
    pack.push_back(std::move(cand));

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool counted = pack[0].skill != kSpawnSkill;
    assert(counted == (row.want != 0));
}

void run_mount_case(const Act5LivenessCase& row, const Level& level) {
    d2d::test::TestData fixture = make_fixture(kMinionBase, kSuicideBase, kImpBase);
    auto& data = fixture.data;
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 40, row.param2);

    Monster self = make_monster(data, kTowerRow, subtile_center(50), subtile_center(50), spawn, 0);
    self.id = 1;
    self.align = row.param2;
    self.aware = true;
    self.first_sight = true;

    int cand_type = kImpBase;
    if (row.param0 == 1) cand_type = kImpVarRow;
    else if (row.param0 == 2) cand_type = kOtherRow;
    else if (row.param0 == 3) cand_type = kRowLimit;

    const int safe_type = cand_type < kRowLimit ? cand_type : kOtherRow;
    Monster cand = make_monster(data, safe_type, subtile_center(50 + row.param5), subtile_center(50), spawn, 0);
    cand.type = cand_type;
    cand.id = 2;
    cand.mode = mode_name(row.param1);
    cand.align = row.param3;
    cand.ai_state = row.param4;
    cand.hit_points = (row.param1 == 0 || row.param1 == 12) ? 10 : 0;

    std::vector<Monster> pack;
    pack.push_back(std::move(self));
    pack.push_back(std::move(cand));

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool mounted = pack[1].ai_state == int(pack[0].id);
    assert(mounted == (row.want != 0));
}

void run_baal_case(const Act5LivenessCase& row, const Level& level) {
    d2d::test::TestData fixture = make_fixture(kMinionBase, kSuicideBase, kImpBase);
    auto& data = fixture.data;
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 40, row.param1);

    Monster self = make_monster(data, kBaalRow, subtile_center(50), subtile_center(50), spawn, 0);
    self.id = 1;
    self.align = row.param1;
    self.aware = true;
    self.first_sight = true;

    Monster cand = make_monster(data, kMinionBase, subtile_center(50 + row.param3), subtile_center(50), spawn, 0);
    cand.id = 2;
    cand.align = row.param2;
    cand.mode = mode_name(row.param0);
    cand.hit_points = (row.param0 == 0 || row.param0 == 12) ? 10 : 0;

    std::vector<Monster> pack;
    pack.push_back(std::move(self));
    pack.push_back(std::move(cand));

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool blocked_by_friend = pack[0].skill != kBaalCeSkill;
    assert(blocked_by_friend == (row.want != 0));
}

void run_bound_case(const Act5LivenessCase& row, const Level& level) {
    d2d::test::TestData fixture = make_fixture(kMinionBase, kSuicideBase, kImpBase);
    auto& data = fixture.data;
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 40);

    Monster tower = make_monster(data, kTowerRow, subtile_center(50), subtile_center(50), spawn, 0);
    tower.id = 1;
    tower.bound = 1;
    tower.aware = true;
    tower.first_sight = true;

    Monster rider = make_monster(data, kImpBase, subtile_center(50), subtile_center(50), spawn, 0);
    rider.id = 2;
    rider.gone = row.param0 == 0;
    rider.mode = mode_name(row.param1);
    rider.hit_points = (row.param1 == 0 || row.param1 == 12) ? 10 : 0;
    rider.ai_state = 1;

    Monster free_imp = make_monster(data, kImpBase, subtile_center(55), subtile_center(50), spawn, 0);
    free_imp.id = 3;
    free_imp.mode = "NU";
    free_imp.ai_state = -1;

    std::vector<Monster> pack;
    pack.push_back(std::move(tower));
    pack.push_back(std::move(rider));
    pack.push_back(std::move(free_imp));

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool expect_remount = (row.want == 0) || (row.want2 != 0);
    assert((pack[2].ai_state == int(pack[0].id)) == expect_remount);
}

void test_extra_edge_cases(const Level& level) {
    // 1) Nihlathak skips gone DD corpse even with corpse_sel == true.
    {
        d2d::test::TestData fixture = make_fixture(kMinionBase, kSuicideBase, kImpBase);
        auto& data = fixture.data;
        const Crowd crowd;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foe(50, 35);

        Monster self = make_monster(data, kNihlRow, subtile_center(50), subtile_center(50), spawn, 0);
        self.id = 1;
        self.aware = true;
        Monster gone_corpse = make_monster(data, kCorpseSelRow, subtile_center(52), subtile_center(50), spawn, 0);
        gone_corpse.id = 2;
        gone_corpse.mode = "DD";
        gone_corpse.hit_points = 0;
        gone_corpse.gone = true;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(gone_corpse));
        monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].skill != kCeSkill);
    }

    // 2) MinionSpawner and SiegeTower with remapped and empty mon_bin.
    for (const bool empty_bin : { false, true }) {
        const int eff_minion = empty_bin ? kMinionBase : 420;
        const int eff_suicide = empty_bin ? kSuicideBase : 421;
        const int eff_imp = empty_bin ? kImpBase : 422;
        d2d::test::TestData fixture = make_fixture(eff_minion, eff_suicide, eff_imp, empty_bin);
        auto& data = fixture.data;
        const Crowd crowd;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foe(50, 40);

        Monster spawner = make_monster(data, kSpawnerRow, subtile_center(50), subtile_center(50), spawn, 0);
        spawner.id = 1;
        spawner.aware = true;
        Monster minion = make_monster(data, eff_suicide, subtile_center(54), subtile_center(50), spawn, 0);
        minion.id = 2;
        minion.mode = "NU";
        minion.hit_points = 0;
        std::vector<Monster> spawner_pack;
        spawner_pack.push_back(std::move(spawner));
        spawner_pack.push_back(std::move(minion));
        monster_update(data, level, spawner_pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, spawner_pack);
        assert(spawner_pack[0].skill != kSpawnSkill);

        Monster tower = make_monster(data, kTowerRow, subtile_center(50), subtile_center(50), spawn, 0);
        tower.id = 3;
        tower.aware = true;
        Monster imp = make_monster(data, eff_imp, subtile_center(54), subtile_center(50), spawn, 0);
        imp.id = 4;
        imp.mode = "NU";
        imp.hit_points = 0;
        imp.ai_state = -1;
        std::vector<Monster> tower_pack;
        tower_pack.push_back(std::move(tower));
        tower_pack.push_back(std::move(imp));
        monster_update(data, level, tower_pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, tower_pack);
        assert(tower_pack[1].ai_state == int(tower_pack[0].id));
    }

    // 3) Imp: gone mount clears ai_state, DT mount with hp > 0 clears ai_state,
    //    NU mount with hp == 0 keeps ride, and empty mon_bin does not crash.
    for (int variant = 0; variant < 4; ++variant) {
        const bool empty_bin = variant == 3;
        d2d::test::TestData fixture = make_fixture(kMinionBase, kSuicideBase, kImpBase, empty_bin);
        auto& data = fixture.data;
        const Crowd crowd;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foe(50, 40);

        Monster imp = make_monster(data, kImpBase, subtile_center(50), subtile_center(50), spawn, 0);
        imp.id = 1;
        imp.aware = true;
        imp.ai_state = 2;

        Monster mount = make_monster(data, kTowerRow, subtile_center(50), subtile_center(50), spawn, 0);
        mount.id = 2;
        if (variant == 0) {
            mount.gone = true;
            mount.mode = "NU";
        } else if (variant == 1) {
            mount.mode = "DT";
            mount.hit_points = 10;
        } else {
            mount.mode = "NU";
            mount.hit_points = 0;
            // Gone rider on the mount must not make ride look busy (rider == false).
            mount.bound = 2;
        }

        std::vector<Monster> pack;
        pack.push_back(std::move(imp));
        pack.push_back(std::move(mount));
        if (variant >= 2) {
            Monster ghost_rider = make_monster(data, kImpBase, subtile_center(50), subtile_center(50), spawn, 0);
            ghost_rider.id = 3;
            ghost_rider.gone = true;
            pack.push_back(std::move(ghost_rider));
        }
        monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        if (variant <= 1) {
            assert(pack[0].ai_state == -1);
        } else {
            assert(pack[0].ai_state == 2);
            assert(pack[0].skill == kImpTpSkill);
        }
    }
}

}  // namespace

int main() try {
    const Level level = make_open_level(d2d::rules::level_ids::kThroneOfDestruction);
    std::ptrdiff_t replayed = 0;
    for (const auto& row : kCases) {
        if (row.kind == kKindNihl) run_nihl_case(row, level);
        else if (row.kind == kKindSpawner) run_spawner_case(row, level);
        else if (row.kind == kKindMount) run_mount_case(row, level);
        else if (row.kind == kKindBaal) run_baal_case(row, level);
        else if (row.kind == kKindBound) run_bound_case(row, level);
        else assert(false && "unknown case kind");
        ++replayed;
    }
    assert(replayed == std::ssize(kCases));
    test_extra_edge_cases(level);

    std::printf("test_act5_search_liveness: ok (%td oracle cases + extra checks)\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_act5_search_liveness: %s\n", error.what());
    return 1;
}
