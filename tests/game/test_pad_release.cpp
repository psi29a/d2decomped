// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-includes: apps/d2d
// A controller's or a finger's skill at a foe (cmd::UseSkill::pad) goes on while its button is held and ends with it, through the REAL
// World: the stick's walk (cmd::Move) isn't that button, as a mouse's walk is and an unmarked command's stays. On made-up data, and
// with the game's when it's there.
#include "../test_data.hpp"
#include "skills/direct.hpp"

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <compcode.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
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
#include <filesystem>
#include <span>
#include <string_view>
#include <utility>

using namespace d2d::game;
namespace fs = std::filesystem;

namespace {

// `bolt` at a foe `type` four tiles off, in `world` standing in the open.
void a_pads_skill_ends_with_its_button(World& world, int bolt, int type) {
    std::uint32_t now = 1000 * kTickMs;
    world.tick({}, now, now - kTickMs);
    auto& fight = world.fight;
    auto* actor = world.actor;
    fight.skill_level = [](int) { return 1; };
    actor->character.stats.values[d2d::d2s::kMana] = 100 << 8;
    Monster foe;
    foe.id = 42;
    foe.type = type;
    foe.hit_points = foe.stats.hit_points = 100000;
    foe.unit.x = actor->player.x + 4.f;
    foe.unit.y = actor->player.y + 0.4f;
    fight.monsters.clear();
    fight.monsters.push_back(std::move(foe));

    // The stick's walk from where the hero is now, back over the start and on: 60 ticks' worth, inside the map.
    const float start_y = actor->player.y;
    const auto stick_out = [&] { return Order{ actor->id, cmd::Move{ actor->player.x, actor->player.y + (actor->player.y > start_y ? -4.5f : 4.5f), false } }; };
    const auto casts_in = [&](std::span<const Order> orders, int ticks) {
        int casts = 0;
        for (int tick = 0; tick < ticks; ++tick) {
            now += kTickMs;
            world.tick(orders, now, now - kTickMs);
            actor->character.stats.values[d2d::d2s::kMana] = 100 << 8;
            casts += int(std::ranges::count_if(fight.missiles, [&](const auto& missile) { return missile.friendly && missile.skill == bolt && missile.born == now; }));
        }
        return casts;
    };
    enum class From : std::uint8_t { Pad, Unmarked, Mouse };
    for (const auto from : { From::Pad, From::Unmarked, From::Mouse }) {
        const auto& target = fight.monsters.front().unit;
        cmd::UseSkill press{ bolt, target.x, target.y, 42, false };
        if (from != From::Mouse) press = d2d::client::skillpad::direct_cast(bolt, target.x, target.y, 42, false);
        if (from == From::Unmarked) press.pad = false;
        const std::array both{ stick_out(), Order{ actor->id, press } };
        const int during = casts_in(both, 60);                 // held, the stick out too: again and again
        assert(during > 1);
        auto walk = stick_out();
        float from_y = actor->player.y;
        const int after = casts_in(std::span(&walk, 1), 60);   // the button let go, the stick not
        assert(from == From::Pad ? after <= 1 && actor->attack_mon < 0 && std::abs(actor->player.y - from_y) > 1.f : after > 1);
        actor->attack_mon = -1;
        static_cast<void>(casts_in({}, 40));
        // A plain command that queues no attack (the spell at the ground) right after the press: the attack is still the press's.
        const std::array covered{ stick_out(), Order{ actor->id, press }, Order{ actor->id, cmd::UseSkill{ bolt, actor->player.x, actor->player.y + 3.f, -1, false } } };
        static_cast<void>(casts_in(covered, 1));
        assert(actor->pmode == kModeSC && actor->attack_mon == 0);
        walk = stick_out();
        from_y = actor->player.y;
        const int uncovered = casts_in(std::span(&walk, 1), 60);
        assert(from == From::Pad ? uncovered <= 1 && actor->attack_mon < 0 && std::abs(actor->player.y - from_y) > 1.f : uncovered > 1);
        actor->attack_mon = -1;
        static_cast<void>(casts_in({}, 40));
    }
}

void on_made_up_data() {
    constexpr int kBolt = 1;
    d2d::test::TestData made;
    auto& data = made.data;
    made.skill(0, "Attack") = { .id = 0, .name = "Attack", .srvdofunc = d2d::rules::ServerDoFunction::kAttack, .anim = "A1", .range = "h2h" };
    made.skill(kBolt, "Test bolt") = { .id = kBolt, .name = "Test bolt", .anim = "SC", .srvmissile = "test bolt" };
    data.missiles["test bolt"] = { .name = "test bolt", .vel = 10, .range = 12 };
    made.monster(0, "foe");
    made.mon_level(1, 10, 0, 0, 0);
    data.walk_velocity[0] = 6;
    data.run_velocity[0] = 9;
    for (const int mode : { kModeA1, kModeSC }) {
        std::array<std::uint8_t, 19> key{ 0, std::uint8_t(mode) };
        key[18] = std::uint8_t(d2d::compcode::wclass_id("hth"));   // nothing in hand (rules::unit_weapon_class)
        data.composite_timings.emplace(key, GameData::AnimTiming{ .speed = 256, .frames = 4, .action = 2 });
    }
    World world(&data, 5, 5);
    Level field;
    field.id = d2d::rules::level_ids::kBloodMoor;
    field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    field.walk.assign(80 * 80, 0);
    world.level = &field;
    a_pads_skill_ends_with_its_button(world, kBolt, 0);
    std::puts("OK: a pad's skill stops with its button while the stick still walks");
}

}  // namespace

int main() try {
    on_made_up_data();
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: the game's own data: no d2data.mpq in %s\n", data_dir.string().c_str()); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: the game's own data: needs 1.14d (D2_PATCH_INSTALLER)\n"); return 0; }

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
    // Where the walk has ten tiles with nothing in its way.
    const auto clear = [&](int x, int y) {
        for (int step = -25; step <= 25; ++step)
            if (open.unit_blocked(float(x) + .1f, float(y) + float(step) / 5.f + .1f)) return false;
        return true;
    };
    bool stands = false;
    for (int y = 6; y < open.ds1.height() - 6 && !stands; ++y)
        for (int x = 6; x < open.ds1.width() - 10 && !stands; ++x)
            if (clear(x, y)) {
                world.actor->player.x = float(x) + .1f;
                world.actor->player.y = float(y) + .1f;
                stands = true;
            }
    assert(stands);
    using MonType = decltype(data->monsters.types)::value_type;
    const auto zombie = std::ranges::find(data->monsters.types, std::string_view("zombie1"), &MonType::id);
    assert(zombie != data->monsters.types.end());
    a_pads_skill_ends_with_its_button(world, data->skills.by_name.at("Fire Bolt"), int(zombie - data->monsters.types.begin()));
    std::puts("OK: with the game's own data too");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pad_release: %s\n", error.what());
    return 1;
}
