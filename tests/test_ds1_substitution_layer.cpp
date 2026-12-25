// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: ds1
// FUN_00665950 reads the substitution stream before objects in v10 and v11.
#include <ds1.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <span>
#include <vector>

namespace {

struct SubstitutionCase {
    std::vector<std::int32_t> words;
    d2d::ds1::Object object;
    std::size_t groups;
};

const SubstitutionCase kCases[] = {
#include "ds1_substitution_layer_cases.inc"
};

}  // namespace

int main() try {
    for (const auto& test : kCases) {
        std::fprintf(stderr, "v%d substitution type %d\n", test.words[0], test.words[0] >= 10 ? test.words[4] : 0);
        const d2d::ds1::Map map(std::as_bytes(std::span(test.words)));
        assert(map.groups().size() == test.groups);
        assert(map.objects().size() == 1);
        const auto& object = map.objects().front();
        const auto& expected = test.object;
        assert(object.type == expected.type && object.id == expected.id && object.x == expected.x
               && object.y == expected.y && object.flags == expected.flags);
    }
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
