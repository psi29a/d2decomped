// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// rules::item_hooks, file_hooks and relink_hooks: the wearer's item event
// hooks in the order its event walk runs them (docs/research/re/skills.md
// "Item stats").
#include <item_events.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

int main() try {
    using d2d::rules::HungProp;
    using d2d::rules::ItemHook;
    constexpr int kHit = d2d::rules::kStatSkillOnHit;
    const auto prop = [](int stat, int layer, int value, std::uint64_t hung) { return HungProp{ { stat, layer, value }, hung, int(hung) }; };
    const std::array hit{ kHit };
    {   // One item: its keys go on smallest first, so the largest runs first.
        const std::vector gear{ prop(kHit, 3 * 64 + 2, 10, 0), prop(kHit, 5 * 64 + 1, 20, 0) };
        const auto hooks = d2d::rules::item_hooks(gear, hit);
        assert((hooks == std::vector<ItemHook>{ { kHit, 5 * 64 + 1, 20 }, { kHit, 3 * 64 + 2, 10 } }));
    }
    {   // Two items: the one hung later runs first, whatever the keys.
        const std::vector gear{ prop(kHit, 100, 10, 1), prop(kHit, 50, 20, 2) };
        const auto hooks = d2d::rules::item_hooks(gear, hit);
        assert((hooks == std::vector<ItemHook>{ { kHit, 50, 20 }, { kHit, 100, 10 } }));
    }
    {   // A key two items share was filed by the first hung, and runs once on their total.
        const std::vector gear{ prop(kHit, 70, 5, 1), prop(kHit, 80, 9, 2), prop(kHit, 70, 7, 3) };
        const auto hooks = d2d::rules::item_hooks(gear, hit);
        assert((hooks == std::vector<ItemHook>{ { kHit, 80, 9 }, { kHit, 70, 12 } }));
    }
    {   // Across stats, one item: skill on hit (198), then the freeze (134), then the howl (112); other stats left out.
        const std::array stats{ d2d::rules::kStatHowl, d2d::rules::kStatFreeze, kHit };
        const std::vector gear{ prop(d2d::rules::kStatHowl, 0, 8, 4), prop(d2d::rules::kStatFreeze, 0, 2, 4), prop(kHit, 64 + 3, 5, 4), prop(7, 0, 30, 4) };
        const auto hooks = d2d::rules::item_hooks(gear, stats);
        assert((hooks == std::vector<ItemHook>{ { kHit, 64 + 3, 5 }, { d2d::rules::kStatFreeze, 0, 2 }, { d2d::rules::kStatHowl, 0, 8 } }));
        const auto skill = d2d::rules::event_skill(hooks.front());
        assert(skill.skill == 1 && skill.level == 3 && skill.chance == 5);
    }
    {   // A shared key keeps its place while its total stays up: its first item off, it still runs after the later one's.
        d2d::rules::HookFiling filed;
        const std::vector worn{ prop(kHit, 70, 5, 1), prop(kHit, 80, 9, 2), prop(kHit, 70, 7, 3) };
        d2d::rules::file_hooks(worn, filed);
        const std::vector first_off{ prop(kHit, 80, 9, 2), prop(kHit, 70, 7, 3) };
        d2d::rules::file_hooks(first_off, filed);
        const auto hooks = d2d::rules::item_hooks(first_off, hit, filed);
        assert((hooks == std::vector<ItemHook>{ { kHit, 80, 9 }, { kHit, 70, 7 } }));
        // Its total at 0 takes it off; worn again, it's the newest.
        const std::vector shared_off{ prop(kHit, 80, 9, 2) };
        d2d::rules::file_hooks(shared_off, filed);
        d2d::rules::file_hooks(first_off, filed);
        const auto again = d2d::rules::item_hooks(first_off, hit, filed);
        assert((again == std::vector<ItemHook>{ { kHit, 70, 7 }, { kHit, 80, 9 } }));
    }
    {   // A level's relink (FUN_0055f500): A's key X only A keeps up, so it's filed anew; B and C share Y, which stays.
        d2d::rules::HookFiling filed;
        const std::vector gear{ prop(kHit, 10, 5, 1), prop(kHit, 20, 3, 2), prop(kHit, 20, 4, 3) };
        d2d::rules::file_hooks(gear, filed);
        const auto before = d2d::rules::item_hooks(gear, hit, filed);
        assert((before == std::vector<ItemHook>{ { kHit, 20, 7 }, { kHit, 10, 5 } }));
        d2d::rules::relink_hooks(gear, filed);
        const auto after = d2d::rules::item_hooks(gear, hit, filed);
        assert((after == std::vector<ItemHook>{ { kHit, 10, 5 }, { kHit, 20, 7 } }));
    }
    {   // A full set's bonus list (item -1) isn't an item: FUN_0055f500 walks type 4 units only, so a level leaves its key
        // where it was. Item A (hung 1) and the set list (newest, hung 2) each give a key; B (hung 2) too.
        d2d::rules::HookFiling filed;
        const auto owned = [&](int stat, int layer, int value, std::uint64_t hung, int item) { return HungProp{ { stat, layer, value }, hung, item }; };
        const std::vector gear{ owned(kHit, 10, 5, 1, 7), owned(kHit, 20, 3, 2, -1), owned(kHit, 30, 4, 2, 8) };
        d2d::rules::file_hooks(gear, filed);
        d2d::rules::relink_hooks(gear, filed);
        const auto after = d2d::rules::item_hooks(gear, hit, filed);
        assert((after == std::vector<ItemHook>{ { kHit, 30, 4 }, { kHit, 10, 5 }, { kHit, 20, 3 } }));
    }
    {   // A loaded item's gem was hung after it, yet the relink takes the item's whole list off and on, merged by key
        // (FUN_006277f0 / FUN_00627910): item 7's own key 70 and its gem's 10 file smallest first.
        d2d::rules::HookFiling filed;
        const std::vector gear{ HungProp{ { kHit, 70, 5 }, 0x8000, 7 }, HungProp{ { kHit, 10, 3 }, 0x8001, 7 } };
        d2d::rules::file_hooks(gear, filed);
        assert((d2d::rules::item_hooks(gear, hit, filed) == std::vector<ItemHook>{ { kHit, 10, 3 }, { kHit, 70, 5 } }));
        d2d::rules::relink_hooks(gear, filed);
        assert((d2d::rules::item_hooks(gear, hit, filed) == std::vector<ItemHook>{ { kHit, 70, 5 }, { kHit, 10, 3 } }));
    }
    {   // FUN_0055f500 walks the inventory in its own order: item 7, first there but put on again since (a set piece's
        // requirements pass), is still relinked first, so item 8's key runs first after it.
        d2d::rules::HookFiling filed;
        const std::vector gear{ HungProp{ { kHit, 20, 5 }, 9, 7 }, HungProp{ { kHit, 30, 3 }, 2, 8 } };
        d2d::rules::file_hooks(gear, filed);
        d2d::rules::relink_hooks(gear, filed);
        assert((d2d::rules::item_hooks(gear, hit, filed) == std::vector<ItemHook>{ { kHit, 30, 3 }, { kHit, 20, 5 } }));
    }
    std::printf("item_hooks: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
