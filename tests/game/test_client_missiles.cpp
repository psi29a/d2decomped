// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What only a client sees of a missile (components/game/client_missiles.cpp), against game.exe's own functions:
//   test_client_missiles            the recorded cases (client_missiles_cases.inc), then the rules round them
//   test_client_missiles CASES      d2d's lines for tools/emu/client_missiles.py's case file

#include "../case_input.hpp"

#include <ai.hpp>
#include <ai/units.hpp>
#include <client_missiles.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missile_flight.hpp>
#include <missiles.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <fstream>
#include <map>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kAtX = 60, kAtY = 70;
constexpr std::uint32_t kNow = 1'000'000;

float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }
int subtile(float cells) { return int(std::floor(cells * 5)); }

Level open_level() {
    Level level;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.walk.assign(200 * 200, 0);
    return level;
}

// The rows the cases read, as client_missiles.py lays them in game.exe's table.
struct Rows {
    std::map<int, GameData::MissileInfo> by_id;
    const GameData::MissileInfo* at(int id) {
        auto& row = by_id[id];
        row.id = id;
        if (row.range == 0) row.range = 25;
        return &row;
    }
    Rows() {
        at(265); by_id[265].rand_start = 5;
        for (const int id : { 42, 51, 52, 53, 54, 69, 104, 105, 115, 141, 163, 164, 165, 285, 286, 364 }) at(id);
        for (const int flies : { 141, 285 }) by_id[flies].vel = 8;
        const auto kind = [&](int id) -> GameData::MissileInfo& { at(id); return by_id[id]; };
        auto& cloud = kind(1); cloud.clt_do = 4; cloud.clt_params = { 6, 2, 6, 0, 0 }; cloud.clt_sub_info = at(141);
        auto& maker = kind(2); maker.clt_do = 6; maker.clt_params = { 4, 0, 0, 0, 0 };
        maker.clt_sub_info = at(69); maker.clt_sub2_info = at(104); maker.clt_sub3_info = at(105);
        auto& control = kind(4); control.clt_do = 21; control.clt_params = { 20, 0, 0, 0, 0 }; control.clt_sub_info = at(285);
        auto& bolt = kind(5); bolt.clt_do = 22; bolt.clt_params = { 3, 0, 0, 0, 0 }; bolt.clt_sub_info = at(286);
        auto& blasts = kind(6); blasts.clt_do = 28; blasts.clt_params = { 15, 0, 0, 0, 0 }; blasts.clt_sub_info = at(115);
        auto& cave = kind(363); cave.clt_do = 36; cave.clt_rows = { at(42), at(364) };
        auto& fireball = kind(62); fireball.clt_hit = 1; fireball.clt_hit_pars = { 3, 1, 0 }; fireball.clt_hit_subs[0] = at(265);
        auto& potion = kind(7); potion.clt_hit = 3; potion.clt_hit_subs[0] = at(51); potion.clt_rows = { at(52), at(53), at(54) };
        auto& immolation = kind(85); immolation.clt_hit = 12; immolation.clt_hit_pars = { 0, 75, 0 }; immolation.clt_hit_subs = { at(69), at(104), at(105), nullptr };
        auto& shard = kind(8); shard.clt_hit = 19; shard.clt_rows = { at(163), at(164), at(165) };
    }
};

struct Case {
    std::string number, kind;
    std::uint32_t low = 0, high = 0;
    int time = 0, way_x = 0, way_y = 0;
};

std::string line_of(const Level& level, Rows& rows, const Case& given) {
    static const std::map<std::string, int> kRow{ { "do4", 1 }, { "do6", 2 }, { "do20", 1 }, { "do21", 4 }, { "do22", 5 }, { "do28", 6 }, { "do36", 363 },
                                                  { "hit1", 62 }, { "hit3", 7 }, { "hit12", 85 }, { "hit19", 8 } };
    const auto row = kRow.find(given.kind);
    if (row == kRow.end()) throw std::invalid_argument("no kind " + given.kind);
    std::vector<Missile> laid;
    const ClientMissiles client{ level, kNow, laid };
    Missile missile;
    missile.info = rows.at(row->second);
    missile.x = centre(kAtX); missile.y = centre(kAtY);
    const bool by_left = given.kind == "do4" || given.kind == "do36";
    missile.born = by_left ? kNow : kNow - std::uint32_t(given.time) * 40;
    missile.dies = by_left ? kNow + std::uint32_t(given.time) * 40 : kNow + 40;
    missile.client_seed.low = given.low; missile.client_seed.high = given.high;
    missile.client_seeded = true;
    missile.way_x = given.way_x; missile.way_y = given.way_y;
    std::string out;
    const auto add = [&](const std::string& what, int first, int second, int third) {
        out += (out.empty() ? "" : " ") + what + " " + std::to_string(first) + " " + std::to_string(second) + " " + std::to_string(third);
    };
    if (given.kind == "do6") {
        Missile fire;
        fire.info = rows.at(69);
        fire_look(level, missile, fire);
        add(std::to_string((fire.look ? fire.look : fire.info)->id), 0, 0, fire.light == 0 ? 1 : 0);
    } else if (given.kind == "do20") {
        if (given.time < 6 && given.time % 2 == 0) std::tie(missile.way_x, missile.way_y) = d2d::rules::curled_way(missile.way_x, missile.way_y);
    } else if (given.kind.starts_with("do")) {
        client_missile_do(client, missile);
    } else {
        missile.clt_burn = std::pair{ 3, 100 };
        client_missile_hit(client, missile, false);
    }
    for (const auto& made : laid) {
        const bool flies = made.velocity_x != 0 || made.velocity_y != 0;
        const int extra = given.kind == "hit1" ? int(kNow - made.born) / 40 : given.kind == "hit12" ? int(made.dies - kNow) / 40 : 0;
        add(std::to_string(made.info->id), flies ? made.way_x : subtile(made.x) - kAtX, flies ? made.way_y : subtile(made.y) - kAtY, extra);
    }
    if (given.kind == "do20" || given.kind == "do22") add("way", missile.way_x, missile.way_y, 0);
    if (given.kind == "do21") add("count", missile.clt_count[0], 0, 0);
    return given.number + " " + given.kind + " | " + out + " | " + std::to_string(missile.client_seed.low) + " " + std::to_string(missile.client_seed.high);
}

Case parsed(const std::string& text) {
    std::istringstream input(text);
    Case given;
    if (!d2d::test::read_case(input, given.number, given.kind, given.low, given.high, given.time, given.way_x, given.way_y))
        throw std::invalid_argument("no case in: " + text);
    given.time = std::clamp(given.time, 0, 10000);
    return given;
}

void step(const Level& level, std::vector<Missile>& missiles, std::uint32_t now) {
    std::array<Foe, 1> nobody{};
    d2d::rules::Rng rng{ 7 };
    missiles_update(level, missiles, std::span<Foe>(nobody.data(), 0), rng, now, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
}

// A maker's fires (do 6) wear the three looks a third each, one in four lit.
void looks(const Level& level, Rows& rows) {
    std::map<int, int> seen;
    int lit = 0;
    Missile maker;
    maker.info = rows.at(2);
    maker.x = maker.y = centre(50);
    for (int made = 0; made < 3000; ++made) {
        Missile fire;
        fire.info = rows.at(69);
        fire_look(level, maker, fire);
        ++seen[(fire.look ? fire.look : fire.info)->id];
        lit += fire.light != 0;
    }
    assert(seen.size() == 3 && std::ranges::all_of(seen, [](const auto& look) { return look.second > 850 && look.second < 1150; }));
    assert(lit > 650 && lit < 850);
}

// In the frame loop: the sights go off once, at the missile's end; nothing of the server's alone (`unseen`) shows.
void in_flight(const Level& level, Rows& rows) {
    auto& shard = rows.by_id[8];
    shard.always_explode = true;
    for (const bool unseen : { false, true }) {
        std::vector<Missile> missiles;
        auto& falling = missiles.emplace_back();
        falling.info = &shard;
        falling.x = falling.y = centre(50);
        falling.dies = 80;
        falling.visual_only = !unseen; falling.unseen = unseen;
        for (std::uint32_t now = 40; now <= 200; now += 40) step(level, missiles, now);
        assert(missiles.size() == (unseen ? 0u : 1u));
        if (!unseen) assert(missiles[0].visual_only && missiles[0].born == 80 && missiles[0].info->id >= 163 && missiles[0].info->id <= 165);
    }
    // A bone spear's trail (do 18, FUN_004d4590) on each new subtile of its flight, facing its way.
    GameData::MissileInfo spear, trail;
    trail.range = 8;
    spear.clt_do = 18; spear.range = 40; spear.clt_sub_info = &trail; spear.vel = spear.max_vel = 24;
    std::vector<Missile> missiles;
    auto& flying = missiles.emplace_back();
    flying.info = &spear;
    flying.x = flying.y = centre(20);
    flying.velocity_x = missile_speed(spear, 1);
    flying.aim_at = std::pair{ centre(90), centre(20) };
    flying.dir = 5;
    flying.dies = 40 * 40;
    flying.visual_only = true;
    int trails = 0;
    for (std::uint32_t now = 40; now <= 20 * 40; now += 40) {
        step(level, missiles, now);
        for (const auto& made : missiles)
            if (made.info == &trail && made.born == now) { ++trails; assert(made.dir == 5 && subtile(made.y) == 20); }
    }
    assert(trails >= 18 && trails <= 20);                               // over a subtile a frame: one trail each
}

// A sub the server's hit function lays there too isn't laid twice (hit 55: a volcano's debris).
void once(const Level& level) {
    GameData::MissileInfo rock, blast, fire;
    rock.clt_hit = 55; rock.clt_hit_subs = { &blast, &fire, nullptr, nullptr };
    for (const bool servers : { false, true }) {
        rock.hit_sub_info = servers ? &fire : nullptr;
        std::vector<Missile> laid;
        Missile missile;
        missile.info = &rock;
        missile.x = missile.y = centre(50);
        client_missile_hit({ level, kNow, laid }, missile, false);
        assert(laid.size() == (servers ? 1u : 2u) && laid[0].info == &blast);
    }
}

}  // namespace

int main(int argc, char** argv) try {
    const Level level = open_level();
    Rows rows;
    if (argc > 1) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error(std::string("can't open the case file ") + argv[1]);
        for (std::string text; std::getline(input, text);) std::printf("%s\n", line_of(level, rows, parsed(text)).c_str());
        return 0;
    }
    static constexpr std::pair<const char*, const char*> kCases[] = {
#include "client_missiles_cases.inc"
    };
    for (const auto& [given, wanted] : kCases) {
        const std::string got = line_of(level, rows, parsed(given));
        if (got != wanted) {
            std::printf("game.exe %s\nd2d      %s\n", wanted, got.c_str());
            return 1;
        }
    }
    looks(level, rows);
    in_flight(level, rows);
    once(level);
    std::printf("OK: %zu cases as game.exe's, looks, trails and ends\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_client_missiles: %s\n", error.what());
    return 1;
}
