// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Who introduces themselves in acts 1 to 3, once a difficulty, and to whom
// in other words: tests/town_intros_cases.inc is game.exe's own
// (tools/emu/town_intros.py). Then the order an NPC's lines play in
// (FUN_006616e0).
#include <quests.hpp>
#include <town_intros.hpp>

#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::rules;

namespace {
struct Case { int npc, player_class, string, alert_before, alert_after; std::uint64_t intros; int word; };
constexpr Case kCases[] = {
#include "town_intros_cases.inc"
};
}  // namespace

int main() try {
    int failures = 0;
    const auto check = [&](bool passed, const char* what, int npc) {
        if (!passed) { std::fprintf(stderr, "FAIL: %s (npc %d)\n", what, npc); ++failures; }
    };
    for (const auto& expected : kCases) {
        QuestBits bits{};
        std::uint64_t intros = 0;
        check(TownIntros::alert(bits, intros, expected.npc) == (expected.alert_before != 0), "the \"!\"", expected.npc);
        const auto lines = TownIntros::talk(bits, intros, expected.npc, expected.player_class);
        const bool same = expected.string < 0 ? lines.empty() : lines.size() == 1 && lines[0].greet && lines[0].string == expected.string;
        check(same, "the line", expected.npc);
        TownIntros::said(bits, intros, expected.npc, 0x3fff);
        check(TownIntros::talk(bits, intros, expected.npc, expected.player_class).size() == lines.size(), "another line isn't it", expected.npc);
        if (!lines.empty()) TownIntros::said(bits, intros, expected.npc, lines[0].string);
        check(TownIntros::talk(bits, intros, expected.npc, expected.player_class).empty(), "said once", expected.npc);
        check(TownIntros::alert(bits, intros, expected.npc) == (expected.alert_after != 0), "the \"!\" after", expected.npc);
        check(intros == expected.intros && quest::bit(bits, 0, 0) == (expected.word == 1), "the bits", expected.npc);
    }
    QuestBits den_done{};
    quest::set(den_done, 1, 0);
    check(!TownIntros::alert(den_done, 0, TownIntros::kAkara), "Akara's \"!\" with the Den done", TownIntros::kAkara);

    std::vector<QuestMsg> lines{ { 183, true }, { 70, false }, { 64, true }, { 70, true } };
    sort_messages(lines);
    check(lines[0].string == 64 && lines[1].string == 70 && !lines[1].greet && lines[3].string == 183, "the lines by string id", 0);
    if (failures) return 1;
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
