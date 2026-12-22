// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Rite of Passage's experience (FUN_0058c5c0, its level-up FUN_00570880).
// `--rite-exp` is the d2d side of tools/emu/rite_exp.py: each case (`difficulty exp`) on a Sorceress at the level that
// experience reaches in the oracle's made-up Experience table (CharStats per level 2 / 1 / 3 life / stamina / mana, 5
// stat points), and `| exp' lastexp' level' statpts' skillpts' sounds` after World::rite_experience on the World's own
// player (lastexp 12345, stat points 7 and skill points 3 before; sounds: the cursor_level_up cues).
// Without arguments it checks that --rite-exp refuses what the oracle refuses.

#include "../case_input.hpp"

#include <d2s.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <sound_ids.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {

constexpr std::int64_t kCap = 3520485254, kLastExp = 12345, kStatPts = 7, kSkillPts = 3;
constexpr int kMaxLevel = 99;

// tools/emu/rite_exp.py's TABLE: exp_next[L] (FUN_00611800's level L, row L + 1) L^3 x 3700 up to 97, then the cap.
std::vector<std::int64_t> table() {
    std::vector<std::int64_t> rows;
    for (std::int64_t level = 0; level <= 100; ++level) rows.push_back(level < kMaxLevel - 1 ? level * level * level * 3700 : kCap);
    return rows;
}

int level_of(const std::vector<std::int64_t>& rows, std::int64_t exp) {
    int level = 0;
    while (level < kMaxLevel && exp >= rows[std::size_t(level)]) ++level;
    return level;
}

struct After { std::int64_t exp = 0, last = 0, level = 0, statpts = 0, skillpts = 0; int sounds = 0; };

After rite_case(d2d::game::GameData& data, int difficulty, std::int64_t exp) {
    d2d::game::Level level;
    level.id = 1;
    d2d::game::World world(&data, -1, -1);
    world.level = &level;
    auto& character = world.actor->character;
    character.character_class = d2d::d2s::kSorceress;
    character.header.cls = d2d::d2s::kSorceress;
    auto& values = character.stats.values;
    values[d2d::d2s::kLevel] = level_of(data.exp_next, exp);
    values[d2d::d2s::kExp] = exp;
    values[d2d::d2s::kLastExperience] = kLastExp;
    values[d2d::d2s::kStatPts] = kStatPts;
    values[d2d::d2s::kSkillPts] = kSkillPts;
    world.cues.due.clear();
    world.rite_experience(difficulty, 1000);
    const auto sounds = std::ranges::count(world.cues.due, d2d::rules::sound_ids::kCursorLevelUp, &d2d::game::Cues::Cue::sound);
    return { values[d2d::d2s::kExp], values[d2d::d2s::kLastExperience], values[d2d::d2s::kLevel], values[d2d::d2s::kStatPts],
             values[d2d::d2s::kSkillPts], int(sounds) };
}

d2d::game::GameData make_data() {
    d2d::game::GameData data;
    data.exp_next = table();
    data.max_level = kMaxLevel;
    for (auto& gains : data.class_gains) {
        gains.life_per_level = 2;
        gains.stamina_per_level = 1;
        gains.mana_per_level = 3;
        gains.stat_per_level = 5;
    }
    return data;
}

// tools/emu/rite_exp.py's cases, its bounds (difficulty 0 .. 2, exp 0 .. the cap) refused alike.
// `rows`: what the cases gave, else printed.
int rite_cases(std::istream& input, std::vector<After>* rows = nullptr) {
    auto data = make_data();
    std::int64_t difficulty = 0, exp = 0;
    int count = 0;
    while (d2d::test::read_case(input, difficulty, exp)) {
        const std::string line = std::to_string(difficulty) + ' ' + std::to_string(exp);
        if (difficulty < 0 || difficulty > 2 || exp < 0 || exp > kCap) throw std::invalid_argument("a case out of range: " + line);
        const After after = rite_case(data, int(difficulty), exp);
        if (rows) rows->push_back(after);
        else
            std::printf("%s | %lld %lld %lld %lld %lld %d\n", line.c_str(), static_cast<long long>(after.exp), static_cast<long long>(after.last),
                        static_cast<long long>(after.level), static_cast<long long>(after.statpts), static_cast<long long>(after.skillpts), after.sounds);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

// Made-up rows --rite-exp refuses, as rite_exp.py does: a field missing or one too many, a word, a difficulty under 0
// or past 2, an exp under 0 or past the cap, no case at all.
int refused() {
    for (const char* text : { "1\n", "1 5 1\n", "x 5\n", "-1 5\n", "3 5\n", "1 -1\n", "1 3520485255\n", "\n" }) {
        std::istringstream input(text);
        std::vector<After> rows;
        bool refused = false;
        try { rite_cases(input, &rows); } catch (const std::exception&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("--rite-exp took a bad case: ") + text);
    }
    std::printf("OK: --rite-exp refuses a missing or extra field, a word, a difficulty or exp out of bounds and no case\n");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    const std::string_view mode = argc < 2 ? "--refused" : argv[1];
    if (argc > 2 || (mode != "--refused" && mode != "--rite-exp")) {
        std::fprintf(stderr, "usage: test_rite_exp [--rite-exp < cases]\n");
        return 2;
    }
    if (mode == "--rite-exp") return rite_cases(std::cin);
    return refused();
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_rite_exp: %s\n", error.what());
    return 1;
}
