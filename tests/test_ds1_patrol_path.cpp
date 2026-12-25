// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: ds1
// FUN_00665950 attaches a patrol to the most recently loaded unit at its anchor.
#include <ds1.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <vector>

namespace {

struct PatrolCase {
    const char* name;
    std::vector<std::int32_t> words;
    std::vector<std::vector<d2d::ds1::PathPoint>> paths;
};

const PatrolCase kCases[] = {
#include "ds1_patrol_path_cases.inc"
};

}  // namespace

int main() try {
    for (const auto& test : kCases) {
        std::fprintf(stderr, "%s\n", test.name);
        const d2d::ds1::Map map(std::as_bytes(std::span(test.words)));
        assert(map.objects().size() == test.paths.size());
        for (std::size_t i = 0; i < test.paths.size(); ++i) {
            const auto& actual = map.objects()[i].path;
            const auto& expected = test.paths[i];
            assert(actual.size() == expected.size());
            for (std::size_t j = 0; j < expected.size(); ++j) {
                assert(actual[j].x == expected[j].x && actual[j].y == expected[j].y
                       && actual[j].action == expected[j].action);
            }
        }
    }
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
