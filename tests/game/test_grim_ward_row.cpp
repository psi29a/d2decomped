// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Which corpses Grim Ward takes and which totem it starts (srvdofunc 75,
// FUN_005d89b0), and which ones Find Potion and Find Item start on (0x5d80c0,
// 0x5d8760), every monster, by the real Fight::fire and corpse_near against
// tools/emu/grim_ward_row.py's output.
// --cases FILE: the oracle's output. Without it: skip (the rows are the game's;
// test_grim_ward_start checks one of each size).
#include <character.hpp>
#include <character_store.hpp>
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

using namespace d2d::game;

// --cases FILE: every monster's corpse through Fight::fire and corpse_near.
int main(int argc, char** argv) try {
    if (argc < 3 || std::string_view(argv[1]) != "--cases") {
        std::printf("SKIP: an oracle mode, run `test_grim_ward_row --cases FILE` (see tools/emu/grim_ward_row.py)\n");
        return D2D_TEST_SKIPPED;
    }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng made_rng(7);
    constexpr int kBarbarian = 4;
    auto made = new_character(*data, kBarbarian, "Headless", false, true, made_rng);
    Character character;
    character.character_class = kBarbarian;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    constexpr std::uint32_t kTick = 40;
    for (std::uint32_t tick = 1; tick <= 25; ++tick) world.tick({}, tick * kTick, (tick - 1) * kTick);
    auto& fight = world.fight;
    constexpr std::uint32_t now = 30 * kTick;

    int skill_id = -1;
    for (int id = 0; id < 400 && skill_id < 0; ++id)
        if (const auto* skill = data->skills.get(id); skill && skill->srvdofunc == d2d::rules::ServerDoFunction::kGrimWard) skill_id = id;
    if (skill_id < 0) throw std::runtime_error("no Grim Ward row");
    const auto& skill = *data->skills.get(skill_id);

    // A level with all its ground open, the caster and the corpse in its middle.
    constexpr int kTiles = 16;
    Level open;
    open.id = d2d::rules::level_ids::kRockyWaste;
    open.ds1 = d2d::ds1::Map(kTiles, kTiles, 1, 1);
    open.walk.assign(std::size_t(kTiles * 5 * kTiles * 5), 0);
    open.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kTiles, .height = kTiles });
    world.level = &open;
    fight.enter(&open);

    std::ifstream input(argv[2]);
    if (!input) throw std::runtime_error(std::string("can't read ") + argv[2]);
    int checked = 0, wrong = 0;
    std::string line;
    while (std::getline(input, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        std::istringstream fields(line);
        int row = 0, missile = 0;
        int potion = 0, item = 0;
        std::string states;
        if (!(fields >> row >> missile >> states >> potion >> item) || row < 0 || std::size_t(row) >= data->mon_bin.size())
            throw std::invalid_argument("a malformed case line: " + line);
        fight.monsters.clear(); fight.pending.clear();
        auto& corpse = fight.monsters.emplace_back();
        corpse.type = int(data->mon_bin[std::size_t(row)]);
        corpse.mode = "DD";
        corpse.unit.x = corpse.unit.y = 8.1f;
        const int potion_got = fight.corpse_near(8.1f, 8.1f, d2d::rules::ServerStartFunction::kTargetCorpse) >= 0 ? 1 : 0;
        const int item_got = fight.corpse_near(8.1f, 8.1f, d2d::rules::ServerStartFunction::kFindItem) >= 0 ? 1 : 0;
        Fight::Caster caster;
        caster.x = caster.y = 7.1f; caster.level = 1;
        caster.to_x = caster.to_y = 8.1f;
        fight.fire(skill, now, caster);
        const int got = fight.pending.empty() ? -1 : fight.pending.front().info->id;
        ++checked;
        if ((got != missile || potion_got != potion || item_got != item || fight.monsters.front().corpse_used != (missile >= 0)) && ++wrong <= 8)
            std::fprintf(stderr, "%s: game.exe missile %d starts %d %d, d2d %d %d %d\n", data->monsters.types[std::size_t(corpse.type)].id.c_str(), missile, potion, item,
                         got, potion_got, item_got);
    }
    std::printf("%d monsters, %d differ\n", checked, wrong);
    return checked > 0 && wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_grim_ward_row: %s\n", error.what());
    return 1;
}
