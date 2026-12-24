// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// What a refused join says against game.exe's (refuse_reason_cases.inc: tools/emu/refuse_reason.py inc).
#include <d2gs/refusal.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {

struct Case { std::uint32_t reason; int string; };
constexpr Case kCases[] = {
#include "refuse_reason_cases.inc"
};

}  // namespace

int main() try {
    using d2d::net::d2gs::refusal_string;
    int wrong = 0;
    for (const auto& row : kCases)
        if (refusal_string(row.reason, false) != row.string) {
            std::printf("reason %#x: %#x, theirs %#x\n", unsigned(row.reason), unsigned(refusal_string(row.reason, false)), unsigned(row.string));
            ++wrong;
        }
    if (refusal_string(0x11, true) != 0x5522 || refusal_string(0x12, true) != 0x5521 || refusal_string(0xf, true) != 0x1505) ++wrong;
    std::printf("test_refusal: %zu reasons, %d differ\n", std::size(kCases), wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_refusal: %s\n", error.what());
    return 1;
}
