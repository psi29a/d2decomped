// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The hands' ammunition alerts (FUN_00497e00, FUN_00497c50) against stock
// 1.14d's own, run by tools/emu/ammo_alerts.py: 2000 cases of two hands, the
// player's stacks, automap and hostility, each icon's frame and spot. Then
// ammo_hand's and ammo_stacks' facts from hand-made tables. No game data
// needed. With a file argument (ammo_alerts.py's `gen` cases or `game`
// output) it prints each case line with d2d's draws instead, to diff.
#include <ammo_alert.hpp>
#include <case_input.hpp>
#include <d2s_items.hpp>
#include <rules.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <fstream>
#include <istream>
#include <iterator>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace {

using d2d::rules::AmmoHand;
using d2d::rules::AmmoStack;

struct HandRow {
    int item, shoots, fits, warning, quality, quantity, code;
};
struct StackRow {
    int page, quantity, code;
};

// The quality test is ammo_hand's; the oracle rows carry the quality itself.
AmmoHand hand_of(const HandRow& row) {
    return { row.item != 0, row.shoots != 0, row.fits != 0, row.warning, row.quantity, row.quality >= 4 && row.quality <= 9, std::to_string(row.code) };
}

AmmoStack stack_of(const StackRow& row) { return { row.page, row.quantity, std::to_string(row.code) }; }

// The most stacks a case carries (ammo_alerts.py's gen; Case::stacks).
constexpr int kMaxStacks = 12;

// One field of a case line, in [low, high]; anything else throws.
int field(std::istringstream& fields, int low, int high, const std::string& line) {
    int value = 0;
    if (!d2d::test::read_in(fields, value, low, high)) throw std::invalid_argument("a malformed case line: " + line);
    return value;
}

// One case line (a `gen` or `game` line, game.exe's draws cut off) with
// d2d's draws after a bar. A missing, extra or out-of-range field throws.
std::string draws_of(std::string line) {
    if (const auto bar = line.find('|'); bar != std::string::npos) line.resize(bar);
    while (!line.empty() && (line.back() == ' ' || line.back() == '\r')) line.pop_back();
    // stat 0x46 is a full int: the oracle's totals wrap past it.
    constexpr int kLow = std::numeric_limits<int>::min(), kHigh = std::numeric_limits<int>::max();
    std::istringstream fields(line);
    const int width = field(fields, 0, 0xffff, line);
    const int automap = field(fields, 0, 1, line);
    const int hostile = field(fields, 0, 1, line);
    std::array<AmmoHand, 2> hands{};
    for (auto& hand : hands) {
        HandRow row{};
        row.item = field(fields, 0, 1, line);
        row.shoots = field(fields, 0, 1, line);
        row.fits = field(fields, 0, 1, line);
        row.warning = field(fields, 0, 0xff, line);
        row.quality = field(fields, 0, 0xff, line);
        row.quantity = field(fields, kLow, kHigh, line);
        row.code = field(fields, kLow, kHigh, line);
        hand = hand_of(row);
    }
    const int count = field(fields, 0, kMaxStacks, line);
    std::vector<AmmoStack> stacks;
    for (int index = 0; index < count; ++index) {
        StackRow row{};
        row.page = field(fields, 0, 0xff, line);
        row.quantity = field(fields, kLow, kHigh, line);
        row.code = field(fields, kLow, kHigh, line);
        stacks.push_back(stack_of(row));
    }
    if (!(fields >> std::ws).eof()) throw std::invalid_argument("a malformed case line: " + line);
    const auto icons = d2d::rules::ammo_icons(hands, stacks, width, automap != 0, hostile != 0);
    std::string out = line + " | " + std::to_string(icons.size());
    for (const auto& icon : icons)
        out += " " + std::to_string(icon.frame) + " " + std::to_string(icon.x) + " " + std::to_string(icon.bottom);
    return out;
}

int diff_file(const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't open ") + path);
    std::string line;
    while (std::getline(input, line))
        if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", draws_of(line).c_str());
    if (input.bad()) throw std::runtime_error(std::string("can't read ") + path);
    return 0;
}

// Quantities of INT_MIN, read whole, and game.exe's draws for them
// (ammo_alerts.py game): the hand alone is 0x80000000, over every limit;
// with stacks the unsigned total wraps to 0 and 5, frame 2.
void check_int_min() {
    const char* const lines[] = {
        "800 0 0 1 0 0 1 2 -2147483648 1 0 0 0 0 0 0 0 0 | 0",
        "800 0 0 1 0 0 1 2 -2147483648 1 0 0 0 0 0 0 0 1 0 -2147483648 1 | 1 2 745 155",
        "800 0 0 1 0 0 1 2 5 1 0 0 0 0 0 0 0 2 0 -2147483648 1 0 -2147483648 1 | 1 2 745 155",
    };
    for (const std::string line : lines) {
        const bool same = draws_of(line) == line;
        if (!same) std::fprintf(stderr, "FAIL: %s\n  d2d: %s\n", line.c_str(), draws_of(line).c_str());
        assert(same);
    }
}

struct Case {
    int width, automap, hostile;
    std::array<HandRow, 2> hands;
    int stack_count;
    std::array<StackRow, 12> stacks;
    int count;
    std::array<std::array<int, 3>, 3> icons;
};

const Case kCases[] = {
#include "ammo_alerts_cases.inc"
};

void check_oracle() {
    for (std::size_t index = 0; index < std::size(kCases); ++index) {
        const auto& row = kCases[index];
        const std::array<AmmoHand, 2> hands{ hand_of(row.hands[0]), hand_of(row.hands[1]) };
        std::vector<AmmoStack> stacks;
        for (int stack = 0; stack < row.stack_count; ++stack) stacks.push_back(stack_of(row.stacks[std::size_t(stack)]));
        const auto icons = d2d::rules::ammo_icons(hands, stacks, row.width, row.automap != 0, row.hostile != 0);
        bool same = int(icons.size()) == row.count;
        for (std::size_t icon = 0; same && icon < icons.size(); ++icon)
            same = icons[icon].frame == row.icons[icon][0] && icons[icon].x == row.icons[icon][1] && icons[icon].bottom == row.icons[icon][2];
        if (!same) std::fprintf(stderr, "FAIL: case %zu: d2d draws %zu icons, game.exe %d\n", index, icons.size(), row.count);
        assert(same);
    }
}

// A short bow and its arrows off the tables: the quiver fits by its type
// (type2 too), a javelin doesn't; a low quiver counts the pack's, a magic
// one only itself.
void check_items() {
    d2d::rules::Tables tables;
    tables.types["bow"].shoots = "bowq";
    tables.types["bowq"].quiver = "bow";
    tables.types["jave"] = {};
    tables.item_info["sbw"].type = "bow";
    tables.item_info["aqv"].type = "bowq";
    tables.item_info["jav"].type = "jave";
    tables.item_base["sbw"] = {};
    tables.item_base["aqv"].qnt_warning = 1;
    tables.item_base["jav"].qnt_warning = 2;

    d2d::d2s::Item bow, arrows, spare, javelins;
    bow.code = "sbw";
    arrows.code = spare.code = "aqv";
    javelins.code = "jav";
    bow.location = arrows.location = d2d::d2s::item_location::kEquipped;
    spare.location = d2d::d2s::item_location::kStored;
    spare.panel = d2d::d2s::item_panel::kInventory;
    arrows.quantity = 20;
    spare.quantity = 40;

    assert(!d2d::rules::ammo_hand(tables, nullptr, &bow).item);
    const auto bow_hand = d2d::rules::ammo_hand(tables, &bow, &arrows);
    assert(bow_hand.item && bow_hand.shoots && bow_hand.fits && bow_hand.warning == 0 && bow_hand.quantity == 0);
    assert(!d2d::rules::ammo_hand(tables, &bow, &javelins).fits);
    assert(!d2d::rules::ammo_hand(tables, &bow, nullptr).fits);
    tables.item_base["jav"].type2 = "bowq";
    assert(d2d::rules::ammo_hand(tables, &bow, &javelins).fits);

    auto quiver = d2d::rules::ammo_hand(tables, &arrows, &bow);
    assert(quiver.item && !quiver.shoots && quiver.warning == 1 && quiver.quantity == 20 && !quiver.magic);
    // A lone quiver: no mismatch icon, as game.exe asks only an item that
    // shoots (FUN_0062e6f0 at 0x497e3a, 0x497e5d); 20 arrows: frame 1 alone.
    const auto lone = d2d::rules::ammo_icons({ quiver, d2d::rules::ammo_hand(tables, nullptr, &arrows) }, {}, 800, false, false);
    assert(lone.size() == 1 && lone[0].frame == 1);
    const std::vector<d2d::d2s::Item> items{ bow, arrows, std::move(spare) };
    const auto stacks = d2d::rules::ammo_stacks(items);
    assert(stacks.size() == 3 && stacks[0].page == 0xff && stacks[1].page == 0xff && stacks[2].page == 0 && stacks[2].quantity == 40);
    assert(d2d::rules::ammo_icons({ bow_hand, quiver }, stacks, 800, false, false).empty());        // 60 left
    arrows.quality = decltype(arrows.quality)(4);
    quiver = d2d::rules::ammo_hand(tables, &arrows, &bow);
    assert(quiver.magic);
    const auto low = d2d::rules::ammo_icons({ bow_hand, std::move(quiver) }, stacks, 800, false, false);       // 20
    assert(low.size() == 1 && low[0].frame == 1 && low[0].x == 745 && low[0].bottom == 0x9b);
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1) return diff_file(argv[1]);
    check_oracle();
    check_int_min();
    check_items();
    std::printf("OK: %zu alert cases as game.exe's, ammo_hand and ammo_stacks\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ammo_alerts: %s\n", error.what());
    return 1;
}
