// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Booster shrines (codes 6..15, states 128..137, curse flag 0x20) and monster
// curses share the player's 0x20 curse slot in FUN_0056e970 and both go
// through stat 0x6d (curse_resistance): >= 100 refuses the new state without
// disturbing the existing 0x20 state (Stamina Shrine's initial refill at
// 0x583ac9 runs before FUN_00582800), else shortens duration by MulDiv and
// evicts the prior 0x20 state (calling FUN_00583a40 to refill stamina when a
// Stamina Shrine is evicted). Diffs d2d against tests/shrine_curse_slot_cases.inc
// generated from stock game.exe 1.14d by tools/emu/shrine_curse_slot.py --inc.

#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <npc.hpp>
#include <shrines.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>

using namespace d2d::game;

int main() try {
    // Pure curse_duration (FUN_0056e970 0x56ea17..0x56ea3a) boundary checks.
    assert(d2d::rules::curse_duration(3600, 0) == 3600);
    assert(d2d::rules::curse_duration(3600, 50) == 1800);
    assert(d2d::rules::curse_duration(3600, 75) == 900);
    assert(d2d::rules::curse_duration(3600, 99) == 36);
    assert(d2d::rules::curse_duration(25, 99) == 1);
    assert(d2d::rules::curse_duration(3600, -50) == 5400);
    assert(d2d::rules::curse_duration(0, 50) == 0);
    assert(!d2d::rules::curse_duration(3600, 100));
    assert(!d2d::rules::curse_duration(3600, 150));

    // Synthetic world with all ten booster shrines (codes 6..15) and Amplify Damage.
    GameData data;
    data.shrines.resize(16);
    for (int code = 6; code <= 15; ++code) {
        data.shrines[std::size_t(code)] = {
            .code = code,
            .arg0 = 100,
            .arg1 = 200,
            .duration = code == 12 ? 2400 : 3600,
        };
    }

    constexpr int kAmp = 66;
    data.skills.rows.resize(std::size_t(kAmp) + 1);
    auto& amp = data.skills.rows[kAmp];
    amp.id = kAmp;
    amp.name = "Amplify Damage";
    amp.auratarget = "amplifydamage";
    amp.auralen.code.push_back({ d2d::rules::Calc::Const, 500 });
    amp.aurastat[0] = d2d::d2s::kDamageResist;
    amp.aura_calc[0].code.push_back({ d2d::rules::Calc::Const, -100 });
    data.skills.by_name[amp.name] = kAmp;

    Level moor;
    moor.id = 2;
    moor.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    Npc shrine_npc;
    shrine_npc.operate_fn = 2;
    shrine_npc.shrine = 6;
    shrine_npc.x = 2.0f;
    shrine_npc.y = 2.0f;
    moor.npcs.push_back(std::move(shrine_npc));

    World world(&data, -1, -1);
    world.level = &moor;
    world.swap_npcs(nullptr);
    auto& stats = world.actor->character.stats.values;
    constexpr std::int64_t kFull = std::int64_t(100) << 8;
    stats[d2d::d2s::kLife] = kFull;
    stats[d2d::d2s::kMaxLife] = kFull;
    stats[d2d::d2s::kStamina] = kFull;
    stats[d2d::d2s::kMaxStamina] = kFull;

    // Differential check: every stock game.exe 1.14d row in tests/shrine_curse_slot_cases.inc
    // matched against World::operate and Fight::hurt_side.
    struct OracleCase {
        int start_kind, start_id, action_kind, action_id, duration, curse_res;
        int want_kind, want_id, want_frames, want_refilled;
    };
    static constexpr OracleCase kOracleCases[] = {
#include "../shrine_curse_slot_cases.inc"
    };
    constexpr std::uint32_t kStartMs = 100u * 40u;
    constexpr std::uint32_t kActionMs = 110u * 40u;

    for (const auto& row : kOracleCases) {
        world.operated.clear();
        world.actor->boost = {};
        world.actor->curses[0] = {};
        world.actor->psum[d2d::d2s::kCurseResistance] = 0;
        stats[d2d::d2s::kStamina] = 0;

        if (row.start_kind == 1) {
            world.operate(0, kStartMs, row.start_id);
        } else if (row.start_kind == 2) {
            std::array<Foe, 2> setup_side{};
            setup_side[0].cursed = { row.start_id, 5, -1 };
            world.fight.hurt_side(setup_side, kStartMs);
        }

        world.operated.clear();
        stats[d2d::d2s::kStamina] = 0;
        world.actor->psum[d2d::d2s::kCurseResistance] = row.curse_res;

        if (row.action_kind == 1) {
            world.operate(0, kActionMs, row.action_id);
        } else {
            std::array<Foe, 2> action_side{};
            action_side[0].cursed = { row.action_id, 5, -1 };
            world.fight.hurt_side(action_side, kActionMs);
        }

        const bool has_boost = world.actor->boost.shrine > 0 && world.actor->boost.until > kActionMs;
        const bool has_curse = world.actor->curses[0].skill >= 0 && world.actor->curses[0].until > kActionMs;
        assert(!(has_boost && has_curse));

        const int got_kind = has_boost ? 1 : has_curse ? 2 : 0;
        const int got_id = has_boost ? world.shrine_code(world.actor->boost.shrine)
                         : has_curse ? world.actor->curses[0].skill
                                     : 0;
        const std::uint32_t got_until = has_boost ? world.actor->boost.until
                                      : has_curse ? world.actor->curses[0].until
                                                  : kActionMs;
        const int got_frames = int((got_until - kActionMs) / 40u);
        const int got_refilled = stats[d2d::d2s::kStamina] == kFull ? 1 : 0;

        assert(got_kind == row.want_kind);
        assert(got_id == row.want_id);
        assert(got_frames == row.want_frames);
        assert(got_refilled == row.want_refilled);
    }

    // Immediate fighter/psum refresh on accepted booster (clears curse penalty before next tick).
    world.operated.clear();
    world.actor->boost = {};
    world.actor->curses[0] = { kAmp, 5, kActionMs + 1000 };
    world.fight.update_fighters(kStartMs);
    assert(world.actor->psum[d2d::d2s::kDamageResist] == -100);
    world.actor->psum[d2d::d2s::kCurseResistance] = 100;
    world.operate(0, kActionMs, 8);                                     // refused: curse stays, no refresh
    assert(world.actor->curses[0].skill == kAmp && world.actor->psum[d2d::d2s::kDamageResist] == -100);
    world.operated.clear();
    world.actor->psum[d2d::d2s::kCurseResistance] = 0;
    world.operate(0, kActionMs, 8);                                     // accepted: curse cleared & fighters refreshed
    assert(world.actor->curses[0].skill < 0);
    assert(world.actor->psum[d2d::d2s::kDamageResist] == 0);
    assert(world.actor->psum[d2d::d2s::kFireResist] == 100);

    std::printf("shrine curse slot: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shrine_curse_slot: %s\n", error.what());
    return 1;
}
