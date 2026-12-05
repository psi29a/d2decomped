// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Hit function 13's length on its record by the missile's EType
// (rules::hit_lengths) against stock 1.14d's FUN_005a8f20, run by
// tools/emu/hit_lengths.py: 2000 cases. No game data needed. With a cases file
// argument (hit_lengths.py's `gen` output) it prints its `game` lines instead, to diff.
#include <case_input.hpp>
#include <missile_damage.hpp>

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
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hit_lengths: %s\n", error.what());
    return 1;
}
