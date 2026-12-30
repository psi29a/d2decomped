// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <functional>
#include <span>
#include <vector>

namespace d2d::rules {

// FUN_00470390 / FUN_00470c30: AnimRate * 16 in an 8.8 counter,
// advanced once per game tick. Kinds 3 / 8 loop without LoopWaitTime;
// kind 4 (a cast overlay) ends at the first wrap. Only kind 6 waits.
// -1 means the one-shot ended, or there are no drawable frames.
constexpr int overlay_frame(std::uint32_t elapsed_ms, int rate, int frames, bool once = false) {
    if (frames <= 0 || rate < 0) return -1;
    const auto ticks = std::uint64_t(elapsed_ms / 40u);
    auto frame = ticks * std::uint32_t(rate) / 16u;
    if (once && frame >= std::uint32_t(frames)) return -1;
    // The original subtracts only one length per tick. A faster-than-
    // one-loop rate can leave the counter past the drawable frame range.
    if (!once && std::uint32_t(rate) > std::uint64_t(frames) * 16u) {
        frame = ticks * (std::uint32_t(rate) - std::uint64_t(frames) * 16u) / 16u;
        return frame < std::uint32_t(frames) ? int(frame) : -1;
    }
    return int(frame % std::uint32_t(frames));
}

// How long one played once shows: till overlay_frame's first wrap.
constexpr std::uint32_t overlay_once_ms(int rate, int frames) {
    return rate <= 0 || frames <= 0 ? 0 : std::uint32_t((frames * 16 + rate - 1) / rate) * 40;
}

// The castoverlay a state plays as it comes on, its overlay1 / 2 waiting for its end (FUN_004d9920, a
// kind 4 node, 9 for an aura state); -1: none, they start at once. `rows`: overlay1..4, castoverlay.
int state_cast_row(const std::array<int, 5>& rows, bool aura, bool other_aura);

// Maul's and Feral Rage's overlays by their charges (States setfunc 16, FUN_004d9480): the front and
// back Overlay.txt row shown, -1 none. `rows`: overlay1..4, castoverlay; `count`: stat 169; `max`:
// the skill's calc2.
std::array<int, 2> stacked_overlay_rows(const std::array<int, 5>& rows, int count, int max);

// A unit's one-shot overlays (FUN_00470390 kind 2, played once), newest first as its list at
// unit +0x2c: a new one takes the one of its row off first (FUN_0046f0c0, the first found),
// but rows 0x8c..0x8e and 0x9e, which stack; other rows play together. {Overlay.txt row, start}.
struct OneShot {
    int row = -1;
    std::uint32_t start = 0;
    bool operator==(const OneShot&) const = default;
};
using OneShots = std::vector<OneShot>;

// What a hit with a second layer flashes on the unit it knocks into a get-hit, back or down (FUN_00480d20: both halves of its
// hit class set; tools/emu/unitmode_hit_overlay.py): an Overlay.txt row, 0 none.
constexpr int hit_overlay(int hit_class) {
    if ((hit_class & 0xf) == 0) return 0;
    switch (hit_class & 0xf0) {
        case 0x10: return 0x36;
        case 0x20: return 0x51;
        case 0x30: return 0x24;
        case 0x40: return 0x01;
        case 0x70: return 0x93;
        case 0x80: return 0x15;
        case 0x90: return 0x71;
        default: return 0;
    }
}
void add_one_shot(OneShots& list, int row, std::uint32_t start);

// A skill start's cast overlay (FUN_004c6140): its castoverlay, or its ItemCastOverlay when cast
// from an item and that is set (row > 0); played (FUN_00470390 kind 2, once) when the row is in
// the table (0 < row) and the caster has no overlay of that row playing (FUN_0046e100). `shown`
// is the caster's one-shots, `now_ms` the time, `rate` / `frames` that row's.
constexpr int cast_overlay_row(int cast_row, int item_row, bool from_item) {
    const int row = from_item && item_row > 0 ? item_row : cast_row;
    return row > 0 ? row : -1;
}
bool cast_overlay_starts(int row, const OneShots& shown, std::uint32_t now_ms, int rate, int frames);

// A unit's kind-8 overlays: a state in the `aura` list (States.txt bit 1,
// data tables +0xd0) makes its overlay1 / overlay2 so (FUN_004d9920), one
// state's shown at a time. In the unit's list order, newest first
// (FUN_00470390 puts a new one at the head, +0x2c). `count` is +8, `shown`
// +0x3c. The algorithm is tools/emu/engine_overlay_frames.py's model,
// checked there against game.exe.
struct AuraOverlay { int state = 0, row = 0; bool shown = false; int count = 0; };
// FUN_0046def0, a new one at the head: the first other with its state lends
// it its shown and count; else, past one of another state that's shown, it
// starts hidden; else shown from 0.
void aura_overlay_made(std::vector<AuraOverlay>& list, AuraOverlay made);
// FUN_0046df40 from state `from`: its overlays hidden (count -1), then those
// of the next higher state shown from 0, or the lowest's when none is higher
// (0 counts as none). The unit's state off / on around it changes nothing here.
void aura_overlays_rotate(std::span<AuraOverlay> list, int from);
// One client tick of them (FUN_00470c30 case 8, in list order): one whose
// state is off is removed (FUN_0046e040, which rotates from its state); a
// shown one counts to 50, then rotates.
template <class Active> void aura_overlays_tick(std::vector<AuraOverlay>& list, Active&& active) {
    for (std::size_t index = 0; index < list.size();) {
        if (!active(list[index].state)) {
            const int from = list[index].state;
            list.erase(list.begin() + std::ptrdiff_t(index));
            aura_overlays_rotate(list, from);
            continue;
        }
        if (list[index].shown) {
            if (list[index].count < 50) ++list[index].count;
            else aura_overlays_rotate(list, list[index].state);
        }
        ++index;
    }
}

// Bone Armor's and Cyclone Armor's layers: their States setfunc (6: FUN_004d8b90, 8: FUN_004d8e60) runs
// as the pool (stat 0x84) changes, a tier 1..3 of it against its max (0x85) kept as stat 0x163, and
// adds or removes overlays by it; FUN_00470c30 then ticks them (kinds 3 loop, 4 a cast that turns into its
// two rows, 7 a delay that adds Bone Armor's cast again). tools/emu/armor_overlays.py runs both.
int armor_tier(int pool, int max);
// A set function's calls in order, as the oracle records them: the tier written, a row removed (the
// unit's first overlay of it, FUN_004d8660 / FUN_0046f0c0), an overlay added (FUN_00470390).
struct ArmorCall {
    enum class Kind : std::uint8_t { kTier, kRemove, kAdd } what = Kind::kTier;
    int kind = 0, row = -1, p5 = -1, p6 = -1;   // kTier: row is the tier
    bool operator==(const ArmorCall&) const = default;
};
// `rows`: the state's overlay1..4 and castoverlay as Overlay.txt rows (-1 none); `old_tier` its 0x163.
std::vector<ArmorCall> armor_calls(bool bone, const std::array<int, 5>& rows, int pool, int max, int old_tier);
// A unit's overlay nodes of these kinds, newest first (its list at +0x2c): counter in 256ths of a frame.
struct OverlayNode { int kind = 0, row = -1, p5 = -1, p6 = -1, counter = 0; };
struct OverlayTiming { int frames = 1, rate = 16, one_of_n = 1; };   // Overlay.txt Frames, AnimRate, 1ofN
using OverlayTimings = std::function<OverlayTiming(int row)>;
// A removal (FUN_004d8660): for each of `one_of_n` rows from `row` on, the first node from the head of that row, or
// a kind 4 / 9 naming it; row -1 none. Newest first in `nodes`.
void remove_overlay(std::vector<OverlayNode>& nodes, int row, int one_of_n);
struct ArmorOverlays {
    int tier = 0;                           // stat 0x163 (0 on a new state list)
    std::vector<OverlayNode> nodes;
    // The set function on a pool change, then one client tick.
    void stage(bool bone, const std::array<int, 5>& rows, int pool, int max, const OverlayTimings& timing);
    void tick(const OverlayTimings& timing);
};

// A quest balloon begins when its alert appears, independent of the NPC's
// current animation and the other NPCs' balloons.
struct OverlayClock {
    std::uint32_t start = 0;
    bool active = false;

    void set(bool shown, std::uint32_t now) {
        if (shown && !active) start = now;
        active = shown;
    }
};

}  // namespace d2d::rules
