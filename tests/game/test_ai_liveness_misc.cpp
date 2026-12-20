// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d liveness/bounds checks:
// - Vulture weak-unit search (FUN_005f30f0 -> FUN_0063ea40): mode-only
//   !gone && !DT && !DD liveness (counts NU with hp == 0, skips DT/DD with hp > 0).
// - VileMother young counter (FUN_005dce10 -> FUN_005541b0): mode-only
//   !gone && !DT && !DD liveness.
// - BaalTentacle master check (ThinkCtx::baal_rider, FUN_005ef820 ->
//   FUN_00552fd0 -> FUN_005541b0): mode-only liveness + bounds-checked other.type.
// - Diablo Bone Prison dry run (Act4Ai::chooser): bounds-checked mon_bin
//   0x154..0x157 translation (with empty-mon_bin fallback) and mon_npc bounds.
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
#include <spawning.hpp>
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

struct MiscLivenessCase {
    int kind;
    int param0;
    int param1;
    int param2;
    int param3;
    int param4;
    int param5;
    int want;
    int want2;
    const char* name;
};

constexpr MiscLivenessCase kCases[] = {
#include "../ai_liveness_misc_cases.inc"
};

constexpr int kKindVulture = 0;
constexpr int kKindVileMother = 1;
constexpr int kKindBaalRider = 2;

constexpr int kVultureRow = 0x6E;
constexpr int kVileMotherRow = 0x12A;
constexpr int kYoungRow = 0x12D;
constexpr int kOtherRow = 0x10;
constexpr int kBoneBase = 0x154;
constexpr int kDiabloRow = 0xF3;
constexpr int kBaalCrabRow = 0x220;
constexpr int kTentacleRow = 0x221;
constexpr int kRowLimit = 0x230;
constexpr int kNestSkill = 260;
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

d2d::test::TestData make_fixture(std::size_t bin_size = kRowLimit, int bone_start = kBoneBase) {
    d2d::test::TestData fixture;
    auto& data = fixture.data;
    if (bin_size > 0) {
        data.mon_bin.resize(bin_size);
        for (std::size_t idx = 0; idx < bin_size; ++idx) data.mon_bin[idx] = idx;
        for (std::size_t bone = 0; bone < 4 && (kBoneBase + bone) < bin_size; ++bone)
            data.mon_bin[kBoneBase + bone] = std::size_t(bone_start) + bone;
    }
    data.monsters.types.resize(kRowLimit);
    data.mon_npc.resize(kRowLimit);
    fixture.mon_level(1, 100, 10, 10, 10);

    fixture.skill(kNestSkill, "Nest").srvdofunc = d2d::rules::ServerDoFunction::kNest;
    data.mon_seqs["S1"] = { { "S1", 0, 1 } };
    data.mon_seqs["SQ"] = { { "S1", 0, 1 } };

    auto setup_mon = [&](int row, const char* mon_id, const char* ai_name, int size = 1) {
        auto& type = fixture.monster(row, mon_id, row);
        type.ai_name = ai_name;
        type.size = size;
        type.can_walk = true;
        type.velocity = 4;
        type.diff[0].aidist = 80;
        data.mon_npc[std::size_t(row)].shape = UnitShape::monster(size, false, false, false);
        return &type;
    };

    auto* vulture = setup_mon(kVultureRow, "vulture1", "Vulture", 1);
    vulture->diff[0].aip = { 0, 0, 50, 0, 0, 0, 0, 0 };

    auto* mother = setup_mon(kVileMotherRow, "vilemother1", "VileMother", 2);
    mother->spawn = "viledog1";
    mother->skill[0] = "Nest";
    mother->sk_mode[0] = "SQ";
    mother->diff[0].aip = { 5, 1, 100, 0, 0, 0, 0, 0 };

    setup_mon(kYoungRow, "viledog1", "VileDog", 1);
    setup_mon(kOtherRow, "other_mon", "Zombie", 1);
    setup_mon(kBaalCrabRow, "baalcrab", "BaalCrab", 3);

    auto* tentacle = setup_mon(kTentacleRow, "baaltentacle", "BaalTentacle", 1);
    tentacle->diff[0].aip = { 0, 10, 5, 0, 0, 0, 0, 0 };

    auto* diablo = setup_mon(kDiabloRow, "diablo", "Diablo", 3);
    diablo->diff[0].aip = { 50, 50, 50, 50, 50, 50, 50, 50 };

    for (int bone = 0; bone < 4; ++bone) {
        const int target_row = bone_start + bone;
        if (target_row >= 0 && target_row < kRowLimit)
            setup_mon(target_row, "boneprison", "None", 1);
    }
    return fixture;
}

std::array<Foe, 1> make_foe(int sub_x, int sub_y) {
    std::array<Foe, 1> foes{};
    foes[0].id = 99;
    foes[0].x = subtile_center(sub_x);
    foes[0].y = subtile_center(sub_y);
    foes[0].size = 2;
    foes[0].alive = true;
    foes[0].life_pct = 100;
    foes[0].threat = 14;
    return foes;
}

void run_vulture_case(const MiscLivenessCase& row, const Level& level) {
    d2d::test::TestData fixture = make_fixture();
    auto& data = fixture.data;
    data.monsters.types[kVultureRow].diff[0].aip[2] = row.param4;
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 40);

    const int dx = row.param5 % 100;
    const int dy = row.param5 / 100;

    Monster self = make_monster(data, kVultureRow, subtile_center(50), subtile_center(50), spawn, 0);
    self.id = 1;
    self.aware = true;
    self.first_sight = true;
    self.aloft = true;
    self.ai_state = 2;
    if (row.param0) {
        self.mode = mode_name(row.param1);
        self.set_life_fine(row.param2);
    }

    std::vector<Monster> pack;
    pack.push_back(std::move(self));
    if (!row.param0) {
        Monster cand = make_monster(data, kVultureRow, subtile_center(50 + dx), subtile_center(50 + dy), spawn, 0);
        cand.id = 2;
        cand.mode = mode_name(row.param1);
        cand.stats.hit_points = (row.param3 + 255) >> 8;
        cand.max_life_frac = cand.stats.hit_points * 256 - row.param3;
        cand.set_life_fine(row.param2);
        pack.push_back(std::move(cand));
    }

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    // With input.victim == true, the aloft vulture drops out of circling (aloft == false).
    const bool saw_victim = !pack[0].aloft;
    assert(saw_victim == (row.want != 0));
}

void run_vilemother_case(const MiscLivenessCase& row, const Level& level) {
    d2d::test::TestData fixture = make_fixture();
    auto& data = fixture.data;
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::vector<Monster> born;
    std::array<Foe, 1> foes = make_foe(50, 40);

    Spawning::LevelState rooms_state;
    rooms_state.rooms_up = { true };
    rooms_state.room_seeds = { d2d::rules::Rng{ 123 } };

    Monster self = make_monster(data, kVileMotherRow, subtile_center(50), subtile_center(50), spawn, 0);
    self.id = 1;
    self.aware = true;
    self.first_sight = true;

    std::vector<Monster> pack;
    pack.push_back(std::move(self));
    if (row.param0 == 1) {
        const int cand_row = row.param1 ? kYoungRow : kOtherRow;
        Monster cand = make_monster(data, cand_row, subtile_center(50 + row.param3), subtile_center(50 + row.param4), spawn, 0);
        cand.id = 2;
        cand.mode = mode_name(row.param2);
        // Invert HP relative to mode to verify mode-only liveness (FUN_005541b0).
        cand.hit_points = (row.param2 == 0 || row.param2 == 12) ? 10 : 0;
        pack.push_back(std::move(cand));
    } else {
        // Non-monster unit (player foe) must not count toward young cap.
        foes[0].x = subtile_center(50 + row.param3);
        foes[0].y = subtile_center(50 + row.param4);
    }

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack, &born, nullptr, nullptr, &rooms_state);
    // Counted young hits aip[1] == 1 cap and prevents spawning (ai_state stays 0).
    const bool counted = pack[0].ai_state == 0;
    assert(counted == (row.want != 0));
}

void run_baal_rider_case(const MiscLivenessCase& row, const Level& level) {
    d2d::test::TestData fixture = make_fixture();
    auto& data = fixture.data;
    const Crowd crowd;
    d2d::rules::Rng spawn{ 0x5eed };
    d2d::rules::Rng loop_rng{ 7 };
    std::vector<Missile> shots;
    std::array<Foe, 1> foes = make_foe(50, 40);

    Monster tentacle = make_monster(data, kTentacleRow, subtile_center(50), subtile_center(50), spawn, 0);
    tentacle.id = 1;
    tentacle.aware = true;
    tentacle.first_sight = true;

    Monster baal = make_monster(data, kBaalCrabRow, subtile_center(52), subtile_center(50), spawn, 0);
    baal.id = 2;
    baal.gone = row.param0 == 0;
    baal.mode = mode_name(row.param1);
    baal.hit_points = (row.param1 == 0 || row.param1 == 12) ? 10 : 0;

    std::vector<Monster> pack;
    pack.push_back(std::move(tentacle));
    pack.push_back(std::move(baal));

    monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
    const bool died = pack[0].mode == "DT" && pack[0].hit_points == 0;
    // Tentacle lives iff master is found (want == 1) and alive (want2 == 0).
    // Note ThinkCtx::baal_rider currently models master presence via rider flag only.
    const bool expect_die = (row.want == 0) || (row.want2 != 0);
    assert(died == expect_die);
}

void test_extra_edge_cases(const Level& level) {
    // 1) Vulture skips gone candidate.
    {
        d2d::test::TestData fixture = make_fixture();
        auto& data = fixture.data;
        const Crowd crowd;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foe(50, 40);

        Monster self = make_monster(data, kVultureRow, subtile_center(50), subtile_center(50), spawn, 0);
        self.id = 1;
        self.aware = true;
        self.aloft = true;
        self.ai_state = 2;
        Monster gone = make_monster(data, kVultureRow, subtile_center(55), subtile_center(50), spawn, 0);
        gone.id = 2;
        gone.gone = true;
        gone.mode = "NU";
        gone.hit_points = 0;

        std::vector<Monster> pack;
        pack.push_back(std::move(self));
        pack.push_back(std::move(gone));
        monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].aloft);
    }

    // 2) BaalTentacle safely skips OOB/negative other.type without crashing.
    for (const int bad_type : { -1, kRowLimit }) {
        d2d::test::TestData fixture = make_fixture();
        auto& data = fixture.data;
        const Crowd crowd;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foe(50, 40);

        Monster tentacle = make_monster(data, kTentacleRow, subtile_center(50), subtile_center(50), spawn, 0);
        tentacle.id = 1;
        tentacle.aware = true;
        Monster bad = make_monster(data, kOtherRow, subtile_center(52), subtile_center(50), spawn, 0);
        bad.id = 2;
        bad.type = bad_type;

        std::vector<Monster> pack;
        pack.push_back(std::move(tentacle));
        pack.push_back(std::move(bad));
        monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack);
        assert(pack[0].mode == "DT" && pack[0].hit_points == 0);
    }

    // 3) Diablo chooser Bone Prison dry run handles remapped, empty, and short mon_bin safely.
    for (const auto& [bin_size, bone_start] : std::array<std::pair<std::size_t, int>, 3>{ { { kRowLimit, 400 }, { 0, kBoneBase }, { 0x100, kBoneBase } } }) {
        d2d::test::TestData fixture = make_fixture(bin_size, bone_start);
        auto& data = fixture.data;
        const Crowd crowd;
        d2d::rules::Rng spawn{ 0x5eed };
        d2d::rules::Rng loop_rng{ 7 };
        std::vector<Missile> shots;
        std::array<Foe, 1> foes = make_foe(50, 40);

        Spawning::LevelState rooms_state;
        rooms_state.rooms_up = { true };
        rooms_state.room_seeds = { d2d::rules::Rng{ 42 } };

        Monster diablo = make_monster(data, kDiabloRow, subtile_center(50), subtile_center(50), spawn, 0);
        diablo.id = 1;
        diablo.aware = true;
        diablo.first_sight = true;

        std::vector<Monster> pack;
        pack.push_back(std::move(diablo));
        monster_update(data, level, pack[0], foes, loop_rng, kNow, 0.04f, crowd, shots, pack, nullptr, nullptr, nullptr, &rooms_state);
        // Remapped and empty mon_bin invoke spawn_spot (advancing the room seed);
        // short non-empty mon_bin (0x100) returns false before calling spawn_spot.
        const bool seed_advanced = rooms_state.room_seeds[0].low != 42u;
        assert(seed_advanced == (bin_size != 0x100));
    }
}

}  // namespace

int main() try {
    const Level level = make_open_level(d2d::rules::level_ids::kChaosSanctuary);
    std::ptrdiff_t replayed = 0;
    for (const auto& row : kCases) {
        if (row.kind == kKindVulture) run_vulture_case(row, level);
        else if (row.kind == kKindVileMother) run_vilemother_case(row, level);
        else if (row.kind == kKindBaalRider) run_baal_rider_case(row, level);
        else assert(false && "unknown case kind");
        ++replayed;
    }
    assert(replayed == std::ssize(kCases));
    test_extra_edge_cases(level);

    std::printf("test_ai_liveness_misc: ok (%td oracle cases + extra checks)\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ai_liveness_misc: %s\n", error.what());
    return 1;
}
