// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What a client shows of a monster's cast (components/game/monster_shows.cpp) against game.exe's own functions
// (monster_shows_cases.inc: tools/emu/client_shows.py inc): each piece's row, spot, way, frames, delay, rate and motion,
// the quake, and the client seed after.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monster_shows.hpp>
#include <rules.hpp>
#include <shake.hpp>
#include <skills.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <functional>
#include <iterator>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kAt = 100;
constexpr std::uint32_t kNow = 1'000'000;

float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }
int subtile(float cells) { return int(std::floor(cells * 5)); }

struct Kind { int start = 0, land = 0; std::array<std::string, 3> rows; };
const std::map<std::string, Kind, std::less<>> kKinds{
    { "regurgitator", { 0, 63, { "corpseexplosion", "bigblood1", "" } } }, { "hell_meteor", { 44, 0, {} } }, { "teleport_from", { 48, 0, { "imp teleport", "", "" } } },
    { "vine_attack", { 49, 0, { "vine beast attack", "vines", "" } } }, { "stomp", { 0, 75, {} } }, { "death_maul", { 0, 76, { "death mauler", "death mauler trail", "" } } },
    { "fenris_rage", { 0, 79, { "corpseexplosion", "", "" } } }, { "maggot_up", { 32, 0, { "dirt pile", "sand pile", "" } } },
    { "breath", { 0, 54, { "fetishinferno1", "fetishinferno2", "" } } }, { "diablight", { 0, 56, { "diablight", "", "" } } },
    { "imp_breath", { 0, 71, { "impinfernoflame1", "impinfernoflame2", "" } } },
};

GameData tables() {
    GameData made;
    made.skills.rows.resize(1);                                                     // row 0, whose calcs Imp Inferno's are here
    made.skills.rows[0].id = 0;
    const auto row = [&](const char* name, int id, int range, int vel = 0) {
        auto& info = made.missiles[name];
        info.name = name; info.id = id; info.range = range; info.vel = vel;
    };
    row("corpseexplosion", 115, 13); row("bigblood1", 20, 128, 3); row("hellmeteordown", 336, 225); row("hellmeteorball", 337, 225);
    row("hellmeteorup", 335, 50); row("hellmeteorlaunch1", 333, 22); row("hellmeteorlaunch2", 334, 22); row("imp teleport", 451, 14, 1);
    row("vine beast attack", 469, 75); row("vines", 471, 20, 7); row("death mauler", 502, 60); row("death mauler trail", 503, 36);
    row("dirt pile", 322, 128); row("sand pile", 76, 128);
    row("fetishinferno1", 144, 30, 12); row("fetishinferno2", 145, 30, 12); row("diablight", 172, 30, 20);
    for (const char* flame : { "fetishinferno1", "fetishinferno2" }) made.missiles[flame].param2 = 7;
    made.missiles["diablight"].param2 = 30;
    row("impinfernoflame1", 398, 80, 20); row("impinfernoflame2", 399, 80, 20);
    for (const char* flame : { "impinfernoflame1", "impinfernoflame2" }) made.missiles[flame].param2 = 16;
    for (const char* flame : { "fetishinferno1", "fetishinferno2", "diablight", "impinfernoflame1", "impinfernoflame2" }) made.missiles[flame].anim_len = 15;
    made.missiles["death mauler trail"].param1 = 6; made.missiles["death mauler trail"].param2 = 4;
    return made;
}

std::string text_of(const std::array<std::int32_t, 3>& three) { return "(" + std::to_string(three[0]) + ", " + std::to_string(three[1]) + ", " + std::to_string(three[2]) + ")"; }

// "made:336:19,16:own::pos=(0, 0, 5625)": its head's fields and its keys.
struct Event { std::vector<std::string> head; std::map<std::string, std::string, std::less<>> sets; };
std::vector<Event> events_of(const std::string& text) {
    std::vector<Event> events;
    std::string field;
    int depth = 0;
    const auto close = [&] {
        if (events.empty()) events.emplace_back();
        if (const auto equals = field.find('='); equals != std::string::npos) events.back().sets[field.substr(0, equals)] = field.substr(equals + 1);
        else events.back().head.push_back(field);
        field.clear();
    };
    for (const char letter : text) {
        depth += letter == '('; depth -= letter == ')';
        if (depth == 0 && letter == ':') close();
        else if (depth == 0 && letter == ' ') { close(); events.emplace_back(); }
        else field += letter;
    }
    if (!text.empty()) close();
    return events;
}

std::string way_of(const Event& event) { return event.head.size() > 3 ? event.head[3] : ""; }

bool same(const std::string& given, const std::string& answer, const GameData& game_data, const Level& level) {
    std::istringstream input(given);
    std::string number, name;
    std::uint32_t low = 0, high = 0;
    int time = 0, first = 0, second = 0, to_x = 0, to_y = 0, lvl = 0, walls = 0, told = 0;
    if (!(input >> number >> name >> low >> high >> time >> first >> second >> to_x >> to_y >> lvl >> walls >> told)) throw std::invalid_argument("no case in: " + given);
    const auto& kind = kKinds.at(name);
    d2d::rules::Skill skill;
    skill.clt_st_func = kind.start; skill.clt_do_func = kind.land; skill.clt_missile_abc = kind.rows;
    skill.id = 0;
    if (kind.land == 71) {                                                        // the oracle's cltcalc1 and 2
        skill.clt_calc[0] = d2d::rules::compile_calc("8", game_data.skills.names);
        skill.clt_calc[1] = d2d::rules::compile_calc("4", game_data.skills.names);
    }
    d2d::rules::Rng seed;
    seed.low = low; seed.high = high;
    std::vector<Missile> laid;
    std::vector<d2d::rules::Quake> quakes;
    const SightLayer sights{ game_data, level, laid, kNow };
    const MonsterCast cast{ centre(kAt), centre(kAt), kAt + to_x, kAt + to_y, lvl, 24, kind.land == 71 ? told : 0 };
    monster_start_shows(sights, skill, cast);
    monster_do_shows(sights, skill, cast, client_breathes(skill) ? 0 : 96, seed, quakes);

    const auto wrong = [&](const std::string& what) {
        std::printf("%s\ngame.exe %s\nd2d: %s\n", given.c_str(), answer.c_str(), what.c_str());
        return false;
    };
    const auto bar = answer.find(" | "), last = answer.rfind(" | ");
    std::size_t piece = 0, quake = 0;
    for (const auto& event : events_of(bar == last ? "" : answer.substr(bar + 3, last - bar - 3))) {
        if (event.head[0] == "self") continue;                                     // its path's aim
        if (event.head[0] == "shake") {
            if (quake == quakes.size()) return wrong("no quake");
            const auto& asked = quakes[quake++];
            const auto values = std::to_string(asked.power) + "," + std::to_string(asked.rise) + "," + std::to_string(asked.hold) + "," + std::to_string(asked.fall);
            if (values != event.head[1]) return wrong("quake " + values);
            continue;
        }
        if (event.head[1] == "471") continue;                                      // the vines: the server's own are shown
        if (piece == laid.size()) return wrong("only " + std::to_string(piece) + " pieces");
        const auto& made = laid[piece++];
        const auto spot = std::to_string(subtile(made.x) - kAt) + "," + std::to_string(subtile(made.y) - kAt);
        if (std::to_string(made.info->id) != event.head[1] || spot != event.head[2]) return wrong(made.info->name + " at " + spot);
        if (const auto& way = event.head[3]; way != "own" && way != "0,0") {
            const auto comma = way.find(',');
            const auto aim = offset_target(made.x, made.y, std::stoi(way.substr(0, comma)), std::stoi(way.substr(comma + 1)));
            if (!made.aim_at || *made.aim_at != aim) return wrong(made.info->name + " goes another way");
        }
        const int waits = int(made.born - kNow) / 40, ends = int(made.dies - kNow) / 40;
        if (event.head.size() > 4 && !event.head[4].empty() && std::to_string(ends) != event.head[4]) return wrong("ends " + std::to_string(ends));
        for (const auto& [key, value] : event.sets) {
            std::string kept = "not checked";
            if (key == "pos") kept = text_of(made.motion.position);
            else if (key == "vel") kept = text_of(made.motion.velocity);
            else if (key == "rate") kept = std::to_string(made.anim_rate);
            else if (key == "stepped") kept = value;                                     // a step of a motion not set yet
            else if (key == "points") kept = value;                                      // its path's length, over before its frames
            else if (key == "unlit") kept = value;                                       // below, lit ones too
            else if (key == "pace") {
                const float speed = missile_speed(std::stoi(value) * 75 / 100), goes = std::hypot(made.velocity_x, made.velocity_y);
                kept = std::abs(goes - speed) < 0.001f || way_of(event) == "0,0" ? value : std::to_string(goes);
            }
            else if (key == "held") kept = std::to_string(ends - waits);
            else if (key == "face") kept = std::to_string(made.info->id == 502 ? 24 : made.dir);
            else if (key == "hidden") kept = waits > 0 || event.head[4] == event.sets.at("held") ? "1" : "0";   // one that isn't late shows at its first step
            else if (key == "faces") kept = event.sets.contains("then") ? "1" : "0";   // its way, till the callback below turns it
            else if (key == "then" && value == "4c7470") {                              // on the next diagonal, as the gore's seed goes round them
                static constexpr std::array<std::string_view, 4> kWays{ "-16,-16", "-16,16", "16,16", "16,-16" };
                const auto way = std::ranges::find(kWays, event.head[3]) - kWays.begin();
                kept = made.dir == int((way + 1) & 3) * 16 ? value : "dir " + std::to_string(made.dir);
            }
            if (kept != value) return wrong(key + " " + kept);
        }
        if (client_breathes(skill) && (made.light == 0) != event.sets.contains("unlit")) return wrong(made.light == 0 ? "unlit" : "lit");
    }
    if (piece != laid.size() || quake != quakes.size()) return wrong(std::to_string(laid.size()) + " pieces, " + std::to_string(quakes.size()) + " quakes");
    const auto after = std::to_string(seed.low) + " " + std::to_string(seed.high);
    return after == answer.substr(last + 3) || wrong("seed " + after);
}

}  // namespace

int main() try {
    static constexpr std::pair<const char*, const char*> kCases[] = {
#include "monster_shows_cases.inc"
    };
    const GameData game_data = tables();
    Level level;
    level.id = 50;                                                                  // Act II, as the maggot's cases
    level.ds1 = d2d::ds1::Map(80, 80, 1, 1);
    level.walk.assign(400 * 400, 0);
    std::set<std::string> kinds;
    int differ = 0;
    for (const auto& [given, answer] : kCases) {
        if (!same(given, answer, game_data, level)) ++differ;
        std::istringstream input(given);
        std::string number, name;
        input >> number >> name;
        kinds.insert(std::move(name));
    }
    // Elsewhere the maggot throws up dirt.
    level.id = 80;
    std::vector<Missile> laid;
    d2d::rules::Skill maggot;
    maggot.clt_st_func = 32; maggot.clt_missile_abc = { "dirt pile", "sand pile", "" };
    monster_start_shows({ game_data, level, laid, kNow }, maggot, { centre(kAt), centre(kAt), kAt, kAt, 1, 0 });
    if (laid.size() != 1 || laid[0].info->name != "dirt pile") ++differ;
    std::printf("%zu cases of %zu kinds, %d differ\n", std::size(kCases), kinds.size(), differ);
    return differ == 0 && kinds.size() == kKinds.size() ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_shows: %s\n", error.what());
    return 1;
}
