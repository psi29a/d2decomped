// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// MonUMod 22's death hook (LAB_005a3250: FUN_005dfe00, FUN_005dfe20,
// FUN_005dfdb0, FUN_005e0020, 0x5dfd90, FUN_005e0040; FUN_005dfbf0 with the
// unit finder FUN_0065aa40): tests/boss_killself_cases.inc holds what game.exe
// does (tools/emu/boss_killself.py); Fight::quest_death must do the same: who
// gets killself and at which frame, the missiles made, the boss's seed after.
// No game data: the room and the rows are built here.

#include <ai/units.hpp>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <ds1.hpp>
#include <exception>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <sstream>
#include <string>
#include <vector>
#include <world.hpp>

using namespace d2d::game;

namespace {

constexpr int kTiles = 80;                  // one room, wider than any radius
constexpr int kBossSpot = 200;              // subtiles, the room's middle
constexpr int kRows = 0x300;
constexpr std::uint32_t kFrame = 1000;

const char* const kCases[] = {
#include "boss_killself_cases.inc"
};

// A subtile's middle in world units.
float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }

// One line: what game.exe did, run again through Fight::quest_death.
void replay(const std::string& line) {
    std::istringstream fields(line);
    int boss_class = 0, range = 0, count = 0;
    std::uint32_t low = 0, high = 0;
    fields >> boss_class >> range >> low >> high >> count;
    assert(fields && boss_class > 0 && boss_class < kRows && count > 0 && count <= 16);

    GameData data;
    data.mon_bin.resize(kRows);
    for (int row = 0; row < kRows; ++row) data.mon_bin[std::size_t(row)] = std::size_t(row);
    data.monsters.types.resize(kRows);
    data.monsters.types[2].undead = data.monsters.types[0x14d].undead = true;
    data.missiles["radamentdeath"].range = range;
    data.missiles["radamenthandofgod"];
    data.missiles["mephistodeathcontrol"];
    Level field;
    field.ds1 = d2d::ds1::Map(kTiles, kTiles, 1, 1);
    field.walk.assign(std::size_t(kTiles * 5) * std::size_t(kTiles * 5), 0);
    field.rooms.push_back({ .x = 0, .y = 0, .width = kTiles, .height = kTiles });
    World world(&data, -1, -1);
    world.level = &field;
    auto& fight = world.fight;

    for (int index = 0; index < count; ++index) {
        int type = 0, mode = 0, align = 0, killable = 0, off_x = 0, off_y = 0;
        fields >> type >> mode >> align >> killable >> off_x >> off_y;
        assert(fields && type >= 0 && type < kRows);
        Monster& foe = fight.monsters.emplace_back();
        foe.type = type;
        foe.align = align;
        foe.killable = killable != 0;
        foe.hit_points = mode == 1 ? 100 : 0;
        foe.mode = mode == 0 ? "DT" : mode == 12 ? "DD" : "NU";
        foe.unit.x = centre(kBossSpot + off_x);
        foe.unit.y = centre(kBossSpot + off_y);
    }
    Monster boss;
    boss.type = boss_class;
    boss.seed = d2d::rules::Rng{ 1 };
    boss.seed.low = low;
    boss.seed.high = high;
    boss.unit.x = boss.unit.y = centre(kBossSpot);
    fight.quest_death(boss, kFrame * 40);

    std::string word;
    fields >> word;
    assert(fields && word == "|");
    for (const Monster& foe : fight.monsters) {
        int frames = 0;
        fields >> frames;
        assert(fields);
        const std::uint32_t want = frames < 0 ? 0 : (kFrame + std::uint32_t(frames)) * 40;
        assert(foe.killself_at == want);
    }
    fields >> word;
    assert(fields && word == "|");
    std::vector<int> want_missiles;
    while (fields >> word && word != "|") want_missiles.push_back(std::stoi(word));
    std::vector<int> made;
    for (const auto& missile : fight.missiles) {
        if (missile.info == &data.missiles.at("radamentdeath")) made.push_back(347);
        if (missile.info == &data.missiles.at("mephistodeathcontrol")) made.push_back(299);
    }
    assert(made == want_missiles);
    std::uint32_t want_low = 0, want_high = 0;
    fields >> want_low >> want_high;
    assert(fields);
    assert(boss.seed.low == want_low && boss.seed.high == want_high);
}

}  // namespace

// Every committed case (FUN_005dfbf0).
int main() try {
    for (const char* line : kCases) replay(line);
    std::printf("ok: %zu boss deaths\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_boss_killself: %s\n", error.what());
    return 1;
}
