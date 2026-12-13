// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A MonStats2 look list (HDv..S8v) as split_variants reads it, against
// stock 1.14d's FUN_00657010 run by tools/emu/component_list.py
// (component_list_cases.inc): quotes, empty entries, long codes, more than
// 12 codes. No game data needed.
#include <gamedata.hpp>

#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <vector>

namespace {

struct Case {
    const char* list;
    std::size_t count;
    const char* codes;
};

constexpr Case kCases[] = {
#include "component_list_cases.inc"
};

std::string joined(const std::vector<std::string>& parts) {
    std::string out;
    for (const auto& part : parts) {
        if (!out.empty()) out += ',';
        out += part;
    }
    return out;
}

}   // namespace

int main() try {
    int bad = 0;
    for (const auto& one : kCases) {
        const auto parts = d2d::game::split_variants(one.list);
        if (parts.size() != one.count || joined(parts) != one.codes) {
            if (++bad <= 10) std::printf("FAIL [%s]: %zu [%s], game.exe %zu [%s]\n", one.list, parts.size(), joined(parts).c_str(), one.count, one.codes);
        }
    }
    // 1.14d's act2male S1v: the trailing comma adds no tenth choice.
    if (d2d::game::split_variants("\"lit,nil,nil,fez,nil,nil,rol,nil,nil,\"").size() != 9) {
        std::printf("FAIL act2male S1v\n");
        ++bad;
    }
    std::printf("%zu cases, %d wrong\n", std::size(kCases), bad);
    return bad == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
