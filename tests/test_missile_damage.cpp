// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A missile's damage functions (pSrvDmgFunc 1, 2, 4, 7, 9, 10, 12 and 14) against game.exe 1.14d's
// own (tools/emu/missile_dmg.py, missile_damage_cases.inc), then what player_blow makes of the ones
// that change its record. No game data needed.
#include <combat.hpp>
#include <missile_damage.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <utility>

using namespace d2d::rules;

namespace {

constexpr int kStale = 99999;                                    // missile_dmg.py's STALE: the field 12 must clear

struct Case { int func, first, second, third, fourth; std::uint32_t low, high; int answer; std::uint32_t answer2, answer3; };
constexpr Case kCases[] = {
#include "missile_damage_cases.inc"
};

// The physical and the element a direct hit of `physical` and the element `field` (256ths) does, nothing resisted.
std::pair<int, int> dealt(const MissileFunction& function, int physical, int field) {
    Fighter owner;
    owner.phys_lo = owner.phys_hi = 0;                              // the row's own alone
    Swing swing{ .row_lo = physical, .row_hi = physical };
    swing.missile = swing.sure_hit = true;
    swing.function = function;
    swing.element = { .etype = function.type, .elo = field, .ehi = field };
    Rng owner_seed{ 1 }, missile_seed{ 2 };
    const auto blow = player_blow(owner, {}, 1, owner_seed, swing, &missile_seed);
    assert(blow.hit);
    return { blow.phys_fine, (blow.damage << 8) + blow.frac - blow.phys_fine };
}

bool same(const Case& one) {
    switch (static_cast<MissileDamageFunction>(one.func)) {
        case MissileDamageFunction::kMovePhysical:
        case MissileDamageFunction::kMoveAll: {
            static constexpr int kElement[] = { -1, 0, 1, 4, 2 };   // EType fire, lightning, magic, cold
            // With no percentage 12 leaves the record alone: the field is the oracle's STALE, not the second roll.
            const bool kept = one.first <= 0 && one.func == int(MissileDamageFunction::kMoveAll);
            const auto [physical, field] = dealt({ one.func, 0, one.first, kElement[one.third] }, one.second, kept ? kStale : one.fourth);
            return physical == one.answer && field == int(one.answer2);
        }
        case MissileDamageFunction::kFreezePercent:
        case MissileDamageFunction::kFreezeLength:
        case MissileDamageFunction::kFreezeAndChill: {
            const auto cold = missile_cold_lengths(one.func, one.first, one.second);
            return cold.freeze == one.answer && cold.chill == int(one.answer2);
        }
        case MissileDamageFunction::kStunByLevel:
        case MissileDamageFunction::kStun:
            return missile_stun(one.func, one.first, one.second, one.third, one.fourth) == one.answer && kMissileStunHitClass == int(one.answer2);
        case MissileDamageFunction::kKnockback: {
            Rng seed;
            seed.low = one.low;
            seed.high = one.high;
            const bool knocked = missile_knock(missile_knock_chance(one.first, one.second, one.third == 0, (one.fourth & 1) != 0, (one.fourth & 2) != 0), seed);
            return knocked == (one.answer == 8) && seed.low == one.answer2 && seed.high == one.answer3;
        }
        default: return false;
    }
}

int fixture_differ() {
    int differ = 0;
    for (const auto& one : kCases)
        if (!same(one) && ++differ <= 5) std::printf("differ: func %d %d %d %d %d: game.exe %d %u\n", one.func, one.first, one.second, one.third, one.fourth, one.answer, one.answer2);
    std::printf("%zu damage function cases, %d differ\n", std::size(kCases), differ);
    return differ;
}

// A cold missile with 100 frames of cold: what chills and what freezes under `func`.
std::pair<int, int> lengths(int func) {
    Fighter owner;
    Swing swing;
    swing.missile = swing.sure_hit = true;
    swing.function = { .func = func, .par1 = 100 };
    swing.element = { .etype = 2, .elo = 256, .ehi = 256, .elen = 100 };
    Rng seed{ 1 };
    const auto blow = player_blow(owner, {}, 1, seed, swing);
    return { blow.chill_ticks, blow.freeze_ticks };
}

}  // namespace

int main() try {
    const int differ = fixture_differ();
    assert(differ == 0);
    assert(lengths(0) == (std::pair{ 100, 0 }));                    // a plain cold missile chills
    assert(lengths(2) == (std::pair{ 0, 100 }));                    // Ice Arrow freezes
    assert(lengths(10) == (std::pair{ 100, 100 }));
    // Function 12 drops the owner's other elements and can't be blocked (no physical in the record); 1 keeps them.
    Fighter owner;
    owner.phys_lo = owner.phys_hi = 2560;
    owner.elem_stats[0] = { 4, 4 };
    Target blocker;
    blocker.block = 100;
    Swing swing;
    swing.missile = swing.sure_hit = true;
    swing.function = { .func = 12, .pct = 100, .type = 1 };
    Rng seed{ 1 };
    auto blow = player_blow(owner, blocker, 1, seed, swing);
    assert(blow.hit && !blow.blocked && blow.phys_fine == 0 && blow.damage == 10);
    swing.function.func = 1;
    blow = player_blow(owner, blocker, 1, seed, swing);
    assert(blow.blocked && !blow.hit);
    blow = player_blow(owner, {}, 1, seed, swing);
    assert(blow.hit && blow.damage == 14);
    // A row without ToHit never misses (FUN_005adf10 0x5ae04c); one with it does.
    owner.attack_rating = 1;
    Target armored;
    armored.armor_class = 1'000'000;
    int sure = 0, rolled = 0;
    for (int shot = 0; shot < 200; ++shot) {
        swing.sure_hit = true;
        sure += int(player_blow(owner, armored, 1, seed, swing).hit);
        swing.sure_hit = false;
        rolled += int(player_blow(owner, armored, 1, seed, swing).hit);
    }
    assert(sure == 200 && rolled < 60);
    std::puts("OK");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_missile_damage: %s\n", error.what());
    return 1;
}
