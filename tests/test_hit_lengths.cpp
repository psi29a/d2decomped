// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Hit function 13's length on its record by the missile's EType
// (rules::hit_lengths) against stock 1.14d's FUN_005a8f20, run by
// tools/emu/hit_lengths.py: 2000 cases. No game data needed. With a cases file
// argument (hit_lengths.py's `gen` output) it prints its `game` lines instead, to diff.
// Then the chill and stun lengths over a rolled blow (rules::record_lengths, FUN_0057c6c0's hand-on), a struck
// player's cannot be frozen / half freeze duration on them (FUN_0057c140), and the poison length written over a
// SrcDamage record's (FUN_005aa8b0: FUN_005a8f20 after the fill).
#include <case_input.hpp>
#include <combat.hpp>
#include <missile_damage.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>

namespace {

struct Case { int elem, length, chill, poison, stun, burn, freeze, other; };
constexpr Case kCases[] = {
#include "hit_lengths_cases.inc"
};

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error(std::string("cannot read the case file ") + argv[1]);
        int seq = 0, elem = 0, length = 0, count = 0;
        while (d2d::test::read_case(input, seq, elem, length)) {
            if (elem < 0 || elem > 255) throw std::invalid_argument("an EType byte outside 0..255: " + std::to_string(elem));
            const auto put = d2d::rules::hit_lengths(elem, length);
            std::printf("%d %d %d %d %d %d %d %d 0\n", seq, elem, length, put.chill, put.poison, put.stun, put.burn, put.freeze);
            ++count;
        }
        if (count == 0) throw std::runtime_error("the case file has no case");
        return 0;
    }
    for (const auto& one : kCases) {
        const auto put = d2d::rules::hit_lengths(one.elem, one.length);
        const bool same = put.chill == one.chill && put.poison == one.poison && put.stun == one.stun && put.burn == one.burn && put.freeze == one.freeze;
        if (!same) std::fprintf(stderr, "FAIL: elem %d length %d\n", one.elem, one.length);
        assert(same && one.other == 0);   // FUN_005a8f20 writes no other field
    }
    // Glacial Spike's missile (EType frze) freezes; the River of Flame's Hell Meteor (fire) takes no length.
    assert(d2d::rules::hit_lengths(12, 50).freeze == 50 && d2d::rules::hit_lengths(1, 1).freeze == 0);
    std::printf("hit lengths: %zu cases match\n", std::size(kCases));

    d2d::rules::Target target;
    target.res[4] = 50;                                          // cold 50, less 10 pierce
    d2d::rules::Blow blow{ .hit = true, .chill_ticks = 200 };
    d2d::rules::record_lengths(blow, 100, 30, target, 10);
    assert(blow.chill_ticks == 60 && blow.stun_ticks == 30);    // the field overwritten, not the longer kept
    d2d::rules::record_lengths(blow, 0, 0, target, 10);
    assert(blow.chill_ticks == 60 && blow.stun_ticks == 30);    // no length: the record's own
    target.res[4] = 100;
    d2d::rules::record_lengths(blow, 100, 0, target, 10);
    assert(blow.chill_ticks == 0);                               // immune: no pierce, no chill
    d2d::rules::Blow missed;
    d2d::rules::record_lengths(missed, 100, 30, target, 0);
    assert(missed.chill_ticks == 0 && missed.stun_ticks == 0);
    std::printf("hit lengths: chill and stun over the blow\n");

    // FUN_0057c140, before the resistance: stat 153 none, else 118 half.
    d2d::rules::Target player;
    player.res[4] = 50;
    d2d::rules::Blow on_player{ .hit = true };
    d2d::rules::record_lengths(on_player, 100, 0, player, 0);
    assert(on_player.chill_ticks == 50);
    player.half_freeze = true;
    d2d::rules::record_lengths(on_player, 100, 0, player, 0);
    assert(on_player.chill_ticks == 25 && d2d::rules::struck_cold_length(100, player, 0) == 25);
    player.cannot_freeze = true;
    d2d::rules::record_lengths(on_player, 100, 0, player, 0);
    assert(on_player.chill_ticks == 0 && d2d::rules::cold_protected(100, player) == 0);
    std::printf("hit lengths: a player's freeze protections first\n");

    // A SrcDamage record: the owner's poison length 100 in it, hit 13's 30 written over it.
    d2d::rules::Fighter owner;
    owner.elem_stats[3] = { 256, 256 };
    owner.record_poison_len = 100;
    d2d::rules::Target struck;
    d2d::rules::Swing swing;
    swing.missile = true;
    swing.sure_hit = true;
    d2d::rules::Rng seed{ 1 };
    const auto owners = d2d::rules::player_blow(owner, struck, 1, seed, swing, &seed, &seed);
    assert(owners.hit && owners.poison_ticks == 100);
    swing.hit_poison_len = 30;
    const auto written = d2d::rules::player_blow(owner, struck, 1, seed, swing, &seed, &seed);
    assert(written.hit && written.poison_ticks == 30);
    std::printf("hit lengths: the poison length over a SrcDamage record's\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hit_lengths: %s\n", error.what());
    return 1;
}
