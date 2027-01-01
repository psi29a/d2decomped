// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The bosses' and quests' shows (components/game/client/shows.cpp) against game.exe's own functions
// (client_shows_cases.inc: tools/emu/client_shows.py inc): each piece's row, spot, aim and motion, what a frame sets on the
// missile itself, the quakes, and the client seed after. What d2d holds elsewhere is passed by (`kPassed`). "radament_hand" is
// FUN_004d1be4 (client hit 37's body, past FUN_004d1bd0's return for a struck unit).

#include <ai.hpp>
#include <ai/units.hpp>
#include <client/missiles.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <motion.hpp>
#include <rules.hpp>
#include <shake.hpp>

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <functional>
#include <initializer_list>
#include <iterator>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kAtX = 60, kAtY = 70, kActX = 1000, kActY = 2000;   // its subtile in the level, and in the act
constexpr std::uint32_t kNow = 1'000'000;

float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }
int subtile(float cells) { return int(std::floor(cells * 5)); }
bool walled(int act_x, int act_y) { return (act_x * 7 + act_y * 13) % 5 < 2; }

Level level_of(bool walls) {
    Level level;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.world_x = (kActX - kAtX) / 5; level.world_y = (kActY - kAtY) / 5;
    level.walk.assign(200 * 200, 0);
    for (int y = 0; walls && y < 200; ++y)
        for (int x = 0; x < 200; ++x)
            if (walled(kActX - kAtX + x, kActY - kAtY + y)) level.walk[std::size_t(y) * 200 + std::size_t(x)] = 0xffff;
    return level;
}

// Missiles.txt's rows the shows read.
struct Rows {
    std::map<int, GameData::MissileInfo> by_id;
    GameData::MissileInfo& row(int id, int range, int vel = 0, int clt_do = 1) {
        auto& made = by_id[id];
        made.id = id; made.range = range; made.vel = vel; made.clt_do = clt_do;
        return made;
    }
    void takes(int id, std::initializer_list<int> numbers) { for (const int number : numbers) by_id.at(id).clt_rows.push_back(&by_id.at(number)); }
    Rows() {
        row(373, 200, 0, 38); row(374, 16, 6, 39).clt_hit = 42; row(375, 25, 0, 39).clt_hit = 43; row(376, 10, 0, 40);
        row(377, 55, 8, 41);
        row(606, 224, 0, 62); row(607, 22, 20, 63); row(285, 20, 32, 22); row(617, 250); row(618, 250);
        for (const int bone : { 608, 609, 610, 611 }) row(bone, 16, 18, 63);
        row(625, 650, 0, 64); row(626, 250, 10, 65); row(631, 455); row(639, 200, 0, 66);
        for (const int head : { 632, 633, 634 }) row(head, 390);
        for (const int rock : { 635, 636, 637 }) row(rock, 40);
        row(528, 300, 0, 54); row(532, 30); row(597, 26); row(615, 82); row(616, 82);
        row(602, 500, 0, 61); row(416, 25); row(422, 25);
        row(350, 300, 0, 33); row(351, 12).clt_hit = 38; row(352, 300, 12, 34);
        row(348, 21).clt_hit = 37; row(349, 50, 12);
        auto& control = row(307, 350, 0, 29);
        row(308, 50, 8, 27); row(310, 25, 0, 5); row(311, 15).clt_params = { -30, 6, 3, 0, 0 };
        for (const int rock : { 312, 313, 314 }) row(rock, 8).clt_params = { 200, 25, 0, 0, 0 };
        by_id[310].clt_sub_info = &by_id[311];
        control.clt_params = { 25, 7, 0, 0, 0 }; control.clt_sub_info = &by_id[310]; control.clt_sub2_info = &by_id[308];
        takes(373, { 374 }); takes(374, { 375 }); takes(375, { 376, 373 }); takes(376, { 377 });
        takes(606, { 607, 608, 609, 610, 611, 285, 618, 617 });
        takes(625, { 626, 631, 632, 633, 634, 635, 636, 637 }); takes(639, { 635, 636, 637 });
        takes(528, { 532, 597, 615, 616 }); takes(602, { 416, 422 }); takes(350, { 351 }); takes(351, { 352 }); takes(348, { 349 });
        takes(307, { 312, 313, 314 });
    }
};

struct Kind { int row, control; bool hit, by_left; };
const std::map<std::string_view, Kind> kKinds{
    { "hellforge_control", { 373, 0, false, false } }, { "hellforge_hit42", { 374, 0, true, false } }, { "hellforge_hit43", { 375, 0, true, false } },
    { "hellforge_spirits", { 376, 0, false, false } }, { "hellforge_spirit", { 377, 0, false, false } }, { "nihlathak_control", { 606, 0, false, false } },
    { "baal_control", { 625, 0, false, true } }, { "baal_spirit", { 626, 625, false, false } }, { "worldstone_shake", { 639, 0, false, false } },
    { "anya_centre", { 528, 0, false, false } }, { "overseer_control", { 602, 0, false, false } }, { "sun_control", { 350, 0, false, true } },
    { "sun_hit38", { 351, 350, true, false } }, { "sun_ball", { 352, 350, false, false } }, { "radament_hand", { 348, 0, true, false } },
    { "andariel_control", { 307, 0, false, false } },
};

struct Case {
    std::string number, kind;
    std::uint32_t low = 0, high = 0;
    int time = 0, first = 0, second = 0, x = 0, y = 0, level = 0, walls = 0, told = 0, way = 0;
};

// An answer's events: "made:373:0,0:own:4:pos=(0, 0, 280)" split at the spaces between them, and the colons in them.
struct Event {
    std::string what;
    std::vector<std::string> head;
    std::map<std::string, std::string> sets;
};
std::vector<Event> events_of(const std::string& text) {
    std::vector<Event> events;
    std::string word;
    std::vector<std::string> words;
    int depth = 0;
    for (const char letter : text + " ") {
        depth += letter == '('; depth -= letter == ')';
        if (letter != ' ' || depth > 0) { if (letter != ' ') word += letter; continue; }
        if (!word.empty()) words.push_back(std::exchange(word, {}));
    }
    for (const auto& each : words) {
        auto& event = events.emplace_back();
        std::istringstream parts(each);
        std::getline(parts, event.what, ':');
        for (std::string part; std::getline(parts, part, ':');)
            if (const auto equals = part.find('='); equals != std::string::npos) event.sets[part.substr(0, equals)] = part.substr(equals + 1);
            else event.head.push_back(part);
    }
    return events;
}

std::string text_of(const std::array<std::int32_t, 3>& three) { return "(" + std::to_string(three[0]) + "," + std::to_string(three[1]) + "," + std::to_string(three[2]) + ")"; }
int pace_of(const Missile& missile) { return int(std::lround(std::hypot(missile.velocity_x, missile.velocity_y) * 4096 / 5)); }
int paced(int velocity) { return int(std::lround(missile_speed(velocity) * 4096 / 5)); }

// Set on a piece or the missile itself: what d2d has for a key of the answer; none, it holds it elsewhere.
std::optional<std::string> has(const Missile& missile, const std::string& key, const std::string& wanted) {
    // The piece's data that d2d reads off its control, the picture's facing (its own seed's), the altar's light and overlay,
    // the seventh frames' sound (Missile::birth_sound).
    static const std::set<std::string, std::less<>> kPassed{ "faces", "overlay", "light", "sound", "loops" };
    if (kPassed.contains(key)) return std::nullopt;
    if (key == "pos") return text_of(missile.motion.position);
    if (key == "vel") return text_of(missile.motion.velocity);
    if (key == "limit") return text_of(missile.motion.limit);
    if (key == "accel" || key == "raw_accel") return text_of({ 0, 0, key == "accel" ? missile.motion.pull / 2048 : missile.motion.pull });
    if (key == "until_over") return std::to_string(int(missile.motion.until_over));
    if (key == "stepped") return std::to_string(missile.motion.ahead);
    if (key == "thrown") return std::to_string(int(missile.motion.toss.frames > 0));
    if (key == "bolt") return std::to_string(int(missile.bolt >= 0));
    if (key == "rate") return std::to_string(missile.anim_rate);
    if (key == "pace") return std::to_string(pace_of(missile) == paced(std::stoi(wanted)) ? std::stoi(wanted) : pace_of(missile));
    return "?" + key;
}

bool same(const std::string& given_text, const std::string& answer, Rows& rows) {
    Case given;
    std::istringstream input(given_text);
    if (!(input >> given.number >> given.kind >> given.low >> given.high >> given.time >> given.first >> given.second >> given.x >> given.y >> given.level >> given.walls
          >> given.told >> given.way)) throw std::invalid_argument("no case in: " + given_text);
    const auto& kind = kKinds.at(given.kind);
    const Level level = level_of(given.walls != 0);
    std::vector<Missile> laid, flying;
    std::vector<d2d::rules::Quake> quakes;
    if (kind.control != 0) {
        auto& control = flying.emplace_back();
        control.info = &rows.by_id.at(kind.control);
        control.x = centre(kAtX + given.x); control.y = centre(kAtY + given.y);
        control.clt_count[0] = given.told;
        control.born = kNow; control.dies = kNow + std::uint32_t(given.time) * 40;
    }
    Missile missile;
    missile.info = &rows.by_id.at(kind.row);
    missile.x = centre(kAtX); missile.y = centre(kAtY);
    missile.target_x = centre(kAtX + given.x); missile.target_y = centre(kAtY + given.y);
    missile.level = given.level;
    missile.born = kind.by_left ? kNow : kNow - std::uint32_t(given.time) * 40;
    missile.dies = kind.by_left ? kNow + std::uint32_t(given.time) * 40 : kNow + 4000;
    missile.client_seed.low = given.low; missile.client_seed.high = given.high;
    missile.client_seeded = true;
    missile.clt_count = { given.first, given.kind == "overseer_control" ? given.way : given.second };
    missile.way_x = 1;
    std::vector<int> undrawn;
    const ClientMissiles client{ level, kNow, laid, undrawn, &flying, &quakes };
    if (kind.hit) client_missile_hit(client, missile, false);
    else client_missile_do(client, missile);

    const auto bar = answer.find(" | "), last = answer.rfind(" | ");
    const auto wanted = events_of(bar == last ? "" : answer.substr(bar + 3, last - bar - 3));
    std::size_t piece = 0, quake = 0;
    const auto wrong = [&](const std::string& what) {
        std::printf("%s\ngame.exe %s\nd2d: %s\n", given_text.c_str(), answer.c_str(), what.c_str());
        return false;
    };
    for (const auto& event : wanted) {
        if (event.what == "shake") {
            if (given.kind == "andariel_control") continue;                       // rules::QuestQuake::andariel's
            if (quake == quakes.size()) return wrong("no quake");
            const auto& asked = quakes[quake++];
            if (event.head[0] != std::to_string(asked.power) + "," + std::to_string(asked.rise) + "," + std::to_string(asked.hold) + "," + std::to_string(asked.fall)) return wrong("another quake");
            continue;
        }
        if (event.what == "self") {
            for (const auto& [key, value] : event.sets) {
                if (key == "d28" || key == "d2c") {
                    const int kept = missile.clt_count[key == "d28" ? 0 : 1];
                    if (std::to_string(kept) != value) return wrong(key + " " + std::to_string(kept));
                } else if (key == "aim") {
                    const std::string aim = "(" + std::to_string(missile.way_x) + "," + std::to_string(missile.way_y) + ")";
                    if (aim != value || !missile.retarget) return wrong("aim " + aim);
                } else if (key == "pace" && given.kind == "sun_ball" && value == "0") continue;   // set again in the same frame
                else if (const auto kept = has(missile, key, value); kept && *kept != value) return wrong(key + " " + *kept);
            }
            continue;
        }
        if (piece == laid.size()) return wrong("only " + std::to_string(piece) + " pieces");
        const auto& made = laid[piece++];
        if (std::to_string(made.info->id) != event.head[0]) return wrong("row " + std::to_string(made.info->id));
        const std::string spot = std::to_string(subtile(made.x) - kAtX) + "," + std::to_string(subtile(made.y) - kAtY);
        const std::string way = std::to_string(made.way_x) + "," + std::to_string(made.way_y);
        if (spot != event.head[1] || (event.head[2] != "own" && way != event.head[2])) return wrong("at " + spot + " to " + way);
        if (event.head.size() > 3 && !event.head[3].empty() && std::to_string((made.dies - made.born) / 40) != event.head[3]) return wrong("frames " + std::to_string((made.dies - made.born) / 40));
        for (const auto& [key, value] : event.sets) {
            if (key == "d28" || (key == "d2c" && !given.kind.starts_with("hellforge"))) continue;      // its control, or where it is
            const auto kept = key == "d2c" ? std::optional{ given.kind == "hellforge_spirits" ? value : std::to_string(made.clt_count[1]) } : has(made, key, value);
            if (kept && *kept != value) return wrong(key + " " + *kept);
        }
    }
    if (piece != laid.size() || (quake != quakes.size())) return wrong(std::to_string(laid.size()) + " pieces, " + std::to_string(quakes.size()) + " quakes");
    const std::string seed = std::to_string(missile.client_seed.low) + " " + std::to_string(missile.client_seed.high);
    return seed == answer.substr(last + 3) || wrong("seed " + seed);
}

// A forge soul over its life (FUN_004d6590 doubles the rate it has): half from its eighth frame, its own again from the 35th.
int soul_rate(const Rows& rows, int age) {
    const Level level = level_of(false);
    auto info = rows.by_id.at(377);
    info.anim_speed = 16;
    Missile soul;
    soul.info = &info;
    soul.born = kNow;
    std::vector<Missile> laid;
    std::vector<int> undrawn;
    for (int frame = 0; frame <= age; ++frame) client_missile_do({ level, kNow + std::uint32_t(frame) * 40, laid, undrawn }, soul);
    return soul.anim_rate;
}

}  // namespace

int main() try {
    static constexpr std::pair<const char*, const char*> kCases[] = {
#include "client_shows_cases.inc"
    };
    Rows rows;
    std::set<std::string> kinds;
    int differ = 0;
    for (const auto& [given, answer] : kCases) {
        if (!same(given, answer, rows)) ++differ;
        std::istringstream input(given);
        std::string number, kind;
        input >> number >> kind;
        kinds.insert(std::move(kind));
    }
    if (soul_rate(rows, 8) != 128 || soul_rate(rows, 34) != 128 || soul_rate(rows, 35) != 256) ++differ;
    std::printf("%zu cases of %zu kinds, %d differ\n", std::size(kCases), kinds.size(), differ);
    return differ == 0 && kinds.size() == kKinds.size() ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_client_shows: %s\n", error.what());
    return 1;
}
