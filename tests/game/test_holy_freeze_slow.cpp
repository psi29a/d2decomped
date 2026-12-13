// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Bosses' Holy Freeze on the player. `--holy-freeze-slow` is the d2d side of
// tools/emu/holy_freeze_slow.py (game.exe's do FUN_005d0920 and its target
// callback FUN_005d07c0 on a player): it reads its cases
// (`seq frame n level1 level2 level3 level4`, a pulse a line) and prints each
// with `| velocity attackrate other velocity' attackrate' other'`, the
// player's velocity_pct, sias and other_rate less their values with no boss,
// at the pulse's frame and the next. Without arguments it skips (rc 77).

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

// Each case: the case's bosses (zombies with Holy Freeze at their levels, a cell from the player, in the case's
// order) pulse at `frame`; Fight::monster_auras then update_fighters at that frame and the next. A sequence's first
// frame is far enough past the last sequence's that nothing of it is left.
int slow_cases(const GameData& data, World& world) {
    auto& fight = world.fight;
    auto& hero = *world.actor;
    const int holy_freeze = data.skills.by_name.at("Holy Freeze");
    const auto zombie = int(data.monsters.by_id.at("zombie1"));
    fight.monsters.clear();
    fight.update_fighters(40);
    const int pace = hero.player_combat.velocity_pct, rate = hero.player_combat.sias, other = hero.other_rate;
    int seq = 0, frame = 0, count = 0, last = 0;
    std::array<int, 4> levels{};
    d2d::rules::Rng make_rng{ 3 };
    const auto look = [&](std::uint32_t now_ms) {
        std::vector<Foe> foes{ fight.player_foe(now_ms) };
        fight.monster_auras(foes, now_ms);
        fight.update_fighters(now_ms);
        return std::array{ hero.player_combat.velocity_pct - pace, hero.player_combat.sias - rate, hero.other_rate - other };
    };
    int bosses = 0;
    while (d2d::test::read_case(std::cin, seq, frame, bosses, levels[0], levels[1], levels[2], levels[3])) {
        const std::string line = std::to_string(seq) + ' ' + std::to_string(frame) + ' ' + std::to_string(bosses) + ' ' + std::to_string(levels[0]) + ' '
                                 + std::to_string(levels[1]) + ' ' + std::to_string(levels[2]) + ' ' + std::to_string(levels[3]);
        if (bosses < 0 || bosses > 4 || frame <= last || (frame - 1) % 50 != 0 || std::uint64_t(frame) * 40 + 40 >= (std::uint64_t{ 1 } << 32))   // the producer's bounds
            throw std::invalid_argument("a case out of range: " + line);
        last = frame;
        fight.monsters.clear();
        for (int k = 0; k < bosses; ++k) {
            if (levels[std::size_t(k)] < 1 || levels[std::size_t(k)] > 99) throw std::invalid_argument("a level out of range: " + line);
            auto& boss = fight.monsters.emplace_back(make_monster(data, zombie, hero.player.x + 1, hero.player.y, make_rng, 0));
            boss.hit_points = boss.stats.hit_points = 1000000;
            boss.aura = holy_freeze;
            boss.aura_lvl = levels[std::size_t(k)];
            boss.aura_next = 0;
        }
        const auto now = look(std::uint32_t(frame) * 40);
        const auto after = look(std::uint32_t(frame + 1) * 40);
        std::printf("%s | %d %d %d %d %d %d\n", line.c_str(), now[0], now[1], now[2], after[0], after[1], after[2]);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc < 2 || std::string_view(argv[1]) != "--holy-freeze-slow") { std::printf("SKIP: needs --holy-freeze-slow < CASES\n"); return D2D_TEST_SKIPPED; }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::fputs("--holy-freeze-slow needs D2_MPQ_DIR\n", stderr); return 1; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(fs::path(mpq_dir), patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::fputs("--holy-freeze-slow: the oracle is 1.14d's game.exe: set D2_PATCH_INSTALLER\n", stderr); return 1; }
    d2d::rules::Rng rng(7);
    constexpr int kPaladin = 3;
    auto made = new_character(*data, kPaladin, "Headless", false, true, rng);
    Character character;
    character.character_class = kPaladin;
    character.name = "Headless";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    const Level* blood_moor = data->level(d2d::rules::level_ids::kBloodMoor);
    if (!blood_moor) throw std::runtime_error("--holy-freeze-slow: the Blood Moor did not build");
    world.level = blood_moor;
    world.actor->aura = -1;
    world.actor->player.x = world.actor->player.y = 10.5f;
    return slow_cases(*data, world);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_holy_freeze_slow: %s\n", error.what());
    return 1;
}
