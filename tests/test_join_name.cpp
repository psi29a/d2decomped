// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// A TCP joiner's name of 2..15 bytes (the lengths FUN_0053eff0 lets through) against game.exe's character check,
// FUN_0052c5b0 with EDI 0x10 (join_name_cases.inc, tools/emu/join_name.py): net::valid_join_name agrees on every one.
#include <join.hpp>

#include <cstdio>
#include <exception>
#include <string_view>

namespace {

struct NameCase { std::string_view name; int taken; };

constexpr NameCase kCases[] = {
#include "join_name_cases.inc"
};

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& [name, taken] : kCases) {
        const bool valid = d2d::net::valid_join_name(name);
        if (valid != (taken != 0)) {
            std::fprintf(stderr, "\"%.*s\": d2d %d, game.exe %d\n", int(name.size()), name.data(), int(valid), taken);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d join names as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_join_name: %s\n", error.what());
    return 1;
}
