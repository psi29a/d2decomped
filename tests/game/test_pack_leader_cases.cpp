// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A pack whose leader dies (FUN_0058f6c0, FUN_0058f530, LAB_0058f660):
// leader_died on the cases game.exe ran (tools/emu/pack_leader.py inc).

#include <ai.hpp>
#include <ai/units.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <functional>
#include <iterator>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

struct Case { const char* input; const char* answer; };
constexpr Case kCases[] = {
#include "../pack_leader_cases.inc"
};
constexpr int kFirstId = 100;

// The case's units as d2d holds them: a MonStats SetBoss party its leader's (Fight::rooms_up), a unique's minions
// theirs (Fight::add_monster).
std::vector<Monster> pack(bool unique, bool set_boss, int members, unsigned gone) {
    std::vector<Monster> monsters(std::size_t(members) + 1);
    for (int index = 0; index <= members; ++index) {
        auto& monster = monsters[std::size_t(index)];
        monster.id = kFirstId + index;
        monster.gone = (gone >> index & 1U) != 0;
        if (unique) {
            monster.boss = index == 0 ? d2d::rules::Boss::unique : d2d::rules::Boss::minion;
            if (index > 0) monster.party_owner = kFirstId;
        } else if (set_boss)
            monster.party_owner = kFirstId;
    }
    return monsters;
}

// Each unit's owner and, when the list passed on, the new leader's list head first.
std::string state(const std::vector<Monster>& monsters, const Monster& dead, bool led) {
    std::ostringstream out;
    for (std::size_t index = 0; index < monsters.size(); ++index)
        out << (index ? " " : "") << (monsters[index].party_owner < 0 ? -1 : monsters[index].party_owner - kFirstId);
    if (led && dead.party_owner >= 0 && dead.party_owner != dead.id) {
        std::vector<std::pair<int, int>> list;                        // rank, unit
        for (const auto& member : monsters)
            if (member.party_owner == dead.party_owner && member.id != dead.party_owner)
                list.emplace_back(member.party_rank ? member.party_rank : member.id, member.id - kFirstId);
        std::ranges::sort(list, std::greater{});
        out << " >";
        for (const auto& [rank, unit] : list) out << ' ' << unit;
    }
    return std::move(out).str();
}

// The case's group made, its kills run through leader_died, printed as pack_leader.py prints game.exe's.
std::string run(const char* input) {
    std::istringstream words(input);
    int unique = 0, set_boss = 0, boss_xfer = 0, members = 0;
    unsigned gone = 0;
    char bar = 0;
    words >> unique >> set_boss >> boss_xfer >> members >> gone >> bar;
    auto monsters = pack(unique != 0, set_boss != 0, std::clamp(members, 0, 7), gone);
    std::string answer;
    for (int index = 0; words >> index;) {
        if (index < 0 || std::size_t(index) >= monsters.size()) return "bad case";
        auto& dead = monsters[std::size_t(index)];
        // Whether it leads a list now: its own owner (a unique never says so in d2d).
        const bool led = dead.party_owner == dead.id;
        leader_died(monsters, dead, boss_xfer != 0);
        answer += (answer.empty() ? "" : " / ") + state(monsters, dead, led);
    }
    return answer;
}

}  // namespace

// Every case's owners and lists are game.exe's.
int main() try {
    int differ = 0;
    for (const auto& [input, answer] : kCases)
        if (const auto got = run(input); got != answer) {
            if (++differ <= 5) std::printf("%s: game %s, d2d %s\n", input, answer, got.c_str());
        }
    std::printf("%zu cases, %d differ\n", std::size(kCases), differ);
    return differ ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pack_leader_cases: %s\n", error.what());
    return 1;
}
