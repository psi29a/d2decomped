// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The codes that start the Transmute flash, FUN_004c2970: game.exe's answer per row code
// (transmute_flash_item_cases.inc, tools/emu/item_client_place.py) against d2d's
// rules::transmute_flash_item. No game data.
#include <transmute_flash.hpp>

#include <cstdio>
#include <exception>
#include <iterator>
#include <string_view>

namespace {

struct Case { std::string_view code; bool flash; };

constexpr Case kCases[] = {
#include "transmute_flash_item_cases.inc"
};

}  // namespace

// Every frozen case; fails when d2d's answer differs.
int main() try {
    int bad = 0;
    for (const auto& row : kCases) {
        if (d2d::rules::transmute_flash_item(row.code) != row.flash) {
            std::fprintf(stderr, "%.*s: game.exe %d\n", int(row.code.size()), row.code.data(), int(row.flash));
            ++bad;
        }
    }
    std::printf("%zu codes, %d differ\n", std::size(kCases), bad);
    return bad == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
