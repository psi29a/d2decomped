// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_005a5e50, FUN_005a5dc0, FUN_005a5d20 and FUN_0054c5d0: a declaration
// reaches Player::declare_hostile, closes the declarer's portal, applies bit 8
// both ways to the target's eligible party, removes a declarer in that party,
// cues the declarer's impossible voice (event 0x13, FUN_00553380) and sends
// 0x5a 0x10 (FUN_00566d90) on cooldown, and refuses cmd::Waypoint with event
// 0x13 during the 10 s hostility window before checking the target waypoint.
#include <cues.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <hostile_toggle.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <player_relations.hpp>
#include <protocol.hpp>
#include <replication.hpp>
#include <world.hpp>
#include <world/events.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <memory>
#include <utility>
#include <variant>

using namespace d2d::game;

// Drives World::toggle_hostility (FUN_005a5e50, party branch FUN_005a5dc0 / FUN_005a5d20) in a hosted world.
int main() try {
    GameData data;
    constexpr int kPaladinImpossibleSound = 42;
    data.sound_index["paladin_impossible_1"] = kPaladinImpossibleSound;
    Level town;
    town.id = 1;
    town.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    World world(&data, -1, -1);
    world.level = &town;
    auto& declarer = world.lead();
    auto& target = world.add_player();
    auto& member = world.add_player();
    auto& low_member = world.add_player();
    declarer.character.character_class = d2d::d2s::kPaladin;
    for (auto* player : { &target, &member, &low_member }) player->own_screen = true;   // other clients, not local co-op
    for (auto* player : { &declarer, &target, &member }) player->character.stats.values[d2d::d2s::kLevel] = 9;
    low_member.character.stats.values[d2d::d2s::kLevel] = 8;
    target.party = member.party = low_member.party = 7;
    world.portal[declarer.portal_pair].level = &town;
    world.portal[declarer.portal_pair + 1].level = &town;

    constexpr std::uint32_t now_ms = 12345;
    assert(world.toggle_hostility(target, 1, now_ms) == d2d::rules::HostileToggle::kDeclared);
    assert(declarer.hostile_at == now_ms);
    assert(declarer.relations.hostile_stamp(declarer.id, target.id) == now_ms + d2d::rules::kHostilePairCooldownMs);
    for (auto* hostile : { &target, &member }) {
        assert(declarer.relations.get(declarer.id, hostile->id, d2d::rules::kRelationHostile) == 8);
        assert(hostile->relations.get(hostile->id, declarer.id, d2d::rules::kRelationHostile) == 8);
    }
    assert(declarer.relations.get(declarer.id, low_member.id, d2d::rules::kRelationHostile) == 0);
    assert(!world.portal[declarer.portal_pair].level && !world.portal[declarer.portal_pair + 1].level);

    // A member of the target's party is expelled after hostility is applied.
    declarer.party = target.party;
    declarer.relations.set(declarer.id, target.id, d2d::rules::kRelationHostile, false);
    target.relations.set(target.id, declarer.id, d2d::rules::kRelationHostile, false);
    declarer.relations.hostile_stamp(declarer.id, target.id, 0);
    assert(world.toggle_hostility(target, 1, now_ms + 1) == d2d::rules::HostileToggle::kDeclared);
    assert(declarer.party == -1);

    // Clearing is one-way and does not move the last-declaration clock.
    assert(world.toggle_hostility(target, 0, now_ms + 2) == d2d::rules::HostileToggle::kCleared);
    assert(declarer.relations.get(declarer.id, target.id, d2d::rules::kRelationHostile) == 0);
    assert(target.relations.get(target.id, declarer.id, d2d::rules::kRelationHostile) == 8);
    assert(declarer.hostile_at == now_ms + 1);
    // Re-declaring inside the 60 s pair cooldown cues the declarer's impossible voice
    // (event 0x13) and sends S->C 0x5a 0x10 to the declarer only, leaving state untouched.
    const std::uint32_t pair_stamp = declarer.relations.hostile_stamp(declarer.id, target.id);
    constexpr std::uint32_t cooldown_ms = now_ms + 10;
    assert(cooldown_ms < pair_stamp);
    declarer.events.clear();
    target.events.clear();
    world.cues.due.clear();
    assert(world.toggle_hostility(target, 1, cooldown_ms) == d2d::rules::HostileToggle::kCoolingDown);
    assert(declarer.relations.get(declarer.id, target.id, d2d::rules::kRelationHostile) == 0);
    assert(declarer.hostile_at == now_ms + 1);
    assert(declarer.relations.hostile_stamp(declarer.id, target.id) == pair_stamp);
    assert(target.events.empty());
    assert(declarer.events.size() == 1);
    const auto* notice = std::get_if<ev::Message>(&declarer.events[0]);
    assert(notice && notice->kind == ev::Message::hostile_cooldown && notice->name.empty() && notice->text.empty());
    assert(world.cues.due.size() == 1);
    const auto& voice = world.cues.due[0];
    assert(voice.sound == kPaladinImpossibleSound && voice.when_ms == cooldown_ms
           && voice.unit == unit_key(kSoundOnPlayer, declarer.id) && voice.hush == Cues::kClassLine);
    // Same cooldown path through World::apply -> cmd::PartyScreen (C->S 0x5d action 4).
    declarer.events.clear();
    world.cues.due.clear();
    world.apply(cmd::PartyScreen{ 4, target.id, 1 }, cooldown_ms + 1);
    assert(declarer.events.size() == 1 && std::holds_alternative<ev::Message>(declarer.events[0])
           && std::get<ev::Message>(declarer.events[0]).kind == ev::Message::hostile_cooldown);
    assert(world.cues.due.size() == 1 && world.cues.due[0].sound == kPaladinImpossibleSound
           && world.cues.due[0].when_ms == cooldown_ms + 1);
    // Round-trip the cooldown notice through the View wire codec (LAN protocol 18).
    {
        View sent;
        sent.level = &data.town;
        sent.events.push_back(ev::Message{ ev::Message::hostile_cooldown });
        ViewEncoder encoder;
        View received;
        assert(apply_view(data, encode_view(data, sent, encoder), received));
        assert(received.events.size() == 1);
        const auto* wire_notice = std::get_if<ev::Message>(&received.events[0]);
        assert(wire_notice && wire_notice->kind == ev::Message::hostile_cooldown);
    }
    // Once the pair stamp is reached (jbe at 0x5a5f22), re-declaring succeeds without the cooldown notice.
    declarer.events.clear();
    world.cues.due.clear();
    assert(world.toggle_hostility(target, 1, pair_stamp) == d2d::rules::HostileToggle::kDeclared);
    assert(declarer.events.empty() && world.cues.due.empty());
    assert(declarer.relations.get(declarer.id, target.id, d2d::rules::kRelationHostile) == 8);
    declarer.relations.set(declarer.id, target.id, d2d::rules::kRelationHostile, false);

    // The declarer's View: a player hostile to us (FUN_0047a560: the target's bit 8 toward the declarer), till it's cleared.
    assert(world.view().hostile_to_us);
    target.relations.set(target.id, declarer.id, d2d::rules::kRelationHostile, false);
    assert(world.view().hostile_to_us);                               // the target's party member still is
    member.relations.set(member.id, declarer.id, d2d::rules::kRelationHostile, false);
    assert(!world.view().hostile_to_us);

    // FUN_0054c5d0: within 10 s of the last hostile declaration (pair_stamp),
    // cmd::Waypoint refuses travel and cues event 0x13 (FUN_00553380 at 0x54c61c)
    // before testing the target waypoint; after 10 s, inactive/same-level/active
    // waypoints emit no impossible voice and an active waypoint travels.
    {
        auto& stone = town.npcs.emplace_back();
        stone.operate_fn = d2d::rules::operate_fn::kWaypoint;
        auto plains = std::make_unique<Level>();
        plains->id = d2d::rules::level_ids::kColdPlains;
        plains->ds1 = d2d::ds1::Map(8, 8, 1, 1);
        const Level* plains_ptr = plains.get();
        data.levels.emplace(plains->id, std::move(plains));
        data.waypoint_levels[0].push_back({ 0, town.id, "Camp" });
        data.waypoint_levels[0].push_back({ 1, d2d::rules::level_ids::kColdPlains, "Cold Plains" });

        // Still inside the 10 s window with Cold Plains inactive: refused AND speaks 0x13.
        world.cues.due.clear();
        world.apply(cmd::Waypoint{ 0, d2d::rules::level_ids::kColdPlains }, pair_stamp + 9'999);
        assert(world.level == &town);
        assert(world.cues.due.size() == 1);
        assert(world.cues.due[0].sound == kPaladinImpossibleSound
               && world.cues.due[0].when_ms == pair_stamp + 9'999
               && world.cues.due[0].unit == unit_key(kSoundOnPlayer, declarer.id)
               && world.cues.due[0].hush == Cues::kClassLine);

        // At +10 s (jbe at 0x54c612) with Cold Plains still inactive: silent refusal.
        world.cues.due.clear();
        world.apply(cmd::Waypoint{ 0, d2d::rules::level_ids::kColdPlains }, pair_stamp + 10'000);
        assert(world.level == &town && world.cues.due.empty());

        // Activate Cold Plains: inside the 10 s window it still refuses with 0x13.
        world.set_waypoint(1);
        world.cues.due.clear();
        world.apply(cmd::Waypoint{ 0, d2d::rules::level_ids::kColdPlains }, pair_stamp + 5'000);
        assert(world.level == &town);
        assert(world.cues.due.size() == 1 && world.cues.due[0].sound == kPaladinImpossibleSound);

        // At +10 s: same level stays silently; active destination travels silently.
        world.cues.due.clear();
        world.apply(cmd::Waypoint{ 0, town.id }, pair_stamp + 10'000);
        assert(world.level == &town && world.cues.due.empty());
        world.apply(cmd::Waypoint{ 0, d2d::rules::level_ids::kColdPlains }, pair_stamp + 10'000);
        assert(world.level == plains_ptr && world.cues.due.empty());
    }
    std::puts("OK: hosted hostility reaches relation nodes, target party, portal closure, cooldown and waypoint refusal feedback");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_hostility_world: %s\n", error.what());
    return 1;
}
