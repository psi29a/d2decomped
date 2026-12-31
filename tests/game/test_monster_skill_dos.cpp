// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The monster skills' starts and dos against game.exe 1.14d: each case of tests/monster_skill_dos_cases.inc
// (tools/emu/monster_skill_dos.py, game.exe's own code) run through monster_update. The kinds: inferno
// (FUN_005d1280 / FUN_005d1350), missile (FUN_005d2090), maul (FUN_005d25b0), warcry (FUN_005d83e0 / FUN_005d8290),
// cold (FUN_005d2940), cry (FUN_005d1800), impreg (FUN_005d2250), lust (FUN_005d1d70), spawn (FUN_005d2490), tentacle
// (FUN_005d2c20), stomp (FUN_005d2320) and corpse (FUN_005d2e80).

#include <ai.hpp>
#include <ai/units.hpp>
#include <breath.hpp>
#include <case_input.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <montypes.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <spawning.hpp>
#include <test_data.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <istream>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;
using d2d::rules::ServerDoFunction;

namespace {

constexpr const char* kOracleCases[] = {
#include "../monster_skill_dos_cases.inc"
};

constexpr int kFrame = 1000;                  // the oracle's cast frame
constexpr std::uint32_t kStart = kFrame * 40;
constexpr int kSkill = 300;
constexpr int kTiles = 40, kSubtiles = kTiles * 5;
constexpr int kAt = 100;                      // the caster's subtile, both ways
constexpr int kCaster = 1, kChild = 2, kTentacle = 10, kMinion = 3, kBarred1 = 4, kBarred2 = 5, kOther = 6;

// A subtile's centre in cells.
float centre(int sub) { return (float(sub) + 0.5f) / 5.f; }
// A position's subtile.
int subtile_of(float cells) { return int(std::floor(cells * 5)); }

// A calc that gives `value`.
d2d::rules::Calc constant(int value) {
    d2d::rules::Calc calc;
    calc.code = { { d2d::rules::Calc::Const, value } };
    return calc;
}

// A one-room open level, a caster casting skill kSkill and the data the dos read.
struct Scene {
    d2d::test::TestData fixture;
    Level level;
    Spawning::LevelState rooms;
    Crowd crowd;
    std::vector<Missile> shots;
    std::vector<Monster> pack, born;
    std::array<Foe, 1> foes{};
    d2d::rules::Rng loop_rng{ 7 };
    d2d::rules::Skill* skill = nullptr;

    // The level, monster rows, skill and target every case starts from.
    explicit Scene(ServerDoFunction srvdo) {
        auto& data = fixture.data;
        level.id = d2d::rules::level_ids::kBloodyFoothills;
        level.ds1 = d2d::ds1::Map(kTiles, kTiles, 1, 1);
        level.walk.assign(std::size_t(kSubtiles) * std::size_t(kSubtiles), 0);
        level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kTiles, .height = kTiles });
        rooms.rooms_up.assign(1, true);
        rooms.room_seeds.assign(1, d2d::rules::Rng{ 1 });
        fixture.mon_level(1, 100, 10, 10, 10);
        const std::array<std::pair<int, const char*>, 6> types{ std::pair{ kCaster, "caster" }, std::pair{ kChild, "child" },
            std::pair{ kMinion, "minion" }, std::pair{ kBarred1, "barred1" }, std::pair{ kBarred2, "barred2" }, std::pair{ kOther, "other" } };
        for (const auto& [row, name] : types) define(row, name);
        for (int step = 0; step < 8; ++step) define(kTentacle + step, "baaltentacle" + std::to_string(step + 1));
        data.mon_bin.assign(0x228, std::size_t(kOther));
        data.mon_bin[0x1c5] = kMinion;
        data.mon_bin[0x222] = kBarred1;
        data.mon_bin[0x227] = kBarred2;
        skill = &fixture.skill(kSkill, "Cast");
        skill->srvdofunc = srvdo;
        foes[0].x = centre(kAt);
        foes[0].y = centre(kAt);
        foes[0].size = 2;
        foes[0].alive = true;
        foes[0].id = 22;
    }

    // A monster row: size 1, one subtile stamped.
    void define(int row, const std::string& name) {
        auto& type = fixture.monster(row, name);
        type.size = 1;
        type.killable = true;
        type.can_walk = true;
        type.velocity = 4;
        // The subtile alone (pattern 0), as the oracle's taken spots are.
        auto& shape = fixture.data.mon_npc[std::size_t(row)].shape;
        shape = UnitShape::monster(1, false, false, false);
        shape.pattern = 0;
    }

    // A missile row living `range` frames.
    GameData::MissileInfo& missile(const std::string& name, int range) {
        auto& info = fixture.data.missiles[name];
        info.name = name;
        info.range = range;
        info.vel = 1;
        return info;
    }

    // A monster of row `type` at a subtile.
    Monster& add(int type, int x, int y) {
        d2d::rules::Rng spawn(0x5eed);
        auto& made = pack.emplace_back(make_monster(fixture.data, type, centre(x), centre(y), spawn, 0));
        made.id = 100 + int(pack.size());
        return made;
    }

    // The caster, its skill's action due at frame kFrame.
    Monster& caster() {
        auto& made = add(kCaster, kAt, kAt);
        made.skill = kSkill;
        made.chase = foes[0].id;
        made.mode = "SC";
        made.struck = false;
        made.scheduled_action_ms = kStart;
        made.mode_until = kStart + 4000;
        return made;
    }

    // One frame of the caster.
    void update(std::uint32_t now_ms) {
        monster_update(fixture.data, level, pack[0], foes, loop_rng, now_ms, 0.04f, crowd, shots, pack, &born, nullptr, nullptr, &rooms);
    }

    // Takes one subtile.
    void block(int x, int y) { level.walk[std::size_t(y) * std::size_t(kSubtiles) + std::size_t(x)] = 0xffff; }
};

// FUN_005d1280 / FUN_005d1350: each flame's frame and range, then the think's frame.
std::string inferno(std::istream& args) {
    int calc1 = 0, calc2 = 0, param2 = 0, delay = 0, off_at = 0;
    const bool parsed = d2d::test::read_in(args, calc1, -100, 100) && d2d::test::read_in(args, calc2, 0, 100)
                     && d2d::test::read_in(args, param2, 0, 100) && d2d::test::read_in(args, delay, 1, 20)
                     && d2d::test::read_in(args, off_at, -1, 100);
    assert(parsed);
    Scene scene(ServerDoFunction::kImpInferno);
    scene.skill->srvmissilea = "flame";
    scene.skill->calc[1] = constant(calc2);
    scene.missile("flame", 3).param2 = param2;
    scene.fixture.data.skills.rows[kSkill].srvstfunc = d2d::rules::ServerStartFunction::kImpInferno;
    auto& caster = scene.caster();
    caster.breath_until = std::uint32_t(d2d::rules::breath_end(kFrame, calc1)) * 40;   // FUN_005d1280, as ThinkCtx::use
    caster.breath_state = true;
    const std::uint32_t action = kStart + std::uint32_t(delay) * 40;
    caster.scheduled_action_ms = action;
    std::ostringstream out;
    std::vector<std::pair<int, int>> flames;
    for (int frame = kFrame + delay; frame < kFrame + delay + 80; ++frame) {
        if (int(flames.size()) == off_at) scene.pack[0].breath_state = false;
        const std::size_t before = scene.shots.size();
        scene.update(std::uint32_t(frame) * 40);
        for (std::size_t k = before; k < scene.shots.size(); ++k)
            flames.emplace_back(frame - kFrame, int((scene.shots[k].dies - std::uint32_t(frame) * 40) / 40));
        if (!flames.empty() && scene.pack[0].breath < 0) break;
    }
    out << flames.size();
    for (const auto& [frame, range] : flames) out << ' ' << frame << ' ' << range;
    out << ' ' << int(scene.pack[0].next_act / 40) - kFrame;
    return out.str();
}

// FUN_005d2090: the row picked.
std::string missile(std::istream& args) {
    int row = 0, trans = 0;
    const bool parsed = d2d::test::read_in(args, row, 0, 1000) && d2d::test::read_in(args, trans, 0, 4);
    assert(parsed);
    Scene scene(ServerDoFunction::kImpFireMissile);
    scene.skill->srvmissilea = "impmiss21";
    for (int k = 0; k < 5; ++k) scene.missile("impmiss2" + std::to_string(1 + k), 20);
    scene.fixture.data.monsters.types[kCaster].trans_lvl = trans;
    scene.caster();
    scene.update(kStart);
    scene.update(kStart + 40);
    assert(scene.shots.size() == 1);
    return std::to_string(scene.shots[0].info->name.back() - '1');
}

// FUN_005d25b0: made or not, the range, the anim rate.
std::string maul(std::istream& args) {
    int dx = 0, dy = 0, total = 0, calc1 = 0;
    const bool parsed = d2d::test::read_in(args, dx, -150, 150) && d2d::test::read_in(args, dy, -150, 150)
                     && d2d::test::read_in(args, total, 0, 1000) && d2d::test::read_in(args, calc1, -100, 1000);
    assert(parsed);
    Scene scene(ServerDoFunction::kDeathMaul);
    scene.skill->srvmissilea = "maul";
    scene.skill->calc[0] = constant(calc1);
    scene.missile("maul", total);
    scene.foes[0].x = centre(kAt + dx);
    scene.foes[0].y = centre(kAt + dy);
    // The do runs on seq_deathmaulerdig's event row.
    scene.fixture.data.mon_seqs["SQ"] = { { "S1", 0, 1 } };
    auto& type = scene.fixture.data.monsters.types[kCaster];
    type.skill[0] = "Cast";
    type.sk_mode[0] = "SQ";
    auto& caster = scene.caster();
    caster.mode = "S1";
    caster.unit.mode_ms = kStart;
    scene.update(kStart);
    if (scene.shots.empty()) return "0 0 -1";
    const auto& erupt = scene.shots[0];
    assert(subtile_of(erupt.x) == kAt + dx && subtile_of(erupt.y) == kAt + dy);
    // game.exe's range can be 0 frames; d2d keeps the missile one.
    return "1 " + std::to_string((erupt.dies - kStart) / 40) + ' ' + std::to_string(calc1 > 0 ? erupt.anim_rate : -1);
}

// FUN_005d83e0 / FUN_005d8290: the missile and the state's frames.
std::string warcry(std::istream& args) {
    int auralen = 0, row = 0;
    const bool parsed = d2d::test::read_in(args, auralen, 1, 100000) && d2d::test::read_in(args, row, 0, 1000);
    assert(parsed);
    Scene scene(ServerDoFunction::kWarCry);
    scene.skill->srvmissilea = "shout";
    scene.skill->aurastate = "battleorders";
    scene.skill->auralen = constant(auralen);
    scene.missile("shout", 10);
    scene.fixture.state("battleorders");
    scene.caster();
    scene.update(kStart);
    assert(!scene.shots.empty() && scene.shots[0].info->name == "shout");
    const auto& states = scene.pack[0].states;
    assert(states.size() == 1 && states[0].skill == kSkill);
    return "0 " + std::to_string((states[0].until - kStart) / 40);
}

// FUN_005d2940: the maker's way.
std::string cold(std::istream& args) {
    int dx = 0, dy = 0;
    const bool parsed = d2d::test::read_in(args, dx, -90, 90) && d2d::test::read_in(args, dy, -90, 90);
    assert(parsed);
    Scene scene(ServerDoFunction::kBaalColdMissiles);
    scene.skill->srvmissilea = "baal cold maker";
    auto& maker = scene.missile("baal cold maker", 50);
    maker.srv_do = 31;
    maker.sub = "baal cold trail";
    scene.missile("baal cold trail", 20);
    scene.foes[0].x = centre(kAt + dx);
    scene.foes[0].y = centre(kAt + dy);
    scene.caster();
    scene.update(kStart);
    assert(!scene.shots.empty());
    return std::to_string(scene.shots[0].way_x) + ' ' + std::to_string(scene.shots[0].way_y);
}

// FUN_005d1800: the command's frames and the overlay.
std::string cry(std::istream& args) {
    int calc1 = 0, has_target = 0, overlay = 0;
    const bool parsed = d2d::test::read_in(args, calc1, -100, 1000) && d2d::test::read_in(args, has_target, 0, 1)
                     && d2d::test::read_in(args, overlay, 0, 50);
    assert(parsed);
    Scene scene(ServerDoFunction::kCryHelp);
    scene.skill->calc[0] = constant(calc1);
    scene.skill->srvoverlay = "curseattract";
    auto& overlays = scene.fixture.data.overlays;
    auto& rows = scene.fixture.data.overlay_rows;
    rows.assign(50, nullptr);
    if (overlay > 0) rows[std::size_t(overlay)] = &overlays["curseattract"];
    if (auto& caster = scene.caster(); has_target == 0) caster.chase = -1;
    scene.add(kChild, kAt + 3, kAt).leader = 0;
    scene.add(kOther, kAt + 6, kAt).leader = 7;
    scene.update(kStart);
    assert(scene.pack[2].ai_command == 0);                     // another group's
    const auto& member = scene.pack[1];
    const bool sent = member.ai_command != 0;
    assert((scene.pack[0].ai_command != 0) == sent);           // the caster's goes with its group's
    assert(!sent || (member.command_foe == 22 && member.ai_command == 1 && scene.pack[0].ai_command == 1));
    return std::to_string(sent ? member.command_until - kFrame : 0) + ' ' + std::to_string(std::max(int(scene.foes[0].flashed), 0));
}

// FUN_005d2250: whether the unit is impregnated.
std::string impreg(std::istream& args) {
    int has_target = 0, dead = 0, base = 0, infected = 0, align = 0;
    const bool parsed = d2d::test::read_in(args, has_target, 0, 1) && d2d::test::read_in(args, dead, 0, 1)
                     && d2d::test::read_in(args, base, 0, 0x227) && d2d::test::read_in(args, infected, 0, 1)
                     && d2d::test::read_in(args, align, 0, 2);
    assert(parsed);
    Scene scene(ServerDoFunction::kImpregnate);
    const int type = base == 0x222 ? kBarred1 : base == 0x227 ? kBarred2 : kOther;
    scene.caster().skill_unit = has_target != 0 ? 1 : -1;
    auto& host = scene.add(type, kAt + 3, kAt);
    host.impregnated = infected != 0;
    host.align = align;
    if (dead != 0) { host.hit_points = 0; host.mode = "DD"; }
    scene.update(kStart);
    return scene.pack[1].impregnated && infected == 0 ? "1" : "0";
}

// FUN_005d1d70: the bloodlust's frames.
std::string lust(std::istream& args) {
    int auralen = 0;
    const bool parsed = d2d::test::read_in(args, auralen, 0, 100000);
    assert(parsed);
    Scene scene(ServerDoFunction::kOverseerWhip);
    scene.skill->auralen = constant(auralen);
    scene.skill->auratarget = "bloodlust";
    scene.fixture.state("bloodlust", true);
    scene.caster().skill_unit = 1;
    scene.add(kOther, kAt + 3, kAt);
    scene.update(kStart);
    const auto& curse = scene.pack[1].curse;
    assert(curse.skill == kSkill);
    return std::to_string((curse.until - kStart) / 40);
}

// FUN_005d2490: where the young one is, and its flags.
std::string spawn(std::istream& args) {
    int dx = 0, dy = 0, blocked = 0;
    const bool parsed = d2d::test::read_in(args, dx, -10, 10) && d2d::test::read_in(args, dy, -10, 10)
                     && d2d::test::read_in(args, blocked, 0, 2);
    assert(parsed);
    Scene scene(ServerDoFunction::kMinionSpawner);
    auto& type = scene.fixture.data.monsters.types[kCaster];
    type.spawn = "child";
    type.spawn_x = dx;
    type.spawn_y = dy;
    scene.caster();
    if (blocked == 1) scene.block(kAt + dx, kAt + dy);
    if (blocked == 2) scene.level.walk.assign(scene.level.walk.size(), 0xffff);
    scene.update(kStart);
    if (scene.born.empty()) return "0 0";
    const auto& young = scene.born[0];
    const bool there = young.unit.x.subtile() == kAt + dx && young.unit.y.subtile() == kAt + dy;
    return std::string(there ? "1" : "2") + (young.no_exp && young.no_drop ? " 1" : " 0");
}

// FUN_005d2c20: the tentacles made, their think and the seed after.
std::string tentacle(std::istream& args) {
    std::uint32_t seed = 0;
    int difficulty = 0, dx = 0, dy = 0, salt = 0;
    const bool parsed = bool(args >> seed) && d2d::test::read_in(args, difficulty, 0, 2) && d2d::test::read_in(args, dx, -20, 20)
                     && d2d::test::read_in(args, dy, -20, 20) && d2d::test::read_in(args, salt, -1, 10);
    assert(parsed);
    Scene scene(ServerDoFunction::kBaalTentacle);
    scene.foes[0].x = centre(kAt + dx);
    scene.foes[0].y = centre(kAt + dy);
    auto& caster = scene.caster();
    caster.difficulty = difficulty;
    caster.seed.low = seed;
    caster.seed.high = 666;
    // The oracle's taken subtiles: (x * 7 + y * 13 + salt) % 3 == 0.
    if (salt >= 0)
        for (int y = 0; y < kSubtiles; ++y)
            for (int x = 0; x < kSubtiles; ++x)
                if ((x * 7 + y * 13 + salt) % 3 == 0) scene.block(x, y);
    scene.update(kStart);
    std::ostringstream out;
    for (const auto& made : scene.born) {
        if (made.mode != "A1" || !made.no_exp || !made.no_drop) out << " no-flags";
        out << ' ' << made.unit.x.subtile() - kAt << ' ' << made.unit.y.subtile() - kAt << ' ' << made.type - kTentacle;
    }
    out << ' ' << int(!scene.born.empty()) << ' ' << (scene.born.empty() ? 0 : int((scene.born[0].next_act - kStart) / 40))
        << ' ' << scene.pack[0].seed.low << ' ' << scene.pack[0].seed.high;
    return out.str();
}

// The oracle's line lists every try, made or not: d2d's born list is compared with the made ones.
std::string made_only(const std::string& want) {
    std::istringstream fields{ want };
    int tries = 0;
    const bool parsed = d2d::test::read_in(fields, tries, 0, 8);
    assert(parsed);
    std::ostringstream out;
    for (int k = 0; k < tries; ++k) {
        int x = 0, y = 0, cls = 0, made = 0;
        const bool try_parsed = bool(fields >> x >> y >> cls >> made);
        assert(try_parsed);
        if (made != 0) out << ' ' << x << ' ' << y << ' ' << cls;
    }
    std::string rest;
    std::getline(fields, rest);
    return out.str() + rest;
}

// FUN_005d2320: nothing made, the seed kept.
std::string stomp(std::istream& args) {
    int row = 0;
    const bool parsed = d2d::test::read_in(args, row, -1, 0);
    assert(parsed);
    Scene scene(ServerDoFunction::kSiegeBeastStomp);
    auto& caster = scene.caster();
    const auto seed = caster.seed;
    scene.update(kStart);
    assert(scene.shots.empty() && scene.born.empty() && scene.pack[0].seed.low == seed.low);
    return "0";
}

// FUN_005d2e80: whether the corpse is spent.
std::string corpse(std::istream& args) {
    int dx = 0, dy = 0, mode = 0;
    const bool parsed = d2d::test::read_in(args, dx, -90, 90) && d2d::test::read_in(args, dy, -90, 90)
                     && d2d::test::read_in(args, mode, 0, 12);
    assert(parsed);
    Scene scene(ServerDoFunction::kBaalCorpseExplode);
    scene.caster();
    auto& body = scene.add(kOther, kAt + dx, kAt + dy);
    body.mode = mode == 0 ? "DT" : mode == 1 ? "NU" : "DD";
    if (mode != 1) body.hit_points = 0;
    scene.update(kStart);
    return scene.pack[1].corpse_used ? "1" : "0";
}

}   // namespace

// Replays every case and counts the differences.
int main() try {
    int checked = 0, differ = 0;
    for (const char* text : kOracleCases) {
        const std::string line = text;
        const auto bar = line.find(" | ");
        assert(bar != std::string::npos);
        std::istringstream args{ line.substr(0, bar) };
        std::string want = line.substr(bar + 3), kind, got;
        args >> kind;
        if (kind == "inferno") got = inferno(args);
        else if (kind == "missile") got = missile(args);
        else if (kind == "maul") got = maul(args);
        else if (kind == "warcry") got = warcry(args);
        else if (kind == "cold") got = cold(args);
        else if (kind == "cry") got = cry(args);
        else if (kind == "impreg") got = impreg(args);
        else if (kind == "lust") got = lust(args);
        else if (kind == "spawn") got = spawn(args);
        else if (kind == "tentacle") { got = tentacle(args); want = made_only(want); }
        else if (kind == "stomp") got = stomp(args);
        else if (kind == "corpse") got = corpse(args);
        else assert(false && "unknown kind");
        if (kind == "maul" && want.starts_with("1 0 ")) want.replace(2, 1, "1");   // the one-frame floor
        if (got != want) {
            if (++differ <= 400) std::printf("%s\n    d2d: %s\n", text, got.c_str());
        }
        ++checked;
    }
    std::printf("test_monster_skill_dos: %d cases, %d differ from game.exe\n", checked, differ);
    return differ == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_skill_dos: %s\n", error.what());
    return 1;
}
