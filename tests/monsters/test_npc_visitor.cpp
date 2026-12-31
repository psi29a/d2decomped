// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A town NPC's visitor (FUN_005e68f0) and first think (FUN_005e6800) against
// game.exe's own runs (tools/emu/npc_visitor.py --dump). The distance to the
// visitor is rules::npc_reach (FUN_005dc380, the NPC's size 2).

#include <rules.hpp>
#include <town_npcs.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <string_view>

// Each dumped case of FUN_005e68f0 / FUN_005e6800 through d2d.
int main() try {
    using Kind = d2d::rules::NpcAct::Kind;
    static constexpr std::string_view kCases[] = {
#include "../npc_visitor_cases.inc"
    };
    int checked = 0;
    for (const std::string_view text : kCases) {
        std::istringstream fields{ std::string(text) };
        int first = 0, x = 0, y = 0, visitor_x = 0, visitor_y = 0, present = 0, talking = 0;
        std::string bar;
        d2d::rules::NpcBrain brain;
        int home_x = 0, home_y = 0, held = 0, greeted = 0;
        fields >> first >> x >> y >> visitor_x >> visitor_y >> home_x >> home_y >> present >> talking >> held >> greeted >> bar;
        int acted = 0, walks = 0, frames = 0, walk_x = 0, walk_y = 0, path = 0, greet = 0, want_held = 0, want_greeted = 0;
        int linger_x = 0, linger_y = 0, linger_count = 0, linger_stand = 0;
        fields >> acted >> walks >> frames >> walk_x >> walk_y >> path >> greet >> want_held >> want_greeted >> linger_x >> linger_y >> linger_count >> linger_stand;
        assert(fields);
        brain.held = held;
        brain.greeted = greeted;
        ++checked;
        if (first != 0) {   // the unit's spot becomes its home (words +0xc, +0x10 of command 10): stand 20
            d2d::rules::Rng seed;
            const auto act = d2d::rules::npc_think(brain, seed, {}, x, y, 148, 0, 1);
            assert(acted != 0 && act.kind == Kind::stand && act.frames == frames && brain.homed);
            assert(brain.home_x == linger_x && brain.home_y == linger_y);
            assert(brain.held == want_held && brain.greeted == want_greeted);
            continue;
        }
        brain.homed = true;
        brain.home_x = home_x;
        brain.home_y = home_y;
        const d2d::rules::NpcVisitor visitor{ .present = present != 0, .talking = talking != 0, .x = visitor_x, .y = visitor_y,
                                              .distance = d2d::rules::npc_reach(x, y, visitor_x, visitor_y, 2) };
        const auto act = d2d::rules::npc_heed(brain, x, y, visitor);
        assert(act.has_value() == (acted != 0));
        if (act) {
            assert((act->kind == Kind::walk) == (walks != 0));
            if (walks != 0) assert(act->x == walk_x && act->y == walk_y && act->path == path);
            else assert(act->frames == frames);
            assert(act->greet == (greet != 0));
        }
        assert(brain.held == want_held && brain.greeted == want_greeted);
        assert(brain.linger_x == linger_x && brain.linger_y == linger_y && brain.linger_count == linger_count && brain.linger_stand == linger_stand);
    }
    std::printf("OK: %d of game.exe's visitor and first thinks\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_npc_visitor: %s\n", error.what());
    return 1;
}
