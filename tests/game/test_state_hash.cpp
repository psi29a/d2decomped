// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// d2d.statehash/1 (components/game/state_hash.hpp). Needs the game data (skips without).
//  - MUTATION CASES: one case per field or group of a hashed section (10 sections; the counts are printed). A case changes
//    one field of a live World, and the hash must change in that section and in no other; undoing it restores the hash
//    exactly (a pure function of the state). A case that pushes an element into a container shows the container's count
//    is walked, not that the element's fields are; not every written member has its own case. Three more checks cover the
//    header (tick, time since the start, world.now), and two the keyed-container order and the float bit pattern;
//  - two runs of one scenario, each on its own GameData (a fresh load, the heap shifted, its clock starting elsewhere),
//    give the same hash and the same event lines at every tick; another seed gives another hash.
//    The five-process form of the same claim is test_state_hash_procs.

#include "ai/units.hpp"

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <hire.hpp>
#include <install.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <npc.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <shadows.hpp>
#include <shake.hpp>
#include <spawning.hpp>
#include <state_hash.hpp>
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
#include <format>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <utility>
#include <variant>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;
namespace game = d2d::game;

namespace {

constexpr std::uint32_t kStart = 60 * kTickMs;

int failures = 0;
void check(bool passed, const std::string& what) {
    if (!passed) { std::fprintf(stderr, "FAIL: %s\n", what.c_str()); ++failures; }
}

using Undo = std::function<void()>;
template <class T> Undo set(T& field, T value) { T old = field; field = std::move(value); return [&field, old] { field = old; }; }
template <class T> Undo bump(T& field) { T old = field; field = T(field + 1); return [&field, old] { field = old; }; }
template <class T> Undo bump_f(T& field) { T old = field; field = std::nextafter(field, T(1e30)); return [&field, old] { field = old; }; }   // one ulp up
// A per-level entry: its vector gets `value`; the undo takes it out and the entry too when it was not there before.
template <class Map, class T> Undo push_keyed(Map& map, const game::Level* key, T value) {
    const bool existed = map.contains(key);
    map[key].push_back(std::move(value));
    return [&map, key, existed] { map[key].pop_back(); if (!existed) map.erase(key); };
}
template <class V, class T> Undo push(V& vec, T value) { vec.push_back(std::move(value)); return [&vec] { vec.pop_back(); }; }

struct Case {
    std::string name, section;
    std::function<Undo(game::World&, const game::GameData&)> apply;
};

// The player walks at the nearest live monster and hits it when close: a choice made from the World's state alone.
std::vector<Order> orders_for(const World& world, int tick) {
    std::vector<Order> orders;
    if (tick % 5 != 0) return orders;
    const auto& lead = world.lead();
    const float x = lead.player.x, y = lead.player.y;
    const Monster* nearest = nullptr;
    float best = 1e9f;
    for (const auto& monster : world.fight.monsters) {
        if (monster.hit_points <= 0) continue;
        const float dx = monster.unit.x - x, dy = monster.unit.y - y;
        if (const float distance = dx * dx + dy * dy; distance < best) { best = distance; nearest = &monster; }
    }
    if (!nearest) return orders;
    const float to_x = nearest->unit.x, to_y = nearest->unit.y;
    if (best > 9.f) orders.push_back({ lead.id, cmd::Move{ .x = to_x, .y = to_y, .fresh = true } });
    else orders.push_back({ lead.id, cmd::UseSkill{ .skill = 0, .x = to_x, .y = to_y, .unit = nearest->id, .left = true } });
    return orders;
}

struct Fixture {
    const GameData& data;
    std::unique_ptr<World> world;
    std::uint32_t start_ms;
    std::uint32_t now_ms;
    int tick = 0;
};

Fixture make(const GameData& data, std::uint32_t start_ms, std::uint32_t rng_seed) {
    const auto* moor = data.level(d2d::rules::level_ids::kBloodMoor);
    if (!moor) throw std::runtime_error("Blood Moor is missing from the game data");
    d2d::rules::Rng rng(rng_seed);
    constexpr int kBarbarian = 4;
    auto made = new_character(data, kBarbarian, "Hasher", false, true, rng);
    Character character;
    character.character_class = kBarbarian;
    character.name = "Hasher";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    Fixture fixture{ data, std::make_unique<World>(&data, -1, -1), start_ms, start_ms };
    fixture.world->enter(character);
    fixture.world->arrive(moor, float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2, "a test");
    return fixture;
}

// One tick of the scenario: the monsters near the player go down to one hit now and then (kills, drops), the player
// fights the nearest one. Returns this tick's event lines.
std::vector<std::string> step(Fixture& fixture) {
    World& world = *fixture.world;
    for (auto& monster : world.fight.monsters)
        if (monster.hit_points > 1 && monster.align == 0) monster.set_life_fine(256);
    const auto orders = orders_for(world, fixture.tick);
    world.tick(orders, fixture.now_ms + kTickMs, fixture.now_ms);
    auto lines = take_event_lines(world, fixture.tick);
    ++fixture.tick;
    fixture.now_ms += kTickMs;
    return lines;
}

struct Run {
    std::vector<StateHash> hashes;
    std::vector<std::string> events;
};

Run play(const fs::path& data_dir, const fs::path& patch, std::uint32_t start_ms, std::uint32_t rng_seed, int ticks) {
    // Its own GameData: the levels a first run built stay in it, and a second World on them starts from a different state.
    auto loaded = load_game_data(data_dir, patch, 4660);
    assert(loaded);
    const GameData& data = *loaded;
    Fixture fixture = make(data, start_ms, rng_seed);
    Run run;
    for (int index = 0; index < ticks; ++index) {
        for (auto& line : step(fixture)) run.events.push_back(std::move(line));
        run.hashes.push_back(hash_state(*fixture.world, data, start_ms, fixture.tick));
    }
    return run;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const fs::path patch_path = patch ? fs::path(patch) : fs::path{};
    game::wait_for_level_builds = true;   // levels are installed in id order, never "when a thread is done"
    auto loaded = load_game_data(data_dir, patch_path, 4660);
    assert(loaded);
    const GameData& data = *loaded;

    // ---- the fixture: a run of 300 ticks, so the World holds monsters, items, timers.
    Fixture fixture = make(data, kStart, 7);
    for (int index = 0; index < 300; ++index) step(fixture);
    game::World& world = *fixture.world;
    check(!world.fight.monsters.empty() && world.fight.monsters.size() >= 2, "the fixture has monsters");
    check(!world.loot.ground.empty(), "the fixture has a ground item");
    check(!world.players.front()->character.items.empty(), "the fixture's hero has items");

    const std::uint32_t origin = kStart;
    const int tick = fixture.tick;
    auto baseline = [&] { return hash_state(world, data, origin, tick); };
    auto& hero = *world.players.front();
    game::Monster spare = world.fight.monsters.front();
    spare.id = 9001;
    game::Missile shot;
    shot.x = 10.5f; shot.y = 11.25f; shot.born = origin + 400; shot.dies = origin + 900; shot.owner = 5; shot.min = 3; shot.max = 7;
    world.fight.missiles.push_back(shot);
    (void)hero;
    const game::Level* here = world.level;
    {   // the cases poke at the hero's first pet
        game::Fight::Hero::Pet pet0;
        pet0.monster = world.fight.monsters.front();
        pet0.monster.id = 9002;
        world.players.front()->pets.push_back(pet0);
    }
    if (world.npc_states.empty()) world.npc_states.push_back(game::UnitState{});   // the cases poke at its first entry
    world.fight.monsters[1].away = game::Monster::Away{};                          // and at the one put away
    const StateHash base = baseline();   // with the missile in
    check(base.fnv == baseline().fnv, "control: hashing twice gives the same hash");
    check(base.sections.size() == 11, "eleven sections");

    std::vector<Case> cases;
    auto add = [&](const std::string& name, const std::string& section, std::function<Undo(game::World&, const game::GameData&)> apply) { cases.push_back({ name, section, std::move(apply) }); };
    auto mon = [](game::World& wld) -> game::Monster& { return wld.fight.monsters.front(); };
    auto shot_of = [](game::World& wld) -> game::Missile& { return wld.fight.missiles.back(); };
    (void)shot_of;

    // 2. rng
    add("rng.low", "rng", [](auto& wld, auto&) { return bump(wld.rng.low); });
    add("rng.high", "rng", [](auto& wld, auto&) { return bump(wld.rng.high); });
    add("spawning.game rng", "rng", [](auto& wld, auto&) { return bump(wld.fight.spawning.game.low); });
    add("spawning.objects rng", "rng", [](auto& wld, auto&) { return bump(wld.fight.spawning.objects.high); });
    add("spawning.proxy rng", "rng", [](auto& wld, auto&) { return bump(wld.fight.spawning.proxy.low); });
    add("spawning.quests rng", "rng", [](auto& wld, auto&) { return bump(wld.fight.spawning.quests.low); });
    add("level room seed", "rng", [here](auto& wld, auto&) { return push(wld.fight.spawning.levels.at(here).room_seeds, d2d::rules::Rng{ 3 }); });
    add("level early seed", "rng", [here](auto& wld, auto&) { return push(wld.fight.spawning.levels.at(here).early_seeds, std::optional<d2d::rules::Rng>{ d2d::rules::Rng{ 3 } }); });
    // 3. players
    add("player.id", "players", [](auto& wld, auto&) { return bump(wld.players.front()->id); });
    add("player.seed", "players", [](auto& wld, auto&) { return bump(wld.players.front()->seed.low); });
    add("player.position", "players", [](auto& wld, auto&) { return bump(wld.players.front()->player.x.raw); });
    add("player.life (stat 6)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.stats.values[6]); });
    add("player.mana (stat 8)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.stats.values[8]); });
    add("player.stamina (stat 10)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.stats.values[10]); });
    add("player.level (stat 12)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.stats.values[12]); });
    add("player.experience (stat 13)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.stats.values[13]); });
    add("player.gold (stat 14)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.stats.values[14]); });
    add("player.skill level", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.stats.skills[3]); });
    add("player.mode", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pmode); });
    add("player.mode end (time)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pmode_until); });
    add("player.skill_delay (time)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->skill_delay); });
    add("player.curse", "players", [](auto& wld, auto&) { return bump(wld.players.front()->curses[0].skill); });
    add("player.attack target", "players", [](auto& wld, auto&) { return bump(wld.players.front()->attack_mon); });
    add("player.prate (float)", "players", [](auto& wld, auto&) { return bump_f(wld.players.front()->prate); });
    add("player.regen accumulator (double)", "players", [](auto& wld, auto&) { return bump_f(wld.players.front()->regen_acc_life); });
    add("player.quest word", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.quests[0][5]); });
    add("player.item field", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.items.front().quality); });
    add("player.item uid", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.items.front().uid); });
    add("player.item prop value", "players", [](auto& wld, auto&) -> Undo {
        auto& item = wld.players.front()->character.items.front();
        if (item.props.empty()) return push(item.props, d2d::d2s::ItemProp{ 1, 0, 1 });
        return bump(item.props.front().value);
    });
    add("player.item added", "players", [](auto& wld, auto&) { return push(wld.players.front()->character.items, d2d::d2s::Item{}); });
    add("player.merc experience (header)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.merc_exp); });
    add("player.merc seed (header)", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.merc_seed); });
    add("player.held item", "players", [](auto& wld, auto&) { auto& held = wld.players.front()->held; held = d2d::d2s::Item{}; return Undo([&held] { held.reset(); }); });
    add("player.mercenary", "players", [spare](auto& wld, auto&) { auto& merc = wld.players.front()->merc; merc = spare; return Undo([&merc] { merc.reset(); }); });
    add("player.pet", "players", [spare](auto& wld, auto&) { game::Fight::Hero::Pet pet; pet.monster = spare; return push(wld.players.front()->pets, pet); });
    add("player.corpse", "players", [](auto& wld, auto&) { return push(wld.players.front()->corpses, game::World::Player::Corpse{}); });
    add("player.ghost flag", "players", [](auto& wld, auto&) { auto& ghost = wld.players.front()->ghost; return set(ghost, !ghost); });
    add("player.walk target", "players", [](auto& wld, auto&) { return bump_f(wld.players.front()->target_x); });
    add("player.NPC to interact", "players", [](auto& wld, auto&) { return bump(wld.players.front()->interact_npc); });
    add("player count", "players", [](auto& wld, auto&) -> Undo { auto copy = std::make_unique<game::World::Player>(); wld.players.push_back(std::move(copy)); return [&wld] { wld.players.pop_back(); }; });
    add("hero.last_paid", "players", [](auto& wld, auto&) { return bump(wld.players.front()->last_paid); });
    add("hero.last_frame", "players", [](auto& wld, auto&) { return bump(wld.players.front()->last_frame); });
    add("hero.merc_target", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_target); });
    add("hero.merc_growth", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_growth); });
    add("hero.merc_aura", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_aura); });
    add("hero.merc_skill", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_skill); });
    add("hero.merc_skill_level", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_skill_level); });
    add("hero.owner_mode", "players", [](auto& wld, auto&) { return bump(wld.players.front()->owner_mode); });
    add("hero.footstep_cursor", "players", [](auto& wld, auto&) { return bump(wld.players.front()->footstep_cursor); });
    add("hero.portal_skill", "players", [](auto& wld, auto&) { return bump(wld.players.front()->portal_skill); });
    add("hero.absorb_max", "players", [](auto& wld, auto&) { return bump(wld.players.front()->absorb_max); });
    add("hero.absorb_frac", "players", [](auto& wld, auto&) { return bump(wld.players.front()->absorb_frac); });
    add("hero.storm_last", "players", [](auto& wld, auto&) { return bump(wld.players.front()->storm_last); });
    add("hero.bo_life", "players", [](auto& wld, auto&) { return bump(wld.players.front()->bo_life); });
    add("hero.bo_mana", "players", [](auto& wld, auto&) { return bump(wld.players.front()->bo_mana); });
    add("hero.stamina_share", "players", [](auto& wld, auto&) { return bump(wld.players.front()->stamina_share); });
    add("hero.merc_seq_done", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_seq_done); });
    add("hero.list_serial", "players", [](auto& wld, auto&) { return bump(wld.players.front()->list_serial); });
    add("hero.merc_listed", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_listed); });
    add("hero.seq_speed", "players", [](auto& wld, auto&) { return bump(wld.players.front()->seq_speed); });
    add("hero.seq_struck", "players", [](auto& wld, auto&) { return bump(wld.players.front()->seq_struck); });
    add("hero.seq_sounded", "players", [](auto& wld, auto&) { return bump(wld.players.front()->seq_sounded); });
    add("hero.merc_pierce_idx", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_pierce_idx); });
    add("hero.effect_serial", "players", [](auto& wld, auto&) { return bump(wld.players.front()->effect_serial); });
    add("hero.action_ms", "players", [](auto& wld, auto&) { return bump(wld.players.front()->action_ms); });
    add("hero.seq_since", "players", [](auto& wld, auto&) { return bump(wld.players.front()->seq_since); });
    add("hero.whirl_next", "players", [](auto& wld, auto&) { return bump(wld.players.front()->whirl_next); });
    add("hero.charge_next_do", "players", [](auto& wld, auto&) { return bump(wld.players.front()->charge_next_do); });
    add("hero.storm_next", "players", [](auto& wld, auto&) { return bump(wld.players.front()->storm_next); });
    add("hero.blade_next", "players", [](auto& wld, auto&) { return bump(wld.players.front()->blade_next); });
    add("hero.armageddon_next", "players", [](auto& wld, auto&) { return bump(wld.players.front()->armageddon_next); });
    add("hero.hurricane_next", "players", [](auto& wld, auto&) { return bump(wld.players.front()->hurricane_next); });
    add("hero.merc_heal_until", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_heal_until); });
    add("hero.merc_poison_until", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_poison_until); });
    add("hero.seq_frame_ms", "players", [](auto& wld, auto&) { return bump(wld.players.front()->seq_frame_ms); });
    add("hero.armageddon_word", "players", [](auto& wld, auto&) { return bump(wld.players.front()->armageddon_word); });
    add("hero.frenzy_aimed", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->frenzy_aimed; return set(flag, !flag); });
    add("hero.frenzy_landed", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->frenzy_landed; return set(flag, !flag); });
    add("hero.direct_swing", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->direct_swing; return set(flag, !flag); });
    add("hero.seq_loop", "players", [](auto& wld, auto&) { return bump(wld.players.front()->seq_loop); });
    add("hero.whirl_begun", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->whirl_begun; return set(flag, !flag); });
    add("hero.whirl_left", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->whirl_left; return set(flag, !flag); });
    add("hero.channel_armed", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->channel_armed; return set(flag, !flag); });
    add("hero.portal_due", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->portal_due; return set(flag, !flag); });
    add("hero.merc_chase", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->merc_chase; return set(flag, !flag); });
    add("hero.move_x", "players", [](auto& wld, auto&) { return bump_f(wld.players.front()->move_x); });
    add("hero.move_y", "players", [](auto& wld, auto&) { return bump_f(wld.players.front()->move_y); });
    add("hero.owed.skill", "players", [](auto& wld, auto&) { return bump(wld.players.front()->owed.skill); });
    add("hero.owed.lvl", "players", [](auto& wld, auto&) { return bump(wld.players.front()->owed.lvl); });
    add("hero.regen list", "players", [](auto& wld, auto&) { return push(wld.players.front()->regen, game::Fight::Hero::Regen{ 1.0, 2.0, 3, false }); });
    add("hero.potion_states", "players", [](auto& wld, auto&) { return push(wld.players.front()->potion_states, game::Fight::Hero::PotionState{ {}, 5, "x" }); });
    add("hero.stamina_pot.bonus", "players", [](auto& wld, auto&) { return bump(wld.players.front()->stamina_pot.bonus); });
    add("hero.stamina_pot.until", "players", [](auto& wld, auto&) { return bump(wld.players.front()->stamina_pot.until); });
    add("hero.boost.shrine", "players", [](auto& wld, auto&) { return bump(wld.players.front()->boost.shrine); });
    add("hero.boost.until", "players", [](auto& wld, auto&) { return bump(wld.players.front()->boost.until); });
    add("hero.boost.instance", "players", [](auto& wld, auto&) { return bump(wld.players.front()->boost.instance); });
    add("hero.boost.stats", "players", [](auto& wld, auto&) { return push(wld.players.front()->boost.stats, std::pair<int, int>{ 1, 2 }); });
    add("hero.self_states", "players", [](auto& wld, auto&) { return push(wld.players.front()->self_states, game::Fight::Hero::SelfState{ 1, 2, 3, 4 }); });
    add("hero.host_states", "players", [](auto& wld, auto&) { return push(wld.players.front()->host_states, std::pair<std::string, game::Fight::Hero::SelfState>{ "a", {} }); });
    add("hero.charges", "players", [](auto& wld, auto&) { return push(wld.players.front()->charges, game::Fight::Hero::Charge{ 1, 2, 3, 4 }); });
    add("hero.wisp_blessing.find", "players", [](auto& wld, auto&) { return bump(wld.players.front()->wisp_blessing.find); });
    add("hero.wisp_blessing.until", "players", [](auto& wld, auto&) { return bump(wld.players.front()->wisp_blessing.until); });
    add("hero.merc_potion_states", "players", [](auto& wld, auto&) { return push(wld.players.front()->merc_potion_states, game::Fight::Hero::PotionState{ {}, 5, "x" }); });
    add("hero.item_charge", "players", [](auto& wld, auto&) { return bump(wld.players.front()->item_charge.left); });
    add("hero.attack_charge", "players", [](auto& wld, auto&) { return bump(wld.players.front()->attack_charge.skill); });
    add("hero.smove.target_x", "players", [](auto& wld, auto&) { return bump_f(wld.players.front()->smove.target_x); });
    add("hero.smove.speed", "players", [](auto& wld, auto&) { return bump_f(wld.players.front()->smove.speed); });
    add("hero.smove.active", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->smove.active; return set(flag, !flag); });
    add("hero.smove.route", "players", [](auto& wld, auto&) { return push(wld.players.front()->smove.route, std::pair<float, float>{ 1.f, 2.f }); });
    add("hero.hit_records", "players", [](auto& wld, auto&) { return push(wld.players.front()->hit_records.nodes, typename decltype(wld.players.front()->hit_records)::Node{}); });
    add("hero.blaze_subtile", "players", [](auto& wld, auto&) { return bump(wld.players.front()->blaze_subtile.first); });
    add("hero.merc_buff", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_buff.skill); });
    add("hero.merc_cry", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_cry.until); });
    add("hero.merc_ids", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_ids[2]); });
    add("hero.merc_levels", "players", [](auto& wld, auto&) { return bump(wld.players.front()->merc_levels[4]); });
    add("hero.footsteps", "players", [](auto& wld, auto&) { return bump(wld.players.front()->footsteps[7].first); });
    add("hero.warp_spot", "players", [](auto& wld, auto&) { return bump(wld.players.front()->warp_spot.second); });
    add("hero.pet_summons", "players", [](auto& wld, auto&) { return push(wld.players.front()->pet_summons, game::Fight::Hero::PetSummon{}); });
    add("hero.self_struck", "players", [](auto& wld, auto&) { return push(wld.players.front()->self_struck, 3); });
    add("hero.gear_aura_events", "players", [](auto& wld, auto&) { return push(wld.players.front()->gear_aura_events, game::Fight::Hero::GearAuraEvent{}); });
    add("hero.gear_aura_sources", "players", [](auto& wld, auto&) { return push(wld.players.front()->gear_aura_sources, game::Fight::Hero::GearAuraSource{}); });
    add("hero.gear_states", "players", [](auto& wld, auto&) { return push(wld.players.front()->gear_states, game::Fight::Hero::GearState{}); });
    add("hero.gear_state_sources", "players", [](auto& wld, auto&) { return push(wld.players.front()->gear_state_sources, game::Fight::Hero::GearStateSource{}); });
    add("pet.shot_skill", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().shot_skill); });
    add("pet.shot_level", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().shot_level); });
    add("pet.shots", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().shots); });
    add("pet.ranged", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().ranged); });
    add("pet.ranged_level", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().ranged_level); });
    add("pet.aura", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().aura); });
    add("pet.aura_level", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().aura_level); });
    add("pet.thorns", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().thorns); });
    add("pet.fire_lo", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().fire_lo); });
    add("pet.fire_hi", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().fire_hi); });
    add("pet.speed_pct", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().speed_pct); });
    add("pet.slow", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().slow); });
    add("pet.to_hit_unscaled", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().to_hit_unscaled); });
    add("pet.damage_pct", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().damage_pct); });
    add("pet.to_hit_pct", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().to_hit_pct); });
    add("pet.skill_low", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().skill_low); });
    add("pet.skill_high", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().skill_high); });
    add("pet.skill_to_hit", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().skill_to_hit); });
    add("pet.variant", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().variant); });
    add("pet.cast", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().cast); });
    add("pet.seq_done", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().seq_done); });
    add("pet.seq_rate", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().seq_rate); });
    add("pet.left_skill", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().left_skill); });
    add("pet.bo_life", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().bo_life); });
    add("pet.blade_next", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().blade_next); });
    add("pet.skill_damage", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->pets.front().skill_damage; return set(flag, !flag); });
    add("pet.lined", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->pets.front().lined; return set(flag, !flag); });
    add("pet.killself", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->pets.front().killself; return set(flag, !flag); });
    add("pet.unlisted", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->pets.front().unlisted; return set(flag, !flag); });
    add("pet.untargetable", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->pets.front().untargetable; return set(flag, !flag); });
    add("pet.idle", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->pets.front().idle; return set(flag, !flag); });
    add("pet.mirror", "players", [](auto& wld, auto&) { auto& flag = wld.players.front()->pets.front().mirror; return set(flag, !flag); });
    add("pet.cast_x", "players", [](auto& wld, auto&) { return bump_f(wld.players.front()->pets.front().cast_x); });
    add("pet.cast_y", "players", [](auto& wld, auto&) { return bump_f(wld.players.front()->pets.front().cast_y); });
    add("pet.res", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().res[2]); });
    add("pet.a1_unscaled", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().a1_unscaled[1]); });
    add("pet.ctrl", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().ctrl[1]); });
    add("pet.line", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().line[1].second); });
    add("pet.skill_list", "players", [](auto& wld, auto&) { return push(wld.players.front()->pets.front().skill_list, d2d::rules::ShadowListed{}); });
    add("pet.charges", "players", [](auto& wld, auto&) { return push(wld.players.front()->pets.front().charges, game::Fight::Hero::Charge{}); });
    add("pet.buffs", "players", [](auto& wld, auto&) { return push(wld.players.front()->pets.front().buffs, game::Fight::Hero::SelfState{}); });
    add("pet.curse", "players", [](auto& wld, auto&) { return bump(wld.players.front()->pets.front().curse.level); });
    add("pet.buff_stats", "players", [](auto& wld, auto&) -> Undo { auto& merc = wld.players.front()->pets.front().buff_stats; merc[77] = 5; return [&wld] { wld.players.front()->pets.front().buff_stats.erase(77); }; });
    // 4. monsters
    add("monster.id", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).id); });
    add("monster.type", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).type); });
    add("monster.seed", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).seed.high); });
    add("monster.x", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).unit.x.raw); });
    add("monster.y", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).unit.y.raw); });
    add("monster.facing", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).unit.facing.now); });
    add("monster.mode", "monsters", [mon](auto& wld, auto&) { auto& merc = mon(wld).mode; return set<std::string_view>(merc, merc == "DD" ? "A1" : "DD"); });
    add("monster.hit_points", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).hit_points); });
    add("monster.life fraction", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).life_frac); });
    add("monster.alignment", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).align); });
    add("monster.chase target", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).chase); });
    add("monster.next think (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).next_act); });
    add("monster.mode end (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).mode_until); });
    add("monster.poison end (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).poison_until); });
    add("monster.poison rate (double)", "monsters", [mon](auto& wld, auto&) { return bump_f(mon(wld).poison_rate); });
    add("monster.curse state", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).curse.skill); });
    add("monster.states list", "monsters", [mon](auto& wld, auto&) { return push(mon(wld).states, game::Monster::SkillState{ 7, 1, 100, false }); });
    add("monster.mods list", "monsters", [mon](auto& wld, auto&) { return push(mon(wld).mods, 3); });
    add("monster.aware flag", "monsters", [mon](auto& wld, auto&) { auto& ref = mon(wld).aware; return set(ref, !ref); });
    add("monster.home (float)", "monsters", [mon](auto& wld, auto&) { return bump_f(mon(wld).home_x); });
    add("monster added", "monsters", [spare](auto& wld, auto&) { return push(wld.fight.monsters, spare); });
    add("monster order swapped", "monsters", [](auto& wld, auto&) -> Undo {
        std::swap(wld.fight.monsters[0], wld.fight.monsters[1]);
        return [&wld] { std::swap(wld.fight.monsters[0], wld.fight.monsters[1]); };
    });
    add("monster level", "monsters", [here](auto& wld, auto&) { return set<const game::Level*>(wld.fight.mon_level, wld.fight.mon_level == here ? nullptr : here); });
    add("monster.ai_state", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).ai_state); });
    add("monster.ai_state2", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).ai_state2); });
    add("monster.ai_state3", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).ai_state3); });
    add("monster.ai_command", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).ai_command); });
    add("monster.skill_unit", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).skill_unit); });
    add("monster.command_foe", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).command_foe); });
    add("monster.command_until", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).command_until); });
    add("monster.command_corpse", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).command_corpse); });
    add("monster.impregnate_skill", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).impregnate_skill); });
    add("monster.seq_done", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).seq_done); });
    add("monster.mosquito_bites", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).mosquito_bites); });
    add("monster.mosquito_target", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).mosquito_target); });
    add("monster.seq_frame", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).seq_frame); });
    add("monster.charging", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).charging); });
    add("monster.diab_run", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).diab_run); });
    add("monster.bound", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).bound); });
    add("monster.leap_target", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).leap_target); });
    add("monster.away frame", "monsters", [](auto& wld, auto&) { return bump(wld.fight.monsters[1].away.value().frame); });
    add("monster.away room", "monsters", [](auto& wld, auto&) { return bump(wld.fight.monsters[1].away.value().room); });
    add("monster.leap_hold_row", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).leap_hold_row); });
    add("monster.seq_shift_ms", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).seq_shift_ms); });
    add("monster.whirl_row", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).whirl_row); });
    add("monster.whirl_last", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).whirl_last); });
    add("monster.move_pct", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).move_pct); });
    add("monster.breath", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).breath); });
    add("monster.armor_pool", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).armor_pool); });
    add("monster.baal_wave", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).baal_wave); });
    add("monster.point_x", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).point_x); });
    add("monster.point_y", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).point_y); });
    add("monster.special", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).special); });
    add("monster.variant", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).variant); });
    add("monster.skill_x", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).skill_x); });
    add("monster.skill_y", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).skill_y); });
    add("monster.own_level", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).own_level); });
    add("monster.own_max_life", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).own_max_life); });
    add("monster.own_max_life_frac", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).own_max_life_frac); });
    add("monster.walk_pct", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).walk_pct); });
    add("monster.reanimate_row", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).reanimate_row); });
    add("monster.reanimate_for", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).reanimate_for); });
    add("monster.aura", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).aura); });
    add("monster.aura_lvl", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).aura_lvl); });
    add("monster.aura_dmg", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).aura_dmg); });
    add("monster.aura_th", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).aura_th); });
    add("monster.aura_rate", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).aura_rate); });
    add("monster.mana_lo", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).mana_lo); });
    add("monster.mana_hi", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).mana_hi); });
    add("monster.spc_to_hit", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).spc_to_hit); });
    add("monster.area", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).area); });
    add("monster.step", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).step); });
    add("monster.budget", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).budget); });
    add("monster.end_x", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).end_x); });
    add("monster.end_y", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).end_y); });
    add("monster.next_path_type", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).next_path_type); });
    add("monster.next_path_steps", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).next_path_steps); });
    add("monster.mode_start_rate", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).mode_start_rate); });
    add("monster.pet_serial", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).pet_serial); });
    add("monster.cage", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).cage); });
    add("monster.name_seed", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).name_seed); });
    add("monster.quest_think", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).quest_think; return set(flag, !flag); });
    add("monster.struck_event", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).struck_event; return set(flag, !flag); });
    add("monster.impregnated", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).impregnated; return set(flag, !flag); });
    add("monster.seq_once", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).seq_once; return set(flag, !flag); });
    add("monster.fire_hit_landed", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).fire_hit_landed; return set(flag, !flag); });
    add("monster.leaping", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).leaping; return set(flag, !flag); });
    add("monster.nesting", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).nesting; return set(flag, !flag); });
    add("monster.whirl", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).whirl; return set(flag, !flag); });
    add("monster.breath_state", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).breath_state; return set(flag, !flag); });
    add("monster.has_point", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).has_point; return set(flag, !flag); });
    add("monster.armored", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).armored; return set(flag, !flag); });
    add("monster.greeted", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).greeted; return set(flag, !flag); });
    add("monster.asleep", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).asleep; return set(flag, !flag); });
    add("monster.baal_leaves", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).baal_leaves; return set(flag, !flag); });
    add("monster.baal_in", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).baal_in; return set(flag, !flag); });
    add("monster.other", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).other; return set(flag, !flag); });
    add("monster.half_freeze", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).half_freeze; return set(flag, !flag); });
    add("monster.in_aura", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).in_aura; return set(flag, !flag); });
    add("monster.sighted", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).sighted; return set(flag, !flag); });
    add("monster.force_sight", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).force_sight; return set(flag, !flag); });
    add("monster.preset", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).preset; return set(flag, !flag); });
    add("monster.fx_done", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).fx_done; return set(flag, !flag); });
    add("monster.classic", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).classic; return set(flag, !flag); });
    add("monster.leap_from_x", "monsters", [mon](auto& wld, auto&) { return bump_f(mon(wld).leap_from_x); });
    add("monster.leap_from_y", "monsters", [mon](auto& wld, auto&) { return bump_f(mon(wld).leap_from_y); });
    add("monster.leap_to_x", "monsters", [mon](auto& wld, auto&) { return bump_f(mon(wld).leap_to_x); });
    add("monster.leap_to_y", "monsters", [mon](auto& wld, auto&) { return bump_f(mon(wld).leap_to_y); });
    add("monster.leap_pace", "monsters", [mon](auto& wld, auto&) { return bump_f(mon(wld).leap_pace); });
    add("monster.regen_from (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).regen_from); });
    add("monster.corpse_hide_at (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).corpse_hide_at); });
    add("monster.diab_run_ms (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).diab_run_ms); });
    add("monster.leap_until (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).leap_until); });
    add("monster.leap_takeoff (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).leap_takeoff); });
    add("monster.whirl_ms (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).whirl_ms); });
    add("monster.breath_until (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).breath_until); });
    add("monster.breath_next (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).breath_next); });
    add("monster.aura_next (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).aura_next); });
    add("monster.just_hit_until (time)", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).just_hit_until); });
    add("monster.wussie.portal_x", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).wussie.portal_x); });
    add("monster.wussie.portal_y", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).wussie.portal_y); });
    add("monster.wussie.player_id", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).wussie.player_id); });
    add("monster.wussie.portal", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).wussie.portal; return set(flag, !flag); });
    add("monster.wussie.cage_left", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).wussie.cage_left; return set(flag, !flag); });
    add("monster.wussie.player", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).wussie.player; return set(flag, !flag); });
    add("monster.wussie.door_broken", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).wussie.door_broken; return set(flag, !flag); });
    add("monster.wussie.cried", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).wussie.cried; return set(flag, !flag); });
    add("monster.wussie.open_portal", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).wussie.open_portal; return set(flag, !flag); });
    add("monster.wussie.left", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).wussie.left; return set(flag, !flag); });
    add("monster.hands_on", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).hands_on; return set(flag, !flag); });
    add("monster.list_seq", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).list_seq); });
    add("monster.party_rank", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).party_rank); });
    add("monster.death_seq", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).death_seq); });
    add("monster.element_on", "monsters", [mon](auto& wld, auto&) { auto& flag = mon(wld).element_on[1]; return set(flag, !flag); });
    add("monster.rand_kind", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).rand_kind[2]); });
    add("monster.boss_res", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).boss_res[3]); });
    add("monster.gear_res", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).gear_res[4]); });
    add("monster.res_cut", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).res_cut[5]); });
    add("monster.look", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).look[7]); });
    add("monster.scheduled_older_think_ms", "monsters", [mon](auto& wld, auto&) { auto& ref = mon(wld).scheduled_older_think_ms; const auto old = ref; ref = old.value_or(0) + 1; return Undo([&ref, old] { ref = old; }); });
    add("monster.wanderer_spot", "monsters", [mon](auto& wld, auto&) { auto& ref = mon(wld).wanderer_spot; const auto old = ref; ref = std::make_pair(old ? old->first + 1 : 1, 2); return Undo([&ref, old] { ref = old; }); });
    add("monster.chamber_portal", "monsters", [mon](auto& wld, auto&) { auto& ref = mon(wld).chamber_portal; const auto old = ref; ref = std::make_pair(old ? old->first + 1 : 1, 2); return Undo([&ref, old] { ref = old; }); });
    add("monster.seq_mode", "monsters", [mon](auto& wld, auto&) { auto& merc = mon(wld).seq_mode; return set<std::string_view>(merc, merc == "A2" ? "A1" : "A2"); });
    add("monster.left_mode", "monsters", [mon](auto& wld, auto&) { auto& merc = mon(wld).left_mode; return set<std::string_view>(merc, merc == "GH" ? "NU" : "GH"); });
    add("monster.scarab_due", "monsters", [mon](auto& wld, auto&) { return push(mon(wld).scarab_due, std::uint32_t(5)); });
    add("monster.steps", "monsters", [mon](auto& wld, auto&) { return push(mon(wld).steps, std::pair<int, int>{ 1, 2 }); });
    add("monster.path", "monsters", [mon](auto& wld, auto&) { return push(mon(wld).path, std::pair<int, int>{ 1, 2 }); });
    add("monster.host_states", "monsters", [mon](auto& wld, auto&) { return push(mon(wld).host_states, std::string_view("x")); });
    add("monster.landing_mark", "monsters", [mon](auto& wld, auto&) { return bump(mon(wld).landing_mark.x.raw); });
    // 5. missiles
    add("missile.x (float)", "missiles", [shot_of](auto& wld, auto&) { return bump_f(shot_of(wld).x); });
    add("missile.velocity (float)", "missiles", [shot_of](auto& wld, auto&) { return bump_f(shot_of(wld).velocity_x); });
    add("missile.born (time)", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).born); });
    add("missile.dies (time)", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).dies); });
    add("missile.owner", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).owner); });
    add("missile.damage", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).max); });
    add("missile.seed", "missiles", [shot_of](auto& wld, auto&) { auto& ref = shot_of(wld).seed; ref = d2d::rules::Rng{ 5 }; return Undo([&ref] { ref.reset(); }); });
    add("missile.target", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).target); });
    add("missile.struck list", "missiles", [shot_of](auto& wld, auto&) { auto& ref = *shot_of(wld).struck; return push(ref, 4); });
    add("missile.flight.x", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).flight.x); });
    add("missile.flight.y", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).flight.y); });
    add("missile.flight.aim_x", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).flight.aim_x); });
    add("missile.flight.aim_y", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).flight.aim_y); });
    add("missile.flight.velocity", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).flight.velocity); });
    add("missile.flight.max_velocity", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).flight.max_velocity); });
    add("missile.flight.accel", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).flight.accel); });
    add("missile.flight.accel_frames", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).flight.accel_frames); });
    add("missile.flight.points", "missiles", [shot_of](auto& wld, auto&) { return push(shot_of(wld).flight.points, std::pair<int, int>{ 1, 2 }); });
    add("missile.flight.point", "missiles", [shot_of](auto& wld, auto&) { return bump(shot_of(wld).flight.point); });
    add("missile.flight.crossed", "missiles", [shot_of](auto& wld, auto&) { return push(shot_of(wld).flight.crossed, std::pair<int, int>{ 1, 2 }); });
    add("missile.rooms", "missiles", [shot_of](auto& wld, auto&) { return push(shot_of(wld).rooms, std::array<int, 4>{ 1, 2, 3, 4 }); });
    add("missile.area_radius", "missiles", [shot_of](auto& wld, auto&) { auto& ref = shot_of(wld).area_radius; const auto old = ref; ref = old.value_or(0) + 1; return Undo([&ref, old] { ref = old; }); });
    add("missile.owner_unit_seed", "missiles", [shot_of](auto& wld, auto&) { auto& ref = shot_of(wld).owner_unit_seed; const auto old = ref; ref = std::make_shared<d2d::rules::Rng>(d2d::rules::Rng{ 6 }); return Undo([&ref, old] { ref = old; }); });
    add("missile added", "missiles", [shot](auto& wld, auto&) { return push(wld.fight.missiles, shot); });
    // 6. ground items
    add("ground.gold", "ground", [](auto& wld, auto&) { return bump(wld.loot.ground.front().gold); });
    add("ground.x (float)", "ground", [](auto& wld, auto&) { return bump_f(wld.loot.ground.front().x); });
    add("ground.item code", "ground", [](auto& wld, auto&) { auto& ref = wld.loot.ground.front().item.code; return set<std::string>(ref, ref + "x"); });
    add("ground.item quality", "ground", [](auto& wld, auto&) { return bump(wld.loot.ground.front().item.quality); });
    add("ground.item id", "ground", [](auto& wld, auto&) { return bump(wld.loot.ground.front().id); });
    add("ground.expiry (frame)", "ground", [](auto& wld, auto&) { return bump(wld.loot.ground.front().expires); });
    add("ground.timed", "ground", [](auto& wld, auto&) { auto& ghost = wld.loot.ground.front().timed; return set(ghost, !ghost); });
    add("ground.asleep", "ground", [](auto& wld, auto&) { auto& ghost = wld.loot.ground.front().asleep; return set(ghost, !ghost); });
    add("ground.room", "ground", [](auto& wld, auto&) { return bump(wld.loot.ground.front().room); });
    add("ground item added", "ground", [](auto& wld, auto&) { return push(wld.loot.ground, game::Loot::GroundItem{}); });
    add("ground next id", "ground", [](auto& wld, auto&) { return bump(wld.loot.next_id); });
    // 7. objects
    add("npc_states added", "objects", [](auto& wld, auto&) { return push(wld.npc_states, game::UnitState{}); });
    add("unit.brain.homed", "objects", [](auto& wld, auto&) { auto& flag = wld.npc_states.front().brain.homed; return set(flag, !flag); });
    add("unit.brain.home_x", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.home_x); });
    add("unit.brain.home_y", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.home_y); });
    add("unit.brain.linger_x", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.linger_x); });
    add("unit.brain.linger_y", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.linger_y); });
    add("unit.brain.linger_count", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.linger_count); });
    add("unit.brain.linger_stand", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.linger_stand); });
    add("unit.brain.special_mode", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.special_mode); });
    add("unit.brain.special_x", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.special_x); });
    add("unit.brain.special_y", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.special_y); });
    add("unit.brain.special_tries", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.special_tries); });
    add("unit.brain.held", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.held); });
    add("unit.brain.greeted", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.greeted); });
    add("unit.brain.guard_frame", "objects", [](auto& wld, auto&) { return bump(wld.npc_states.front().brain.guard_frame); });
    add("unit.brain.listed", "objects", [](auto& wld, auto&) { auto& flag = wld.npc_states.front().brain.listed; return set(flag, !flag); });
    add("door used", "objects", [here](auto& wld, auto&) -> Undo { auto key = std::make_pair(here, 77); wld.doors[key] = {}; return [&wld, key] { wld.doors.erase(key); }; });
    add("portal.x (float)", "objects", [](auto& wld, auto&) { return bump_f(wld.portal[0].x); });
    add("portal.born (time)", "objects", [](auto& wld, auto&) { return bump(wld.portal[1].born); });
    add("quest clock frame", "objects", [](auto& wld, auto&) { return bump(wld.quest_clock.frame); });
    add("game quest bits", "objects", [](auto& wld, auto&) { return bump(wld.game_bits[3]); });
    add("party added", "objects", [](auto& wld, auto&) { return push(wld.parties, game::World::Party{ 1, { 1 } }); });
    add("shrine operated", "objects", [here](auto& wld, auto&) -> Undo { auto key = std::make_pair(here, 5); wld.operated[key] = 77; return [&wld, key] { wld.operated.erase(key); }; });
    add("wirt gold", "objects", [here](auto& wld, auto&) -> Undo { auto key = std::make_pair(here, 5); wld.wirt_gold[key] = { 77, 1, 2 }; return [&wld, key] { wld.wirt_gold.erase(key); }; });
    add("fissure", "objects", [here](auto& wld, auto&) -> Undo { auto key = std::make_pair(here, 5); wld.fissures[key] = {}; return [&wld, key] { wld.fissures.erase(key); }; });
    add("object event", "objects", [](auto& wld, auto&) { return push(wld.object_events, game::World::ObjectEvent{}); });
    add("chest fire", "objects", [here](auto& wld, auto&) { return push(wld.fires, game::World::Fire{ here, nullptr, 1.f, 2.f, 3, 4 }); });
    add("trap", "objects", [here](auto& wld, auto&) { return push(wld.traps, game::World::Trap{ here, 1, 2.f, 3.f, 4, 5, false, nullptr }); });
    add("treasure pile", "objects", [here](auto& wld, auto&) { return push(wld.treasure, game::World::Treasure{ here, 1, 2, d2d::rules::Rng{ 9 } }); });
    // 8. kept sets
    add("kept monster", "kept", [spare, here](auto& wld, auto&) { return push_keyed(wld.fight.kept, here, spare); });
    add("kept missile", "kept", [shot, here](auto& wld, auto&) { return push_keyed(wld.fight.kept_missiles, here, shot); });
    add("kept ground item", "kept", [here](auto& wld, auto&) { return push_keyed(wld.loot.kept, here, game::Loot::GroundItem{}); });
    add("kept npc states", "kept", [here](auto& wld, auto&) { return push_keyed(wld.other_npcs, here, game::UnitState{}); });
    // 9. levels
    add("installed level", "levels", [](auto&, auto& data_ref) -> Undo { data_ref.levels.emplace(9999, std::make_unique<game::Level>()); return [&data_ref] { data_ref.levels.erase(9999); }; });

    // 9b. what the game rolled on the levels' own units (GameData): the first NPC of the current level stands for all
    auto npc_of = [](const game::GameData& data_in, const game::Level* level) -> game::Npc& { return const_cast<game::Npc&>(data_in.levels.at(level->id)->npcs.front()); };
    add("level npc seed", "levels", [npc_of, here](auto&, auto& data_ref) { return bump(npc_of(data_ref, here).seed.low); });
    add("level npc unit id", "levels", [npc_of, here](auto&, auto& data_ref) { return bump(npc_of(data_ref, here).unit_id); });
    add("level npc shrine", "levels", [npc_of, here](auto&, auto& data_ref) { return bump(npc_of(data_ref, here).shrine); });
    add("level npc trap", "levels", [npc_of, here](auto&, auto& data_ref) { return bump(npc_of(data_ref, here).trap); });
    add("level npc locked", "levels", [npc_of, here](auto&, auto& data_ref) { auto& ref = npc_of(data_ref, here).locked; return set(ref, !ref); });
    add("level trap kind", "levels", [here](auto&, auto& data_ref) { return bump(data_ref.levels.at(here->id)->trap_kind); });
    add("level npc added", "levels", [here](auto&, auto& data_ref) { return push(data_ref.levels.at(here->id)->npcs, game::Npc{}); });
    add("level neighbour order", "levels", [here](auto&, auto& data_ref) { return push(data_ref.levels.at(here->id)->nearby, game::Level::Near{ nullptr, 1, 2 }); });

    add("clock.count", "game", [](auto& wld, auto&) { return bump(wld.quest_clock.count); });
    add("den.state", "game", [](auto& wld, auto&) { return bump(wld.den.state); });
    add("den.log", "game", [](auto& wld, auto&) { return bump(wld.den.log); });
    add("andy.state", "game", [](auto& wld, auto&) { return bump(wld.andy.state); });
    add("andy.log", "game", [](auto& wld, auto&) { return bump(wld.andy.log); });
    add("andy.start_in", "game", [](auto& wld, auto&) { return bump(wld.andy.start_in); });
    add("andy.after_kill", "game", [](auto& wld, auto&) { return bump(wld.andy.after_kill); });
    add("andy.after_kill_steps", "game", [](auto& wld, auto&) { return bump(wld.andy.after_kill_steps); });
    add("burial.state", "game", [](auto& wld, auto&) { return bump(wld.burial.state); });
    add("burial.log", "game", [](auto& wld, auto&) { return bump(wld.burial.log); });
    add("burial.log_in", "game", [](auto& wld, auto&) { return bump(wld.burial.log_in); });
    add("tower.state", "game", [](auto& wld, auto&) { return bump(wld.tower.state); });
    add("tower.log", "game", [](auto& wld, auto&) { return bump(wld.tower.log); });
    add("tower.log_in", "game", [](auto& wld, auto&) { return bump(wld.tower.log_in); });
    add("tools.state", "game", [](auto& wld, auto&) { return bump(wld.tools.state); });
    add("tools.log", "game", [](auto& wld, auto&) { return bump(wld.tools.log); });
    add("tools.carriers", "game", [](auto& wld, auto&) { return bump(wld.tools.carriers); });
    add("cain.state", "game", [](auto& wld, auto&) { return bump(wld.cain.state); });
    add("cain.log", "game", [](auto& wld, auto&) { return bump(wld.cain.log); });
    add("cain.touched", "game", [](auto& wld, auto&) { return bump(wld.cain.touched); });
    add("cain.throttle", "game", [](auto& wld, auto&) { return bump(wld.cain.throttle); });
    add("cain.spot_x", "game", [](auto& wld, auto&) { return bump(wld.cain.spot_x); });
    add("cain.spot_y", "game", [](auto& wld, auto&) { return bump(wld.cain.spot_y); });
    add("den.active", "game", [](auto& wld, auto&) { auto& flag = wld.den.active; return set(flag, !flag); });
    add("den.news", "game", [](auto& wld, auto&) { auto& flag = wld.den.news; return set(flag, !flag); });
    add("den.told", "game", [](auto& wld, auto&) { auto& flag = wld.den.told; return set(flag, !flag); });
    add("den.closing", "game", [](auto& wld, auto&) { auto& flag = wld.den.closing; return set(flag, !flag); });
    add("andy.active", "game", [](auto& wld, auto&) { auto& flag = wld.andy.active; return set(flag, !flag); });
    add("andy.leave_hook", "game", [](auto& wld, auto&) { auto& flag = wld.andy.leave_hook; return set(flag, !flag); });
    add("andy.cain_pending", "game", [](auto& wld, auto&) { auto& flag = wld.andy.cain_pending; return set(flag, !flag); });
    add("andy.news", "game", [](auto& wld, auto&) { auto& flag = wld.andy.news; return set(flag, !flag); });
    add("burial.open", "game", [](auto& wld, auto&) { auto& flag = wld.burial.open; return set(flag, !flag); });
    add("burial.news", "game", [](auto& wld, auto&) { auto& flag = wld.burial.news; return set(flag, !flag); });
    add("burial.pending", "game", [](auto& wld, auto&) { auto& flag = wld.burial.pending; return set(flag, !flag); });
    add("tower.dead", "game", [](auto& wld, auto&) { auto& flag = wld.tower.dead; return set(flag, !flag); });
    add("tower.treasure", "game", [](auto& wld, auto&) { auto& flag = wld.tower.treasure; return set(flag, !flag); });
    add("tower.first_talk", "game", [](auto& wld, auto&) { auto& flag = wld.tower.first_talk; return set(flag, !flag); });
    add("tower.tome_early", "game", [](auto& wld, auto&) { auto& flag = wld.tower.tome_early; return set(flag, !flag); });
    add("tower.news", "game", [](auto& wld, auto&) { auto& flag = wld.tower.news; return set(flag, !flag); });
    add("tools.active", "game", [](auto& wld, auto&) { auto& flag = wld.tools.active; return set(flag, !flag); });
    add("tools.dropped", "game", [](auto& wld, auto&) { auto& flag = wld.tools.dropped; return set(flag, !flag); });
    add("tools.given", "game", [](auto& wld, auto&) { auto& flag = wld.tools.given; return set(flag, !flag); });
    add("tools.returned", "game", [](auto& wld, auto&) { auto& flag = wld.tools.returned; return set(flag, !flag); });
    add("tools.game_returned", "game", [](auto& wld, auto&) { auto& flag = wld.tools.game_returned; return set(flag, !flag); });
    add("tools.carried_in", "game", [](auto& wld, auto&) { auto& flag = wld.tools.carried_in; return set(flag, !flag); });
    add("tools.news", "game", [](auto& wld, auto&) { auto& flag = wld.tools.news; return set(flag, !flag); });
    add("cain.active", "game", [](auto& wld, auto&) { auto& flag = wld.cain.active; return set(flag, !flag); });
    add("cain.ordered", "game", [](auto& wld, auto&) { auto& flag = wld.cain.ordered; return set(flag, !flag); });
    add("cain.rejoined", "game", [](auto& wld, auto&) { auto& flag = wld.cain.rejoined; return set(flag, !flag); });
    add("cain.stones_open", "game", [](auto& wld, auto&) { auto& flag = wld.cain.stones_open; return set(flag, !flag); });
    add("cain.deciphered", "game", [](auto& wld, auto&) { auto& flag = wld.cain.deciphered; return set(flag, !flag); });
    add("cain.stones_done", "game", [](auto& wld, auto&) { auto& flag = wld.cain.stones_done; return set(flag, !flag); });
    add("cain.resolved", "game", [](auto& wld, auto&) { auto& flag = wld.cain.resolved; return set(flag, !flag); });
    add("cain.camp_cain", "game", [](auto& wld, auto&) { auto& flag = wld.cain.camp_cain; return set(flag, !flag); });
    add("cain.camp_due", "game", [](auto& wld, auto&) { auto& flag = wld.cain.camp_due; return set(flag, !flag); });
    add("cain.akara_log", "game", [](auto& wld, auto&) { auto& flag = wld.cain.akara_log; return set(flag, !flag); });
    add("cain.closed_join", "game", [](auto& wld, auto&) { auto& flag = wld.cain.closed_join; return set(flag, !flag); });
    add("cain.decipher_log", "game", [](auto& wld, auto&) { auto& flag = wld.cain.decipher_log; return set(flag, !flag); });
    add("cain.portal_made", "game", [](auto& wld, auto&) { auto& flag = wld.cain.portal_made; return set(flag, !flag); });
    add("cain.tree_used", "game", [](auto& wld, auto&) { auto& flag = wld.cain.tree_used; return set(flag, !flag); });
    add("cain.rescued_flag", "game", [](auto& wld, auto&) { auto& flag = wld.cain.rescued_flag; return set(flag, !flag); });
    add("cain.spot_noted", "game", [](auto& wld, auto&) { auto& flag = wld.cain.spot_noted; return set(flag, !flag); });
    add("cain.tristram_talked", "game", [](auto& wld, auto&) { auto& flag = wld.cain.tristram_talked; return set(flag, !flag); });
    add("cain.news", "game", [](auto& wld, auto&) { auto& flag = wld.cain.news; return set(flag, !flag); });
    add("den.participants list", "game", [](auto& wld, auto&) { return bump(wld.den.participants.count); });
    add("andy.cain list", "game", [](auto& wld, auto&) { return bump(wld.andy.cain.count); });
    add("andy.akara list", "game", [](auto& wld, auto&) { return bump(wld.andy.akara.count); });
    add("andy.kashya list", "game", [](auto& wld, auto&) { return bump(wld.andy.kashya.count); });
    add("andy.rewarded list", "game", [](auto& wld, auto&) { return bump(wld.andy.rewarded.count); });
    add("burial.rewarded list", "game", [](auto& wld, auto&) { return bump(wld.burial.rewarded.count); });
    add("tower.told list", "game", [](auto& wld, auto&) { return bump(wld.tower.told.count); });
    add("tower.due list", "game", [](auto& wld, auto&) { return bump(wld.tower.due.count); });
    add("cain.missed list", "game", [](auto& wld, auto&) { return bump(wld.cain.missed.count); });
    add("cain.thanked list", "game", [](auto& wld, auto&) { return bump(wld.cain.thanked.count); });
    add("cain.rewarded list", "game", [](auto& wld, auto&) { return bump(wld.cain.rewarded.count); });
    add("tower.chests", "game", [](auto& wld, auto&) { return push(wld.tower.chests, 3); });
    add("cain.order", "game", [](auto& wld, auto&) { return bump(wld.cain.order[3]); });
    add("world.afterglow_in", "game", [](auto& wld, auto&) { return bump(wld.afterglow_in); });
    add("world.ubers_dead", "game", [](auto& wld, auto&) { return bump(wld.ubers_dead); });
    add("world.statues_back_in", "game", [](auto& wld, auto&) { return bump(wld.statues_back_in); });
    add("world.betrayal_log_in", "game", [](auto& wld, auto&) { return bump(wld.betrayal_log_in); });
    add("world.izual_ghost_in", "game", [](auto& wld, auto&) { return bump(wld.izual_ghost_in); });
    add("world.gem_rounds", "game", [](auto& wld, auto&) { return bump(wld.gem_rounds); });
    add("world.gem_shares", "game", [](auto& wld, auto&) { return bump(wld.gem_shares); });
    add("world.gidbinn_in", "game", [](auto& wld, auto&) { return bump(wld.gidbinn_in); });
    add("world.gidbinn_altar", "game", [](auto& wld, auto&) { return bump(wld.gidbinn_altar); });
    add("world.flavie_line", "game", [](auto& wld, auto&) { return bump(wld.flavie_line); });
    add("world.guard_line", "game", [](auto& wld, auto&) { return bump(wld.guard_line); });
    add("world.den_left", "game", [](auto& wld, auto&) { return bump(wld.den_left); });
    add("world.den_log_in", "game", [](auto& wld, auto&) { return bump(wld.den_log_in); });
    add("world.bridge_check", "game", [](auto& wld, auto&) { return bump(wld.bridge_check); });
    add("world.tyrael_at", "game", [](auto& wld, auto&) { return bump(wld.tyrael_at); });
    add("world.statues_at", "game", [](auto& wld, auto&) { return bump(wld.statues_at); });
    add("world.anya_think_ms", "game", [](auto& wld, auto&) { return bump(wld.anya_think_ms); });
    add("world.fana_at", "game", [](auto& wld, auto&) { return bump(wld.fana_at); });
    add("world.diablo_dead_at", "game", [](auto& wld, auto&) { return bump(wld.diablo_dead_at); });
    add("world.gems_at", "game", [](auto& wld, auto&) { return bump(wld.gems_at); });
    add("world.npc_linger_walks", "game", [](auto& wld, auto&) { return bump(wld.npc_linger_walks); });
    add("world.timers_filed", "game", [](auto& wld, auto&) { return bump(wld.timers_filed); });
    add("world.cages_seen", "game", [](auto& wld, auto&) { return bump(wld.cages_seen); });
    add("world.afterglow_made", "game", [](auto& wld, auto&) { auto& flag = wld.afterglow_made; return set(flag, !flag); });
    add("world.afterglow_due", "game", [](auto& wld, auto&) { auto& flag = wld.afterglow_due; return set(flag, !flag); });
    add("world.cow_portal_opened", "game", [](auto& wld, auto&) { auto& flag = wld.cow_portal_opened; return set(flag, !flag); });
    add("world.statues_back_due", "game", [](auto& wld, auto&) { auto& flag = wld.statues_back_due; return set(flag, !flag); });
    add("world.rite_died", "game", [](auto& wld, auto&) { auto& flag = wld.rite_died; return set(flag, !flag); });
    add("world.thaw_due", "game", [](auto& wld, auto&) { auto& flag = wld.thaw_due; return set(flag, !flag); });
    add("world.nihlathak_made", "game", [](auto& wld, auto&) { auto& flag = wld.nihlathak_made; return set(flag, !flag); });
    add("world.izual_ghost_due", "game", [](auto& wld, auto&) { auto& flag = wld.izual_ghost_due; return set(flag, !flag); });
    add("world.fortress_warp_done", "game", [](auto& wld, auto&) { auto& flag = wld.fortress_warp_done; return set(flag, !flag); });
    add("world.last_portal_made", "game", [](auto& wld, auto&) { auto& flag = wld.last_portal_made; return set(flag, !flag); });
    add("world.game_closed", "game", [](auto& wld, auto&) { auto& flag = wld.game_closed; return set(flag, !flag); });
    add("world.forge_inited", "game", [](auto& wld, auto&) { auto& flag = wld.forge_inited; return set(flag, !flag); });
    add("world.gidbinn_due", "game", [](auto& wld, auto&) { auto& flag = wld.gidbinn_due; return set(flag, !flag); });
    add("world.hosted_quests", "game", [](auto& wld, auto&) { auto& flag = wld.hosted_quests; return set(flag, !flag); });
    add("world.baal_fell", "game", [](auto& wld, auto&) { return bump_f(wld.baal_fell.first); });
    add("world.fana id", "game", [](auto& wld, auto&) { return bump(wld.fana.second); });
    add("world.ormus_walk", "game", [](auto& wld, auto&) { return bump(wld.ormus_walk.x); });
    add("world.durance_stairs_due", "game", [](auto& wld, auto&) { return bump(wld.durance_stairs_due.at_ms); });
    add("world.closed_at_join", "game", [](auto& wld, auto&) { return [&]{ auto& flag = wld.closed_at_join[2]; return set(flag, !flag); }(); });
    add("world.seal_bosses", "game", [](auto& wld, auto&) { return push(wld.seal_bosses, game::World::SealBoss{ 1, 2, 3, 4 }); });
    add("store.stock added", "game", [](auto& wld, auto&) -> Undo { wld.stocks[{ 1, 2 }] = {}; return [&wld] { wld.stocks.erase({ 1, 2 }); }; });
    add("store.stock tab item", "game", [](auto& wld, auto&) -> Undo { wld.stocks[{ 1, 2 }].tabs[1].push_back(d2d::d2s::Item{}); return [&wld] { wld.stocks.erase({ 1, 2 }); }; });
    add("store.gamble kept", "game", [](auto& wld, auto&) -> Undo { wld.kept_gambles[{ 1, 2, 3 }] = {}; return [&wld] { wld.kept_gambles.erase({ 1, 2, 3 }); }; });
    add("npc talkers", "game", [](auto& wld, auto&) -> Undo { wld.npc_talkers[{ 1, 2 }].talkers.push_back({ 4, 1 }); return [&wld] { wld.npc_talkers.erase({ 1, 2 }); }; });
    add("hire entry", "game", [](auto& wld, auto&) { return push(wld.hire_lists[1], d2d::rules::HireEntry{ 1, 2, true, false }); });
    add("hire entry seed", "game", [](auto& wld, auto&) -> Undo { auto& ref = wld.hire_lists[2]; ref.push_back({}); return [&ref] { ref.pop_back(); }; });
    add("fight.made_bosses", "game", [](auto& wld, auto&) { return push(wld.fight.made_bosses, game::Fight::MadeBoss{ 1, 2, 3 }); });
    add("fight.room_stamps", "game", [](auto& wld, auto&) { return bump(wld.fight.room_stamps); });
    add("fight.players_setting", "game", [](auto& wld, auto&) { return bump(wld.fight.players_setting); });
    add("fight.game_difficulty", "game", [](auto& wld, auto&) { return bump(wld.fight.game_difficulty); });
    add("fight.game_expansion", "game", [](auto& wld, auto&) { auto& flag = wld.fight.game_expansion; return set(flag, !flag); });
    add("fight.revived_ids", "game", [](auto& wld, auto&) { return push(wld.fight.revived_ids, std::pair<int, int>{ 1, 2 }); });
    add("fight.golem_item", "game", [](auto& wld, auto&) -> Undo { auto& ghost = wld.fight.golem_item; ghost = d2d::d2s::Item{}; return [&ghost] { ghost.reset(); }; });
    add("header.status", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.status); });
    add("header.progression", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.progression); });
    add("header.weapon_set", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.weapon_set); });
    add("header.left_skill", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.left_skill); });
    add("header.right_skill", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.right_skill); });
    add("header.left_swap", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.left_swap); });
    add("header.right_swap", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.right_swap); });
    add("header.waypoints", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.waypoints[1][2]); });
    add("header.intros", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.intros[1]); });
    add("header.congrats", "players", [](auto& wld, auto&) { return bump(wld.players.front()->character.header.congrats[2]); });
    // 8b. spawning state
    auto lvl_state = [here](game::World& wld) -> game::Spawning::LevelState& { return wld.fight.spawning.levels.at(here); };
    add("spawn.difficulty", "spawn", [](auto& wld, auto&) { return bump(wld.fight.spawning.difficulty); });
    add("spawn.next monster id", "spawn", [](auto& wld, auto&) { return bump(wld.fight.spawning.next_monster_id); });
    add("spawn.next object id", "spawn", [](auto& wld, auto&) { return bump(wld.fight.spawning.next_object_id); });
    add("spawn.deaths rung (relative)", "spawn", [](auto& wld, auto&) { return bump(wld.fight.spawning.deaths_rung); });
    add("spawn.level rooms_up", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).rooms_up, true); });
    add("spawn.level live", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).live, true); });
    add("spawn.level idle sweeps", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).idle_sweeps, std::uint8_t(1)); });
    add("spawn.level order", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).order, std::size_t(1)); });
    add("spawn.level group room", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).group_rooms, game::GroupRoom{ 1, 2, 3, {} }); });
    add("spawn.level seeds laid", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).seeds_laid, true); });
    add("spawn.level gold", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).gold, std::array<int, 3>{ 1, 2, 3 }); });
    add("spawn.level dying ring", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).dying, game::Spawning::LevelState::DyingRing{}); });
    add("spawn.level spawn record", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).spawns, d2d::rules::Spawn{}); });
    add("spawn.level spawn slot", "spawn", [lvl_state](auto& wld, auto&) { return push(lvl_state(wld).spawn_slots, 4); });
    add("spawn.populated", "spawn", [](auto& wld, auto&) { return push(wld.fight.spawning.populated, game::Spawning::Populated{}); });
    add("spawn.room order", "spawn", [here](auto& wld, auto&) { return push(wld.fight.spawning.room_order, std::pair<const game::Level*, std::size_t>{ here, 1 }); });
    add("spawn.super unique", "spawn", [](auto& wld, auto&) { auto& spawning = wld.fight.spawning; const bool old = spawning.superuniques.test(77); spawning.superuniques.set(77, !old); return Undo([&spawning, old] { spawning.superuniques.set(77, old); }); });
    add("spawn.quest word", "spawn", [](auto& wld, auto&) { return bump(wld.fight.spawning.game_quests[3]); });
    add("spawn.tomb symbols", "spawn", [](auto& wld, auto&) { return bump(wld.fight.spawning.tomb_symbols); });
    add("spawn.room sweep frame", "spawn", [](auto& wld, auto&) { return bump(wld.fight.spawning.room_sweep_frame); });
    add("spawn.client ring countdown", "spawn", [](auto& wld, auto&) { return bump(wld.fight.spawning.client_rings[1].countdown); });
    // P3c cases: the members the verifier found missing from the walk (players: join, voice and talk state; game: Act 1 stones
    // and Cain, the stand's event, movie and save flags).
    auto first_player = [](game::World& wld) -> game::World::Player& { return *wld.players.front(); };
    auto flip = [](bool& flag) { return set(flag, !flag); };
    add("player.movie", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).movie); });
    add("player.own_screen", "players", [first_player, flip](auto& wld, auto&) { return flip(first_player(wld).own_screen); });
    add("player.sent_log_joined", "players", [first_player, flip](auto& wld, auto&) { return flip(first_player(wld).sent_log_joined); });
    add("player.later_join", "players", [first_player, flip](auto& wld, auto&) { return flip(first_player(wld).later_join); });
    add("player.voice_level", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).voice_level); });
    add("player.voice_level_at", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).voice_level_at); });
    add("player.voice_checked", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).voice_checked); });
    add("player.voice_until", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).voice_until); });
    add("player.swung_at", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).swung_at); });
    add("player.voice_found", "players", [first_player](auto& wld, auto&) {   // a shifted mask, not set(1000): GCC 15 -Warray-bounds misreads a constant high index on a bitset<1024>
        auto& bits = first_player(wld).voice_found; const auto voice_mask = std::remove_cvref_t<decltype(bits)>(1) << 1000; bits ^= voice_mask; return Undo([&bits, voice_mask] { bits ^= voice_mask; }); });
    add("player.talking", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).talking[2]); });
    add("player.hostile_at", "players", [first_player](auto& wld, auto&) { auto& stamp = first_player(wld).hostile_at; const auto old = stamp; stamp = 5; return Undo([&stamp, old] { stamp = old; }); });
    add("player.tower_line_held", "players", [first_player](auto& wld, auto&) { auto& stamp = first_player(wld).tower_line_held; const auto old = stamp; stamp = 5; return Undo([&stamp, old] { stamp = old; }); });
    add("player.greeted", "players", [first_player](auto& wld, auto&) { return push(first_player(wld).greeted, 7); });
    add("player.returning", "players", [first_player](auto& wld, auto&) { return push(first_player(wld).returning, 7); });
    add("player.portal_pair", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).portal_pair); });
    add("player.had_gidbinn", "players", [first_player, flip](auto& wld, auto&) { return flip(first_player(wld).had_gidbinn); });
    add("player.raising", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).raising); });
    add("player.right_before", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).right_before); });
    add("player.kept_left", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).kept_left); });
    add("player.kept_right", "players", [first_player](auto& wld, auto&) { return bump(first_player(wld).kept_right); });
    add("world.stones_pending", "game", [flip](auto& wld, auto&) { return flip(wld.stones_pending); });
    add("world.tristram_due.x", "game", [](auto& wld, auto&) { return bump_f(wld.tristram_due.x); });
    add("world.tristram_due.level", "game", [here](auto& wld, auto&) { auto& level = wld.tristram_due.level; return set(level, level == here ? nullptr : here); });
    add("world.tristram_due.born", "game", [](auto& wld, auto&) { return bump(wld.tristram_due.born); });
    add("world.stones_portal_in", "game", [](auto& wld, auto&) { return bump(wld.stones_portal_in); });
    add("world.cain_walk.npc", "game", [](auto& wld, auto&) { return bump(wld.cain_walk.npc); });
    add("world.cain_walk.stage", "game", [](auto& wld, auto&) { return bump(wld.cain_walk.stage); });
    add("world.cain_walk.tries", "game", [](auto& wld, auto&) { return bump(wld.cain_walk.tries); });
    add("world.cain_walk.x", "game", [](auto& wld, auto&) { return bump(wld.cain_walk.x); });
    add("world.cain_walk.y", "game", [](auto& wld, auto&) { return bump(wld.cain_walk.y); });
    add("world.cain_walk.spot_x", "game", [](auto& wld, auto&) { return bump(wld.cain_walk.spot_x); });
    add("world.cain_walk.spot_y", "game", [](auto& wld, auto&) { return bump(wld.cain_walk.spot_y); });
    add("world.cain_walk.next", "game", [](auto& wld, auto&) { return bump(wld.cain_walk.next); });
    add("world.cain_walk.lifeless", "game", [flip](auto& wld, auto&) { return flip(wld.cain_walk.lifeless); });
    add("world.cain_portal.x", "game", [](auto& wld, auto&) { return bump_f(wld.cain_portal.x); });
    add("world.cain_portal.y", "game", [](auto& wld, auto&) { return bump_f(wld.cain_portal.y); });
    add("world.cain_portal.born", "game", [](auto& wld, auto&) { return bump(wld.cain_portal.born); });
    add("world.cain_portal.level", "game", [here](auto& wld, auto&) { auto& level = wld.cain_portal.level; return set(level, level == here ? nullptr : here); });
    add("world.cain_portal_closes", "game", [](auto& wld, auto&) { return bump(wld.cain_portal_closes); });
    add("world.camp_cain_placed", "game", [flip](auto& wld, auto&) { return flip(wld.camp_cain_placed); });
    add("world.stand_on.level", "game", [here](auto& wld, auto&) { auto& level = wld.stand_on.level; return set(level, level == here ? nullptr : here); });
    add("world.stand_on.npc", "game", [](auto& wld, auto&) { return bump(wld.stand_on.npc); });
    add("world.stand_on.due", "game", [](auto& wld, auto&) { return bump(wld.stand_on.due); });
    add("world.stand_on.count", "game", [](auto& wld, auto&) { return bump(wld.stand_on.count); });
    add("world.opening2.told", "game", [](auto& wld, auto&) { return bump(wld.opening2.told.count); });
    add("world.save_due", "game", [flip](auto& wld, auto&) { return flip(wld.save_due); });
    add("world.end_movie", "game", [flip](auto& wld, auto&) { return flip(wld.end_movie); });
    add("world.split_levels", "game", [flip](auto& wld, auto&) { return flip(wld.split_levels); });
    add("world.first_turn", "game", [flip](auto& wld, auto&) { return flip(wld.first_turn); });
    add("world.day_frames", "game", [](auto& wld, auto&) { return push(wld.day_frames, std::uint32_t(40)); });
    add("world.not_there", "game", [](auto& wld, auto&) { return push(wld.not_there, 9); });
    // 6b. Loot::found_uniques lives in the ground section
    add("loot.found uniques", "ground", [](auto& wld, auto&) { return push(wld.loot.found_uniques, true); });


    int section_cases = 0;
    std::map<std::string, int> per_section;
    for (const auto& one : cases) {
        const Undo undo = one.apply(world, data);
        const StateHash changed = baseline();
        undo();
        const StateHash back = baseline();
        check(changed.fnv != base.fnv, "mutation: " + one.name + ": the hash changes");
        check(back.fnv == base.fnv, "mutation: " + one.name + ": undone, the hash is back");
        bool section_changed = false;
        for (std::size_t at_section = 0; at_section < base.sections.size(); ++at_section) {
            const bool differs = changed.sections[at_section].fnv != base.sections[at_section].fnv;
            if (base.sections[at_section].name == one.section) section_changed = differs;
            else check(!differs, "mutation: " + one.name + ": section " + base.sections[at_section].name + " stays");
        }
        check(section_changed, "mutation: " + one.name + ": section " + one.section + " changes");
        ++section_cases;
        ++per_section[one.section];
    }
    // header: the tick number and the time from the start.
    check(hash_state(world, data, origin, tick + 1).section("header") != base.section("header"), "mutation: header tick number");
    check(hash_state(world, data, origin + 40, tick).section("header") != base.section("header"), "mutation: header time since the start");
    {
        const auto before = world.now;
        world.now += 40;
        check(baseline().section("header") != base.section("header"), "mutation: world.now (header)");
        world.now = before;
    }
    // per-level containers: the order they were filled in must not matter (keyed by pointer in the World).
    {
        const auto saved = world.fight.kept;
        world.fight.kept.clear();
        world.fight.kept[nullptr].push_back(spare);
        world.fight.kept[here].push_back(spare);
        const auto one = baseline();
        world.fight.kept.clear();
        world.fight.kept[here].push_back(spare);
        world.fight.kept[nullptr].push_back(spare);
        check(baseline().fnv == one.fnv, "kept sets: the hash does not depend on the order the levels went in");
        world.fight.kept = saved;
    }
    // a float is hashed by its bit pattern, never rounded: a drift of one ulp shows.
    {
        const auto drift = [&](float delta) { const float old = shot_of(world).x; shot_of(world).x = old + delta; const auto shifted = baseline(); shot_of(world).x = old; return shifted; };
        check(drift(0.0001f).fnv != base.fnv, "drift of 0.0001 cell is seen");
    }
    world.fight.missiles.pop_back();

    // ---- the event lines: every alternative of ev::Event has its own line, in the order said, once (the list is emptied).
    {
        auto& events = world.players.front()->events;
        events.clear();
        events.push_back(ev::LevelChanged{ here, true, false, true });
        events.push_back(ev::Reassigned{});
        events.push_back(ev::Lightning{});
        events.push_back(ev::QuestQuake{ d2d::rules::QuestQuake::diablo });
        events.push_back(ev::OpenUI{ ev::OpenUI::talk, 7, { { 5, true } } });
        events.push_back(ev::Speech{ 3, 127 });
        events.push_back(ev::QuestNews{ 2, 4 });
        events.push_back(ev::MusicCue{ 1, 2, 3, true });
        events.push_back(ev::TradeResult{ d2d::rules::Trade::refused, 9 });
        events.push_back(ev::AmbientDip{ 1, 2, 3, 4 });
        events.push_back(ev::ServiceResult{ 5, 6 });
        events.push_back(ev::Message{ ev::Message::chat, "a", "hello", 1, 2 });
        events.push_back(ev::StoneOrder{ { 0, 1, 2, 3, 4 } });
        events.push_back(ev::UniqueEvent{ 3 });
        events.push_back(ev::UseCursor{ 8 });
        events.push_back(ev::Quake{ { 5, 6, 7, 8 } });
        events.push_back(ev::QuestLogs{});
        static_assert(std::variant_size_v<Event> == 17, "a new Event alternative needs a line in take_event_lines and a case here");
        const auto lines = take_event_lines(world, 41);
        check(lines.size() == 17, "event lines: one line per event");
        check(events.empty(), "event lines: the players' lists are emptied");
        check(take_event_lines(world, 42).empty(), "event lines: nothing said, nothing logged");
        const char* kinds[] = { "LevelChanged", "Reassigned", "Lightning", "QuestQuake", "OpenUI", "Speech", "QuestNews", "MusicCue", "TradeResult", "AmbientDip", "ServiceResult", "Message", "StoneOrder", "UniqueEvent", "UseCursor", "Quake", "QuestLogs" };
        for (std::size_t at = 0; at < lines.size() && at < 17; ++at)
            check(lines[at].find(std::string(" ") + kinds[at]) != std::string::npos && lines[at].rfind("41 player ", 0) == 0, "event lines: line " + std::to_string(at) + " names " + kinds[at]);
        check(lines[4] == std::format("41 player {} OpenUI kind 2 npc 7 quest 5/true", world.players.front()->id), "event lines: OpenUI writes its quest messages");
        events.push_back(ev::Speech{ 3, 127 });
        events.push_back(ev::Speech{ 3, 128 });
        events.push_back(ev::Message{ ev::Message::chat, "a'b", "x\ny\\z", 1, 2 });
        const auto two = take_event_lines(world, 43);
        check(two.size() == 3 && two[0] != two[1], "event lines: two events of one kind differ by their fields");
        check(two[2].find('\n') == std::string::npos && two[2].find("name 'a\\'b' text 'x\\ny\\\\z'") != std::string::npos, "event lines: a message's line break, quote and backslash are escaped, one line");
    }

    // ---- controls: the same inputs, per tick, heap and clock shifted.
    constexpr int kTicks = 300;
    const Run first = play(data_dir, patch_path, kStart, 7, kTicks);
    std::vector<std::unique_ptr<char[]>> ballast;   // shift the heap
    for (int block = 1; block <= 64; ++block) ballast.push_back(std::make_unique<char[]>(std::size_t(block) * 97));
    const Run second = play(data_dir, patch_path, 123457, 7, kTicks);   // the clock's origin moves off the tick grid
    bool alike = first.hashes.size() == second.hashes.size();
    for (std::size_t at = 0; alike && at < first.hashes.size(); ++at)
        if (first.hashes[at].fnv != second.hashes[at].fnv) {
            alike = false;
            std::string which;
            for (std::size_t sec = 0; sec < first.hashes[at].sections.size(); ++sec)
                if (first.hashes[at].sections[sec].fnv != second.hashes[at].sections[sec].fnv) which += " " + first.hashes[at].sections[sec].name;
            check(false, "control: two runs differ at tick " + std::to_string(at) + " in:" + which);
        }
    check(alike, "control: " + std::to_string(kTicks) + " ticks alike (heap shifted, clock origin 2400 vs 123457)");
    check(first.events == second.events, "control: the event lines are alike");
    {   // the state really moves: more than 250 distinct section states in 300 ticks (the header, with its tick word, left out)
        std::set<std::vector<std::uint64_t>> seen;
        for (const auto& each : first.hashes) {
            std::vector<std::uint64_t> parts;
            for (std::size_t sec = 1; sec < each.sections.size(); ++sec) parts.push_back(each.sections[sec].fnv);
            seen.insert(std::move(parts));
        }
        check(seen.size() > 250, "the hash moves with the state (more than 250 distinct section states in 300 ticks)");
    }
    std::printf("event log: %zu lines in %d ticks\n", first.events.size(), kTicks);
    const Run other = play(data_dir, patch_path, kStart, 8, kTicks);   // another character seed
    check(other.hashes.back().fnv != first.hashes.back().fnv && other.hashes.front().fnv != first.hashes.front().fnv, "control: another seed gives another hash from the first tick");

    std::string counts;
    for (const auto& [name, count] : per_section) counts += std::format(" {}={}", name, count);
    std::printf("state hash: %d mutation cases (%zu sections with cases:%s; the header has 3 checks), %zu sections in all, %d failures\n", section_cases, per_section.size(), counts.c_str(), base.sections.size(), failures);
    return failures ? 1 : 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_state_hash: %s\n", error.what());
    return 1;
}
