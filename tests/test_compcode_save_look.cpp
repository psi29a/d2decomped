// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: compcode
// compcode::save_look on a made-up table (FUN_0063e510 -> FUN_0063da70 ->
// FUN_0063d930): one pass in list order, a FUN_0063d900 miss sets its
// component's code and tint to 0xff, and the crossbow copy runs at each
// hand item. No 1.14d head or hand item misses, so no game data reaches
// these (tools/emu/save_look.py runs game.exe on the same rules).
#include <compcode.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

using d2d::compcode::Piece;
using d2d::compcode::Worn;

// A piece drawn on `component`, its graphic `gfx`, tinted through Transform 1.
Piece piece(std::string gfx, int component) {
    Piece made;
    made.gfx = std::move(gfx);
    made.component = component;
    made.transform = 1;
    return made;
}

}  // namespace

// compcode::save_look's order, miss and crossbow-copy rules on made-up items.
int main() try {
    std::vector<d2d::compcode::Entry> table(5);
    table[1].code = "lit"; table[2].code = "xbw"; table[3].code = "hlm"; table[4].code = "sht";
    std::unordered_map<std::string, Piece> pcs;
    pcs.emplace("bow", piece("xbw", 5));     // listed (2), component 5
    pcs.emplace("cap", piece("hlm", 0));     // listed (3), the head
    pcs.emplace("odd", piece("zzz", 0));     // unlisted head item
    pcs.emplace("gun", piece("zzz", 6));     // unlisted, component 6
    pcs.emplace("fan", piece("sht", 6));     // listed (4), component 6
    pcs.emplace("rod", piece("yyy", 5));     // unlisted, component 5
    pcs.emplace("sword", piece("sht", 5));   // listed (4), component 5
    constexpr int kHead = 1, kRightCell = 4, kLeftCell = 5;
    const auto tint = [](int colour) { return std::uint8_t(32 + colour + 1); };
    const auto save = [&](const std::vector<Worn>& worn) { return d2d::compcode::save_look(table, pcs, worn); };

    {   // an unlisted head item: its code and tint both 0xff, its colour dropped
        const auto saved = save({ { kHead, "odd", 3 } });
        assert(saved.codes[0] == 0xff && saved.tints[0] == 0xff);
    }
    {   // list order: a later miss on LH's component clears what an earlier item wrote; an earlier one is overwritten
        const auto cleared = save({ { kLeftCell, "fan", 2, 6 }, { kLeftCell, "gun", 5 } });
        assert(cleared.codes[6] == 0xff && cleared.tints[6] == 0xff);
        const auto kept = save({ { kLeftCell, "gun", 5 }, { kLeftCell, "fan", 2, 6 } });
        assert(kept.codes[6] == 4 && kept.tints[6] == tint(2));
    }
    {   // the crossbow copy runs at the hand item, so a later LH miss undoes it and an earlier one doesn't
        const auto undone = save({ { kRightCell, "bow", 1, 5, true }, { kLeftCell, "gun", 4 } });
        assert(undone.codes[5] == 2 && undone.tints[5] == tint(1) && undone.codes[6] == 0xff && undone.tints[6] == 0xff);
        const auto copied = save({ { kLeftCell, "gun", 4 }, { kRightCell, "bow", 1, 5, true } });
        assert(copied.codes[6] == 2 && copied.tints[6] == 0xff);   // the copy leaves LH's tint alone
    }
    {   // RH's item unlisted: the copy at LH's item sets LH's code 0xff, then LH's own tint lands
        const auto saved = save({ { kRightCell, "rod", 1, 5, true }, { kLeftCell, "fan", 2, 6 } });
        assert(saved.codes[5] == 0xff && saved.tints[5] == 0xff && saved.codes[6] == 0xff && saved.tints[6] == tint(2));
    }
    {   // an item FUN_0063c050 names for neither hand goes on its own component, a component-5 one in the left hand on RH
        const auto saved = save({ { kRightCell, "bow", 1, 5 }, { kLeftCell, "sword", 3 } });
        assert(saved.codes[5] == 4 && saved.tints[5] == tint(3) && saved.codes[6] == 0xff);
    }
    {   // without xbw no copy; a listed head item keeps its code and tint
        const auto saved = save({ { kHead, "cap", 7 }, { kRightCell, "bow", 1, 5 } });
        assert(saved.codes[0] == 3 && saved.tints[0] == tint(7) && saved.codes[6] == 0xff);
        const std::vector<Worn> worn = { { kHead, "cap", 7 }, { kRightCell, "bow", 1, 5 } };
        assert(d2d::compcode::look(table, pcs, worn, d2d::compcode::LookTarget::save) == saved.codes);   // look's save codes are these
    }
    std::printf("test_compcode_save_look: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_compcode_save_look: %s\n", error.what());
    return 1;
}
