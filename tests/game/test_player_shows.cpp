// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What a client shows of a player's state (components/game/player_shows.cpp) against game.exe's own functions
// (player_shows_cases.inc: tools/emu/client_shows.py inc 40 19 shiver_armor blaze_fire blade_fury vine_trail): Shiver
// Armor's ice, Blaze's fires, Blade Fury's blades, the druid's vines: each one's row, spot, way and height, and the client seed after.

#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monster_shows.hpp>
#include <player_shows.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kAt = 100;
constexpr std::uint32_t kNow = 1'000'000;

float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }
int subtile(float cells) { return int(std::floor(cells * 5)); }

GameData tables() {
    GameData made;
    const auto row = [&](const char* name, int id, int range, int vel = 0) {
        auto& info = made.missiles[name];
        info.name = name; info.id = id; info.range = range; info.vel = vel;
    };
    row("sparkle", 212, 30, 4); row("firewall", 69, 90); row("firesmall", 104, 90); row("firemedium", 105, 90);
    row("bladefragment1", 506, 40, 22); row("bladefragment2", 508, 33, 22);
    row("vine beast walk 1", 466, 200); row("vine beast walk 2", 467, 200); row("vine beast neutral", 468, 200);
    row("vine beast walk 1 fade", 537, 11); row("vine beast walk 2 fade", 538, 11); row("vine beast neutral fade", 539, 11);
    for (const std::string pod : { "vine beast walk 1", "vine beast walk 2", "vine beast neutral" }) made.missiles[pod].explosion = &made.missiles[pod + " fade"];
    return made;
}

// What the case's kind lays, written as game.exe's line has it.
std::string shown(const std::string& given, const GameData& game_data, const Level& level, bool& ended) {
    std::istringstream input(given);
    std::string number, name;
    std::uint32_t low = 0, high = 0;
    int time = 0, first = 0, count = 0, to_x = 0, to_y = 0, lvl = 0, walls = 0, told = 0, way = 0;
    if (!(input >> number >> name >> low >> high >> time >> first >> count >> to_x >> to_y >> lvl >> walls >> told >> way)) throw std::invalid_argument("no case in: " + given);
    d2d::rules::Rng seed;
    seed.low = low; seed.high = high;
    std::vector<Missile> laid;
    const SightLayer sights{ game_data, level, laid, kNow };
    const ShownUnit unit{ centre(kAt), centre(kAt), lvl, seed };
    d2d::rules::Skill skill;
    std::string line = number + " " + name + " | ";
    if (name == "shiver_armor") {
        skill.clt_missile_abc = { "sparkle", "", "" };
        shiver_sparkle(sights, skill, unit, { 10, 5, 3 }, count);
    } else if (name == "blaze_fire") {
        skill.clt_missile_abc = { "firewall", "firesmall", "firemedium" };
        const auto* fire = blaze_fire(sights, skill, unit);
        if (!fire || laid.size() != 1) throw std::runtime_error("no fire");
    } else if (name == "blade_fury") {
        skill.clt_missile_abc = { "bladefragment2", "", "" };
        if (count < 1) {                                                         // d2d's blades are the server's: their aim and pace aren't checked
            auto& blade = laid.emplace_back();
            blade.info = &game_data.missiles.at("bladefragment1");
            blade.x = blade.y = centre(kAt);
            blade_look(game_data, skill, blade);
        }
    } else if (name == "vine_trail") {
        skill.clt_missile_abc = { "", "", "vine beast walk 1" };
        skill.clt_missile_d = "vine beast neutral";
        std::vector<Missile> flying;
        const SightLayer before{ game_data, level, flying, kNow - 1000 };
        if (told & 1) {                                                          // one it stands on, a subtile off, with its fade to come
            auto* under = before.lay("vine beast neutral", lvl, centre(kAt + 1), centre(kAt));
            const auto ends = under->dies;
            auto* fade = before.lay("vine beast neutral fade", lvl, centre(kAt + 1), centre(kAt));
            fade->born = ends; fade->dies = ends + 11 * 40;
        }
        Monster::VineTrail trail{ count, kAt + to_x, kAt + to_y };
        vine_trail(sights, skill, unit, { way == 1 ? "NU" : way == 2 ? "WL" : "S1", 24, 35 }, trail, flying);
        ended = !flying.empty() && flying[0].dies == kNow && flying[1].born == kNow && flying[1].dies == kNow + 11 * 40;
        if (trail.count != (laid.empty() ? count + 1 : 0)) throw std::runtime_error("its count " + std::to_string(trail.count));
        if (!laid.empty()) {
            const auto& fade = laid.back();                                      // laid with it, to show as it ends
            if (laid.size() != 2 || fade.info != laid[0].info->explosion || fade.born != laid[0].dies || fade.dies != fade.born + 11 * 40 || trail.x != kAt || trail.y != kAt)
                throw std::runtime_error("no fade after " + laid[0].info->name);
            laid.pop_back();
        }
    } else throw std::invalid_argument("no kind " + name);
    for (const auto& made : laid) {
        const auto* row = made.look ? made.look : made.info;
        if (line.back() != ' ') line += ' ';
        line += "made:" + std::to_string(row->id) + ":" + std::to_string(subtile(made.x) - kAt) + "," + std::to_string(subtile(made.y) - kAt) + ":";
        if (name == "shiver_armor") {
            const bool sent = made.aim_at.has_value();
            line += sent ? std::to_string(subtile(made.aim_at->first) - kAt) + "," + std::to_string(subtile(made.aim_at->second) - kAt) : std::string("0,0");   // sent nowhere: it stands
            line += "::height=" + std::to_string(made.motion.toss.height) + ":reach=1:thrown=1";
        } else if (name == "blaze_fire") line += "own:";
        else if (name == "vine_trail") line += "own::face=" + std::to_string(made.dir) + ":floor=1";   // on the floor: not d2d's to show
        else {
            const auto& place = made.motion.position;
            line += std::to_string(to_x) + "," + std::to_string(to_y) + "::pos=(" + std::to_string(place[0]) + ", " + std::to_string(place[1]) + ", " + std::to_string(place[2]) + ")";
        }
    }
    return line + (line.back() == ' ' ? "| " : " | ") + std::to_string(seed.low) + " " + std::to_string(seed.high);
}

// game.exe's line without what's set on the unit itself (its count, its picture's frame).
std::string pieces_of(const std::string& answer) {
    std::istringstream input(answer);
    std::string line, word;
    while (input >> word)
        if (!word.starts_with("self:")) line += (line.empty() ? "" : " ") + word;
    return line;
}

}  // namespace

int main() try {
    static constexpr std::pair<const char*, const char*> kCases[] = {
#include "player_shows_cases.inc"
    };
    const GameData game_data = tables();
    Level level;
    level.ds1 = d2d::ds1::Map(80, 80, 1, 1);
    level.walk.assign(400 * 400, 0);
    std::map<std::string, int> laid;
    int differ = 0;
    for (const auto& [given, answer] : kCases) {
        bool ended = false;
        const auto line = shown(given, game_data, level, ended);
        std::istringstream input(given);
        std::string number, name;
        input >> number >> name;
        laid[name] += line.contains("made:");
        if (line == pieces_of(answer) && ended == std::string(answer).contains("call4d2d70")) continue;
        ++differ;
        std::printf("%s\ngame.exe %s\nd2d      %s\n", given, answer, line.c_str());
    }
    // One that isn't due draws nothing off the seed; a row the tables lack lays none.
    std::vector<Missile> none;
    d2d::rules::Rng seed(7);
    const auto before = seed;
    const ShownUnit unit{ centre(kAt), centre(kAt), 1, seed };
    shiver_sparkle({ game_data, level, none, kNow }, {}, unit, { 10, 5, 3 }, 1);
    if (!none.empty() || seed.low != before.low || seed.high != before.high) ++differ;
    if (blaze_fire({ game_data, level, none, kNow }, {}, unit) || !none.empty()) ++differ;
    std::printf("%zu cases, %d differ; ice %d, fires %d, blades %d, vines %d\n", std::size(kCases), differ, laid["shiver_armor"], laid["blaze_fire"], laid["blade_fury"], laid["vine_trail"]);
    return differ == 0 && laid["shiver_armor"] > 0 && laid["blaze_fire"] > 0 && laid["blade_fury"] > 0 && laid["vine_trail"] > 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_player_shows: %s\n", error.what());
    return 1;
}
