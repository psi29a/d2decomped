// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A ground item's time against stock 1.14d's own, run by
// tools/emu/ground_expiry.py: the deadline (FUN_00558a10,
// rules::ground_deadline), the sweep's frames (FUN_0052d310,
// ground_sweep_frame), its tests for an item in a room that's up
// (FUN_00558b90, ground_due) and for one kept while its room is gone
// (FUN_00542ac0, asleep_due), and the kept one as its room comes back
// (FUN_00541ac0 / FUN_00541990, ground_wake). Then ground_life on items
// typed in. No game data needed at runtime. With a file argument
// (ground_expiry.py's `game` output, or its `gen` cases) it prints each
// line with d2d's answer instead, to diff.
#include "case_input.hpp"

#include <d2s_items.hpp>
#include <ground_expiry.hpp>
#include <rules.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <limits>
#include <sstream>
#include <string>

namespace {

using namespace d2d::rules;
using d2d::d2s::Item;

struct Case {
    int routine, quest, quality, type, coins, sock;
    std::uint32_t deadline, frame;
};
struct Answer {
    std::uint32_t first, second;
    friend bool operator==(const Answer&, const Answer&) = default;
};

// Routine 3's unit is an item only when its type is 4: d2d's floors hold items alone.
Answer answer(const Case& row) {
    switch (row.routine) {
    case 1: return { ground_deadline({ row.quest != 0, row.quality, row.type == 4, row.coins, row.sock != 0 }, row.frame), 0 };
    case 2: return { ground_sweep_frame(row.frame) ? 1u : 0u, 0 };
    case 3: return { row.type == 4 && ground_due(row.deadline, row.frame) ? 1u : 0u, 0 };
    case 4: return { asleep_due(row.deadline, row.frame) ? 1u : 0u, 0 };
    default: {
        const auto woke = ground_wake(row.deadline, row.frame);
        return { woke ? 1u : 0u, woke.value_or(0) };
    }
    }
}

int typed_items() {
    int failed = 0;
    const auto expect = [&](bool good, const char* what) {
        if (!good) { std::fprintf(stderr, "FAIL: %s\n", what); ++failed; }
    };
    Tables tables;
    tables.types["gem"] = { .equiv = { "sock", "" } };
    tables.types["gem0"] = { .equiv = { "gem", "" } };
    tables.types["sock"] = { .equiv = { "misc", "" } };
    tables.item_info["gld"] = { .type = "gold" };
    tables.item_info["gcv"] = { .type = "gem0" };
    tables.item_info["bks"] = { .type = "ques" };
    tables.item_base["bks"] = { .quest = true };
    tables.item_info["hax"] = { .type = "axe" };
    tables.item_base["hax"] = {};

    Item gold;
    gold.code = "gld";
    expect(ground_deadline(ground_life(tables, gold, 10000), 100) == 15100, "10000 gold: 10 minutes");
    expect(ground_deadline(ground_life(tables, gold, 10001), 100) == 45100, "10001 gold: 30 minutes");
    Item gem;
    gem.code = "gcv";
    expect(ground_life(tables, gem, 0).socket_filler, "a chipped gem is a socket filler (gem0 -> gem -> sock)");
    expect(ground_deadline(ground_life(tables, gem, 0), 0) == 30000, "a gem: 20 minutes");
    Item scroll;
    scroll.code = "bks";
    expect(ground_deadline(ground_life(tables, scroll, 0), 500) == 0, "a quest item stays");
    Item axe;
    axe.code = "hax";
    expect(ground_deadline(ground_life(tables, axe, 0), 0) == 15000, "a normal axe: 10 minutes");
    axe.quality = 4;
    expect(ground_deadline(ground_life(tables, axe, 0), 0) == 30000, "a magic axe: 20 minutes");
    axe.quality = 7;
    expect(ground_deadline(ground_life(tables, axe, 0), 0) == 45000, "a unique axe: 30 minutes");

    // Asleep at 1000 with 15000 to go; back up 20000 frames later: gone at the
    // sweep. Back up at 2000: it keeps 16000, not the 17000 the wake would give.
    expect(!ground_wake(16000, 20000), "a kept item past its time is gone as its room comes up");
    expect(ground_wake(16000, 2000) == 17000u, "it comes up with 15000 frames at least");
    expect(ground_wake(20000, 2000) == 20000u, "or its own when later");
    expect(ground_wake(0, 2000) == 0u, "a quest item's 0 stays");
    return failed;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1) {
        std::ifstream input(argv[1]);
        if (!input) {
            std::fprintf(stderr, "test_ground_expiry: cannot open %s\n", argv[1]);
            return 1;
        }
        std::string line;
        int line_number = 0;
        while (std::getline(input, line)) {
            ++line_number;
            if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
            std::istringstream fields(line);
            using d2d::test::read_in;
            constexpr int kIntLow = std::numeric_limits<int>::min(), kIntHigh = std::numeric_limits<int>::max();
            constexpr long long kU32High = std::numeric_limits<std::uint32_t>::max();
            long long id = 0, deadline = 0, frame = 0;
            Case row{};
            if (!read_in(fields, id, 0LL, static_cast<long long>(d2d::test::kMaxCases)) || !read_in(fields, row.routine, 1, 5) || !read_in(fields, row.quest, 0, 1)
                || !read_in(fields, row.quality, kIntLow, kIntHigh) || !read_in(fields, row.type, kIntLow, kIntHigh) || !read_in(fields, row.coins, kIntLow, kIntHigh)
                || !read_in(fields, row.sock, 0, 1) || !read_in(fields, deadline, 0LL, kU32High) || !read_in(fields, frame, 0LL, kU32High)) {
                std::fprintf(stderr, "test_ground_expiry: %s:%d: not a case line (want 9 numbers in range)\n", argv[1], line_number);
                return 1;
            }
            row.deadline = static_cast<std::uint32_t>(deadline);
            row.frame = static_cast<std::uint32_t>(frame);
            const auto got = answer(row);
            std::printf("%lld %d %d %d %d %d %d %u %u %u %u\n", id, row.routine, row.quest, row.quality, row.type, row.coins, row.sock, row.deadline, row.frame,
                        got.first, got.second);
        }
        if (input.bad() || !input.eof()) {
            std::fprintf(stderr, "test_ground_expiry: %s: read error after line %d\n", argv[1], line_number);
            return 1;
        }
        return 0;
    }
    struct Row { Case in; Answer out; };
    const Row cases[] = {
#include "ground_expiry_cases.inc"
    };
    int failed = 0;
    for (const auto& row : cases) {
        const auto got = answer(row.in);
        if (got == row.out) continue;
        ++failed;
        std::fprintf(stderr, "FAIL: routine %d quest %d quality %d type %d coins %d sock %d deadline %u frame %u: d2d %u %u, game.exe %u %u\n", row.in.routine,
                     row.in.quest, row.in.quality, row.in.type, row.in.coins, row.in.sock, row.in.deadline, row.in.frame, got.first, got.second,
                     row.out.first, row.out.second);
    }
    failed += typed_items();
    if (failed) return 1;
    std::printf("OK: %zu ground item times as game.exe's\n", sizeof(cases) / sizeof(cases[0]));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_ground_expiry: %s\n", error.what());
    return 1;
}
