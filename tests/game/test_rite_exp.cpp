// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Rite of Passage's experience (FUN_0058c5c0, its level-up FUN_00570880).
// `--rite-exp` is the d2d side of tools/emu/rite_exp.py: each case (`difficulty exp`) on a Sorceress at the level that
// experience reaches in the oracle's made-up Experience table (CharStats per level 2 / 1 / 3 life / stamina / mana, 5
// stat points), and `| exp' lastexp' level' statpts' skillpts' sounds` after World::rite_experience on the World's own
// player (lastexp 12345, stat points 7 and skill points 3 before; sounds: 1 on a level-up, which must recompute the panel
// (Fight::levelled_up) and queue one cursor_level_up cue, else 0 with neither).
// Without arguments it replays tests/rite_exp_cases.inc (game.exe's own code, tools/emu/rite_exp.py inc 2000 1) and
// checks that --rite-exp refuses what the oracle refuses.

#include "../case_input.hpp"
#include "../rite_exp_cases.inc"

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
#include <iterator>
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
    const int before = level_of(data.exp_next, exp);
    values[d2d::d2s::kLevel] = before;
    values[d2d::d2s::kExp] = exp;
    values[d2d::d2s::kLastExperience] = kLastExp;
    values[d2d::d2s::kStatPts] = kStatPts;
    values[d2d::d2s::kSkillPts] = kSkillPts;
    world.cues.due.clear();
    constexpr std::int64_t kUntouched = -12345;   // Fight::levelled_up recomputes the panel; a level change alone leaves this
    character.panel.per_level_max[0] = kUntouched;
    world.rite_experience(difficulty, 1000);
    // The oracle's sounds need both effects of FUN_00570880's level-up: the panel recomputed and the level-up cue.
    const bool recomputed = character.panel.per_level_max[0] != kUntouched;
    const auto cues_queued = std::count_if(world.cues.due.begin(), world.cues.due.end(), [](const d2d::game::Cues::Cue& cue) { return cue.sound == d2d::rules::sound_ids::kCursorLevelUp; });
    const bool grew = values[d2d::d2s::kLevel] != before;
    // The level reached is the one the experience gives (a one-step award would match the other fields).
    const bool level_right = values[d2d::d2s::kLevel] == level_of(data.exp_next, values[d2d::d2s::kExp]);
    if (!level_right || recomputed != grew || cues_queued != (grew ? 1 : 0))   // each effect with the level change, never one without it; the cue once
        throw std::runtime_error("the level-up effects disagree with the level change: " + std::to_string(difficulty) + ' ' + std::to_string(exp));
    return { values[d2d::d2s::kExp], values[d2d::d2s::kLastExperience], values[d2d::d2s::kLevel], values[d2d::d2s::kStatPts],
             values[d2d::d2s::kSkillPts], grew ? 1 : 0 };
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

// tests/rite_exp_cases.inc through --rite-exp's reader: each case's results as game.exe's.
int frozen() {
    std::string text;
    for (const auto& row : kRiteExpCases) text += std::to_string(row.difficulty) + ' ' + std::to_string(row.exp) + '\n';
    std::istringstream input(text);
    std::vector<After> rows;
    rite_cases(input, &rows);
    int differ = 0;
    for (std::size_t k = 0; k < rows.size() && k < std::size(kRiteExpCases); ++k) {
        const auto& want = kRiteExpCases[k];
        const auto& got = rows[k];
        if (got.exp != std::int64_t(want.after) || got.last != want.last || got.level != want.level || got.statpts != want.statpts
            || got.skillpts != want.skillpts || got.sounds != want.sounds) {
            if (++differ <= 5)
                std::fprintf(stderr, "differ: %d %u: game %u %d %d %d %d %d, d2d %lld %lld %lld %lld %lld %d\n", want.difficulty, want.exp, want.after,
                             want.last, want.level, want.statpts, want.skillpts, want.sounds, static_cast<long long>(got.exp),
                             static_cast<long long>(got.last), static_cast<long long>(got.level), static_cast<long long>(got.statpts),
                             static_cast<long long>(got.skillpts), got.sounds);
        }
    }
    if (rows.size() != std::size(kRiteExpCases) || differ != 0)
        throw std::runtime_error(std::to_string(differ) + " of " + std::to_string(std::size(kRiteExpCases)) + " frozen cases differ");
    std::printf("OK: %zu frozen Rite of Passage experience cases as game.exe's\n", rows.size());
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    const std::string_view mode = argc < 2 ? "--frozen" : argv[1];
    if (argc > 2 || (mode != "--frozen" && mode != "--rite-exp")) {
        std::fprintf(stderr, "usage: test_rite_exp [--rite-exp < cases]\n");
        return 2;
    }
    if (mode == "--rite-exp") return rite_cases(std::cin);
    frozen();
    return refused();
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_rite_exp: %s\n", error.what());
    return 1;
}
