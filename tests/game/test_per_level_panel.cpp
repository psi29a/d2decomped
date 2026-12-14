// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The char panel's sums take the gear's per-level stats (ItemStatCost op 2,
// rules::add_per_level) at the character's level: the attributes, and
// through vitality the life share (op 9), the resistances, and the
// per-level life apart in 256ths for update_fighters. Over hand-made tables.
#include <character.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <vector>

int main() try {
    d2d::game::GameData game_data;
    game_data.class_gains[0].life_per_vit = 8;                // quarter points: 2 life a vitality point
    std::vector<d2d::d2s::Item> items;
    auto& helm = items.emplace_back();
    helm.code = "cap";
    helm.identified = true;
    helm.location = d2d::d2s::item_location::kEquipped;
    helm.slot = d2d::d2s::body_location::kHead;
    helm.props = { { .stat = 220, .value = 4 }, { .stat = 223, .value = 8 }, { .stat = 230, .value = 8 }, { .stat = 216, .value = 3 } };
    d2d::d2s::Stats stats;
    stats.values[d2d::d2s::kLevel] = 10;
    const auto panel = d2d::game::panel_stats(game_data, d2d::d2s::Header{}, items, stats);
    assert(panel.bonus[d2d::d2s::kStr] == 5 && panel.bonus[d2d::d2s::kVit] == 10);   // 4 x 10 >> 3, 8 x 10 >> 3
    assert(panel.bonus[d2d::d2s::kMaxLife] == 10 * 8 / 4);                         // the vitality's life share
    assert(panel.res[1] == 10);                                                    // cold: 8 x 10 >> 3, no penalty in normal
    assert(panel.per_level_max[0] == 960 && panel.max_flat[0] == 0);               // (3 << 8) x 10 >> 3: 3.75 life, not flat
    // At level 1 the shares round down to nothing but the life's 256ths.
    stats.values[d2d::d2s::kLevel] = 1;
    const auto low = d2d::game::panel_stats(game_data, d2d::d2s::Header{}, items, stats);
    assert(low.bonus[d2d::d2s::kStr] == 0 && low.bonus[d2d::d2s::kVit] == 1 && low.per_level_max[0] == 96);
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_per_level_panel: %s\n", error.what());
    return 1;
}
