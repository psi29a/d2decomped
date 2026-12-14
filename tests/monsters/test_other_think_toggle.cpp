// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The AI toggle (FUN_005b0e00, rules::ai_toggle) on a monster whose MonAI
// row has an other think, and that other think's next pass
// (rules::other_think). `--other-think-toggle` is the d2d side of
// tools/emu/other_think_toggle.py: it reads its cases (`row name start other w1
// w2 w3 aloft state_c skill1 st1 st2 st3`) and prints each with `| special think w1
// w2 w3 state_c fulls acts`: the special AI, `row` (its special's row's think) or
// `other`, the AI words, state 0xc, the full toggles (FUN_0058ede0) and each
// other think's act. A step is a toggle to special N, -1 the other think
// when it's on it, 99 none. The effects apply as game::think applies them.
// No game data. Without arguments, fixed cases.

#include <case_input.hpp>
#include <monsters.hpp>

#include <array>
#include <cassert>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

namespace {

using d2d::rules::MonAct;
using d2d::rules::ThinkEffect;

constexpr int kOther = -1, kNone = 99;

// A case (tools/emu/other_think_toggle.py): the MonAI row's name, the AI control's special and think (other 1: its
// MonAI row's other think), its words, in S4, state 0xc on, a Skill1, then three steps.
struct Case {
    std::string name;
    int start = 0, other = 0;
    std::array<int, 3> words{};
    int aloft = 0, state_c = 0, skill1 = 0;
    std::array<int, 3> steps{ kNone, kNone, kNone };
};
// After the steps: the special, on the other think, the words, state 0xc, the full toggles and the acts.
struct After {
    int special = 0, other = 0;
    std::array<int, 3> words{};
    int state_c = 0, fulls = 0;
    std::string acts;
    bool operator==(const After&) const = default;
};

// The steps as game::think and game::ai_toggle run them.
After run(const Case& input) {
    After out{ input.start, input.other, input.words, input.state_c, 0, {} };
    bool other = input.other != 0;
    const bool has_other = d2d::rules::has_other_think(input.name);
    auto toggle = [&](int next) {
        if (d2d::rules::ai_toggle(out.special, other, { &out.words[0], &out.words[1], &out.words[2] }, next, has_other)) ++out.fulls;
    };
    auto add = [&](const std::string& act) { out.acts += (out.acts.empty() ? "" : ",") + act; };
    for (const int step : input.steps) {
        if (step == kNone) { add("."); continue; }
        if (step != kOther) { toggle(step); continue; }
        if (!other) { add("-"); continue; }
        std::vector<ThinkEffect> effects;
        int word = 0;                                              // the SandMaggot's command 14 +0x18 (never set)
        d2d::rules::ThinkIn think_in{ .effects = &effects };
        think_in.state = &out.words[0]; think_in.state2 = &out.words[1]; think_in.state3 = &out.words[2];
        think_in.in_s4 = input.aloft != 0; think_in.state_c = out.state_c != 0; think_in.cast_word = &word;
        think_in.skill[0] = input.skill1 != 0;
        think_in.special = out.special;
        const auto act = d2d::rules::other_think(input.name, think_in);
        bool took_off = false;
        for (const auto& effect : effects) {
            if (effect.kind == ThinkEffect::state && effect.id == 0xc && !effect.value) out.state_c = 0;
            if (effect.kind == ThinkEffect::take_off) took_off = true;
            if (effect.kind == ThinkEffect::toggle) {                // game::think: the third word kept when value
                const int kept = out.words[2];
                toggle(effect.id);
                if (effect.value) out.words[2] = kept;
            }
        }
        if (act.act == MonAct::skill && took_off) add("dive");
        else if (act.act == MonAct::idle) add("stand" + std::to_string(act.n));
        else if (act.act == MonAct::s3) add("mode10");
        else if (act.act == MonAct::none && act.wait) add("wait" + std::to_string(act.wait));
        else if (act.act == MonAct::none && act.event) add("event" + std::to_string(act.event));
        else add("untraced");
    }
    out.other = other ? 1 : 0;
    if (out.acts.empty()) out.acts = "x";                     // only toggles
    return out;
}

bool special_ok(int special) { return special >= 0 && special <= 17 && special != 4; }

bool read_case(const std::string& line, Case& out) {
    std::istringstream fields(line);
    int row = 0;
    if (!d2d::test::read_in(fields, row, 0, 0x93) || !(fields >> out.name)) return false;
    bool ok = d2d::test::read_in(fields, out.start, 0, 17) && special_ok(out.start) && d2d::test::read_in(fields, out.other, 0, 1);
    for (auto& word : out.words) ok = ok && d2d::test::read_in(fields, word, 0, 1000);
    ok = ok && d2d::test::read_in(fields, out.aloft, 0, 1) && d2d::test::read_in(fields, out.state_c, 0, 1) && d2d::test::read_in(fields, out.skill1, 0, 1);
    for (auto& step : out.steps) ok = ok && d2d::test::read_in(fields, step, kOther, kNone) && (step == kOther || step == kNone || special_ok(step));
    return ok && (fields >> std::ws).eof();
}

// --other-think-toggle: reads other_think_toggle.py's cases and prints each with what the steps leave.
int toggle_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        Case input;
        if (!read_case(line, input)) {
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        const After after = run(input);
        std::printf("%s | %d %s %d %d %d %d %d %s\n", line.c_str(), after.special, after.other ? "other" : "row", after.words[0], after.words[1],
                    after.words[2], after.state_c, after.fulls, after.acts.c_str());
    }
    return 0;
}

// game.exe's answers (tools/emu/other_think_toggle.py inc): the case, then what the steps leave.
struct FrozenCase { Case input; After after; };

const std::vector<FrozenCase> kFrozen = {
#include "../other_think_toggle_cases.inc"
};

// The fixed cases: a row without an other think toggles in full every time; any toggle on its own think puts one
// with an other think on it, ctrl[0] the new special, words kept (FUN_005b0e00 0x5b0e7d..0x5b0e99), and its next pass
// toggles to that special in full: a BatDemon in S4 waits, one at state 4 rises (S3), a FrogDemon dives unless the
// special is a curse's (0x5f81df..0x5f81ef).
int checks() {
    const After zombie = run({ .name = "Zombie", .start = 0, .words = { 4, 5, 6 }, .steps = { 10, 0, kNone } });
    assert((zombie == After{ 0, 0, { 0, 0, 0 }, 0, 2, "." }));
    const After back = run({ .name = "FetishShaman", .start = 0, .words = { 4, 5, 6 }, .state_c = 1, .steps = { 0, kOther, kNone } });
    assert((back == After{ 0, 0, { 0, 0, 0 }, 0, 1, "stand1,." }));
    const After maggot = run({ .name = "SandMaggot", .start = 0, .words = { 4, 5, 6 }, .steps = { 0, kOther, kOther } });
    assert((maggot == After{ 0, 0, { 0, 0, 6 }, 0, 1, "event1,-" }));
    const After dim = run({ .name = "FetishShaman", .start = 0, .words = { 4, 5, 6 }, .state_c = 1, .steps = { 10, kOther, kOther } });
    assert((dim == After{ 10, 0, { 0, 0, 0 }, 0, 1, "stand1,-" }));
    const After aloft = run({ .name = "BatDemon", .start = 0, .words = { 2, 5, 6 }, .aloft = 1, .steps = { 11, kOther, kOther } });
    assert((aloft == After{ 11, 1, { 1, 5, 6 }, 0, 0, "wait1,wait1" }));
    const After rises = run({ .name = "BatDemon", .start = 0, .words = { 4, 5, 6 }, .steps = { 10, kOther, kOther } });
    assert((rises == After{ 10, 0, { 0, 0, 0 }, 0, 1, "mode10,stand1" }));
    const After frog = run({ .name = "FrogDemon", .start = 0, .words = { 0, 0, 2 }, .skill1 = 1, .steps = { 10, kOther, kNone } });
    assert((frog == After{ 10, 0, { 0, 0, 0 }, 0, 1, "wait1,." }));
    const After taunted = run({ .name = "FrogDemon", .start = 0, .words = { 0, 0, 2 }, .skill1 = 1, .steps = { 12, kOther, kOther } });
    assert((taunted == After{ 12, 0, { 0, 0, 0 }, 0, 1, "dive,wait1" }));
    const After eggs = run({ .name = "SandMaggot", .start = 0, .words = { 4, 5, 6 }, .steps = { 11, kOther, kNone } });
    assert((eggs == After{ 11, 0, { 0, 0, 6 }, 0, 1, "event1,." }));
    for (const auto& [input, after] : kFrozen) {
        const After got = run(input);
        if (got != after) std::fprintf(stderr, "frozen case %s: got %d %d %s\n", input.name.c_str(), got.special, got.other, got.acts.c_str());
        assert(got == after);
    }
    assert(kFrozen.size() >= 100);
    std::puts("ok");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc == 2 && std::string(argv[1]) == "--other-think-toggle") return toggle_cases();
    if (argc != 1) {
        std::fprintf(stderr, "usage: test_other_think_toggle [--other-think-toggle < cases]\n");
        return 2;
    }
    return checks();
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_other_think_toggle: %s\n", error.what());
    return 1;
}
