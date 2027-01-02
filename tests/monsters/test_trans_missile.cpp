// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Which missile a monster's TransMissile do fires (srvdofunc 85,
// FUN_005cb0c0): srvmissilea's row plus its TransLvl, by number. unraveler5's
// (TransLvl 4; Baal's second wave) is the row after unholybolt4,
// sanctuarycenter, as tools/emu/trans_missile.py reads on game.exe. The variant
// dos (148, FUN_005cdfb0: the knights in monster_update; 149, FUN_005ce0b0: the
// skeletal mage's Fight::pet_missile) add the caster's variant to that row.
// --cases FILE: every caster in the oracle's output against d2d's pick.
#include <ai.hpp>
#include <ai/units.hpp>
#include <fight.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <outdoor.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

// The mage's missile row for `variant`, by Fight::pet_missile; -1 none.
int mage_missile(const GameData& data, const d2d::rules::Skill& skill, int variant) {
    const World world(&data, -1, -1);
    const auto* info = world.fight.pet_missile(skill, variant);
    return info ? info->id : -1;
}

// The missile id an Oblivion Knight of `variant` casts DoomKnightMissile as, through the real monster_update; -1 none.
int knight_missile(const GameData& data, int variant);

// Compares each caster's line of the oracle's output; the lines whose monster lacks the skill aren't d2d's.
void run_cases(const GameData& data, const char* path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    int checked = 0, wrong = 0;
    std::string line;
    while (std::getline(input, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        std::istringstream fields(line);
        int do_func = 0, row = 0, skill_id = 0, missile = 0;
        if (!(fields >> do_func >> row >> skill_id >> missile)) throw std::invalid_argument("a malformed case line: " + line);
        const auto* skill = data.skills.get(skill_id);
        if (!skill) throw std::invalid_argument("an unknown case: " + line);
        if (do_func == 148 || do_func == 149) {
            if (row < 0 || row > 3) throw std::invalid_argument("an unknown case: " + line);
            const int got = do_func == 148 ? knight_missile(data, row) : mage_missile(data, *skill, row);
            ++checked;
            if (got != missile && ++wrong <= 5) std::fprintf(stderr, "do %d variant %d: game.exe missile %d, d2d %d\n", do_func, row, missile, got);
            continue;
        }
        if (do_func != 85 || row < 0 || std::size_t(row) >= data.mon_bin.size()) throw std::invalid_argument("an unknown case: " + line);
        const auto& type = data.monsters.types[std::size_t(data.mon_bin[std::size_t(row)])];
        bool casts = false;
        for (const auto& name : type.skill)
            if (const auto found = data.skills.by_name.find(name); found != data.skills.by_name.end()) casts = casts || found->second == skill_id;
        if (!casts) continue;
        const auto found = data.missiles.find(missile_row_after(data, skill->srvmissilea, type.trans_lvl));
        const int got = found == data.missiles.end() ? -1 : found->second.id;
        ++checked;
        if (got != missile && ++wrong <= 5)
            std::fprintf(stderr, "%s casting %d: game.exe missile %d, d2d %d\n", type.id.c_str(), skill_id, missile, got);
    }
    std::printf("%d casters, %d differ\n", checked, wrong);
    if (checked == 0 || wrong != 0) throw std::runtime_error("d2d's missiles differ from game.exe's");
}

// The missile `id`'s UnHolyBolt / ShamanFire sequence sends through the real monster_update.
std::string fired(const GameData& data, std::string_view id, std::string_view skill_name, int variant = -1) {
    constexpr int kTiles = 16;
    Level level;
    level.id = d2d::rules::level_ids::kRockyWaste;
    level.ds1 = d2d::ds1::Map(kTiles, kTiles, 1, 1);
    level.walk.assign(std::size_t(kTiles * 5 * kTiles * 5), 0);
    level.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kTiles, .height = kTiles });
    const auto row = data.monsters.by_id.find(std::string(id));
    const auto skill = data.skills.by_name.find(std::string(skill_name));
    assert(row != data.monsters.by_id.end() && skill != data.skills.by_name.end());
    d2d::rules::Rng spawn(1), loop(2);
    std::vector<Monster> pack{ make_monster(data, row->second, 4.f, 4.f, spawn, 0) };
    auto& monster = pack.front();
    monster.id = 1;
    monster.skill = skill->second;
    monster.variant = variant;
    monster.mode = variant < 0 ? "S1" : "SC";                             // a sequence, or a plain cast on its action frame
    if (variant >= 0) monster.scheduled_action_ms = 80;
    monster.unit.mode_ms = 0;
    monster.seq_done = 0;
    monster.seq_once = false;
    std::array<Foe, 1> foes{};
    foes[0].x = 4.f; foes[0].y = 6.f; foes[0].size = 2; foes[0].alive = true;
    const Crowd crowd;
    std::vector<Missile> shots;
    for (std::uint32_t now = 40; now <= 4000 && shots.empty(); now += 40)
        static_cast<void>(monster_update(data, level, monster, foes, loop, now, 0.04f, crowd, shots, pack));
    return shots.empty() ? std::string{} : shots.front().info->name;
}

// The missile id a knight of `variant` fires, through monster_update; -1 none.
int knight_missile(const GameData& data, int variant) {
    const auto name = fired(data, "doomknight3", "DoomKnightMissile", variant);
    const auto found = data.missiles.find(name);
    return found == data.missiles.end() ? -1 : found->second.id;
}

}  // namespace

// Two TransMissile casters and a knight; --cases FILE compares the oracle's lines.
int main(int argc, char** argv) try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    if (argc > 2 && std::string_view(argv[1]) == "--cases") {
        run_cases(*data, argv[2]);
        return 0;
    }
    const auto unraveler4 = fired(*data, "unraveler4", "UnHolyBolt");
    assert(unraveler4 == "unholybolt4");
    const auto unraveler5 = fired(*data, "unraveler5", "UnHolyBolt");
    assert(unraveler5 == "sanctuarycenter");
    const auto shaman5 = fired(*data, "fallenshaman5", "ShamanFire");
    assert(shaman5 == "shafire5");
    const auto knight3 = fired(*data, "doomknight3", "DoomKnightMissile", 3);
    assert(knight3 == "undeadmissile4");
    std::puts("OK: a TransMissile cast's missile by its row (FUN_005cb0c0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_trans_missile: %s\n", error.what());
    return 1;
}
