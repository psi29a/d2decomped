// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Stock Game.exe 1.14d fight/tick hook verification (Issue #1271):
// replays all 12 frozen oracle rows from tools/emu/tick_hooks.py
// (tests/tick_hooks_cases.inc) through d2d's Fight methods:
//   - kShrineCases (10 rows): Fire (004bd0c0), Exploding (004bd220), and
//     Poison (004bd360) shrines via Fight::shrine_missiles
//   - kRestrictCases (2 rows): restrict-form state check (0063a510) via
//     Fight::skill_status
// The remaining 6 oracle-only functions (004adce0, 004c85b0, 00580280,
// 0058f090, 005c6dc0, 0063a690) are covered directly by tools/emu/tick_hooks.py.
// Zero-MPQ test using d2d::test::TestData.

#include <ai/units.hpp>
#include <character.hpp>
#include <d2s.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

using namespace d2d::game;

namespace {

#include "../tick_hooks_cases.inc"

constexpr std::uint32_t kNowMs = 1000;

void add_missile(GameData& data, const char* name, int missile_id, int range = 20, int vel = 12) {
    GameData::MissileInfo info;
    info.name = name;
    info.id = missile_id;
    info.range = range;
    info.vel = vel;
    info.hitshift = 8;
    data.missiles.emplace(name, std::move(info));
}

int subtile_of(float coord) {
    return int(std::floor(coord * 5.f));
}

}  // namespace

int main() try {
    d2d::test::TestData test;
    add_missile(test.data, "fireball", 62, 20, 12);
    add_missile(test.data, "explosivepotion", 45, 20, 12);
    add_missile(test.data, "chokinggaspoition", 48, 20, 12);

    test.data.skills.rows.resize(16);
    auto& fireball_skill = test.skill(1, "Fire Ball");
    test.data.skills.by_name["Fire Ball"] = fireball_skill.id;

    auto& wolf_skill = test.skill(2, "Werewolf");
    wolf_skill.aurastate = "wolf";
    test.data.states["wolf"].restrict_form = true;

    auto& blocked_skill = test.skill(3, "BlockedWhileShifted");
    blocked_skill.restrict_form = 0;

    Level open;
    open.id = 2;  // Blood Moor (not town)
    open.ds1 = d2d::ds1::Map(60, 60, 1, 1);
    open.walk.assign(std::size_t(60 * 5) * std::size_t(60 * 5), std::uint16_t(0));
    open.rooms.push_back({ .x = 0, .y = 0, .width = 60, .height = 60 });

    World world(&test.data, -1, -1);
    Character hero;
    hero.character_class = d2d::d2s::kDruid;
    hero.name = "Druid";
    world.enter(hero);
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;
    fight.skill_level = [](int) { return 1; };

    int replayed = 0;

    // 1. Replay shrine missiles (004bd0c0, 004bd220, 004bd360) through Fight::shrine_missiles.
    static constexpr std::array<std::pair<int, int>, 6> kPotionOffsets{
        { { -6, 6 }, { -6, -6 }, { 0, 6 }, { 0, -6 }, { 6, 6 }, { 6, -6 } }
    };
    static constexpr std::array<int, 4> kFireX{ { 5, -10, 15, -20 } };
    static constexpr std::array<int, 4> kFireY{ { 5, -10, 15, -20 } };
    constexpr float kShrineX = 20.1f;
    constexpr float kShrineY = 40.1f;
    const int shrine_sx = subtile_of(kShrineX);
    const int shrine_sy = subtile_of(kShrineY);

    for (const auto& row : kShrineCases) {
        fight.pending.clear();
        fight.shrine_missiles(row.code, kShrineX, kShrineY, row.clvl, kNowMs);
        assert(int(fight.pending.size()) == row.spawns);
        for (const auto& msl : fight.pending) {
            assert(msl.info != nullptr);
            assert(msl.info->id == row.missile_id);
            assert(msl.level == row.lvl);
        }
        if (row.code == 19) {
            std::size_t idx = 0;
            for (const int off_x : kFireX) {
                for (const int off_y : kFireY) {
                    const auto& msl = fight.pending[idx++];
                    assert(msl.velocity_x * float(off_x) > 0.f);
                    assert(msl.velocity_y * float(off_y) > 0.f);
                    // Same direction as (off_x, off_y): cross product vanishes.
                    assert(std::fabs(msl.velocity_x * float(off_y) - msl.velocity_y * float(off_x)) < 1e-3f);
                }
            }
        } else {
            for (std::size_t idx = 0; idx < kPotionOffsets.size(); ++idx) {
                const auto& msl = fight.pending[idx];
                const auto [off_x, off_y] = kPotionOffsets[idx];
                assert((off_x == 0 ? msl.velocity_x == 0.f : msl.velocity_x * float(off_x) > 0.f));
                assert((off_y == 0 ? msl.velocity_y == 0.f : msl.velocity_y * float(off_y) > 0.f));
                assert(msl.aim_at.has_value());
                assert(subtile_of(msl.aim_at->first) == shrine_sx + off_x);
                assert(subtile_of(msl.aim_at->second) == shrine_sy + off_y);
            }
        }
        ++replayed;
    }

    // 2. Replay restrict-form state check (0063a510) through Fight::skill_status.
    for (const auto& row : kRestrictCases) {
        world.actor->self_states.clear();
        if (row.shifted != 0) {
            world.actor->self_states.push_back({ wolf_skill.id, 1, kNowMs + 5000, 1 });
        }
        const int status = fight.skill_status(blocked_skill.id, kNowMs);
        assert(status == (row.want_restrict != 0 ? 4 : 0));
        ++replayed;
    }

    // Account honestly: all 12 dump rows replayed through d2d;
    // 6 oracle-only functions (004adce0, 004c85b0, 00580280, 0058f090,
    // 005c6dc0, 0063a690) are covered directly by tools/emu/tick_hooks.py.
    std::printf("OK: replayed %d oracle rows (6 oracle-only functions covered by tick_hooks.py)\n", replayed);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_tick_hooks: %s\n", error.what());
    return 1;
}
