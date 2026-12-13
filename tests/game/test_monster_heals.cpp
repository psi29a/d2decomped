// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Monster 256ths heal skills against Game.exe 1.14d:
// - MagottDown (srvdofunc 86, FUN_005cb300): adds MulDiv(cur_life_fine, calc1, 100)
//   to current life_fine (capped at max_life_fine), setting flag 0x40 (seq_once).
// - Bestow / ZakarumHeal (srvdofunc 96, FUN_005cc840): resolves target before
//   setting flag 0x40 (seq_once) or rolling caster.seed; adds MulDiv(max_life_fine,
//   low + rand(high - low), 100) clamped to [1, max_life_fine].
// Zero-MPQ regression test using d2d::test::TestData and tools/emu/monster_heals.py cases.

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
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

constexpr const char* kOracleCases[] = {
#include "../monster_heals_cases.inc"
};

struct HealCase {
    std::string kind;
    int has_target = 0;
    int cur_fine = 0;
    int max_fine = 0;
    int calc1 = 0;
    int calc2 = 0;
    std::uint32_t seed_low = 0;
    std::uint32_t seed_high = 0;
    int want_life_fine = 0;
    int want_once = 0;
    std::uint32_t want_seed_low = 0;
    std::uint32_t want_seed_high = 0;
};

constexpr int kCasterRow = 0;
constexpr int kTargetRow = 1;
constexpr int kMaggotSkill = 86;
constexpr int kBestowSkill = 96;
constexpr int kMapTiles = 16;

float sub_centre(int sub) { return (float(sub) + 0.5f) / 5.f; }

void set_life_bounds(Monster& monster, int cur_fine, int max_fine) {
    monster.stats.hit_points = int((std::int64_t(max_fine) + 255) >> 8);
    monster.max_life_frac = monster.stats.hit_points * 256 - max_fine;
    monster.set_life_fine(cur_fine);
}

HealCase parse_case(const char* text) {
    HealCase row;
    std::istringstream fields{ text };
    const bool parsed = bool(fields >> row.kind) && d2d::test::read_in(fields, row.has_target, 0, 1)
                     && d2d::test::read_in(fields, row.cur_fine, 1, 0x200000)
                     && d2d::test::read_in(fields, row.max_fine, 256, 0x200000)
                     && d2d::test::read_in(fields, row.calc1, -100, 200)
                     && d2d::test::read_in(fields, row.calc2, -100, 200)
                     && bool(fields >> row.seed_low >> row.seed_high)
                     && d2d::test::read_in(fields, row.want_life_fine, 1, 0x200000)
                     && d2d::test::read_in(fields, row.want_once, 0, 1)
                     && bool(fields >> row.want_seed_low >> row.want_seed_high);
    assert(parsed);
    return row;
}

Level make_level() {
    Level level;
    level.id = d2d::rules::level_ids::kRockyWaste;
    level.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
    level.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
    return level;
}

void build_fixture(d2d::test::TestData& fixture, const HealCase& row, bool plain_sc) {
    auto& data = fixture.data;
    data.mon_bin.resize(2);
    data.mon_bin[0] = 0;
    data.mon_bin[1] = 1;
    data.monsters.types.resize(2);
    data.mon_npc.resize(2);
    fixture.mon_level(1, 100, 10, 10, 10);

    auto& maggot = fixture.skill(kMaggotSkill, "MagottDown");
    maggot.srvdofunc = d2d::rules::ServerDoFunction::kMaggotDown;
    maggot.calc[0].code = { { d2d::rules::Calc::Const, row.calc1 } };

    auto& bestow = fixture.skill(kBestowSkill, plain_sc ? "ZakarumHeal" : "Bestow");
    bestow.srvdofunc = d2d::rules::ServerDoFunction::kBestow;
    bestow.calc[0].code = { { d2d::rules::Calc::Const, row.calc1 } };
    bestow.calc[1].code = { { d2d::rules::Calc::Const, row.calc2 } };

    if (!plain_sc) data.mon_seqs["S1"] = { { "S1", 0, 0 }, { "S1", 1, 1 }, { "S1", 2, 0 }, { "S1", 3, 0 } };

    for (const int idx : { kCasterRow, kTargetRow }) {
        auto& mon = fixture.monster(idx, idx == kCasterRow ? "caster" : "ally");
        mon.ai_name = "Fallen";
        mon.size = 2;
        mon.can_walk = true;
        mon.velocity = 4;
        if (idx == kCasterRow) {
            mon.skill[0] = "MagottDown";
            mon.sk_mode[0] = "S1";
            if (!plain_sc) {
                mon.skill[1] = "Bestow";
                mon.sk_mode[1] = "S1";
            }
        }
        data.mon_npc[std::size_t(idx)].shape = UnitShape::monster(2, false, false, false);
    }
}

void run_case(const HealCase& row, bool plain_sc) {
    d2d::test::TestData fixture;
    build_fixture(fixture, row, plain_sc);
    const auto& data = fixture.data;
    const Level level = make_level();
    const Crowd crowd;
    std::vector<Missile> shots;
    d2d::rules::Rng loop_rng(7);
    d2d::rules::Rng spawn(0x5eed);

    std::vector<Monster> pack;
    pack.push_back(make_monster(data, kCasterRow, sub_centre(20), sub_centre(20), spawn, 0));
    pack[0].id = 1;
    pack[0].seed.low = row.seed_low;
    pack[0].seed.high = row.seed_high;
    pack[0].skill = row.kind == "maggot" ? kMaggotSkill : kBestowSkill;
    pack[0].seq_done = 0;
    pack[0].seq_once = false;
    pack[0].unit.mode_ms = 0;

    if (plain_sc) {
        pack[0].mode = "SC";
        pack[0].struck = false;
        pack[0].scheduled_action_ms = 80;
    } else {
        pack[0].mode = "S1";
    }

    if (row.kind == "maggot") {
        set_life_bounds(pack[0], row.cur_fine, row.max_fine);
    } else if (row.has_target) {
        pack.push_back(make_monster(data, kTargetRow, sub_centre(24), sub_centre(20), spawn, 0));
        pack[1].id = 2;
        set_life_bounds(pack[1], row.cur_fine, row.max_fine);
        pack[0].skill_unit = 1;
    } else {
        pack[0].skill_unit = -1;
    }

    std::array<Foe, 1> foes{};
    foes[0].x = sub_centre(20);
    foes[0].y = sub_centre(10);
    foes[0].size = 2;
    foes[0].alive = true;

    monster_update(data, level, pack[0], foes, loop_rng, 80, 0.04f, crowd, shots, pack);

    const Monster& patient = (row.kind == "bestow" && row.has_target) ? pack[1] : pack[0];
    if (row.kind == "maggot" || row.has_target) {
        const int got_life = patient.life_fine();
        if (got_life != row.want_life_fine)
            std::fprintf(stderr, "life mismatch (%s sc=%d has_t=%d cur=%d max=%d c1=%d c2=%d): got=%d want=%d mode=%s once=%d\n",
                         row.kind.c_str(), int(plain_sc), row.has_target, row.cur_fine, row.max_fine, row.calc1, row.calc2,
                         got_life, row.want_life_fine, std::string(pack[0].mode).c_str(), int(pack[0].seq_once));
        assert(got_life == row.want_life_fine);
    }
    const bool got_once = pack[0].seq_once;
    const std::uint32_t got_seed_low = pack[0].seed.low;
    const std::uint32_t got_seed_high = pack[0].seed.high;
    assert(got_once == (row.want_once != 0));
    assert(got_seed_low == row.want_seed_low);
    assert(got_seed_high == row.want_seed_high);
}

}   // namespace

int main() try {
    std::ptrdiff_t checked = 0;
    for (const char* text : kOracleCases) {
        const HealCase row = parse_case(text);
        run_case(row, false);
        ++checked;
        if (row.kind == "bestow") {
            run_case(row, true);
            ++checked;
        }
    }

    std::printf("test_monster_heals: %td assertions passed (MagottDown, Bestow, and ZakarumHeal)\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_heals: %s\n", error.what());
    return 1;
}
