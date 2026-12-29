// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A boss's aura pulses with no player near. `--cases FILE` is the d2d side of
// tools/emu/boss_pulse_range.py (game.exe's aura start FUN_0056fc50 and unit
// event 8, FUN_0056fcb0 -> FUN_0056cda0): each case `seq level start away back
// end` is a zombie with Conviction at `level` beside the player from frame
// `start`; from frame `away` until `back` the player stands 40 cells off (more
// than near_players' 30), and Fight::monster_auras runs each frame to `end`.
// It prints the case with `| frames`, the frames a pulse put or renewed the
// player's Conviction list. Without arguments: the reader refuses made-up bad
// lines, then, with the game data, tests/boss_pulse_range_cases.inc (game.exe's
// own code, boss_pulse_range.py inc 300 1) replays through the same side: a
// boss back in reach pulses next on its grid, not at once.

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <istream>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// The producer's bounds (boss_pulse_range.py parse).
constexpr int kMaxLevel = 60, kMaxStart = 1 << 20, kSpan = 400;

struct PulseCase {
    int seq = 0, level = 0, start = 0, away = 0, back = 0, end = 0;
};

// One case line, each field in its range; throws std::invalid_argument on anything else.
PulseCase parse_case(const std::string& line) {
    PulseCase row;
    std::istringstream fields{ line };
    const bool read = d2d::test::read_in(fields, row.seq, 0, d2d::test::kMaxCases) && d2d::test::read_in(fields, row.level, 1, kMaxLevel)
                   && d2d::test::read_in(fields, row.start, 1, kMaxStart) && d2d::test::read_in(fields, row.away, 1, kMaxStart + kSpan)
                   && d2d::test::read_in(fields, row.back, 1, kMaxStart + kSpan) && d2d::test::read_in(fields, row.end, 1, kMaxStart + kSpan);
    if (!read || !(fields >> std::ws).eof() || row.start >= row.away || row.away > row.back || row.back > row.end || row.end > row.start + kSpan)
        throw std::invalid_argument("a case out of range: " + line);
    return row;
}

// The frames the boss's pulse put or renewed the player's Conviction list.
std::vector<int> pulse_frames(const GameData& data, World& world, const PulseCase& row) {
    auto& fight = world.fight;
    auto& hero = *world.actor;
    const float home_x = hero.player.x;
    d2d::rules::Rng make_rng{ 3 };
    fight.monsters.clear();
    auto& boss = fight.monsters.emplace_back(make_monster(data, int(data.monsters.by_id.at("zombie1")), home_x + 1, hero.player.y, make_rng, 0));
    boss.hit_points = boss.stats.hit_points = 1000000;
    boss.aura = data.skills.by_name.at("Conviction");
    boss.aura_lvl = row.level;
    boss.aura_next = 0;
    hero.conviction = {};
    std::vector<int> frames;
    for (int frame = row.start; frame <= row.end; ++frame) {
        hero.player.x = frame >= row.away && frame < row.back ? home_x + 40 : home_x;
        const auto now_ms = std::uint32_t(frame) * 40;
        const auto until = hero.conviction.until;
        std::vector<Foe> foes{ fight.player_foe(now_ms) };
        fight.monster_auras(foes, now_ms);
        if (hero.conviction.until != until) frames.push_back(frame);
    }
    hero.player.x = home_x;
    return frames;
}

int oracle_cases(const GameData& data, World& world, const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    std::string line;
    int count = 0;
    while (std::getline(input, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        if (++count > d2d::test::kMaxCases) throw std::invalid_argument("more cases than the test runs");
        const auto row = parse_case(line);
        std::printf("%d %d %d %d %d %d |", row.seq, row.level, row.start, row.away, row.back, row.end);
        for (const int frame : pulse_frames(data, world, row)) std::printf(" %d", frame);
        std::printf("\n");
    }
    if (count == 0) throw std::runtime_error("no case in the file");
    return 0;
}

// Made-up lines the reader refuses, as boss_pulse_range.py's parse does: a field missing or one too many, a level
// past 60, `away` not after `start`, `back` before `away`, `end` before `back` or past `start` + 400.
void refused_cases() {
    for (const char* text : { "1 1 100 120 150", "1 1 100 120 150 200 7", "1 61 100 120 150 200", "1 1 100 100 150 200",
                              "1 1 100 120 110 200", "1 1 100 120 150 140", "1 1 100 120 150 501", "1 0 100 120 150 200" }) {
        bool refused = false;
        try { parse_case(text); } catch (const std::invalid_argument&) { refused = true; }
        if (!refused) throw std::runtime_error(std::string("the reader took a bad case: ") + text);
    }
    std::printf("OK: the reader refuses short and long lines and cases out of range\n");
}

#include "../boss_pulse_range_cases.inc"

int frozen_cases(const GameData& data, World& world) {
    int differ = 0;
    for (const auto& row : kBossPulseCases) {
        const auto got = pulse_frames(data, world, { row.seq, row.level, row.start, row.away, row.back, row.end });
        if (!std::equal(got.begin(), got.end(), std::begin(row.frames), std::begin(row.frames) + row.count)) {
            if (++differ <= 5) std::fprintf(stderr, "differs: seq %d\n", row.seq);
        }
    }
    if (differ) throw std::runtime_error(std::to_string(differ) + " of the frozen boss pulse cases differ from game.exe");
    std::printf("OK: %zu frozen boss pulse cases match game.exe\n", std::size(kBossPulseCases));
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const bool have_data = mpq_dir && fs::exists(fs::path(mpq_dir) / "d2data.mpq");
    const bool frozen = argc == 1;
    if (!frozen && (argc != 3 || std::string_view(argv[1]) != "--cases")) {
        std::fputs("usage: test_boss_pulse_range [--cases CASES]\n", stderr);
        return 1;
    }
    if (frozen) refused_cases();
    if (!have_data) {
        if (frozen) {
            std::printf("SKIP: tests/boss_pulse_range_cases.inc needs D2_MPQ_DIR (Skills.txt's Conviction)\n");
            return 0;
        }
        throw std::runtime_error("--cases needs D2_MPQ_DIR");
    }
    auto data = load_game_data(fs::path(mpq_dir), patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) {
        if (frozen) {   // the frozen cases are 1.14d's; the reader's checks passed
            std::printf("SKIP: tests/boss_pulse_range_cases.inc needs D2_PATCH_INSTALLER\n");
            return 0;
        }
        throw std::runtime_error("--cases: the oracle is 1.14d's game.exe: set D2_PATCH_INSTALLER");
    }
    d2d::rules::Rng rng(7);
    constexpr int kPaladin = 3;
    auto made = new_character(*data, kPaladin, "Headless", false, true, rng);
    Character character;
    character.character_class = kPaladin;
    character.name = "Headless";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    const Level* blood_moor = data->level(d2d::rules::level_ids::kBloodMoor);
    if (!blood_moor) throw std::runtime_error("the Blood Moor did not build");
    world.level = blood_moor;
    world.actor->aura = -1;
    world.actor->player.x = world.actor->player.y = 10.5f;
    return frozen ? frozen_cases(*data, world) : oracle_cases(*data, world, argv[2]);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_boss_pulse_range: %s\n", error.what());
    return 1;
}
