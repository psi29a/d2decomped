// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// What a player's hand and shield layers show (rules/items/layer_token.hpp)
// against stock 1.14d's FUN_004dad80, run by tools/emu/layer_token.py. No
// game data needed.
#include <layer_token.hpp>

#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case {
    int layer;
    const char* weapon_class;
    int holy_shield, shield;
    int answer;
};

constexpr Case kCases[] = {
#include "layer_token_cases.inc"
};

}  // namespace

int main() try {
    int bad = 0;
    for (const auto& one : kCases) {
        const int answer = int(d2d::rules::layer_token(one.layer, one.weapon_class, one.holy_shield != 0, one.shield != 0));
        if (answer != one.answer && ++bad <= 10)
            std::printf("FAIL layer %d class %s holy %d shield %d: %d, game.exe %d\n", one.layer, one.weapon_class, one.holy_shield, one.shield,
                        answer, one.answer);
    }
    std::printf("%zu layer tokens, %d wrong\n", std::size(kCases), bad);
    return bad == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_layer_token: %s\n", error.what());
    return 1;
}
