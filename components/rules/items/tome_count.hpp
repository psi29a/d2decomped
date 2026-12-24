// SPDX-License-Identifier: GPL-3.0-or-later
// The count a scroll or tome skill has (Identify, Town Portal): game.exe
// keeps it on the player's skill entry (+0x30, FUN_006450f0 /
// FUN_00645120) and changes it as items move (ItemMode.cpp), not by
// counting the items each time. docs/research/re/items-mode-early.md and
// items-mode-late.md have the trace; tests/test_tome_count.cpp the cases.
#pragma once

#include "rules.hpp"

#include <d2s_items.hpp>

#include <optional>
#include <utility>
#include <vector>

namespace d2d::rules {

// A player's scroll and tome skill entries: Skills.txt id and count.
// An id that isn't listed has no entry.
struct TomeCounts {
    std::vector<std::pair<int, int>> entries;
    [[nodiscard]] int count(int skill) const;
    [[nodiscard]] bool has(int skill) const;
    void set(int skill, int count);
    friend bool operator==(const TomeCounts&, const TomeCounts&) = default;
};

// A count that was set: what S->C 0x22 tells the client (its byte is
// the count's low 8 bits). At 0 a hand whose skill this is may go back
// to Attack (FUN_005701b0(player, hand, 0, -1)): `clear_left`,
// `clear_right` say which hands are asked.
struct TomeChange {
    int skill = -1, count = 0;
    bool clear_left = false, clear_right = false;
    friend bool operator==(const TomeChange&, const TomeChange&) = default;
};

// The skill a scroll or tome feeds (FUN_0055bff0), -1 none.
[[nodiscard]] int tome_skill(const Tables& tables, const d2d::d2s::Item& item);

// An item into (`add`) or out of the player's count (FUN_0055c110).
[[nodiscard]] std::optional<TomeChange> tome_update(const Tables& tables, TomeCounts& counts, const d2d::d2s::Item& item, bool add);

// `delta` onto the item's skill count, no floor (FUN_0055c070).
[[nodiscard]] std::optional<TomeChange> tome_delta(const Tables& tables, TomeCounts& counts, const d2d::d2s::Item& item, int delta);

// `amount` more in a tome, its count too (FUN_0055f6e0).
[[nodiscard]] std::optional<TomeChange> tome_fill(const Tables& tables, TomeCounts& counts, d2d::d2s::Item& tome, int amount);

// The item's skill count to 0 (FUN_0055f9c0).
[[nodiscard]] std::optional<TomeChange> tome_zero(const Tables& tables, TomeCounts& counts, const d2d::d2s::Item& item);

// One read of a scroll or a tome's charge: its skill's count one down
// (FUN_0055e0d0, FUN_0055e170's scroll branch). Only the right hand is
// cleared at 0.
[[nodiscard]] std::optional<TomeChange> tome_used(TomeCounts& counts, int skill);

// One sold from the grid (FUN_00579510 -> FUN_00576e40): a tome's charges or a scroll off its skill's count. Only the
// right hand is cleared at 0.
[[nodiscard]] std::optional<TomeChange> tome_sold(const Tables& tables, TomeCounts& counts, const d2d::d2s::Item& item);

// The counts worked out again from the items (FUN_0055fa40).
[[nodiscard]] std::vector<TomeChange> tome_rebuild(const Tables& tables, TomeCounts& counts, const std::vector<d2d::d2s::Item>& items);

// The counts a character comes into the game with (PlrSave.cpp's
// FUN_00531040): every scroll and book skill at 0, then each item it
// carries but the stash's and the cursor's.
[[nodiscard]] TomeCounts tome_load(const Tables& tables, const std::vector<d2d::d2s::Item>& items);

// Two items' magic prefixes, suffixes and automagic affix all the same
// (FUN_0055f5d0).
[[nodiscard]] bool same_affixes(const d2d::d2s::Item& one, const d2d::d2s::Item& other);

}  // namespace d2d::rules
