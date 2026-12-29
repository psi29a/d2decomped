// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules compcode
// Which of a unit's layers draw see-through (rules/items/layer_effect.hpp)
// against stock 1.14d's FUN_004db360, run by tools/emu/layer_effect.py;
// then which layers a character's ethereal items draw on
// (compcode::ethereal_layers). No game data needed.
#include <compcode.hpp>
#include <layer_effect.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <unordered_map>
#include <vector>

namespace {

struct Case {
    int player, fade, carried, item, layer, worn;
    int effect;
};

constexpr Case kCases[] = {
#include "layer_effect_cases.inc"
};

int check_oracle() {
    using namespace d2d::rules;
    int bad = 0;
    for (const auto& one : kCases) {
        int layer = one.item;                                                  // a layer's item row comes first
        if (layer == kNoEffect && one.player && one.worn) layer = ethereal_effect(one.layer);
        int effect = layer_effect(fade_effect(one.player != 0, one.fade, one.carried != 0), layer);
        if (effect != one.effect && ++bad <= 10)
            std::printf("FAIL player %d fade %d carried %d item %d layer %d worn %d: %d, game.exe %d\n", one.player, one.fade, one.carried,
                        one.item, one.layer, one.worn, effect, one.effect);
    }
    return bad;
}

d2d::compcode::Piece piece(const char* gfx, int component) {
    d2d::compcode::Piece made;
    made.gfx = gfx;
    made.component = component;
    return made;
}

// A sword in the right hand and a shield: each marks its own layer, and only when ethereal.
void check_worn() {
    constexpr int kRightCell = 4, kLeftCell = 5;
    std::unordered_map<std::string, d2d::compcode::Piece> pieces;
    pieces.emplace("sword", piece("ssd", 5));
    pieces.emplace("buckler", piece("buc", 7));
    d2d::compcode::Worn sword{ kRightCell, "sword" }, shield{ kLeftCell, "buckler" };
    assert(d2d::compcode::ethereal_layers(pieces, { sword, shield }) == 0);
    sword.ethereal = true;
    const auto one = d2d::compcode::ethereal_layers(pieces, { sword, shield });
    assert(one == 1u << 5);
    shield.ethereal = true;
    const auto both = d2d::compcode::ethereal_layers(pieces, { sword, shield });
    assert(both == (1u << 5 | 1u << 7));
}

}  // namespace

int main() try {
    const int bad = check_oracle();
    check_worn();
    std::printf("%zu layer effects, %d wrong\n", std::size(kCases), bad);
    return bad == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_layer_effect: %s\n", error.what());
    return 1;
}
