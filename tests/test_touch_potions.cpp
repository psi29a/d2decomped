// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// Bounded touch HUD potion aggregation (apps/d2d/input/touch/potions.hpp).
#include "input/touch/potions.hpp"

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <span>

using d2d::client::touch::PotionEntry;
using d2d::client::touch::PotionPlace;
using d2d::client::touch::summarize_touch_potions;

int main() try {
    {
        const std::array entries{
            PotionEntry{ "hp1", PotionPlace::Belt, 0 },
            PotionEntry{ "hp5", PotionPlace::Belt, 4 }, // deep stock doesn't change the consumable at slot 0
            PotionEntry{ "mp3", PotionPlace::Belt, 1 },
            PotionEntry{ "mp5", PotionPlace::Belt, 5 },
            PotionEntry{ "hp4", PotionPlace::Inventory, 0 },
            PotionEntry{ "rvl", PotionPlace::Belt, 2 },
            PotionEntry{ "rvs", PotionPlace::Belt, 3 },
        };
        const auto summary = summarize_touch_potions(entries);
        assert(summary.healing == 2 && summary.mana == 2);
        assert(summary.strongest_healing_slot == 0 && summary.strongest_mana_slot == 1);
        assert(summary.rejuvenation == 2 && summary.strongest_rejuvenation_slot == 2);   // the full one
    }
    {
        const std::array entries{
            PotionEntry{ "hp4", PotionPlace::Belt, 2 },
            PotionEntry{ "mp4", PotionPlace::Belt, 1 },
            PotionEntry{ "hp5", PotionPlace::Belt, 6 }, // deeper row is stock, not currently consumed
            PotionEntry{ "mp5", PotionPlace::Belt, 5 }, // below mp4; cannot be consumed first
            PotionEntry{ "hp5", PotionPlace::Inventory, 0 },
        };
        const auto summary = summarize_touch_potions(entries);
        assert(summary.healing == 2 && summary.mana == 2);
        assert(summary.strongest_healing_slot == 2 && summary.strongest_mana_slot == 1);
    }
    {
        const std::array entries{
            PotionEntry{ "hp5", PotionPlace::Inventory, 0 },
            PotionEntry{ "rvl", PotionPlace::Belt, 0 },
            PotionEntry{ "rvs", PotionPlace::Belt, 4 },
            PotionEntry{ "hp1", PotionPlace::Belt, 16 }, // invalid box
        };
        const auto summary = summarize_touch_potions(entries);
        assert(summary.healing == 0 && summary.mana == 0 && !summary.strongest_healing_slot && !summary.strongest_mana_slot);
    }
    {
        const std::array entries{
            PotionEntry{ "hp5", PotionPlace::Belt, 3 },
            PotionEntry{ "hp2", PotionPlace::Belt, 0 },
            PotionEntry{ "hp5", PotionPlace::Belt, 2 },
            PotionEntry{ "mp4", PotionPlace::Belt, 1 },
        };
        const auto summary = summarize_touch_potions(entries);
        assert(summary.healing == 3 && summary.mana == 1);
        assert(summary.strongest_healing_slot == 2 && summary.strongest_mana_slot == 1);
    }
    {
        const std::array<PotionEntry, 0> entries{};
        const auto summary = summarize_touch_potions(entries);
        assert(summary.healing == 0 && summary.mana == 0 && !summary.strongest_healing_slot && !summary.strongest_mana_slot);
    }
    {
        const std::array entries{
            PotionEntry{ "rvl", PotionPlace::Belt, 0 }, // non-healing first match blocks hp5 in the same box
            PotionEntry{ "hp5", PotionPlace::Belt, 0 },
            PotionEntry{ "mp3", PotionPlace::Belt, 1 },
            PotionEntry{ "hp4", PotionPlace::Belt, 4 }, // deeper row does not occupy slot 0's drinkable box
        };
        const auto summary = summarize_touch_potions(entries);
        assert(summary.healing == 1 && summary.mana == 1);
        assert(!summary.strongest_healing_slot && summary.strongest_mana_slot == 1);
    }
    {   // After a drink the same potion comes from the bag, else the largest of its kind, once the drunk one is gone.
        d2d::client::touch::BeltRefill refill;
        const std::array before{ PotionEntry{ "hp4", PotionPlace::Belt, 0, 10 }, PotionEntry{ "hp2", PotionPlace::Inventory, 0, 11 },
                                 PotionEntry{ "hp5", PotionPlace::Inventory, 1, 12 }, PotionEntry{ "mp5", PotionPlace::Inventory, 2, 13 } };
        const std::span<const PotionEntry> after = std::span(before).subspan(1);
        int next = refill.next(before, 0);
        assert(next == -1);
        refill.drunk(before, 0, 1000);
        next = refill.next(before, 1100);
        assert(next == -1);                               // still on its way
        next = refill.next(after, 1200);
        assert(next == 12);
        next = refill.next(after, 1300);
        assert(next == -1);
        const std::array same{ PotionEntry{ "hp5", PotionPlace::Inventory, 1, 12 }, PotionEntry{ "hp4", PotionPlace::Inventory, 0, 14 } };
        refill.drunk(before, 0, 1000);
        next = refill.next(same, 1200);
        assert(next == 14);
        refill.drunk(before, 0, 1000);
        next = refill.next(after, 4000);
        assert(next == -1);                               // too late: something else took it
        refill.drunk(before, 0, 1000);
        next = refill.next(std::span(before).last(1), 1200);
        assert(next == -1);                               // no healing left
    }
    assert(d2d::client::touch::cures("yps", true, false) && !d2d::client::touch::cures("yps", false, true) && d2d::client::touch::cures("wms", false, true));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_touch_potions: %s\n", error.what());
    return 1;
}
