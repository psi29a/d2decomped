// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A player's blow on a player (rules::player_target, rules::player_blow): FUN_0057c060's 17 % pair,
// FUN_0057bf80's flat reductions before the percents with a field under 0 summed (FUN_0057c1e0),
// the defender's rolls (FUN_0057ec10, FUN_0057dfb0) and Crushing Blow's 10 (FUN_005bffc0).
// `--reduce CASES` runs tools/emu/pvp_reduce.py's cases.
#include <combat.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <string>
#include <string_view>

namespace {

using d2d::rules::Fighter;
using d2d::rules::Rng;
using d2d::rules::Swing;

struct Reduce {
    long physical = 0;
    std::array<long, 4> elements{};   // fire, lightning, cold, magic: whole points
    long dr_pct = 0, dr_flat = 0, mdr = 0;
    std::array<long, 4> res{};        // fire, lightning, cold, magic
};

// The record's total in 256ths, clamped at 0, as FUN_0057c1e0 leaves it on a player from a player.
auto reduced(const Reduce& reduce) -> long {
    Fighter attacker;
    static constexpr std::size_t kElement[4] = { 0, 1, 2, 4 };   // Fighter::elem: fire, lightning, cold, poison, magic
    for (std::size_t field = 0; field < 4; ++field)
        attacker.elem[kElement[field]] = { int(reduce.elements[field]), int(reduce.elements[field]) };
    Fighter defender;
    defender.dr_pct = int(reduce.dr_pct);
    defender.dr_flat = int(reduce.dr_flat);
    defender.mdr = int(reduce.mdr);
    defender.res = { int(reduce.res[0]), int(reduce.res[1]), int(reduce.res[2]), 0 };
    defender.res_magic = int(reduce.res[3]);
    Swing swing;
    swing.sure_hit = true;
    swing.crit = false;
    swing.rolled = reduce.physical;
    Rng seed;
    const auto blow = d2d::rules::player_blow(attacker, d2d::rules::player_target(defender, 1, 1000 << 8, false, false), 1, seed, swing);
    return long(blow.damage) * 256 + blow.frac;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--reduce") {
        std::ifstream cases(argv[2]);
        if (!cases) return 2;
        std::string line;
        while (std::getline(cases, line)) {
            std::istringstream fields(line);
            long case_id = 0;
            Reduce reduce;
            fields >> case_id >> reduce.physical;
            for (auto& element : reduce.elements) fields >> element;
            fields >> reduce.dr_pct >> reduce.dr_flat >> reduce.mdr;
            for (auto& resist : reduce.res) fields >> resist;
            std::printf("%ld %ld\n", case_id, reduced(reduce));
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
