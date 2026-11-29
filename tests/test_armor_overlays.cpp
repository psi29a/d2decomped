// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Bone Armor's and Cyclone Armor's staged overlays against game.exe's own run (tools/emu/armor_overlays.py writes
// the cases): the set functions FUN_004d8b90 / FUN_004d8e60 (rules::armor_calls: the tier from the pool against its
// max, the overlays removed and added) and the overlay tick FUN_00470c30 on kinds 3 / 4 / 7 (ArmorOverlays::tick).
#include <overlays.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::rules;

namespace {

// Overlay.txt's rows the oracle uses: frames, AnimRate (1ofN 1).
OverlayTiming timing(int row) {
    switch (row) {
        case 0x8c: return { 12, 16, 1 };
        case 0x8d: case 0x8e: return { 24, 16, 1 };
        case 0x8f: return { 2, 4, 1 };
        case 0x90: return { 2, 2, 1 };
        default: return { 11, 16, 1 };   // cyclonearmor1..3 front / back
    }
}

}  // namespace

int main() try {
    struct Stage { int bone; std::array<int, 5> rows; int pool, max, old_tier; std::array<int, 100> calls; };
    static const Stage stages[]{
#include "armor_overlays_cases.inc"
    };
    int differ = 0;
    for (const auto& sample : stages) {
        std::vector<ArmorCall> want;
        for (std::size_t k = 0; k + 4 < sample.calls.size() && sample.calls[k] >= 0; k += 5) {
            const auto* call = &sample.calls[k];
            if (call[0] == 0) want.push_back({ ArmorCall::Kind::kTier, 0, call[1] });
            else if (call[0] == 1) want.push_back({ ArmorCall::Kind::kRemove, 0, call[1] });
            else want.push_back({ ArmorCall::Kind::kAdd, call[1], call[2], call[3], call[4] });
        }
        if (armor_calls(sample.bone != 0, sample.rows, sample.pool, sample.max, sample.old_tier) != want && ++differ <= 5)
            std::printf("differ: %s pool %d max %d old tier %d\n", sample.bone ? "bone" : "cyclone", sample.pool, sample.max, sample.old_tier);
    }
    std::printf("%zu set-function cases, %d differ\n", sizeof(stages) / sizeof(stages[0]), differ);
    struct Tick { std::array<int, 15> start; int ticks; std::array<int, 24> after; };
    static const Tick ticks[]{
#include "armor_tick_cases.inc"
    };
    int tick_differ = 0;
    for (const auto& sample : ticks) {
        ArmorOverlays overlays;
        for (std::size_t k = 0; k < 15; k += 5)
            if (sample.start[k] != 0) overlays.nodes.push_back({ sample.start[k], sample.start[k + 1], sample.start[k + 2], sample.start[k + 3], sample.start[k + 4] });
        for (int tick = 0; tick < sample.ticks; ++tick) overlays.tick(timing);
        std::vector<std::array<int, 3>> want, got;
        for (std::size_t k = 0; k < 24 && sample.after[k] != 0; k += 3) want.push_back({ sample.after[k], sample.after[k + 1], sample.after[k + 2] });
        for (const auto& node : overlays.nodes) got.push_back({ node.kind, node.row, node.counter });
        if (got != want && ++tick_differ <= 5) std::printf("tick differ: %d ticks, %zu nodes from game.exe, %zu from d2d\n", sample.ticks, want.size(), got.size());
    }
    std::printf("%zu tick runs, %d differ\n", sizeof(ticks) / sizeof(ticks[0]), tick_differ);
    // A whole cast: tier 3 from a full pool, then the two delays each add a layer (cast, then front / back).
    ArmorOverlays bone;
    bone.stage(true, { 0x8d, 0x8e, 0x8f, 0x90, 0x8c }, 300, 300, timing);
    assert(bone.tier == 3 && bone.nodes.size() == 3);
    for (int tick = 0; tick < 60; ++tick) bone.tick(timing);
    int fronts = 0;
    for (const auto& node : bone.nodes) fronts += node.row == 0x8d;
    assert(fronts == 3);
    bone.stage(true, { 0x8d, 0x8e, 0x8f, 0x90, 0x8c }, 90, 300, timing);   // under a third: tier 1, two layers off
    fronts = 0;
    for (const auto& node : bone.nodes) fronts += node.row == 0x8d;
    assert(bone.tier == 1 && fronts == 1);
    std::puts("OK: a full Bone Armor shows three layers, one under a third of its pool");
    // The removal itself (FUN_004d8660 -> FUN_0046f0c0), game.exe's lists after it.
    struct Removal { std::array<int, 24> start; int row, one_of_n; std::array<int, 12> after; };
    static const Removal removals[]{
#include "armor_remove_cases.inc"
    };
    int remove_differ = 0;
    for (const auto& sample : removals) {
        std::vector<OverlayNode> nodes;
        for (std::size_t k = 0; k < 24; k += 4)
            if (sample.start[k] != 0) nodes.push_back({ sample.start[k], sample.start[k + 1], sample.start[k + 2], sample.start[k + 3], 0 });
        remove_overlay(nodes, sample.row, sample.one_of_n);
        std::vector<std::array<int, 2>> want, got;
        for (std::size_t k = 0; k < 12 && sample.after[k] != 0; k += 2) want.push_back({ sample.after[k], sample.after[k + 1] });
        for (const auto& node : nodes) got.push_back({ node.kind, node.row });
        if (got != want && ++remove_differ <= 5) std::printf("remove differ: row %#x, %zu nodes from game.exe, %zu from d2d\n", sample.row, want.size(), got.size());
    }
    std::printf("%zu removals, %d differ\n", sizeof(removals) / sizeof(removals[0]), remove_differ);
    // A hit mid-cast (300 / 300, 16 ticks in, then 150 / 300: tier 2): the front's removal takes the newest cast
    // (a kind 4 naming 0x8d) and the back's an older layer's back, as game.exe's walk does, so the list holds two
    // fronts and one back while a cast is still up to add a layer, not the tier's two of each.
    ArmorOverlays hit;
    hit.stage(true, { 0x8d, 0x8e, 0x8f, 0x90, 0x8c }, 300, 300, timing);
    for (int tick = 0; tick < 16; ++tick) hit.tick(timing);
    hit.stage(true, { 0x8d, 0x8e, 0x8f, 0x90, 0x8c }, 150, 300, timing);
    const auto count = [&](int kind, int row) { return std::ranges::count_if(hit.nodes, [&](const OverlayNode& node) { return node.kind == kind && node.row == row; }); };
    assert(hit.tier == 2 && count(3, 0x8d) == 1 && count(3, 0x8e) == 0 && count(4, 0x8c) == 1);
    for (int tick = 0; tick < 60; ++tick) hit.tick(timing);
    assert(count(3, 0x8d) == 2 && count(3, 0x8e) == 1 && count(4, 0x8c) == 0);
    std::puts("OK: game.exe's removals; a hit mid-cast leaves two fronts and one back, as its walk does");
    assert(differ == 0 && tick_differ == 0 && remove_differ == 0);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_armor_overlays: %s\n", error.what());
    return 1;
}
