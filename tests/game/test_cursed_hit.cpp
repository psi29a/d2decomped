// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Whom a Cursed boss's hit hook (FUN_005a2530) curses. `--cursed-hit` is the
// d2d side of tools/emu/cursed_hit.py: it reads its cases (`low high mlvl
// radius struck target n (kind owned x y alive) x n`, x and y in 16.16
// subtiles, the target the boss's Monster::chase; kind 0 a player, 1 a pet,
// 2 / 3 / 4 a monster of alignment 0 / 1 / 2, owned 1 the boss's minion, 2 + j
// unit j's (Monster::party_owner), 5 the boss itself) and prints
// each with `| low lvl i j ..`: the boss's seed low after ai.cpp's
// cursed_hit, the level of the Amplify Damage put (`-` none) and the foes it
// was put on, ascending. Typed-in rows (test_data.hpp); no game data.
// Without arguments, fixed cases: the area is whole subtiles round the
// target's subtile (FUN_0056d2c0), dx^2 + dy^2 <= r^2 (FUN_0065aa40, 0x65aadd).

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <test_data.hpp>
#include <uniques.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

const Level kActOrigin;                                  // a level at its act's (0, 0)

namespace {

constexpr int kAmplify = 66;

enum Kind : std::uint8_t { kPlayer, kPet, kKin, kNeutral, kConverted, kBoss };
constexpr int kBossId = 0x100;

struct Unit { int kind = kPlayer; int owned = 0;   // owned: 0 none, 1 the boss's, 2 + j unit j's (an earlier monster)
                   std::uint32_t x = 0, y = 0; bool alive = true; };   // 16.16 subtiles

struct Result {
    std::uint32_t low = 0;
    int level = -1;                    // -1: none put
    std::vector<int> cursed;
    bool operator==(const Result&) const = default;
};

// The boss's hook on one hit: a unique Cursed boss of level `mlvl`, Amplify Damage's aurarange `radius`, its chase `target`.
Result hit(d2d::rules::Rng seed, int mlvl, int radius, int struck, int target, const std::vector<Unit>& units) {
    d2d::test::TestData test;
    test.skill(kAmplify, "Amplify Damage").aurarange.code = { { d2d::rules::Calc::Const, radius } };
    Monster boss;
    boss.boss = d2d::rules::Boss::unique;
    boss.mods = { d2d::rules::umod::curse };
    boss.stats.level = mlvl;
    boss.seed = seed;
    boss.id = kBossId;
    std::vector<Foe> foes(units.size());
    std::vector<Monster> others(units.size());                      // the monster foes' own
    for (std::size_t k = 0; k < units.size(); ++k) {
        foes[k].id = int(k) + 1;                                    // a unit id: the chase names its foe by it
        if (units[k].kind == kPet) foes[k].pet = true;
        if (units[k].kind >= kKin && units[k].kind <= kConverted) {
            others[k].id = foes[k].id;
            others[k].align = units[k].kind - kKin;
            others[k].party_owner = units[k].owned == 1 ? kBossId : units[k].owned >= 2 ? units[k].owned - 1 : -1;   // unit j's id is j + 1
            foes[k].monster = &others[k];
        }
        if (units[k].kind == kBoss) {
            foes[k].id = kBossId;
            foes[k].monster = &boss;
        }
        Fine x, y;
        x.raw = units[k].x;
        y.raw = units[k].y;
        foes[k].x = x;
        foes[k].y = y;
        foes[k].alive = units[k].alive;
    }
    boss.chase = foes[std::size_t(target)].id;
    cursed_hit(test.data, kActOrigin, boss, foes, foes[std::size_t(struck)], others);
    Result result{ boss.seed.low };
    for (std::size_t k = 0; k < foes.size(); ++k)
        if (foes[k].cursed.skill == kAmplify) {
            result.level = foes[k].cursed.level;
            result.cursed.push_back(int(k));
        }
    return result;
}

// --cursed-hit: reads cursed_hit.py's cases and prints each with whom the hook cursed.
int hit_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;   // a blank line, as cursed_hit.py skips it
        std::istringstream fields(line);
        d2d::rules::Rng seed;
        int mlvl = 0, radius = 0, struck = 0, target = 0, count = 0;
        constexpr int kMaxUnits = 8;
        constexpr std::int64_t kLast = 500LL * 65536 - 1;           // the test level's 500 subtiles, 16.16
        // An unsigned field read wide, so a minus sign or a value past 32 bits is refused, not wrapped.
        const auto u32 = [&](std::uint32_t& value, std::int64_t high) {
            std::int64_t wide = 0;
            if (!d2d::test::read_in(fields, wide, std::int64_t{ 0 }, high)) return false;
            value = std::uint32_t(wide);
            return true;
        };
        const bool head = u32(seed.low, 0xFFFFFFFFLL) && u32(seed.high, 0xFFFFFFFFLL)
            && d2d::test::read_in(fields, mlvl, 0, 1000) && d2d::test::read_in(fields, radius, -1000, 1000)
            && d2d::test::read_in(fields, struck, 0, kMaxUnits - 1) && d2d::test::read_in(fields, target, 0, kMaxUnits - 1)
            && d2d::test::read_in(fields, count, 1, kMaxUnits) && struck < count && target < count;
        std::vector<Unit> units(head ? std::size_t(count) : 0);
        bool read = head;
        int bosses = 0;
        for (std::size_t k = 0; k < units.size(); ++k) {
            auto& unit = units[k];
            int owned = 0, alive = 0;
            read = read && d2d::test::read_in(fields, unit.kind, int(kPlayer), int(kBoss)) && d2d::test::read_in(fields, owned, 0, 1 + kMaxUnits)
                && u32(unit.x, kLast) && u32(unit.y, kLast) && d2d::test::read_in(fields, alive, 0, 1);
            unit.owned = owned;
            unit.alive = alive != 0;
            // Only a monster of kind 2..4 has the boss for its owner; the boss is one at most, alive, neither struck nor the target.
            // An owner (2 + j) is an earlier monster of kind 2..4: no cycle.
            read = read && (!unit.owned || (unit.kind >= kKin && unit.kind <= kConverted))
                && (unit.owned < 2 || (unit.owned - 2 < int(k) && units[std::size_t(unit.owned - 2)].kind >= kKin && units[std::size_t(unit.owned - 2)].kind <= kConverted))
                && (unit.kind != kBoss || (++bosses == 1 && unit.alive && int(k) != struck && int(k) != target));
        }
        if (!read || !(fields >> std::ws).eof() || !units[std::size_t(struck)].alive) {   // a field too many refused too
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        const auto result = hit(seed, mlvl, radius, struck, target, units);
        std::string shown = std::to_string(result.low) + (result.level < 0 ? " -" : " " + std::to_string(result.level));
        for (const int index : result.cursed) shown += " " + std::to_string(index);
        std::printf("%s | %s\n", line.c_str(), shown.c_str());
    }
    return 0;
}

// game.exe's answers (tools/emu/cursed_hit.py inc): the boss's seed and level, the radius, the unit struck, its target and the units, then
// the seed's low after the hook, the level put (-1 none) and the units put on as a bit mask.
struct FrozenCase {
    std::uint32_t low, high;
    int mlvl, radius, struck, target;
    std::vector<Unit> units;
    std::uint32_t low_after;
    int level;
    unsigned cursed_mask;
};

const std::vector<FrozenCase> kFrozen = {
#include "../cursed_hit_cases.inc"
};

// A unit at subtile `x`, `y` plus `fraction` 65536ths of one on each.
Unit at(int x, int y, std::uint32_t fraction = 0, bool alive = true) {
    return { kPlayer, 0, (std::uint32_t(x) << 16) + fraction, (std::uint32_t(y) << 16) + fraction, alive };
}

// The fixed cases: radius 3 round the first unit, a seed whose draw curses (Rng(3): low & 3 is 1).
int checks() {
    const auto cursed = [](const std::vector<Unit>& units) { return hit(d2d::rules::Rng(3), 24, 3, 0, 0, units).cursed; };
    using Indices = std::vector<int>;
    const Indices far_end = cursed({ at(200, 200), at(203, 200, 0xFFFF) });
    assert((far_end == Indices{ 0, 1 }));                       // 3.99 x 0.99 off (4.1): whole 3 x 0, in
    const Indices diagonal = cursed({ at(200, 200), at(202, 202, 0xE000) });
    assert((diagonal == Indices{ 0, 1 }));                      // 2.9 x 2.9 (4.1 off): 4 + 4 <= 9, in
    const Indices whole_out = cursed({ at(200, 200, 0xFFFF), { kPlayer, 0, (203u << 16), (202u << 16) } });
    assert((whole_out == Indices{ 0 }));                        // 2.0 x 1.0 off (2.24): 9 + 4 > 9, out
    const Indices past = cursed({ at(200, 200, 0xFFFF), at(204, 200) });
    assert((past == Indices{ 0 }));                             // whole 4 > 3: out, however near
    const Indices corpse = cursed({ at(200, 200), at(201, 200, 0, false) });
    assert((corpse == Indices{ 0 }));                           // a dead one isn't found
    const auto clamp = hit(d2d::rules::Rng(3), 24, 99, 0, 0, { at(200, 200), at(240, 200), at(241, 200) });
    assert((clamp.cursed == Indices{ 0, 1 } && clamp.level == 24 / 5 + 1));   // the radius held to 40
    const auto shot = hit(d2d::rules::Rng(3), 24, 3, 1, 0, { at(200, 200), at(230, 200), at(231, 200) });
    assert((shot.cursed == Indices{ 0 }));                      // a shot struck unit 1: round the target, unit 0
    const auto dead_target = hit(d2d::rules::Rng(3), 24, 3, 1, 0, { at(200, 200, 0, false), at(202, 200), at(230, 200) });
    assert((dead_target.cursed == Indices{ 1 }));               // its dead target is still the centre
    // FUN_00554200 judges a monster by its owner: the boss's own minion, confused (1) or any owned shape (2: in play a
    // converted one has no owner), is no enemy (0x55426c); one of no owner is.
    auto minion = at(201, 200), stray = at(199, 200);
    minion.kind = stray.kind = kNeutral;
    minion.owned = 1;
    const auto confused = hit(d2d::rules::Rng(3), 24, 3, 0, 0, { at(200, 200), minion, stray });
    assert((confused.cursed == Indices{ 0, 2 }));
    // A minion of another unique is judged by that unique's side (FUN_00554200 trades each monster for its owner,
    // down the chain, 0x554250): a confused one (1) or a converted one (2) of an evil unique's, or of its minion's, is
    // no enemy; one of no owner is. The owner is unit 1, far off; `*_by_kin` own it, `*_chain` its minion.
    auto kin = at(230, 200);
    kin.kind = kKin;
    auto owned = [](Unit unit, int kind, int owner) { unit.kind = kind; unit.owned = owner; return unit; };
    const auto by_kin = hit(d2d::rules::Rng(3), 24, 3, 0, 0, { at(200, 200), kin, owned(at(201, 200), kNeutral, 2 + 1),
                                                               owned(at(199, 200), kConverted, 2 + 1), owned(at(200, 201), kNeutral, 2 + 2), at(200, 199), owned(at(200, 198), kNeutral, 0) });
    assert((by_kin.cursed == Indices{ 0, 5, 6 }));            // the player and the two with no evil owner (a plain player, a stray)
    for (const auto& frozen : kFrozen) {
        d2d::rules::Rng seed;
        seed.low = frozen.low;
        seed.high = frozen.high;
        const auto result = hit(seed, frozen.mlvl, frozen.radius, frozen.struck, frozen.target, frozen.units);
        unsigned mask = 0;
        for (const int index : result.cursed) mask |= 1u << index;
        assert(result.low == frozen.low_after && result.level == frozen.level && mask == frozen.cursed_mask);   // game.exe's answer
    }
    std::puts("OK: a Cursed boss curses by whole subtiles round its target (FUN_0056d2c0, FUN_0065aa40)");

    // A monster in reach is cursed when the boss is hostile to it (FUN_00554200: a converted one), not when it's of
    // the boss's side.
    {
        d2d::test::TestData test;
        test.skill(kAmplify, "Amplify Damage").aurarange.code = { { d2d::rules::Calc::Const, 3 } };
        Monster boss;
        boss.boss = d2d::rules::Boss::unique;
        boss.mods = { d2d::rules::umod::curse };
        boss.stats.level = 24;
        boss.seed = d2d::rules::Rng(3);
        std::array<Monster, 2> others{};
        others[0].align = 2;                                        // converted
        std::vector<Foe> foes(3);
        for (std::size_t k = 0; k < foes.size(); ++k) {
            foes[k].id = int(k) + 1;
            foes[k].x = 40.f + float(k) * 0.2f;
            foes[k].y = 40.f;
            foes[k].alive = true;
            if (k > 0) foes[k].monster = &others[k - 1];
        }
        boss.chase = foes[0].id;                                    // the struck one is its target
        cursed_hit(test.data, kActOrigin, boss, foes, foes[0]);
        assert(foes[0].cursed.skill == kAmplify && foes[1].cursed.skill == kAmplify && foes[2].cursed.skill < 0);
        std::puts("OK: a converted monster in reach is cursed, one of the boss's side isn't");
    }
    // With no target (no chase), the area is round its path's point (+0x10 / +0x12), not the unit struck.
    {
        d2d::test::TestData test;
        test.skill(kAmplify, "Amplify Damage").aurarange.code = { { d2d::rules::Calc::Const, 3 } };
        Monster boss;
        boss.boss = d2d::rules::Boss::unique;
        boss.mods = { d2d::rules::umod::curse };
        boss.stats.level = 24;
        boss.seed = d2d::rules::Rng(3);
        boss.unit.goal_x = 10.f;
        boss.unit.goal_y = 10.f;
        std::vector<Foe> foes(2);
        foes[0].x = 40.f; foes[0].y = 40.f;                         // struck, far from the path's point
        foes[1].x = 10.2f; foes[1].y = 10.f;                        // a subtile off the point
        for (auto& foe : foes) foe.alive = true;
        cursed_hit(test.data, kActOrigin, boss, foes, foes[0]);
        assert(foes[0].cursed.skill < 0 && foes[1].cursed.skill == kAmplify);
        std::puts("OK: with no target the curse goes round the boss's path point");
        // No route planned: the path's point is unset (FUN_0056d2c0 answers 0 with a zero word), no one cursed.
        Monster unplanned = std::move(boss);
        unplanned.unit.goal_x = 0.f;
        unplanned.seed = d2d::rules::Rng(3);
        std::vector<Foe> near_origin(1);
        near_origin[0].x = 0.1f; near_origin[0].y = 10.f; near_origin[0].alive = true;
        cursed_hit(test.data, kActOrigin, unplanned, near_origin, near_origin[0]);
        assert(near_origin[0].cursed.skill < 0);
        // A planned point at local subtile x 0 of a level 2 tiles into its act is act subtile 10: it curses.
        Level placed;
        placed.world_x = 2;
        unplanned.seed = d2d::rules::Rng(3);
        cursed_hit(test.data, placed, unplanned, near_origin, near_origin[0]);
        assert(near_origin[0].cursed.skill == kAmplify);
        std::puts("OK: an unset path point curses no one; a point at a level's local 0 does");
    }
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--cursed-hit") return hit_cases();
    return checks();
} catch (const std::exception& error) {
    std::printf("test_cursed_hit: %s\n", error.what());
    return 1;
}
