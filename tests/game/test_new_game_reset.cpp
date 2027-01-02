// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A new game's player is a new unit (FUN_00555230): a player with every kind of state on it, hosting a party, then
// another character's game (World::enter): the World's hash (state_hash.hpp) is a World's that had no game before. The
// gear's auras, the uniques found (FUN_00530930 zeroes game +0x1b24) and the fissures' clocks go too. Made-up data.

#include "../test_data.hpp"

#include <character.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <item_events.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <state_hash.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>

using namespace d2d::game;

namespace {

constexpr int kAura = 1;

d2d::test::TestData tables() {
    d2d::test::TestData made;
    auto& aura = made.skill(kAura, "Aura");
    aura.aura = true;
    aura.aurastate = "glow";
    made.state("glow");
    auto& town = made.data.town;
    town.id = d2d::rules::level_ids::kRogueEncampment;
    town.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    town.walk.assign(80 * 80, 0);
    town.start = { 8.f, 8.f };
    return made;
}

Character character_named(const char* name, int cls) {
    Character character;
    character.name = name;
    character.character_class = cls;
    character.stats.values[d2d::d2s::kLevel] = 1;
    character.stats.values[d2d::d2s::kLife] = character.stats.values[d2d::d2s::kMaxLife] = 100 << 8;
    return character;
}

// What a game leaves on its player, one of each kind.
void play(World& world, int skill) {
    auto& player = world.lead();
    const std::uint32_t late = world.now + 100000;
    player.running = true;
    player.aura = skill;
    player.aura_next = player.merc_aura_next = late;
    player.no_mana_regen = true;
    player.self_states.push_back({ .skill = skill, .level = 5, .until = late });
    player.charges.push_back({ .skill = skill, .level = 5, .count = 3, .until = late });
    player.boss_aura = player.conviction = { .skill = skill, .level = 5, .monster_level = 20, .until = late };
    player.rabies = { .skill = skill, .level = 5, .until = late };
    player.curses[0] = player.marks[0] = { .skill = skill, .level = 5, .until = late };
    player.burning = player.skill_delay = player.inferno_list = player.just_hit_until = late;
    player.chilled = player.stunned = player.slow_until = late;
    player.slow_speed = player.slow_rate = 40;
    player.wisp_blessing = { .find = 50, .until = late };
    player.absorb_pool = 100; player.absorb_max = 25600; player.absorb_skill = skill;
    player.storm_next = player.blade_next = player.armageddon_next = player.hurricane_next = late;
    player.strafe_left = 3; player.channel = skill; player.kicks_left = 2; player.attack_skill = player.swing_skill = skill;
    player.leap = Fight::Leap{};
    player.knock = { 0.f, 0.f, 1.f, 1.f };
    player.smove.active = true;
    player.portal_due = true; player.portal_skill = skill;
    player.seq_loop = 1; player.pierce_idx = 9;
    player.interact_npc = player.take_corpse = player.take_portal = player.take_warp = player.pick_item = 0;
    player.walk_pending = player.player.walking = true;
    player.player.path.emplace_back(1.f, 1.f);
    player.ghost = player.out = player.cutscene = player.storage_open = player.had_gidbinn = player.later_join = true;
    player.trade = { .state = PlayerTrade::State::accepted, .with = 2, .gold = 5, .revision = 3, .locked_until = late, .backup = PlayerTrade::Backup{},
                     .walk = 2, .ended_at = late, .notice_at = late };
    player.body = World::Player::Body{ world.level };
    player.raising = 2;
    player.right_before = player.kept_left = player.kept_right = 3;
    player.exp_lost = player.gold_lost = 77;
    player.talking[0] = 0; player.greeted.push_back(1); player.returning.push_back(1);
    player.hostile_at = world.now; player.tower_line_held = world.now;
    player.just_portaled_until = late;
    player.merc_self_states.push_back({ .skill = skill, .level = 5, .until = late });
    player.one_shots.push_back({ 1, world.now });
}

}  // namespace

int main() try {
    auto made = tables();
    auto& data = made.data;
    auto wearer = character_named("Wearer", 4);
    wearer.items.push_back({ .code = "axe", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kRightArm });
    wearer.items.back().props.push_back({ .stat = d2d::rules::kStatItemAura, .param = kAura, .value = 5 });
    const auto second = character_named("Second", 1);
    const std::uint32_t now = 1000;

    const auto clean = std::make_unique<World>(&data, -1, -1);
    clean->now = now;
    clean->enter(second);
    const auto want = hash_state(*clean, data, now, 0);

    const auto played = std::make_unique<World>(&data, -1, -1);
    played->now = now;
    played->enter(wearer);
    const auto& guest = played->join(second);         // hosting: the two in one party
    assert(guest.party >= 0 && played->lead().party == guest.party);
    played->lead().character.items[0].flags = 0;     // the requirements pass flags an item with no Items.txt row (0x4000)
    played->fight.gear_worn(now);
    assert(!played->lead().gear_auras.empty());
    play(*played, kAura);
    played->loot.found_uniques.assign(8, true);       // uniques that dropped: one of each a game
    played->fissures[{ played->level, 0 }] = { .next_ms = now + 100000, .stopped = true };
    played->enter(second);
    const auto after = hash_state(*played, data, now, 0);
    int differ = 0;
    assert(after.sections.size() == want.sections.size());
    for (std::size_t index = 0; index < want.sections.size(); ++index)
        if (after.sections[index].fnv != want.sections[index].fnv) { ++differ; std::fprintf(stderr, "differs: %s\n", want.sections[index].name.c_str()); }
    // What the hash doesn't read (state_hash.hpp names it).
    const auto& player = played->lead();
    assert(player.conviction.skill == -1 && !player.body && player.just_portaled_until == 0 && player.merc_self_states.empty() && player.one_shots.empty());
    assert(player.gear_auras.empty() && player.gear_aura_events.empty() && player.gear_aura_sources.empty());
    assert(differ == 0);
    std::printf("OK: a new game after another is a first game: the player, their party, its uniques and the rest\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_new_game_reset: %s\n", error.what());
    return 1;
}
