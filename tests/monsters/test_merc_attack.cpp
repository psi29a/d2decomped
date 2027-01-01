// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The merc's attack think and its skill pick (FUN_005e5050, FUN_005e4d30)
// against game.exe's own runs (tools/emu/merc_attack.py --dump). The gap is
// rules::merc_gap (FUN_005dc380) and Inferno's distance rules::unit_range
// (FUN_006416d0), as Fight::merc_turn feeds them.

#include <merc.hpp>
#include <monsters.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

// Each dumped case of FUN_005e5050 through rules::merc_attack.
int main() try {
    using Kind = d2d::rules::MercAttack::Kind;
    struct Tried { int x, y, found; };
    struct Case {
        int cls, level, aip1, size, foe_size, dx, dy, owner_x, owner_y, melee, growth;
        std::uint32_t low, high;
        int row_level, default_chance;
        std::array<int, 6> ids, chance, per, mode, levels, aura, running;
        int skill1, sk1mode;
        std::vector<Tried> tried;
        Kind kind;
        int skill, use_mode, growth_after;
        std::uint32_t after_low, after_high;
    };
    static const Case kCases[] = {
#include "../merc_attack_cases.inc"
    };
    int checked = 0;
    for (const auto& entry : kCases) {
        d2d::rules::Hireling row;
        row.level = entry.row_level;
        row.default_chance = entry.default_chance;
        for (std::size_t k = 0; k < 6; ++k) row.skills[k] = { "", entry.mode[k], entry.chance[k], entry.per[k], 0, 0 };
        constexpr int kSpot = 5000;
        d2d::rules::MercFightView view{ .cls = entry.cls, .level = entry.level, .aip1 = entry.aip1,
            .gap = d2d::rules::merc_gap(kSpot, kSpot, entry.size, kSpot + entry.dx, kSpot + entry.dy),
            .distance = d2d::rules::unit_range(entry.dx, entry.dy, entry.size, entry.foe_size), .melee = entry.melee != 0, .row = &row,
            .ids = entry.ids, .levels = entry.levels, .skill1 = entry.skill1, .sk1mode = entry.sk1mode,
            .owner_x = kSpot + entry.owner_x, .owner_y = kSpot + entry.owner_y };
        for (std::size_t k = 0; k < 6; ++k) { view.aura[k] = entry.aura[k] != 0; view.running[k] = entry.running[k] != 0; }
        d2d::rules::Rng seed;
        seed.low = entry.low;
        seed.high = entry.high;
        int growth = entry.growth;
        std::size_t next = 0;
        const auto attack = d2d::rules::merc_attack(view, growth, kSpot, kSpot, kSpot + entry.dx, kSpot + entry.dy, seed, [&](int kind, int x, int y) {
            assert(next < entry.tried.size());
            const auto& want = entry.tried[next++];
            if (kind != 2) assert(x == kSpot + want.x && y == kSpot + want.y);   // a run is at the foe's unit, not a spot
            return want.found != 0;
        });
        assert(next == entry.tried.size() && attack.kind == entry.kind && growth == entry.growth_after);
        assert(seed.low == entry.after_low && seed.high == entry.after_high);
        if (attack.kind == Kind::skill || attack.kind == Kind::aura) assert(attack.skill == entry.skill && attack.mode == entry.use_mode);
        ++checked;
    }
    std::printf("OK: %d of game.exe's merc attack thinks\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_merc_attack: %s\n", error.what());
    return 1;
}
