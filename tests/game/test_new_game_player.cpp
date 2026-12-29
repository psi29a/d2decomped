// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A new game's player is a new unit (FUN_00555230): nothing the last game's character had on it stays when
// another one enters (World::enter). Needs the game's MPQs (D2_MPQ_DIR, the 1.14d ones with D2_PATCH_INSTALLER).
//  - the report: a weapon's aura (stat 151) on the first character, still lit on the second in the camp;
//  - the rest: a player with every kind of state on it, hosting a party, then another character's game: the World's
//    hash (state_hash.hpp) is a World's that had no game before.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_events.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <state_hash.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string_view>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

Character made_character(const GameData& data, int cls, const char* name) {
    d2d::rules::Rng rng(7);
    auto made = new_character(data, cls, name, false, true, rng);
    Character character;
    character.character_class = cls;
    character.name = name;
    character.panel = panel_stats(data, made.header, made.items, made.stats);
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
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
    player.body = World::Player::Body{ world.level };
    player.raising = 2;
    player.right_before = player.kept_left = player.kept_right = 3;
    player.exp_lost = player.gold_lost = 77;
    player.talking[0] = 0; player.greeted.push_back(1); player.returning.push_back(1);
    player.hostile_at = world.now; player.tower_line_held = world.now;
    player.just_portaled_until = late;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const fs::path patch_path = patch ? fs::path(patch) : fs::path{};
    auto data = load_game_data(data_dir, patch_path, 0x1234);
    assert(data && data->town.id == 1);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const int might = data->skills.by_name.at("Might"), holy_freeze = data->skills.by_name.at("Holy Freeze");
    constexpr int kSorceress = 1, kBarbarian = 4;

    // An aura on the enemies shows on its wearer in town too; Might's aurafilter takes nobody there.
    const auto shows = [&](const World& world, int skill) { return std::ranges::contains(world.view().aura_states, std::string_view(data->skills.get(skill)->aurastate)); };
    auto wearer = made_character(*data, kBarbarian, "Wearer");
    const auto weapon = std::ranges::find_if(wearer.items, [](const d2d::d2s::Item& item) {
        return item.location == d2d::d2s::item_location::kEquipped && item.slot == d2d::d2s::body_location::kRightArm; });
    assert(weapon != wearer.items.end());
    weapon->props.push_back({ .stat = d2d::rules::kStatItemAura, .param = might, .value = 17 });
    weapon->props.push_back({ .stat = d2d::rules::kStatItemAura, .param = holy_freeze, .value = 5 });
    const auto second = made_character(*data, kSorceress, "Second");

    auto played = std::make_unique<World>(&*data, -1, -1);
    played->enter(wearer);
    std::uint32_t now = 1000;
    const auto run = [&](World& world, int frames) { for (int frame = 0; frame < frames; ++frame, now += kTickMs) world.tick({}, now + kTickMs, now); };
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor && !shows(*played, holy_freeze));
    played->arrive(moor, float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2, "a test");
    run(*played, 60);                                // out of town its events run, each within its perdelay
    assert(!played->fight.dead() && shows(*played, holy_freeze) && shows(*played, might));
    played->enter(second);
    run(*played, 50);                                // in the camp, where no aura pulses (and none was looked at again)
    assert(!shows(*played, holy_freeze) && !shows(*played, might));
    assert(played->lead().gear_auras.empty() && played->lead().gear_aura_events.empty() && played->lead().gear_aura_sources.empty());
    std::printf("OK: a weapon's aura goes with its character: the next one's game starts without it\n");

    // Everything else, against a World with no game behind it. No tick on either: the levels' own rolls stay out of it.
    auto untouched = load_game_data(data_dir, patch_path, 0x1234);
    assert(untouched);
    const auto clean = std::make_unique<World>(&*untouched, -1, -1);
    clean->now = now;
    clean->enter(second);
    const auto want = hash_state(*clean, *untouched, now, 0);
    played = std::make_unique<World>(&*untouched, -1, -1);
    played->now = now;
    played->enter(wearer);
    const auto& guest = played->join(second);         // hosting: the two in one party
    assert(guest.party >= 0 && played->lead().party == guest.party);
    played->fight.gear_worn(now);
    play(*played, might);
    played->loot.found_uniques.assign(8, true);       // uniques that dropped: one of each a game
    played->fissures[{ played->level, 0 }] = { .next_ms = now + 100000, .stopped = true };
    played->enter(second);
    const auto after = hash_state(*played, *untouched, now, 0);
    int differ = 0;
    assert(after.sections.size() == want.sections.size());
    for (std::size_t index = 0; index < want.sections.size(); ++index)
        if (after.sections[index].fnv != want.sections[index].fnv) { ++differ; std::fprintf(stderr, "differs: %s\n", want.sections[index].name.c_str()); }
    // What the hash doesn't read (state_hash.hpp names it).
    const auto& player = played->lead();
    assert(player.conviction.skill == -1 && !player.body && player.just_portaled_until == 0 && player.merc_self_states.empty() && player.one_shots.empty());
    assert(differ == 0);
    std::printf("OK: a new game after another is a first game: the player, their party, its uniques and the rest\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_new_game_player: %s\n", error.what());
    return 1;
}
