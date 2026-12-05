// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A Paladin who raises a skeleton or revives a monster (charges) hits himself, as tools/emu/paladin_raise_hit.py runs
// game.exe's FUN_005c2ff0: `--paladin-raise-hit` reads its cases (`type class max_life`) and prints each with
// `| applied reduce physical total` (rules::raise_self_hit_fine; no reduction). Without arguments: a few typed-in
// numbers and, with the game data, a Paladin's Raise Skeleton on a zombie's corpse through Fight::summon (a
// Necromancer's costs nothing).

#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <string_view>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

int raise_hit_cases() {
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        std::istringstream fields(line);
        int unit_type = 0, cls = 0, max_life = 0;
        using d2d::test::read_in;
        if (!read_in(fields, unit_type, 0, 1) || !read_in(fields, cls, 0, 6) || !read_in(fields, max_life, -(1 << 30), 1 << 30)) {
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        // The record FUN_0057c6c0 is handed: its reduce argument 0, +8 and +0x4c the hit.
        if (const auto hit = d2d::rules::raise_self_hit_fine(unit_type == 0, cls, max_life)) std::printf("%s | 1 0 %d %d\n", line.c_str(), *hit, *hit);
        else std::printf("%s | 0 0 0 0\n", line.c_str());
    }
    return 0;
}

// Raise Skeleton on a zombie's corpse by a level-30 character of class `cls`: what it took off himself (256ths).
std::int64_t raised_by(const GameData& data, int cls) {
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, cls, "Raiser", false, true, rng);
    character.character_class = cls;
    character.name = "Raiser";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    character.stats.values[d2d::d2s::kLevel] = 30;
    character.stats.values[d2d::d2s::kMaxLife] = character.stats.values[d2d::d2s::kLife] = 400 << 8;
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    auto* actor = world->actor;
    actor->self_hurt = 0;
    auto& corpse = world->fight.monsters.emplace_back();
    corpse.type = data.monsters.row("zombie1");
    corpse.id = 501;
    corpse.mode = "DD";
    corpse.hit_points = 0;
    corpse.unit.x = actor->player.x + 1; corpse.unit.y = actor->player.y;
    const auto& raise = *data.skills.get(data.skills.by_name.at("Raise Skeleton"));
    world->fight.summon(raise, 1, corpse.unit.x, corpse.unit.y, 1000);
    assert(world->fight.monsters[0].corpse_used);
    return actor->self_hurt;
}

int checks(const GameData* data) {
    using d2d::rules::raise_self_hit_fine;
    assert(raise_self_hit_fine(true, d2d::d2s::kPaladin, 400 << 8) == 50 << 8);   // max life / 8
    assert(raise_self_hit_fine(true, d2d::d2s::kPaladin, 7) == 0);
    assert(!raise_self_hit_fine(true, d2d::d2s::kNecromancer, 400 << 8) && !raise_self_hit_fine(false, d2d::d2s::kPaladin, 400 << 8));
    std::puts("OK: a Paladin's Raise or Revive takes max life / 8");
    if (!data) {
        std::puts("SKIP: Fight::summon's Raise checks need the 1.14d data (D2_MPQ_DIR, D2_PATCH_INSTALLER)");
        return 0;
    }
    const std::int64_t necromancer = raised_by(*data, d2d::d2s::kNecromancer);
    const std::int64_t paladin = raised_by(*data, d2d::d2s::kPaladin);
    assert(necromancer == 0);
    assert(paladin == 50 << 8);                                  // max life / 8, unreduced
    std::puts("OK: a Paladin's Raise Skeleton hits himself through Fight::summon, a Necromancer's doesn't");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--paladin-raise-hit") return raise_hit_cases();
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) return checks(nullptr);
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    return checks(loaded && loaded->patched ? &*loaded : nullptr);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_paladin_raise_hit: %s\n", error.what());
    return 1;
}
