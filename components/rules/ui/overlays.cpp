// SPDX-License-Identifier: GPL-3.0-or-later
// The bodies of overlays.hpp's functions; their notes are in the header.
#include "overlays.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <utility>
#include <vector>

namespace d2d::rules {

void add_one_shot(OneShots& list, int row, std::uint32_t start) {
    if (row < 0) return;
    if (row < 0x8c || (row > 0x8e && row != 0x9e))
        if (const auto found = std::ranges::find(list, row, &OneShot::row); found != list.end()) list.erase(found);
    list.insert(list.begin(), OneShot{ row, start });
}

bool cast_overlay_starts(int row, const OneShots& shown, std::uint32_t now_ms, int rate, int frames) {
    return row > 0 && std::ranges::none_of(shown, [&](const OneShot& shot) { return shot.row == row && overlay_frame(now_ms - shot.start, rate, frames, true) >= 0; });
}

void aura_overlay_made(std::vector<AuraOverlay>& list, AuraOverlay made) {
    made.shown = true; made.count = 0;
    for (const auto& other : list) {
        if (other.state == made.state) { made.shown = other.shown; made.count = other.count; break; }
        if (other.shown) { made.shown = false; break; }
    }
    list.insert(list.begin(), made);
}

void aura_overlays_rotate(std::span<AuraOverlay> list, int from) {
    int next = 0, low = 0;
    for (auto& overlay : list) {
        if (overlay.state == from) { overlay.shown = false; overlay.count = -1; }
        if ((next == 0 || overlay.state < next) && overlay.state > from) next = overlay.state;
        if (low == 0 || overlay.state < low) low = overlay.state;
    }
    if (next == 0) next = low;
    for (auto& overlay : list) if (overlay.state == next) { overlay.shown = true; overlay.count = 0; }
}

// FUN_004d9920: an aura state on a unit that has another one (FUN_0063a250, asked with this one off)
// makes no cast node; else castoverlay (+0xa) is kind 4, or 9, carrying overlay1 / 2 (+2 / +4), which
// FUN_00470c30 makes as the cast first wraps. tools/emu/plrskills.py runs both.
// A nooverlays state (States +0x14 bit 3: bone and cyclone armor, maul, feralrage) makes none of these; the armors'
// setfuncs add their own (rules::ArmorOverlays).
int state_cast_row(const std::array<int, 5>& rows, bool aura, bool other_aura) {
    return aura && other_aura ? -1 : rows[4];
}

// FUN_004d9480: the runs are Overlay.txt rows overlay1..overlay2 and overlay3..overlay4. `max` and `count` are
// both held to the first run's length (the second's is not read for that); each run with a first row from 0 up to
// its last shows the row at (count - 1) x its length / max, truncated toward zero, and takes the others off. An
// index outside the run (count 0) shows none; max under 1 does nothing. tools/emu/state_charge_overlays_sync.py.
std::array<int, 2> stacked_overlay_rows(const std::array<int, 5>& rows, int count, int max) {
    std::array<int, 2> shown{ -1, -1 };
    const int length = rows[1] - rows[0] + 1;
    max = std::min(max, length);
    count = std::min(count, length);
    if (max <= 0) return shown;
    for (std::size_t run = 0; run < shown.size(); ++run) {
        const int first = rows[run * 2], last = rows[run * 2 + 1];
        if (first < 0 || first > last) continue;
        const int span = last - first + 1, index = (count - 1) * span / max;
        if (index >= 0 && index < span) shown[run] = first + index;
    }
    return shown;
}

// 0x4d8c79..0x4d8ca2 (and 0x4d8f22..): 3, one less under (max / 3) x 2, one less again under max / 3, the third
// a signed division toward zero.
int armor_tier(int pool, int max) {
    const int third = max / 3;
    int tier = pool >= third ? 3 : 2;
    if (pool < third * 2) --tier;
    return tier;
}

// Bone Armor (FUN_004d8b90): a higher tier clears its overlays (FUN_004d8a60: castoverlay, overlay1 and
// overlay2 three times each, overlay3 and overlay4 once), adds overlay3 (kind 7) at tier 3, overlay4 (kind 7)
// at tier 2 or more, then castoverlay as a kind 4 turning into overlay1 and overlay2 (all three set); a lower
// one takes off one overlay1 and one overlay2 a tier lost; an equal one nothing. Cyclone Armor (FUN_004d8e60,
// overlay1..3 each with the row after it): a higher tier clears them (FUN_004d8d90, each pair once) and adds
// overlay3's pair at tier 3, overlay2's at 2 or more, overlay1's always, kind 3; an equal or lower one takes
// overlay3's pair off under tier 3, overlay2's under tier 2, each row tested against 0, not -1 (0x4d9028:
// a missing one takes row 0, its "+ 1"), and overlay1's when its row is at most 1 (0x4d906e reads the row, not
// the tier), which no Overlay.txt row it names is. FUN_004d8660 skips row -1.
std::vector<ArmorCall> armor_calls(bool bone, const std::array<int, 5>& rows, int pool, int max, int old_tier) {
    std::vector<ArmorCall> calls;
    calls.reserve(16);                                   // at most 15 (Bone Armor's raise); MinGW's -O3 warns on the growth otherwise
    const int tier = armor_tier(pool, max);
    calls.push_back({ ArmorCall::Kind::kTier, 0, tier });
    const auto remove = [&](int row) { if (row != -1) calls.push_back({ ArmorCall::Kind::kRemove, 0, row }); };
    const auto add = [&](int kind, int row, int first = 0, int second = 0) { calls.push_back({ ArmorCall::Kind::kAdd, kind, row, first, second }); };
    if (bone) {
        const auto [front, back, null1, null2, cast] = rows;
        if (tier > old_tier) {
            for (const int row : { cast, cast, cast, front, front, front, back, back, back, null1, null2 }) remove(row);
            if (null1 != -1 && tier >= 3) add(7, null1);
            if (null2 != -1 && tier >= 2) add(7, null2);
            if (cast != -1 && front != -1 && back != -1) add(4, cast, front, back);
        } else if (tier < old_tier) {
            for (int lost = old_tier - tier; lost > 0; --lost) { remove(front); remove(back); }
        }
        return calls;
    }
    const auto [one, two, three, unused4, unused5] = rows;
    (void)unused4; (void)unused5;
    const auto pair = [&](int row) { remove(row); remove(row + 1); };
    if (tier > old_tier) {
        for (const int row : { one, two, three }) if (row != -1) pair(row);
        for (const auto& [row, need] : { std::pair{ three, 3 }, std::pair{ two, 2 }, std::pair{ one, 1 } })
            if (row != -1 && tier >= need) { add(3, row); add(3, row + 1); }
        return calls;
    }
    if (three != 0 && tier <= 2) pair(three);
    if (two != 0 && tier <= 1) pair(two);
    if (one != 0 && one <= 1) pair(one);
    return calls;
}

// FUN_004d8660 -> FUN_0046f0c0 for each row of the 1ofN (FUN_00664740): the first node of the row from the head,
// or a kind 4 / 9 naming it at +8 / +0xc. So a tier lost while a cast's kind 4 is up takes the cast for the
// front and an older layer's back (tools/emu/armor_overlays.py `remove` runs it).
void remove_overlay(std::vector<OverlayNode>& nodes, int row, int one_of_n) {
    if (row == -1) return;
    for (int offset = 0; offset < one_of_n; ++offset) {
        const int want = row + offset;
        const auto found = std::ranges::find_if(nodes, [&](const OverlayNode& node) {
            return node.row == want || ((node.kind == 4 || node.kind == 9) && (node.p5 == want || node.p6 == want));
        });
        if (found != nodes.end()) nodes.erase(found);
    }
}

// The calls on the unit's list: a removal by FUN_004d8660 takes 1ofN rows from it (FUN_00664740, row +0x4c),
// an add goes at the head (FUN_00470390: counter 0, no random start for these).
void ArmorOverlays::stage(bool bone, const std::array<int, 5>& rows, int pool, int max, const OverlayTimings& timing) {
    for (const auto& call : armor_calls(bone, rows, pool, max, tier)) {
        if (call.what == ArmorCall::Kind::kTier) tier = call.row;
        else if (call.what == ArmorCall::Kind::kRemove)
            remove_overlay(nodes, call.row, timing(call.row).one_of_n);
        else nodes.insert(nodes.begin(), { call.kind, call.row, call.kind == 4 ? call.p5 : -1, call.kind == 4 ? call.p6 : -1, 0 });
    }
}

// FUN_00470c30 on kinds 3 / 4 / 7: each node once a tick, from the head again after each (so one added in the
// pass is ticked in it); its counter + AnimRate x 16, and at Frames x 256 kind 3 loops (0x470e2a), kind 4 goes
// for kind 3 overlays of its +8 then its +0xc (0x470d7a), kind 7 for a kind 4 of row 0x8c with 0x8d / 0x8e
// (0x470e4e: Bone Armor's rows, whatever the node's).
void ArmorOverlays::tick(const OverlayTimings& timing) {
    std::vector<bool> ticked(nodes.size(), false);
    while (true) {
        const auto first = std::ranges::find(ticked, false);
        if (first == ticked.end()) return;
        const auto index = std::size_t(first - ticked.begin());
        ticked[index] = true;
        auto& node = nodes[index];
        const auto row = timing(node.row);
        node.counter += row.rate << 4;
        if (node.counter < row.frames * 256) continue;
        if (node.kind == 3 || (node.kind != 4 && node.kind != 7)) { node.counter -= row.frames * 256; continue; }
        const OverlayNode was = node;
        nodes.erase(nodes.begin() + std::ptrdiff_t(index));
        ticked.erase(ticked.begin() + std::ptrdiff_t(index));
        const auto put = [&](OverlayNode made) { nodes.insert(nodes.begin(), made); ticked.insert(ticked.begin(), false); };
        if (was.kind == 4) {
            if (was.p5 != -1) put({ 3, was.p5 });
            if (was.p6 != -1) put({ 3, was.p6 });
        } else {
            put({ 4, 0x8c, 0x8d, 0x8e });
        }
    }
}

}
