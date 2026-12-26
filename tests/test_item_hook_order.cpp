// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The order a striker's event 5 / 6 item hooks draw in: FUN_005c0c30 walks them from the head, each handler on the
// striker's seed (FUN_005bffc0 Crushing Blow, FUN_005bfe60 Open Wounds, FUN_005bfc60 freeze, FUN_005bfa10 Howl,
// FUN_005c0470 skill on hit). rules::roll_hit_hooks against stock 1.14d's own dispatcher over the same lists
// (tools/emu/item_hook_order.py: the seed after, each handler's outcome), then rules::player_blow taking its hooks in
// Fighter::hook_order.
#include <combat.hpp>
#include <item_events.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <vector>

namespace {

struct Row {
    int in[24];    // low, event, special, wearer level, other level, count, 6 x (stat, layer, value)
    int out[6];    // seed low after, crush, wounds, freeze length, howl, skill casts (bit i: the hook at place i)
};

const Row kRows[] = {
#include "item_hook_order_cases.inc"
};

using d2d::rules::HookOutcome;
using d2d::rules::ItemHook;
using d2d::rules::Rng;

}   // namespace

int main() try {
    for (const auto& row : kRows) {
        std::vector<ItemHook> order;
        for (int place = 0; place < row.in[5]; ++place) order.push_back({ row.in[6 + 3 * place], row.in[7 + 3 * place], row.in[8 + 3 * place] });
        Rng seed{ static_cast<std::uint32_t>(row.in[0]) };
        const auto rolled = d2d::rules::roll_hit_hooks(order, { .missile = row.in[1] == 6, .monster = true, .special = row.in[2] != 0, .wearer_level = row.in[3], .other_level = row.in[4] }, seed);
        assert(rolled.size() == order.size());
        int crush = 0, wounds = 0, freeze = 0, howl = 0, casts = 0;
        for (std::size_t place = 0; place < rolled.size(); ++place) {
            const auto& done = rolled[place];
            assert(done.stat == order[place].stat);
            if (done.stat == d2d::rules::kStatCrushingBlow) crush = done.result > 0;
            if (done.stat == d2d::rules::kStatOpenWounds) wounds = done.result > 0;
            if (done.stat == d2d::rules::kStatFreeze) freeze = done.result > 0 ? done.result : 0;
            if (done.stat == d2d::rules::kStatHowl) howl = done.result > 0;
            if (done.stat == d2d::rules::kStatSkillOnHit && done.result >= 0 && d2d::rules::event_cast_rolled(order[place].value, done.result, true, true, false).cast) casts |= 1 << place;
        }
        assert(int(seed.low) == row.out[0]);
        assert(crush == row.out[1] && wounds == row.out[2] && freeze == row.out[3] && howl == row.out[4] && casts == row.out[5]);
    }
    std::printf("OK: %zu hook lists draw as game.exe's walk does\n", std::size(kRows));

    // player_blow takes Crushing Blow's draw where its hook stands: after the freeze's, not first.
    d2d::rules::Target target;
    target.level = 1; target.hit_points = target.max_hp = 1000;
    int later = 0;
    for (std::uint32_t start = 1; start <= 200; ++start) {
        d2d::rules::Fighter plain = d2d::rules::simple_fighter(10, 20, 100000, 0);
        Rng base{ start };
        const auto missed = d2d::rules::player_blow(plain, target, 30, base, {}, nullptr, nullptr);   // no hook value: no hook draw, the seed where they start
        if (!missed.hit) continue;
        d2d::rules::Fighter wearer = plain;
        wearer.crushing = 50; wearer.item_freeze = 5;
        wearer.hook_order = { { d2d::rules::kStatFreeze, 0, 5 }, { d2d::rules::kStatCrushingBlow, 0, 50 } };
        Rng seed{ start };
        const auto blow = d2d::rules::player_blow(wearer, target, 30, seed, {}, nullptr, nullptr);
        Rng expected = base;
        const int length = d2d::rules::item_freeze_length(5, 30, 1, false, expected);
        const bool crush = expected.next() % 100u < 50u;
        assert(blow.crushing == crush && seed.low == expected.low);
        const auto* freeze = d2d::rules::rolled_hook(blow.hook_rolls, d2d::rules::kStatFreeze);
        assert(freeze && freeze->result == length);
        Rng first = base;
        later += (first.next() % 100u < 50u) != crush;
    }
    assert(later > 0);   // the draw taken first would have given another answer on some seeds
    std::printf("OK: player_blow rolls Crushing Blow after the freeze when its hook is older\n");

    // A stored record (FUN_0057dbf0) draws no hook; strike_hooks as it resolves gives what the blow rolled at once would.
    int stored_hits = 0;
    for (std::uint32_t start = 1; start <= 200; ++start) {
        d2d::rules::Fighter wearer = d2d::rules::simple_fighter(10, 20, 100000, 0);
        Rng bare{ start }, at_once{ start }, later_on{ start };
        static_cast<void>(d2d::rules::player_blow(wearer, target, 30, bare));   // for its draws alone
        wearer.crushing = 50; wearer.open_wounds = 50; wearer.item_freeze = 5; wearer.life_steal = 10;
        wearer.hook_order = { { d2d::rules::kStatFreeze, 0, 5 }, { d2d::rules::kStatCrushingBlow, 0, 50 }, { d2d::rules::kStatOpenWounds, 0, 50 } };
        const auto whole = d2d::rules::player_blow(wearer, target, 30, at_once);
        auto kept = d2d::rules::player_blow(wearer, target, 30, later_on, { .stored = true });
        assert(later_on.low == bare.low && later_on.high == bare.high && kept.hook_rolls.empty() && !kept.crushing && !kept.bleed);
        d2d::rules::strike_hooks(kept, wearer, target, 30, later_on);
        assert(later_on.low == at_once.low && later_on.high == at_once.high && kept.hit == whole.hit && kept.hook_rolls == whole.hook_rolls);
        assert(kept.damage == whole.damage && kept.frac == whole.frac && kept.crush_fine == whole.crush_fine && kept.life == whole.life && kept.bleed_fine == whole.bleed_fine);
        stored_hits += kept.hit;
    }
    assert(stored_hits > 0);
    std::printf("OK: a stored blow's hooks draw as it resolves\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
