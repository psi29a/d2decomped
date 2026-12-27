// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// What a finishing hit releases (FUN_005d5220): rules::charge_releases against
// game.exe's own calls on 1.14d's charge-up rows (tools/emu/charge_release.py).

#include <skills.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::rules;

namespace {

struct ReleaseRow { int state, skill; bool prgstack; int funcs[3]; };
struct ReleaseCase { const char* held; const char* calls; };
#include "charge_release_cases.inc"

// A case's charges, in the order gained, as the calls rules::charge_releases makes of them.
std::string released(const char* text) {
    std::vector<HeldCharge> held;
    std::istringstream line{ text };
    for (std::string entry; line >> entry;) {
        HeldCharge charge;
        const bool read = std::sscanf(entry.c_str(), "%d:%d:%d:%d", &charge.state, &charge.count, &charge.stored, &charge.current) == 4;
        assert(read);
        for (const auto& row : kReleaseRows)
            if (row.state == charge.state) {
                charge.skill = row.skill;
                charge.prgstack = row.prgstack;
                for (int k = 0; k < 3; ++k) charge.funcs[std::size_t(k)] = ServerDoFunction(row.funcs[k]);
            }
        held.push_back(charge);
    }
    std::string calls;
    for (const auto& release : charge_releases(held))
        calls += (calls.empty() ? "" : " ") + std::to_string(release.skill) + ":" + std::to_string(int(release.func)) + ":" + std::to_string(release.count) + ":" + std::to_string(release.level);
    return calls;
}

}  // namespace

int main() try {
    int wrong = 0;
    for (const auto& [held, calls] : kReleaseCases)
        if (const auto got = released(held); got != calls) {
            std::printf("%s: %s, game.exe %s\n", held, got.c_str(), calls);
            ++wrong;
        }
    assert(wrong == 0);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_charge_release: %s\n", error.what());
    return 1;
}
