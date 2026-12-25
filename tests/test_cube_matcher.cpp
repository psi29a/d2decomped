// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Match the stock Cube input walk and its mod output's source item.
#include <cube.hpp>
#include <d2s_items.hpp>
#include <rules.hpp>

#include <array>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <vector>

namespace {

struct Input { int selector, qty; };
struct Item { int selector, quantity; };
struct Case {
    const char* name;
    Input slots[2];
    Item items[3];
    bool accepted;
    int source;
};

constexpr Case kCases[] = {
#include "cube_matcher_cases.inc"
};

constexpr const char* kCodes[] = { "aaa", "bbb", "ccc" };
constexpr const char* kType = "mix";
constexpr int kTypeSelector = 4;
constexpr int kFirstLevel = 10;

bool matches(const d2d::rules::Tables& tables, const Case& test) {
    using namespace d2d::rules;
    CubeRecipe recipe;
    recipe.outputs[0].flags = cube_out::kMod;
    for (std::size_t slot = 0; slot < std::size(test.slots); ++slot) {
        const auto& input = test.slots[slot];
        if (input.selector < 0) continue;
        auto& compiled = recipe.inputs[slot];
        compiled.qty = input.qty;
        if (input.selector == kTypeSelector) {
            compiled.flags = cube_in::kType;
            compiled.code = kType;
        } else {
            compiled.flags = cube_in::kItem;
            compiled.code = kCodes[std::size_t(input.selector)];
        }
    }

    std::array<d2d::d2s::Item, 3> inventory{};
    std::vector<const d2d::d2s::Item*> cube;
    for (std::size_t index = 0; index < inventory.size(); ++index) {
        const auto& input = test.items[index];
        if (input.selector < 0) break;
        auto& item = inventory[index];
        item.code = kCodes[std::size_t(input.selector)];
        item.quantity = input.quantity;
        item.ilvl = kFirstLevel + int(index);
        cube.push_back(&item);
    }
    const auto match = cube_match(tables, recipe, cube, 0, true);
    if (match.has_value() != test.accepted) {
        std::fprintf(stderr, "%s: stock accepted %d, D2D accepted %d\n", test.name, int(test.accepted), int(match.has_value()));
        return false;
    }
    if (!match) return true;
    const int level = test.source < 0 ? 0 : kFirstLevel + test.source;
    for (std::size_t index = 0; index < match->source.size(); ++index) {
        if (match->source[index] == test.source && match->ilvl[index] == level && match->base[index].empty()) continue;
        std::fprintf(stderr, "%s output %zu: stock source %d at level %d, D2D source %d at level %d\n",
                     test.name, index, test.source, level, match->source[index], match->ilvl[index]);
        return false;
    }
    return true;
}

}  // namespace

int main() try {
    d2d::rules::Tables tables;
    for (const char* code : kCodes) tables.item_base.try_emplace(code);
    tables.item_base["bbb"].stackable = true;
    tables.types[kType] = {};
    tables.item_info["aaa"].type = kType;
    tables.item_info["bbb"].type = kType;

    bool passed = true;
    for (const auto& test : kCases)
        if (!matches(tables, test)) passed = false;
    if (!passed) return 1;
    std::printf("OK: %zu Cube matcher cases match stock 1.14d\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cube_matcher: %s\n", error.what());
    return 1;
}
