// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A player's blow on a player (rules::player_target, rules::player_blow): FUN_0057c060's 17 % pair,
// FUN_0057bf80's flat reductions before the percents with a field under 0 summed (FUN_0057c1e0),
// Vengeance's share and the gear's element as one field, the defender's rolls (FUN_0057ec10, FUN_0057dfb0)
// and Crushing Blow's 10 (FUN_005bffc0), after the record's total is clamped.
// `--reduce CASES` runs tools/emu/pvp_reduce.py's cases.
#include <case_input.hpp>
#include <combat.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {

using d2d::rules::Fighter;
using d2d::rules::Rng;
using d2d::rules::Swing;

struct Reduce {
    int physical = 0;
    std::array<int, 4> elements{};    // fire, lightning, cold, magic: whole points
    int dr_pct = 0, dr_flat = 0, mdr = 0;
    std::array<int, 4> res{};         // fire, lightning, cold, magic
};

// A case's fields in the ranges pvp_reduce.py's gen writes them (with room): anything else is a broken file.
auto checked(const Reduce& reduce) -> bool {
    const auto within = [](int value, int low, int high) { return value >= low && value <= high; };
    if (!within(reduce.physical, 0, 1000 << 8) || !within(reduce.dr_pct, 0, 100) || !within(reduce.dr_flat, 0, 1000) || !within(reduce.mdr, 0, 1000)) return false;
    for (const int element : reduce.elements)
        if (!within(element, 0, 10000)) return false;
    for (const int resist : reduce.res)
        if (!within(resist, -100, 100)) return false;
    return true;
}

// The record's total in 256ths, clamped at 0, as FUN_0057c1e0 leaves it on a player from a player.
auto reduced(const Reduce& reduce) -> std::int64_t {
    Fighter attacker;
    static constexpr std::size_t kElement[4] = { 0, 1, 2, 4 };   // Fighter::elem: fire, lightning, cold, poison, magic
    for (std::size_t field = 0; field < 4; ++field)
        attacker.elem[kElement[field]] = { reduce.elements[field], reduce.elements[field] };
    Fighter defender;
    defender.dr_pct = reduce.dr_pct;
    defender.dr_flat = reduce.dr_flat;
    defender.mdr = reduce.mdr;
    defender.res = { reduce.res[0], reduce.res[1], reduce.res[2], 0 };
    defender.res_magic = reduce.res[3];
    Swing swing;
    swing.sure_hit = true;
    swing.crit = false;
    swing.rolled = reduce.physical;
    Rng seed;
    const auto blow = d2d::rules::player_blow(attacker, d2d::rules::player_target(defender, 1, 1000 << 8, false, false), 1, seed, swing);
    return std::int64_t(blow.damage) * 256 + blow.frac;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--reduce") {
        std::ifstream cases(argv[2]);
        if (!cases) return 2;
        int case_id = 0;
        Reduce reduce;
        int count = 0;
        while (d2d::test::read_case(cases, case_id, reduce.physical, reduce.elements[0], reduce.elements[1], reduce.elements[2], reduce.elements[3],
                                    reduce.dr_pct, reduce.dr_flat, reduce.mdr, reduce.res[0], reduce.res[1], reduce.res[2], reduce.res[3])) {
            if (++count > d2d::test::kMaxCases || case_id < 0 || !checked(reduce)) throw std::invalid_argument("case " + std::to_string(count) + " out of range");   // the count is bounded, the id isn't
            std::printf("%d %lld\n", case_id, static_cast<long long>(reduced(reduce)));
        }
        return 0;
    }
    // The pair: 100 physical points on a player from a player are 17 (FUN_0057c060 0x57c0b6).
    assert(reduced({ .physical = 100 << 8 }) == 17 << 8);
    // 10 fire is 1.7 points: the field stays in 256ths (2560 x 17 / 100 = 435).
    assert(reduced({ .elements = { 10, 0, 0, 0 } }) == 435);
    // The flat first: 20 points less 10 flat, then 50 % (FUN_0057bf80): 100 x 17 % = 17, 17 - 10 = 7, half 3.5.
    assert(reduced({ .physical = 100 << 8, .dr_pct = 50, .dr_flat = 10 }) == (7 << 8) / 2);
    // A field left under 0 lowers the others (0057c852 clamps the total once): 17 physical less 30 flat is -13,
    // with 17 fire (100 x 17 %) the total is 4.
    assert(reduced({ .physical = 100 << 8, .elements = { 100, 0, 0, 0 }, .dr_flat = 30 }) == 4 << 8);
    // MDR comes off fire before its resistance: 17 - 5 = 12, at 50 % 6.
    assert(reduced({ .elements = { 100, 0, 0, 0 }, .mdr = 5, .res = { 50, 0, 0, 0 } }) == 6 << 8);
    {
        // Vengeance's fire share and the gear's fire are one record field (FUN_005cfe10, then FUN_0057a8e0 adds the roll to it):
        // 100.x (its base, stats 21 / 22 + a draw below a point, FUN_005cfd20) + 100 fire, 17 % is 34, less 5 MDR once is 29;
        // with the 17 physical, 46 (the share's part under a point stays in frac).
        Fighter attacker;
        attacker.elem[0] = { 100, 100 };
        attacker.armed = true;
        attacker.stat_lo = attacker.stat_hi = 100;
        Fighter defender;
        defender.mdr = 5;
        Swing swing;
        swing.sure_hit = true;
        swing.crit = false;
        swing.rolled = 100 << 8;
        swing.vengeance = true;
        swing.fire_pct = 100;
        Rng seed;
        const auto blow = d2d::rules::player_blow(attacker, d2d::rules::player_target(defender, 1, 1000 << 8, false, false), 1, seed, swing);
        assert(blow.damage == 46 && blow.frac < 64);
        // The record's total is clamped before the crush (FUN_005bffc0 takes the life apart, 0057c852 the total): 17 physical
        // less 30 flat is -13, so 0, and a sure crush on 100 life is 10.
        attacker.elem[0] = {};
        attacker.crushing = 100;
        defender = {};
        defender.dr_flat = 30;
        swing.vengeance = false;
        swing.fire_pct = 0;
        const auto crushed = d2d::rules::player_blow(attacker, d2d::rules::player_target(defender, 1, 100 << 8, false, false), 1, seed, swing);
        assert(crushed.crushing && crushed.damage == 10 && crushed.frac == 0);
        assert(crushed.sum && *crushed.sum == -(13 << 8));
        // A row's physical goes into the same field (missile_blow on a player): 17 + 17 less 30 flat is 4, the record 4.
        d2d::rules::MissileDamage row;
        row.phys_lo = 100 << 8;
        row.phys_hi = (100 << 8) + 1;
        attacker.crushing = 0;
        const auto plain = d2d::rules::player_blow(attacker, d2d::rules::player_target(defender, 1, 100 << 8, false, false), 1, seed, swing);
        const auto shared = d2d::rules::missile_blow(row, d2d::rules::player_target(defender, 1, 100 << 8, false, false), {}, seed, plain, nullptr);
        assert(shared.damage == 4 && shared.frac == 0 && shared.sum && *shared.sum == 4 << 8 && shared.phys_raw_fine == 34 << 8);
    }
    {
        // A spell's own element on a player (missile_blow, no SrcDamage): FUN_0057c1e0 takes the MDR off it too, 17 - 5 = 12.
        Fighter defender;
        defender.mdr = 5;
        d2d::rules::MissileDamage fire;
        fire.etype = 0;
        fire.elo = 100 << 8;
        fire.ehi = (100 << 8) + 1;
        Rng seed;
        const auto spell = d2d::rules::missile_blow(fire, d2d::rules::player_target(defender, 1, 100 << 8, false, false), {}, seed, { .hit = true }, nullptr);
        assert(spell.damage == 12 && spell.frac == 0 && spell.elemental);
        // With a physical row against 30 flat: 17 - 30 = -13 summed with the 12 fire, -1, so nothing.
        defender.dr_flat = 30;
        fire.phys_lo = 100 << 8;
        fire.phys_hi = (100 << 8) + 1;
        const auto under = d2d::rules::missile_blow(fire, d2d::rules::player_target(defender, 1, 100 << 8, false, false), {}, seed, { .hit = true }, nullptr);
        assert(under.damage == 0 && under.frac == 0 && under.sum && *under.sum == -(1 << 8));
    }
    {
        // A missile carrying its owner's fire (player_blow, the record's +0x10) and a fire row of its own: one field,
        // FUN_0057c1e0 takes the MDR off it once, so 5 MDR costs 5, not 5 for each part.
        Fighter attacker;
        attacker.elem_stats[0] = { 100, 100 };
        Swing swing;
        swing.sure_hit = true;
        swing.crit = false;
        swing.missile = true;
        swing.srcdam = 128;
        d2d::rules::MissileDamage fire;
        fire.etype = 0;
        fire.elo = 100 << 8;
        fire.ehi = (100 << 8) + 1;
        const auto hit_with = [&](int mdr) {
            Fighter defender;
            defender.mdr = mdr;
            Rng seed;
            const auto target = d2d::rules::player_target(defender, 1, 1000 << 8, false, false);
            const auto owner = d2d::rules::player_blow(attacker, target, 1, seed, swing);
            assert(owner.elem_raw_fine[0] > 0);
            const auto joined = d2d::rules::missile_blow(fire, target, {}, seed, owner, nullptr);
            assert(joined.elem_raw_fine[0] == owner.elem_raw_fine[0] + (17 << 8) && joined.sum);
            return *joined.sum;
        };
        assert(hit_with(5) == hit_with(0) - (5 << 8));
    }

    // The defender's rolls: a running player blocks a third (FUN_00622d00), and a swing lands on it unrolled.
    Fighter defender;
    defender.block = 75;
    const auto running = d2d::rules::player_target(defender, 10, 100 << 8, true, true);
    assert(running.block == 75 && running.running && running.crush_divisor == 10 && running.pair_pct == 17 && running.unit_type == 0);
    Fighter attacker;
    attacker.ar_base = 1;
    defender.defense = 100000;
    int landed = 0;
    Rng seed;
    for (int swing_index = 0; swing_index < 200; ++swing_index) {
        Rng block_seed(std::uint32_t(swing_index) + 1);
        const auto blow = d2d::rules::player_blow(attacker, d2d::rules::player_target(defender, 10, 100 << 8, true, true), 1, seed, {}, nullptr, &block_seed);
        landed += blow.hit ? 1 : 0;
    }
    // Defense far over the rating: standing, nearly every swing misses (5 % floor); running, only the 25 % block stops it.
    assert(landed > 120);

    std::printf("test_pvp: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pvp: %s\n", error.what());
    return 1;
}
