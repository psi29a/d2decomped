// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// When Frenzy's charge goes on (do 9, FUN_005d8e00): at the do after a landed blow (FUN_005d8c70 reads the
// flag the last FUN_005d8b10 left), hit or miss. Two-axe swings through the real Fight, each event's blow made
// to land or miss by the monster's defense (a swing that doesn't come out as the row says is retried with
// another seed), against game.exe's charges (tools/emu/frenzy_do.py). Needs the game data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>

using namespace d2d::game;

namespace {

constexpr int kEvents = 6, kBarbarian = d2d::d2s::kBarbarian, kLife = 50000, kTries = 200;

struct Case { int level, hits, alone; std::array<int, kEvents> charges; };
constexpr Case kCases[] = {
#include "frenzy_do_cases.inc"
};

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng made_rng{ 7 };
    auto made_character = new_character(*data, kBarbarian, "Headless", false, true, made_rng);
    Character character;
    character.character_class = kBarbarian;
    character.name = "Headless";
    character.header = made_character.header;
    character.stats = made_character.stats;
    character.items = made_character.items;
    // A hand axe in each hand.
    const auto in_arm = [](const d2d::d2s::Item& item) {
        return item.location == d2d::d2s::item_location::kEquipped
            && (item.slot == d2d::d2s::body_location::kRightArm || item.slot == d2d::d2s::body_location::kLeftArm);
    };
    const auto axe = std::ranges::find_if(character.items, [&](const auto& item) { return in_arm(item) && item.slot == d2d::d2s::body_location::kRightArm; });
    assert(axe != character.items.end());
    auto second = *axe;
    second.slot = d2d::d2s::body_location::kLeftArm;
    std::erase_if(character.items, [&](const auto& item) { return in_arm(item) && item.slot == d2d::d2s::body_location::kLeftArm; });
    character.items.push_back(std::move(second));
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    world.level = data->level(2);                                 // the Blood Moor
    assert(world.level);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    const int frenzy = data->skills.by_name.at("Frenzy");
    const auto fallen = data->monsters.by_id.find("fallen1");
    assert(fallen != data->monsters.by_id.end());
    d2d::rules::Rng rng{ 3 };
    int level = 1;
    fight.skill_level = [&level](int) { return level; };

    const auto charges = [&] {
        const auto held = std::ranges::find(actor.self_states, frenzy, &Fight::SelfState::skill);
        return held == actor.self_states.end() ? -1 : held->level;
    };
    const auto place = [&](int life) {
        fight.monsters.clear();
        Monster made = make_monster(*data, fallen->second, 10, 10, rng, 0);
        made.stats.hit_points = life; made.hit_points = life;
        made.unit.x = actor.player.x + 0.6f; made.unit.y = actor.player.y;
        fight.add_monster(std::move(made));
    };
    std::uint32_t now = 1000;
    // Starts a swing at monster 0 and returns it ready to tick.
    const auto start = [&] {
        actor.character.stats.values[d2d::d2s::kMana] = 100 << 8;
        actor.attack_skill = frenzy; actor.attack_mon = 0; actor.pmode = -1;
        now += 40;
        const bool started = fight.start_swing(now);
        assert(started && actor.swing_skill == frenzy && !actor.seq.empty());
    };
    // Ticks to the swing's next event: true if it came.
    const auto next_event = [&] {
        const int before = actor.seq_struck;
        for (int tick = 0; tick < 100 && actor.pmode >= 0; ++tick) {
            now += 40;
            fight.player_modes(true, now, 0.04f);
            if (actor.seq_struck > before) return true;
        }
        return false;
    };
    const auto finish = [&] {
        for (int tick = 0; tick < 100 && actor.pmode >= 0; ++tick) { now += 40; fight.player_modes(true, now, 0.04f); }
        assert(actor.pmode < 0);
    };
    // Life left alone by a miss, taken by a hit.
    const auto defend = [&](bool hit) { fight.monsters[0].stats.armor_class = hit ? 0 : 1'000'000; };

    // One try of a row: false when a blow didn't come out as the row's bit says (to-hit is 5..95 %).
    const auto attempt = [&](const Case& row, std::uint32_t seed) {
        level = row.level;
        fight.new_game(0);
        actor.self_states.clear();
        actor.hit_records = {};
        actor.seed = d2d::rules::Rng{ seed };
        place(kLife);
        for (int event = 0; event < kEvents; ++event) {
            if (event % 2 == 0) {
                if (event > 0) finish();
                start();
            }
            const bool alone = event % 2 != 0 && (row.alone >> event & 1) != 0;
            const bool hit = (row.hits >> event & 1) != 0;
            defend(hit);
            const float near_x = fight.monsters[0].unit.x;
            if (alone) fight.monsters[0].unit.x = near_x + 30.f;   // nothing in reach for the second hand
            const int life = fight.monsters[0].hit_points;
            const bool came = next_event();
            assert(came);
            if (alone) fight.monsters[0].unit.x = near_x;
            const bool landed = fight.monsters[0].hit_points < life;
            if (!alone && landed != hit) return false;
            assert(!alone || !landed);
            assert(charges() == row.charges[std::size_t(event)]);
        }
        finish();
        return true;
    };

    for (std::size_t index = 0; index < std::size(kCases); ++index) {
        bool reached = false;
        for (int retry = 0; retry < kTries && !reached; ++retry)
            reached = attempt(kCases[index], std::uint32_t(index * kTries + std::size_t(retry)) * 7919U + 1U);
        if (!reached) std::printf("row %zu never came out\n", index);
        assert(reached);
    }

    // The blow that kills the only monster: the second event still puts the charge on (the target is there, dead).
    level = 3;
    fight.new_game(0);
    actor.self_states.clear();
    bool killed = false;
    for (std::uint32_t seed = 1; seed < kTries && !killed; ++seed) {
        fight.new_game(0);
        actor.self_states.clear();
        actor.hit_records = {};
        actor.seed = d2d::rules::Rng{ seed };
        place(1);
        start();
        defend(true);
        const bool first = next_event();
        assert(first);
        if (fight.monsters[0].alive()) { finish(); continue; }
        killed = true;
        assert(charges() == -1);
        const bool second_event = next_event();
        assert(second_event);
        assert(charges() == 1);
        finish();
    }
    assert(killed);

    // The flag outlasts the state: after it has run out, the next do puts a charge on again, its own blow a miss.
    actor.self_states.clear();
    place(kLife);
    start();
    defend(false);
    const bool again = next_event();
    assert(again);
    assert(charges() == 1);
    // A new game forgets the blow.
    finish();
    fight.new_game(0);
    actor.self_states.clear();
    place(kLife);
    start();
    defend(false);
    const bool fresh = next_event();
    assert(fresh);
    assert(charges() == -1);
    std::printf("OK: %zu rows of FUN_005d8e00\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_frenzy_do: %s\n", error.what());
    return 1;
}
