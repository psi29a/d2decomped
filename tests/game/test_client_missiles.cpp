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
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missile_flight.hpp>
#include <missile_hits.hpp>
#include <missiles.hpp>
#include <rules.hpp>
#include <skills.hpp>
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
#include <optional>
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
        for (const int id : { 42, 51, 52, 53, 54, 69, 104, 105, 115, 141, 163, 164, 165, 181, 285, 286, 364 }) at(id);
        for (const int flies : { 141, 285, 354, 365, 380, 382, 417, 456 }) by_id[flies].vel = 8;
        for (const int stands : { 11, 12, 88, 89, 344, 345, 366, 423, 454, 455, 482, 483, 484, 500, 591, 604, 621 }) at(stands);
        by_id[417].vel = 6; by_id[417].range = 15;
        const auto kind = [&](int id) -> GameData::MissileInfo& { at(id); return by_id[id]; };
        auto& cloud = kind(1); cloud.clt_do = 4; cloud.clt_params = { 6, 2, 6, 0, 0 }; cloud.clt_sub_info = at(141);
        auto& maker = kind(2); maker.clt_do = 6; maker.clt_params = { 4, 0, 0, 0, 0 };
        maker.clt_sub_info = at(69); maker.clt_sub2_info = at(104); maker.clt_sub3_info = at(105);
        auto& curse = kind(9); curse.clt_do = 17; curse.clt_params = { 7, 0, 0, 0, 0 };
        auto& control = kind(4); control.clt_do = 21; control.clt_params = { 20, 0, 0, 0, 0 }; control.clt_sub_info = at(285);
        auto& bolt = kind(5); bolt.clt_do = 22; bolt.clt_params = { 3, 0, 0, 0, 0 }; bolt.clt_sub_info = at(286);
        auto& blasts = kind(6); blasts.clt_do = 28; blasts.clt_params = { 15, 0, 0, 0, 0 }; blasts.clt_sub_info = at(115);
        auto& cave = kind(363); cave.clt_do = 36; cave.clt_rows = { at(42), at(364) };
        auto& fireball = kind(62); fireball.clt_hit = 1; fireball.clt_hit_pars = { 3, 1, 0 }; fireball.clt_hit_subs[0] = at(265);
        auto& queen = kind(1012); queen.clt_do = 35; queen.clt_rows = { at(354) };
        auto& izual = kind(379); izual.clt_do = 42; izual.range = 200; izual.param1 = 25; izual.param2 = 150; izual.clt_rows = { at(380), at(382) };
        auto& glob = kind(10); glob.clt_hit = 39; glob.clt_rows = { at(11), at(12) };
        auto& rock = kind(1013); rock.clt_hit = 41; rock.clt_rows = { at(365), at(366) };
        auto& cold = kind(1014); cold.clt_hit = 48; cold.clt_rows = { at(88), at(89), at(417) };
        auto& meteor = kind(1015); meteor.clt_hit = 50; meteor.clt_hit_pars = { 10, 15, 0 }; meteor.clt_hit_subs = { at(456), at(423), nullptr, nullptr };
        auto& spike = kind(96); spike.clt_hit = 14; spike.clt_hit_subs = { at(88), at(89), nullptr, nullptr };
        for (const int melts : { 272, 273, 274, 1417 }) { auto& ice = kind(melts); ice.clt_hit = 31; ice.clt_rows = { at(melts == 272 ? 344 : 345) }; }
        auto& firehead = kind(277); firehead.clt_hit = 32; firehead.clt_hit_pars = { 1, 2, 0 }; firehead.clt_hit_subs = { at(42), at(265), nullptr, nullptr };
        auto& boulder = kind(452); boulder.clt_hit = 52; boulder.clt_hit_pars = { 10, 15, 0 }; boulder.clt_hit_subs = { at(454), at(456), at(455), nullptr };
        auto& debris = kind(16); debris.clt_hit = 55; debris.clt_hit_subs = { at(482), at(483), at(484), nullptr };
        auto& vine = kind(499); vine.clt_hit = 56; vine.clt_hit_subs[0] = at(500);
        auto& spawn = kind(550); spawn.clt_hit = 57; spawn.clt_hit_pars = { 10, 20, 0 }; spawn.clt_hit_subs[0] = at(591);
        auto& nihlathak = kind(603); nihlathak.clt_hit = 60; nihlathak.clt_hit_pars = { 85, 0, 0 }; nihlathak.clt_hit_subs = { at(604), at(621), nullptr, nullptr };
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

// The casts' sights (client_casts.cpp): each one's row, its start off the caster's subtile and its aim off that.
std::string cast_line(const Case& given) {
    GameData data;
    for (const auto& [name, id] : { std::pair{ "small1", 18 }, std::pair{ "small2", 19 }, std::pair{ "small3", 20 }, std::pair{ "small4", 21 }, std::pair{ "body", 115 },
                                    std::pair{ "blast", 42 }, std::pair{ "light", 151 }, std::pair{ "cast", 218 }, std::pair{ "fire", 556 } }) {
        auto& row = data.missiles[name];
        row.name = name; row.id = id; row.range = 20; row.vel = 3;
    }
    data.missiles["body"].sub = "small3"; data.missiles["body"].sub2 = "small4";
    data.monsters.types.resize(1);
    data.monsters.types[0].small = given.time % 3 == 0; data.monsters.types[0].large = given.time % 3 == 1;
    Level level = open_level();
    World world(&data, -1, -1);
    world.level = &level;
    auto& fight = world.fight;
    d2d::rules::Rng seed;
    seed.low = given.low; seed.high = given.high;
    d2d::rules::Skill skill;
    const int to_x = kAtX + given.way_x, to_y = kAtY + given.way_y;
    if (given.kind == "bone") {
        skill.clt_st_func = 19; skill.clt_missile_abc = { "", "", "cast" };
        fight.start_sights(skill, 1, centre(kAtX), centre(kAtY), centre(to_x), centre(to_y), 0);
    } else if (given.kind == "blood") {
        skill.clt_do_func = 34; skill.clt_missile_abc = { "small1", "", "" };
        UnitState striker;
        striker.x = centre(kAtX); striker.y = centre(kAtY);
        fight.blood_sight(skill, 1, striker, 3, seed, 0);
    } else if (given.kind == "gore") {
        skill.clt_do_func = 32; skill.clt_missile_abc = { "body", "blast", "light" };
        Monster corpse;
        corpse.type = 0;
        corpse.unit.x = centre(to_x); corpse.unit.y = centre(to_y);
        fight.corpse_sights(skill, 1, corpse, seed, 0);
    } else {
        skill.clt_missile_abc = { "", "fire", "" };
        fight.release_sights(skill, 1, 4, centre(to_x), centre(to_y), 0);
    }
    std::string out;
    for (const auto& made : fight.pending) {
        const int from_x = subtile(made.x), from_y = subtile(made.y);
        const int aim_x = made.aim_at ? subtile(made.aim_at->first) - from_x : 0, aim_y = made.aim_at ? subtile(made.aim_at->second) - from_y : 0;
        for (const int value : { made.info->id, from_x - kAtX, from_y - kAtY, aim_x, aim_y }) out += (out.empty() ? "" : " ") + std::to_string(value);
    }
    return given.number + " " + given.kind + " | " + out + " | " + std::to_string(seed.low) + " " + std::to_string(seed.high);
}

void step(const Level& level, std::vector<Missile>& missiles, std::uint32_t now) {
    std::array<Foe, 1> nobody{};
    d2d::rules::Rng rng{ 7 };
    missiles_update(level, missiles, std::span<Foe>(nobody.data(), 0), rng, now, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                    [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {});
}

// The functions the client and the server both have (client_missiles.py's SHARED): d2d runs one of them for both, on
// the server's columns, so each is run here where the game runs it, on a row with the client's values in those.
constexpr std::array kShared{ "do3", "do16", "do19", "do49", "do50", "do52", "do56", "hit2", "hit16", "hit25", "hit28", "hit29", "hit30", "hit47", "hit62" };

std::string shared_line(const Case& given) {
    const std::string& kind = given.kind;
    const int lvl = given.time % 30 + 1, wide = std::abs(given.way_x);
    const bool odd = given.way_x % 2 != 0;
    GameData data;
    const auto named = [&](const char* name, int id) -> GameData::MissileInfo& {
        auto& row = data.missiles[name];
        row.name = name; row.id = id; row.range = 60; row.vel = 8; row.anim_len = 1000;
        return row;
    };
    auto &info = named("own", 1), &sub = named("sub", 2), &second = named("second", 3);
    const auto lays = [&](int sub_id) { sub.id = sub_id; info.sub = info.hit_sub = "sub"; info.subs[0] = info.hit_sub_info = &sub; };
    // The loops: a sub that wraps two frames a loop, so its Range over its row's tells them.
    sub.sub_loop = 1; sub.sub_start = 10; sub.sub_stop = 12;
    if (kind == "do3") { info.clt_do = 3; info.srv_do = 2; sub.id = 221; info.clt_sub_info = &sub; info.clt_calc.code = { { d2d::rules::Calc::Const, odd ? 1 : 0 } }; }
    if (kind == "do16") { lays(180); info.srv_do = 12; }
    if (kind == "do19") { lays(261); info.srv_do = 15; info.param1 = 2; info.param2 = 19; }
    if (kind == "do49") { lays(472); info.srv_do = 26; info.param1 = 9; }
    if (kind == "do50") { lays(481); info.srv_do = 28; info.param1 = 3; info.param2 = 4; info.param3 = 2; info.param4 = 128; info.clt_params[4] = 30; }
    if (kind == "do52") { lays(518); info.srv_do = 31; }
    if (kind == "do56") { lays(654); second.id = 655; info.subs[1] = &second; info.srv_do = 34; info.param1 = 25; info.param2 = 3; info.param3 = 45; }
    if (kind == "hit2") { lays(44); info.hit_func = 2; info.hit_par1 = given.time % 4; info.hit_par2 = wide % 4; info.hit_par3 = 3; sub.param1 = 20; sub.param2 = 14; }
    if (kind == "hit16") { info.id = 93; info.hit_func = 12; info.hit_par1 = 10; info.collide_kill = true; }
    if (kind == "hit25") { lays(207); info.hit_func = 20; info.hit_par1 = 9; info.hit_par2 = 2; }
    if (kind == "hit28") { lays(50); info.hit_func = 25; info.hit_par1 = given.time % 4; sub.param1 = 20; }
    if (kind == "hit29") { lays(250); info.hit_func = 26; sub.clt_hit = 29; second.id = 251; sub.clt_hit_subs[0] = &second; }
    if (kind == "hit30") { lays(262); info.hit_func = 29; info.hit_par1 = 4; }
    if (kind == "hit47") { lays(412); info.hit_func = 40; info.always_explode = true; second.id = 413; info.clt_hit = 47; info.clt_hit_subs[1] = &second; }
    if (kind == "hit62") { lays(656); info.hit_func = 58; info.hit_par1 = 10; }
    for (int id = 0; id < 40; ++id) {
        auto& skill = data.skills.rows.emplace_back();
        skill.id = id;
        skill.calc[0].code = { { d2d::rules::Calc::Const, (id * 7 + 3) % 23 - 2 } };
    }
    data.monsters.types.resize(1);
    Level level = open_level();
    const int at_x = kAtX + (kind == "do56" || kind == "hit62" ? wide : 0);
    Missile missile;
    missile.info = &info; missile.skill = 5; missile.level = lvl;
    missile.x = centre(at_x); missile.y = centre(kAtY);
    missile.subtile_x = odd ? 0 : at_x; missile.subtile_y = kAtY;
    missile.way_x = given.way_x; missile.way_y = given.way_y;
    missile.seed = d2d::rules::Rng{};
    missile.seed->low = given.low; missile.seed->high = given.high;
    missile.client_seeded = true;
    const bool by_passed = kind == "do19" || kind == "do49" || kind == "do50", by_age = kind == "do56";
    // The case's time is FUN_0064a3b0's frames passed; in Fight::missile_tick the first run, none passed, is at age 1.
    missile.born = by_age || by_passed ? kNow - std::uint32_t(given.time + (by_passed ? 1 : 0)) * 40 : kNow;
    missile.dies = kNow + 100 * 40;
    std::vector<Missile> made;
    std::string out;
    const auto add = [&](const std::string& what, int first, int second_value, int third) {
        out += (out.empty() ? "" : " ") + what + " " + std::to_string(first) + " " + std::to_string(second_value) + " " + std::to_string(third);
    };
    int next_turn = 0;
    d2d::rules::Rng after{};
    after.low = given.low; after.high = given.high;
    if (kind == "do3") {
        std::vector<int> undrawn;
        missile.trail_loops = trail_loops_of(data, info, missile.skill, lvl);
        missile.flight.crossed.emplace_back();
        client_missile_do({ level, kNow, made, undrawn }, missile);
    } else if (kind == "do16" || kind == "do56" || kind == "hit28" || kind == "hit47" || kind == "hit62") {   // a monster's
        missile.owner = 7;
        if (kind.starts_with("hit")) missile.dies = kNow;
        if (kind == "hit47") {
            missile.aim_at = std::pair{ centre(at_x + given.way_x), centre(kAtY + given.way_y) };
            missile.hit_count = d2d::rules::burst_count(lvl, 8, 2, std::nullopt);
        }
        std::vector<Missile> missiles;
        missiles.push_back(std::move(missile));
        missiles[0].client_seed = after;
        step(level, missiles, kNow);
        if (kind == "do16") after = missiles[0].client_seed;
        for (auto& laid : missiles)
            if (laid.info != &info) made.push_back(std::move(laid));
        if (kind == "hit47")                                     // its seed: set from its target, then two draws a spike
            static_cast<void>(d2d::rules::scatter_targets(after, { at_x, kAtY }, { at_x + given.way_x, kAtY + given.way_y }, 8 + 2 * (lvl - 1), (8 + 2 * (lvl - 1)) / 4));
    } else {                                                      // a player's
        World world(&data, -1, -1);
        world.level = &level;
        auto& fight = world.fight;
        missile.friendly = true;
        missile.caster = world.fight.actor->id;
        world.actor->player.x = centre(kAtX); world.actor->player.y = centre(kAtY);
        const auto stands = [&](int off_x, int off_y) {
            auto& monster = fight.monsters.emplace_back();
            monster.type = 0; monster.id = int(fight.monsters.size()); monster.hit_points = monster.stats.hit_points = 1'000'000;
            monster.unit.x = centre(kAtX + off_x); monster.unit.y = centre(kAtY + off_y);
        };
        if (kind.starts_with("do")) {
            if (kind == "do19") missile.turn = wide;
            if (kind == "do50") missile.data = std::uint32_t(given.way_x);
            fight.missiles.push_back(std::move(missile));
            fight.missile_tick(kNow);
            made = fight.pending;
            if (kind == "do19") next_turn = fight.missiles[0].turn;
            if (kind == "do50") after = *fight.missiles[0].seed;
        } else if (kind == "hit16") {
            stands(0, 0); stands(given.way_x, given.way_y);
            missile.hops = given.time % 3;
            fight.skill_missile_hits(missile, 0, kNow);
            made = fight.pending;
        } else {
            if (kind == "hit25") { stands(2, 1); stands(given.way_x / 2, given.way_y / 2); stands(given.way_x, given.way_y); }   // the room's list: newest first
            fight.burst(missile, kNow);
            made = fight.pending;
            if (kind == "hit29") {
                std::vector<int> undrawn;
                Missile totem = made.front();
                client_missile_hit({ level, kNow, made, undrawn }, totem, false);
            }
        }
    }
    for (const auto& piece : made) {
        const int from_x = subtile(piece.x), from_y = subtile(piece.y), whole = int(piece.dies - piece.born) / 40;
        if (from_x != at_x || from_y != kAtY) throw std::runtime_error(given.kind + ": not from where it is");
        const bool flies = piece.velocity_x != 0 || piece.velocity_y != 0;
        const int aim_x = flies && piece.aim_at ? subtile(piece.aim_at->first) - from_x : 0, aim_y = flies && piece.aim_at ? subtile(piece.aim_at->second) - from_y : 0;
        const int loops = (whole - 60) / 2, velocity = int(std::lround(std::hypot(piece.velocity_x, piece.velocity_y) * 4096 / 5));
        int extra = 0;
        if (kind == "do3") extra = loops;
        else if (kind == "do16") extra = piece.light == 0;
        else if (kind == "do50") extra = piece.motion.toss.height;
        else if (kind == "hit2" || kind == "hit28") extra = velocity * 100 + loops;
        else if (kind == "hit16") extra = piece.hops;
        else if (kind == "hit29") extra = whole;
        add(std::to_string(piece.info->id), aim_x, aim_y, extra);
    }
    if (kind == "do19") add("way", next_turn, 0, 0);
    if (kind == "do56" || kind == "hit62") after.low = after.high = 0;
    return given.number + " " + given.kind + " | " + out + " | " + std::to_string(after.low) + " " + std::to_string(after.high);
}

std::string line_of(const Level& level, Rows& rows, const Case& given) {
    if (std::ranges::contains(kShared, given.kind)) return shared_line(given);
    if (given.kind == "bone" || given.kind == "blood" || given.kind == "gore" || given.kind == "fists") return cast_line(given);
    static const std::map<std::string, int> kRow{ { "do4", 1 }, { "do6", 2 }, { "do17", 9 }, { "do20", 1 }, { "do21", 4 }, { "do22", 5 }, { "do28", 6 }, { "do36", 363 },
                                                  { "hit1", 62 }, { "hit3", 7 }, { "hit12", 85 }, { "hit19", 8 },
                                                  { "do35", 1012 }, { "do42", 379 }, { "hit39", 10 }, { "hit41", 1013 }, { "hit48", 1014 }, { "hit50", 1015 },
                                                  { "hit14", 96 }, { "hit31", 272 }, { "hit32", 277 }, { "hit52", 452 }, { "hit55", 16 }, { "hit56", 499 }, { "hit57", 550 }, { "hit60", 603 } };
    static constexpr std::array kMelts{ 272, 273, 274, 1417 };
    const auto row = kRow.find(given.kind);
    if (row == kRow.end()) throw std::invalid_argument("no kind " + given.kind);
    std::vector<Missile> laid;
    std::vector<int> undrawn;
    const ClientMissiles client{ level, kNow, laid, undrawn };
    Missile missile;
    missile.info = rows.at(given.kind == "hit31" ? kMelts[std::size_t(given.time % 4)] : row->second);
    if (given.kind == "hit31" || given.kind == "hit56") missile.dir = given.time % 64;
    missile.x = centre(kAtX); missile.y = centre(kAtY);
    const bool by_left = given.kind == "do4" || given.kind == "do35" || given.kind == "do36" || given.kind == "do42";
    missile.born = by_left ? kNow : kNow - std::uint32_t(given.time) * 40;
    missile.dies = by_left ? kNow + std::uint32_t(given.time) * 40 : kNow + 40;
    missile.client_seed.low = given.low; missile.client_seed.high = given.high;
    missile.client_seeded = true;
    missile.way_x = given.way_x; missile.way_y = given.way_y;
    if (given.kind == "do17") { missile.sub = rows.at(181); missile.clt_count[0] = std::abs(given.way_x) % 12; }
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
        const bool may_strike = std::ranges::contains(std::array{ 14, 31, 32, 52, 55, 56, 57, 60 }, missile.info->clt_hit);
        client_missile_hit(client, missile, may_strike && given.way_x % 2 != 0);
    }
    for (const auto& made : laid) {
        const bool flies = made.velocity_x != 0 || made.velocity_y != 0 || made.motion.toss.frames > 0;
        if (given.kind == "hit48" || given.kind == "hit14") {
            // A freezingarrowexp1 by where it lies, a freezingarrowexp2 on the missile by the subtile it faces, a chunk by its throw's frames and its pace.
            static constexpr std::array<std::pair<int, int>, 8> kRound{ { { 0, 1 }, { 1, 1 }, { 1, 0 }, { 1, -1 }, { 0, -1 }, { -1, -1 }, { -1, 0 }, { -1, 1 } } };
            const auto faced = std::ranges::find_if(kRound, [&](const auto& off) { return missile_facing(made.x, made.y, float(off.first) / 5, float(off.second) / 5) == made.dir; });
            const int pace = int(std::lround(std::hypot(made.velocity_x, made.velocity_y) * 4096 / 5));
            const int off_x = subtile(made.x) - kAtX, off_y = subtile(made.y) - kAtY;
            assert(made.info->id != 89 || (faced != kRound.end() && off_x == 0 && off_y == 0));
            if (made.info->id == 88) add("88", off_x, off_y, 0);
            else if (made.info->id == 89) add("89", faced->first, faced->second, 0);
            else add(std::to_string(made.info->id), made.way_x, made.way_y, made.motion.toss.frames * 10000 + pace);
            continue;
        }
        int extra = 0;
        if (given.kind == "do42") extra = -made.motion.toss.pull / 2048;
        else if (given.kind == "hit1" || given.kind == "hit32" || given.kind == "hit57") extra = int(kNow - made.born) / 40;
        else if (given.kind == "hit12") extra = int(made.dies - kNow) / 40;
        else if (given.kind == "hit31") extra = made.anim_rate * 100 + made.dir;
        else if (given.kind == "hit56") extra = made.dir;
        else if (given.kind == "hit60") extra = made.motion.position[2];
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
    // The Finger Mages' spider (do 15, FUN_004d4180): another every third of its frames left, twenty-one frames long, which leaves none.
    GameData::MissileInfo spider;
    spider.clt_do = 15; spider.range = 80; spider.clt_params = { 3, 20, 5, 20, 2 }; spider.clt_sub_info = &spider;
    std::vector<Missile> crawls;
    auto& leader = crawls.emplace_back();
    leader.info = &spider;
    leader.x = leader.y = centre(20);
    leader.dies = 80 * 40;
    std::size_t most = 0;
    for (std::uint32_t now = 40; now <= 60 * 40; now += 40) {
        step(level, crawls, now);
        most = std::max(most, crawls.size());
        for (std::size_t other = 1; other < crawls.size(); ++other) assert(crawls[other].visual_only && crawls[other].dies - crawls[other].born == 21 * 40);
    }
    assert(most == 1 + 7 && !crawls.front().visual_only);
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

// Do 3 (0x4d3460 -> FUN_004ce050): a trap's poison ball, whose row names its clouds for the client alone, and Plague
// Javelin, whose server do 3 lays none, leave one on each new subtile for the cloud's Range and its loops; where the
// server's do 2 lays the same row, none twice.
void poison_trail(const Level& level) {
    GameData::MissileInfo ball, cloud;
    cloud.range = 60;
    ball.clt_do = 3; ball.range = 40; ball.clt_sub_info = &cloud; ball.vel = ball.max_vel = 12;
    for (const auto& [server_do, named] : { std::pair{ 2, false }, std::pair{ 3, true }, std::pair{ 2, true } }) {
        const bool servers = server_do == 2 && named;
        ball.srv_do = server_do;
        ball.subs[0] = named ? &cloud : nullptr;
        std::vector<Missile> missiles;
        auto& flying = missiles.emplace_back();
        flying.info = &ball;
        flying.x = flying.y = centre(20);
        flying.velocity_x = missile_speed(ball, 1);
        flying.aim_at = std::pair{ centre(90), centre(20) };
        flying.dies = 40 * 40;
        flying.trail_loops = 18;
        flying.friendly = named;                                        // a player's: Fight::missile_tick lays its clouds
        for (std::uint32_t now = 40; now <= 20 * 40; now += 40) step(level, missiles, now);
        std::vector<int> spots;
        for (const auto& made : missiles) {
            if (made.info != &cloud) continue;
            assert(made.visual_only && made.dies - made.born == (60 + 18) * 40 && subtile(made.y) == 20 && made.velocity_x == 0);
            spots.push_back(subtile(made.x));
        }
        const int went = subtile(missiles.front().x) - 20;
        if (servers) assert(spots.empty());
        else assert(went > 5 && std::ssize(spots) == went && std::ranges::adjacent_find(spots) == spots.end());
    }
}

// Hit 14 (FUN_004cf640) in our own games: a hero's Glacial Spike bursts into the ice where it strikes, a freezingarrowexp1
// and three or four freezingarrowexp2; with no AlwaysExplode, not where its Range runs out.
void ice(const Level& level, Rows& rows) {
    for (const bool strikes : { true, false }) {
        std::vector<Missile> missiles;
        auto& spike = missiles.emplace_back();
        spike.info = rows.at(96);
        spike.x = spike.y = centre(50);
        spike.velocity_x = missile_speed(8 * 256);
        spike.aim_at = std::pair{ centre(90), centre(50) };
        spike.friendly = true;
        spike.dies = 10 * 40;
        std::array<Foe, 1> nobody{};
        d2d::rules::Rng rng{ 7 };
        std::pair<float, float> struck_at;
        for (std::uint32_t now = 40; now <= 12 * 40; now += 40)
            missiles_update(level, missiles, std::span<Foe>(nobody.data(), 0), rng, now, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                            [&](Missile& flying) { struck_at = { flying.x, flying.y }; return strikes && now == 5 * 40; }, [](int) { return true; }, [](Missile&) {});
        const auto count = [&](int id) { return std::ranges::count_if(missiles, [&](const Missile& made) { return made.info->id == id && made.visual_only && made.born == 5 * 40 && std::pair{ made.x, made.y } == struck_at; }); };
        if (strikes) assert(struck_at.first > centre(50) && count(88) == 1 && (count(89) == 3 || count(89) == 4) && std::ssize(missiles) == 1 + count(89));
        else assert(missiles.empty());
    }
}

// A sub the server's hit function lays there too isn't laid twice (hit 55: a volcano's debris).
void once(const Level& level) {
    GameData::MissileInfo rock, blast, fire;
    rock.clt_hit = 55; rock.clt_hit_subs = { &blast, &fire, nullptr, nullptr };
    for (const bool servers : { false, true }) {
        rock.hit_sub_info = servers ? &fire : nullptr;
        std::vector<Missile> laid;
        std::vector<int> undrawn;
        Missile missile;
        missile.info = &rock;
        missile.x = missile.y = centre(50);
        client_missile_hit({ level, kNow, laid, undrawn }, missile, false);
        assert(laid.size() == (servers ? 1u : 2u) && laid[0].info == &blast);
    }
}

// Hit 34 (0x4ccca0: mephistodonotdraw, AlwaysExplode) as its 70 frames run out: its unit, the owner, isn't drawn
// from then on (+0xc8 |= 0x40000); none sooner, and none for a missile with no owner.
void undrawn_owner(const Level& level) {
    GameData::MissileInfo hide;
    hide.clt_hit = 34; hide.range = 70; hide.always_explode = true;
    for (const int owner : { 7, -1 }) {
        std::vector<Missile> missiles;
        auto& made = missiles.emplace_back();
        made.info = &hide;
        made.x = made.y = centre(50);
        made.owner = owner;
        made.dies = 70 * 40;
        made.visual_only = true;
        std::vector<int> undrawn;
        std::array<Foe, 1> nobody{};
        d2d::rules::Rng rng{ 7 };
        for (std::uint32_t now = 40; now <= 80 * 40; now += 40) {
            missiles_update(level, missiles, std::span<Foe>(nobody.data(), 0), rng, now, [](float, float) { return std::vector<std::array<int, 4>>{}; },
                            [](Missile&) { return false; }, [](int) { return true; }, [](Missile&) {}, NoOwnerSeed{}, NoLeech{}, NoHeal{},
                            [&](int unit) { undrawn.push_back(unit); });
            if (now < 70 * 40) assert(undrawn.empty() && missiles.size() == 1);
        }
        assert(missiles.empty() && undrawn == (owner >= 0 ? std::vector<int>{ owner } : std::vector<int>{}));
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
    poison_trail(level);
    ice(level, rows);
    once(level);
    undrawn_owner(level);
    std::printf("OK: %zu cases as game.exe's, looks, trails, the ice, ends and hit 34\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_client_missiles: %s\n", error.what());
    return 1;
}
