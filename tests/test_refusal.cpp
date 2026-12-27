// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// What a refused join says against game.exe's (refuse_reason_cases.inc: tools/emu/refuse_reason.py inc),
// and who is refused: FUN_00569d80's reason for every mix of save status, game and difficulty, at each progression byte
// 0..0x2f (join_refusal_cases.inc: tools/emu/player_status_check.py --inc).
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

struct JoinCase { std::uint32_t status; int expansion, hardcore, difficulty; std::uint32_t reasons[0x30]; };
constexpr JoinCase kJoinCases[] = {
#include "join_refusal_cases.inc"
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
    for (const auto& row : kJoinCases)
        for (std::uint32_t progression = 0; progression < std::size(row.reasons); ++progression) {
            const auto ours = d2d::net::d2gs::join_refusal(row.status | progression << 8, { .expansion = row.expansion != 0, .hardcore = row.hardcore != 0, .difficulty = row.difficulty });
            if (ours == row.reasons[progression]) continue;
            std::printf("status %#x, progression %#x, game %d/%d/%d: %#x, theirs %#x\n", unsigned(row.status), unsigned(progression), row.expansion, row.hardcore, row.difficulty,
                        unsigned(ours), unsigned(row.reasons[progression]));
            ++wrong;
        }
    std::printf("test_refusal: %zu reasons, %zu joins, %d differ\n", std::size(kCases), std::size(kJoinCases) * std::size(kJoinCases[0].reasons), wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_refusal: %s\n", error.what());
    return 1;
}
