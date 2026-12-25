// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-includes: apps/d2d
// A controller's skill at a foe (cmd::UseSkill::pad) goes on while its button is held and ends with it, through the REAL
// World: the stick's walk (cmd::Move) isn't that button, as a mouse's walk is and a finger's stays. Needs the game data.
#include "skills/direct.hpp"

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
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <span>
#include <string_view>
#include <utility>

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
    auto made = new_character(*data, d2d::d2s::kSorceress, "Embers", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kSorceress;
    character.name = "Embers";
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
    foe.id = 42;
    foe.type = int(zombie - data->monsters.types.begin());
    foe.hit_points = foe.stats.hit_points = 100000;
    foe.unit.x = actor->player.x + 4.f;
    foe.unit.y = actor->player.y + 0.4f;
    fight.monsters.clear();
    fight.monsters.push_back(std::move(foe));

    const int fire_bolt = data->skills.by_name.at("Fire Bolt");
    const Order walk{ actor->id, cmd::Move{ actor->player.x, actor->player.y + 6.f, false } };
    const auto casts_in = [&](std::span<const Order> orders, int ticks) {
        int casts = 0;
        for (int tick = 0; tick < ticks; ++tick) {
            now += kTickMs;
            world.tick(orders, now, now - kTickMs);
            actor->character.stats.values[d2d::d2s::kMana] = 100 << 8;
            casts += int(std::ranges::count_if(fight.missiles, [&](const auto& missile) { return missile.friendly && missile.skill == fire_bolt && missile.born == now; }));
        }
        return casts;
    };
    enum class From : std::uint8_t { Pad, Touch, Mouse };
    for (const auto from : { From::Pad, From::Touch, From::Mouse }) {
        const auto& target = fight.monsters.front().unit;
        cmd::UseSkill press{ fire_bolt, target.x, target.y, 42, false };
        if (from != From::Mouse) press = d2d::client::skillpad::direct_cast(fire_bolt, target.x, target.y, 42, false);
        if (from == From::Touch) press.pad = false;
        const std::array both{ walk, Order{ actor->id, press } };
        assert(casts_in(both, 60) > 1);                        // held, the stick out too: again and again
        const int after = casts_in(std::span(&walk, 1), 60);   // the button let go, the stick not
        assert(from == From::Pad ? after <= 1 && actor->attack_mon < 0 : after > 1);
        actor->attack_mon = -1;
        (void)casts_in({}, 40);
    }
    std::puts("OK: a pad's skill stops with its button while the stick still walks");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pad_release: %s\n", error.what());
    return 1;
}
