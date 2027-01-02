// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Zeal's hits (do 13, FUN_005dbc60): on each hit's action frame with hits
// left, the next target by FUN_0056bd10 (the next id up from the struck one)
// and the swing starts over at once (FUN_0056e210 -> FUN_00553b10 with
// Param2 100: frame 0), so a chain of calc1 hits takes calc1 - 1 action
// frames and one whole swing. Dragon Talon's kicks after them. Through the REAL Fight on three Fallen in the
// Blood Moor. Needs the game data.

#include <act1/chain.hpp>
#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <rules.hpp>
#include <sound_ids.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }
    constexpr int kPaladin = 3;
    d2d::rules::Rng made_rng{ 7 };
    auto made_character = new_character(*data, kPaladin, "Headless", false, true, made_rng);
    Character character;
    character.character_class = kPaladin;
    character.name = "Headless";
    character.header = made_character.header;
    character.stats = made_character.stats;
    character.items = made_character.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    world.level = data->level(2);                                 // the Blood Moor: out of town, so in reach finds them
    assert(world.level);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    const int zeal = data->skills.by_name.at("Zeal");
    assert(data->skills.get(zeal)->par[1] == 100);                // Param2 (+0x14c): starts over from frame 0
    fight.skill_level = [](int) { return 5; };                    // calc1 = min(Param5 2 + 5 - 1, Param6 5) = 5 hits
    const auto fallen = data->monsters.by_id.find("fallen1");
    assert(fallen != data->monsters.by_id.end());
    d2d::rules::Rng rng{ 3 };
    const auto place = [&](int count) {
        fight.monsters.clear();
        const float offsets[3][2] = { { 0.6f, 0 }, { -0.6f, 0 }, { 0, 0.6f } };
        for (int index = 0; index < count; ++index) {
            Monster made = make_monster(*data, fallen->second, 10, 10, rng, 0);
            made.stats.hit_points = 50000; made.hit_points = 50000;
            made.unit.x = actor.player.x + offsets[index][0]; made.unit.y = actor.player.y + offsets[index][1];
            fight.add_monster(std::move(made));
        }
    };
    // One chain: the target at each action frame, and how long it took.
    struct Chain { std::vector<int> targets; std::uint32_t took = 0, action = 0, swing = 0; };
    const auto chain = [&] {
        Chain out;
        actor.character.stats.values[d2d::d2s::kMana] = 100 << 8;
        actor.attack_skill = zeal; actor.attack_mon = 0; actor.pmode = -1;
        std::uint32_t now = 1000;
        world.cues.due.clear();
        assert(fight.start_swing(now));
        assert(actor.swing_skill == zeal && actor.kicks_left == 4);
        out.action = actor.action_ms; out.swing = actor.pmode_until - now;
        for (int tick = 0; tick < 400 && actor.pmode >= 0; ++tick) {
            now += 40;
            const bool struck = actor.pstruck;
            const int target = actor.attack_mon;
            const auto started = actor.player.mode_ms;
            fight.player_modes(true, now, 0.04f);
            if (!struck && (actor.pstruck || actor.player.mode_ms != started)) out.targets.push_back(target);   // the last hit, or one that started the next
        }
        out.took = now - 1000;
        return out;
    };
    const auto to_tick = [](std::uint32_t span_ms) { return (span_ms + 39) / 40 * 40; };

    place(3);
    const auto three = chain();
    std::printf("three: %zu hits in %u ms (action %u, swing %u)\n", three.targets.size(), three.took, three.action, three.swing);
    assert((three.targets == std::vector<int>{ 0, 1, 2, 0, 1 }));          // round the ring by id
    assert(three.took == 4 * to_tick(three.action) + to_tick(three.swing));   // four action frames, then one whole swing

    place(1);                                                              // alone: every hit on it (FUN_0056bd10 wraps to the lowest)
    const auto one = chain();
    assert((one.targets == std::vector<int>{ 0, 0, 0, 0, 0 }));
    assert(one.took == three.took);
    std::puts("OK: Zeal's next hit starts on the last one's action frame");

    // Its sounds (FUN_004f4c20): the start's once, then the weapon's swing at each new start, on its frame.
    const auto heard = [&](int sound) { return std::ranges::count(world.cues.due, sound, &Cues::Cue::sound); };
    const int swing_sound = d2d::rules::sound_ids::kSwing[std::size_t(actor.player_combat.hit_class & 0xf)].sound;
    assert(data->skills.get(zeal)->st_sound > 0 && heard(data->skills.get(zeal)->st_sound) == 1);
    assert(swing_sound > 0 && heard(swing_sound) == 5);
    std::vector<std::uint32_t> swung;
    for (const auto& cue : world.cues.due) if (cue.sound == swing_sound) swung.push_back(cue.when_ms);
    for (std::size_t hit = 1; hit < swung.size(); ++hit) assert(swung[hit] == 1000 + std::uint32_t(hit) * to_tick(one.action));

    // Dragon Talon (FUN_005d5970, FUN_005d5a30): the kick its start built and the next land together, then one a swing cut
    // at its action frame: calc1 kicks in calc1 - 1 swings, all at one monster.
    const int talon = data->skills.by_name.at("Dragon Talon");
    fight.skill_level = [](int) { return 20; };
    place(3);
    actor.character.stats.values[d2d::d2s::kMana] = 100 << 8;
    actor.attack_skill = talon; actor.attack_mon = 1; actor.pmode = -1;
    std::uint32_t now = 5000;
    world.cues.due.clear();
    assert(fight.start_swing(now) && actor.swing_skill == talon);
    const int kicks = actor.kicks_left + 1;
    assert(kicks >= 4 && actor.hit_records.find(fight.player_key(), { 1, fight.monsters[1].id }));
    const std::uint32_t action = actor.action_ms, swing = actor.pmode_until - now;
    std::vector<int> left;
    for (int tick = 0; tick < 400 && actor.pmode >= 0; ++tick) {
        now += 40;
        const int before = actor.kicks_left;
        fight.player_modes(true, now, 0.04f);
        assert(actor.pmode < 0 || actor.attack_mon == 1);
        if (actor.kicks_left != before) left.push_back(actor.kicks_left);
    }
    assert(int(left.size()) == kicks - 1 && left.front() == kicks - 2 && left.back() == 0);
    assert(now - 5000 == std::uint32_t(kicks - 2) * to_tick(action) + to_tick(swing));
    assert(!actor.hit_records.find(fight.player_key(), { 1, fight.monsters[1].id }));
    assert(fight.monsters[0].hit_points == 50000 && fight.monsters[2].hit_points == 50000);
    assert(data->skills.get(talon)->st_sound > 0 && heard(data->skills.get(talon)->st_sound) == 1);   // FUN_004f2160 plays none
    std::printf("OK: Dragon Talon's %d kicks take %d swings\n", kicks, kicks - 1);

    // Impale's price is rolled as it starts (FUN_005dab40), when that start's to-hit hits; none as the blow lands.
    const auto weapon = std::ranges::find_if(actor.character.items, [](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped && item.slot == d2d::d2s::body_location::kRightArm; });
    assert(weapon != actor.character.items.end());
    weapon->code = "spr";
    weapon->max_durability = 200; weapon->durability = 200;
    actor.character.stats.values[d2d::d2s::kStr] = actor.character.stats.values[d2d::d2s::kDex] = 200;
    const int impale = data->skills.by_name.at("Impale");
    int worn_at_start = 0;
    for (int cast = 0; cast < 40; ++cast) {
        place(1);
        actor.character.stats.values[d2d::d2s::kMana] = 100 << 8;
        actor.attack_skill = impale; actor.attack_mon = 0; actor.pmode = -1;
        now += 40;
        const int before = weapon->durability;
        const bool started = fight.start_swing(now);
        assert(started && actor.swing_skill == impale && before - weapon->durability <= 1);
        worn_at_start += before - weapon->durability;
        actor.pmode = -1; actor.seq = {};
        actor.hit_records = {};
    }
    assert(worn_at_start > 0 && worn_at_start < 40);
    std::printf("OK: Impale wore the weapon on %d of 40 starts\n", worn_at_start);
    return 0;
} catch (const std::exception& error) {
    std::printf("test_zeal_chain: %s\n", error.what());
    return 1;
}
