// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Bone Spirit cast at a monster (do 10, then missile do 7, FUN_005ae780) through the REAL Fight: it turns to it when
// its frames left are a multiple of Param1 (5) and it's 4..24 off. Made on frame N, game.exe first runs it on N + 1
// (FUN_005414d0 runs the missile list before the units', and a new one goes on its head, FUN_00541650), its frames
// left then still Range (128: FUN_005ae1f0 ticks them down after the turn), so it turns at ages 4, 9, 14 ..., not on
// its age's multiples of 5. Needs the game data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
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
#include <optional>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kNecromancer, "Spirits", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kNecromancer;
    character.name = "Spirits";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    world.level = &open;
    world.fight.enter(&open);
    std::uint32_t now = 1000 * kTickMs;
    world.tick({}, now, now - kTickMs);
    auto& fight = world.fight;
    auto* actor = world.actor;
    fight.skill_level = [](int) { return 1; };
    actor->character.stats.values[d2d::d2s::kMana] = 100 << 8;
    using MonType = decltype(data->monsters.types)::value_type;
    const auto zombie = std::ranges::find(data->monsters.types, std::string_view("zombie1"), &MonType::id);
    assert(zombie != data->monsters.types.end());
    Monster foe;
    foe.type = int(zombie - data->monsters.types.begin());
    foe.hit_points = foe.stats.hit_points = 100000;
    foe.unit.x = actor->player.x + 4.f;   // 20 subtiles off: in reach of a turn for its first frames
    foe.unit.y = actor->player.y + 0.4f;
    fight.monsters.clear();
    fight.monsters.push_back(std::move(foe));

    const int spirit = data->skills.by_name.at("Bone Spirit");
    const auto& target = fight.monsters.front();
    actor->attack_mon = 0;   // cast at the monster, not at a point
    assert(fight.cast_missile(spirit, target.unit.x, target.unit.y, now));
    // It moves across the line each frame, so a turn shows as a new velocity.
    std::vector<int> turned;
    std::optional<std::pair<float, float>> last;
    for (int frame = 0; frame < 40; ++frame) {
        fight.monsters.front().unit.y += 0.04f;
        now += kTickMs;
        world.tick({}, now, now - kTickMs);
        for (const auto& missile : fight.missiles)
            if (missile.friendly && missile.skill == spirit) {
                assert(missile.target == 0 && int(missile.dies - missile.born) / 40 == 128);
                if (last && *last != std::pair{ missile.velocity_x, missile.velocity_y }) turned.push_back(int(now - missile.born) / 40);
                last = std::pair{ missile.velocity_x, missile.velocity_y };
            }
    }
    assert(turned.size() >= 3 && turned[0] == 4 && std::ranges::all_of(turned, [](int age) { return age % 5 == 4; }));
    std::puts("OK: Bone Spirit turns to its target at ages 4, 9, 14 ..., on its frames left (FUN_005ae780)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_bone_spirit_turn: %s\n", error.what());
    return 1;
}
