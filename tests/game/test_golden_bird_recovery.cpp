// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game net
// test-includes: apps/d2d
// Stock 1.14d TCP/IP, a host and two clients: a monster drops the Jade
// Figurine. The observer sees log 7 when its carrier leaves, then 1 when
// the carrier rejoins with it. After Meshif's exchange the pair is 7, 3.
#include "session/lan_recovery.hpp"

#include <act3/golden_bird.hpp>
#include <character.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <lan.hpp>
#include <level.hpp>
#include <quest.hpp>
#include <replication.hpp>
#include <world.hpp>
#include <world/events.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <span>
#include <string>
#include <variant>
#include <vector>

using namespace d2d::game;
using Bird = d2d::rules::GoldenBirdQuest;

namespace {

Character make_character(const char* name) {
    Character character;
    character.name = name;
    character.header.difficulty[0] = 0x82;
    d2d::rules::quest::set(character.header.quests[0], 0xf, 0);
    return character;
}

void expect_news(World::Player& player, std::initializer_list<int> expected) {
    std::vector<int> states;
    for (const auto& event : player.events)
        if (const auto* news = std::get_if<ev::QuestNews>(&event); news && news->quest == Bird::kQuest) states.push_back(news->state);
    assert(states == std::vector<int>(expected));
    player.events.clear();
}

void leave(World& world, int id) {
    const auto result = world.leave(id);
    assert(result == "no character store");
}

void check_recovery(const char* code, int restored_log) {
    GameData data;
    data.town.id = 75;
    data.town.ds1 = d2d::ds1::Map(8, 8, 1, 1);
    data.town.walk.assign(40 * 40, 0);
    World world(&data, -1, -1);
    world.level = &data.town;
    world.fight.enter(&data.town);
    world.lead().character = make_character("Host");

    auto witness = make_character("Witness");
    auto& observer = world.join(witness, true);
    auto carrier = make_character("Carrier");
    auto& player = world.join(carrier, true);

    world.act_as(player);
    world.golden_bird.made(101);
    const bool dropped = world.golden_bird.killed(world.quests(), 101);
    assert(dropped);
    carrier.items.push_back({ .code = code });
    player.character.items.push_back({ .code = code });
    world.item_event(code, 0);
    world.act_as(world.lead());

    leave(world, player.id);
    expect_news(observer, { 7 });

    // A client who returns empty does not clear the missing-item state.
    auto empty = make_character("Empty");
    const int empty_id = world.join(empty, true).id;
    leave(world, empty_id);
    expect_news(observer, {});

    auto& returned = world.join(carrier, true);
    expect_news(observer, { restored_log });
    expect_news(returned, {});

    // Another copy can already be in the game. Losing either one alone
    // must not send a lost-item update.
    carrier.name = "Other";
    const int other_id = world.join(carrier, true).id;
    leave(world, returned.id);
    expect_news(observer, {});
    leave(world, other_id);
    expect_news(observer, { 7 });
}

// Poll can report Bye before the session gets to a rejected View. The
// disconnected session must still pass along the final save's bytes.
void check_final_save_after_failed_resync() {
    using LanEvent = d2d::net::lan::Client::Event;
    using Result = d2d::client::LanViewResult;
    const std::vector<std::uint8_t> final_save{ 0x55, 0xaa, 0x71 };
    std::vector<LanEvent> events{
        { .type = LanEvent::Type::View, .view = { 0x70, 0 } },
        { .type = LanEvent::Type::View, .view = { 0x70, 1 } },
        { .type = LanEvent::Type::Save, .view = final_save },
        { .type = LanEvent::Type::Lost, .reason = "the host left" },
    };
    GameData data;
    View client;
    d2d::client::LanRecovery recovery;
    d2d::rules::QuestLogStates displayed{};
    std::string lost;
    int views = 0, requests = 0, saves = 0;
    std::vector<std::uint8_t> saved;
    d2d::client::drain_lan_events(events, lost,
        [&](std::span<const std::uint8_t> bytes) {
            ++views;
            const auto result = recovery.receive(bytes, client, displayed,
                [&](std::span<const std::uint8_t> payload) { return apply_view(data, payload, client); },
                [&] { ++requests; return false; }, [] { return 2; }, [](int) {}, [](const Event&) {});
            assert(result == Result::disconnected);
            return result;
        },
        [&](std::span<const std::uint8_t> bytes) {
            ++saves;
            assert(lost == d2d::client::kLanHostNotAnswering);
            saved.assign(bytes.begin(), bytes.end());
        });
    assert(views == 1 && requests == 1 && saves == 1);
    assert(saved == final_save && lost == "the host left");
}

// A new host numbers notices from zero. The first keyframe has to
// recover news sent with Welcome even if the previous join lost its host.
void check_rejoin_recovers_initial_notice() {
    using Result = d2d::client::LanViewResult;
    GameData data;
    data.town.id = 75;
    View host, client;
    ViewEncoder encoder;
    d2d::client::LanQuestNotices history;
    d2d::client::LanRecovery recovery;
    d2d::rules::QuestLogStates displayed{};
    std::string lost = "previous host left";
    recovery.seen[Bird::kQuest] = 9;
    recovery.waiting = true;
    int requests = 0;
    recovery.begin_join(lost, [&] { ++requests; return false; });
    assert(requests == 1 && !recovery.waiting && lost == d2d::client::kLanHostNotAnswering);
    assert(recovery.seen[Bird::kQuest] == 0);

    // Reproduce the stale state a no-save disconnect can leave behind.
    recovery.seen[Bird::kQuest] = 9;
    recovery.begin_join(lost, [&] { ++requests; return true; });
    assert(requests == 2 && recovery.waiting && lost.empty());

    host.level = &data.town;
    host.quest_log[Bird::kQuest] = 3;
    host.events = { ev::QuestNews{ Bird::kQuest, 3 } };
    history.record(host, 2);
    encode_view(data, host, encoder);   // discarded by the Welcome loop
    host.events.clear();
    history.record(host, 2);
    std::vector<int> notices;
    const auto accept = [&](std::span<const std::uint8_t> bytes) {
        return recovery.receive(bytes, client, displayed,
            [&](std::span<const std::uint8_t> payload) { return apply_view(data, payload, client); },
            [&] { ++requests; return true; }, [] { return 2; },
            [&](int quest) { notices.push_back(quest); }, [](const Event&) {});
    };
    const auto ignored = accept(encode_view(data, host, encoder));
    assert(ignored == Result::ignored && recovery.waiting && notices.empty());
    encoder.reset();
    const auto restored = accept(encode_view(data, host, encoder));
    assert(restored == Result::applied && !recovery.waiting && displayed[Bird::kQuest] == 3);
    assert((notices == std::vector<int>{ Bird::kQuest }));
    const auto next = accept(encode_view(data, host, encoder));
    assert(next == Result::applied && notices.size() == 1 && requests == 2);
}

// Drive the same receiver as ClientSession with real View messages.
void check_recovery_keyframe() {
    GameData data;
    data.town.id = 75;
    View host, client;
    ViewEncoder encoder;
    d2d::client::LanQuestNotices history;
    d2d::client::LanRecovery recovery;
    d2d::rules::QuestLogStates displayed{};
    std::vector<int> notices;
    int requests = 0, applied = 0;
    bool send_ok = true;
    constexpr int kActThree = 2;
    constexpr int kOtherActQuest = 1;
    constexpr int kOtherActThreeQuest = 17;
    using Result = d2d::client::LanViewResult;

    host.level = &data.town;
    const auto packet = [&](int act) {
        history.record(host, act);
        return encode_view(data, host, encoder);
    };
    const auto accept = [&](std::span<const std::uint8_t> bytes) {
        return recovery.receive(bytes, client, displayed,
            [&](std::span<const std::uint8_t> payload) { ++applied; return apply_view(data, payload, client); },
            [&] { ++requests; return send_ok; },
            [] { return kActThree; },
            [&](int quest) { notices.push_back(quest); }, [](const Event&) {});
    };

    host.quest_log[Bird::kQuest] = 1;
    const auto first = accept(packet(kActThree));
    assert(first == Result::applied);
    displayed = client.quest_log;   // the session initializes the journal on the first View

    host.quest_log[Bird::kQuest] = 7;
    host.events.push_back(ev::QuestNews{ Bird::kQuest, 7 });
    auto rejected = packet(kActThree);
    rejected.pop_back();   // the decoder reads the changed log and then rejects the packet
    const auto failed = accept(rejected);
    assert(failed == Result::ignored && recovery.waiting && requests == 1);
    assert(displayed[Bird::kQuest] == 1 && recovery.seen[Bird::kQuest] == 0);

    // Events can also be lost in the deltas dropped while a keyframe is owed.
    host.quest_log[kOtherActThreeQuest] = 3;
    host.events = { ev::QuestNews{ kOtherActThreeQuest, 3 } };
    const int before_delta = applied;
    const auto intervening = accept(packet(kActThree));
    assert(intervening == Result::ignored && recovery.waiting && requests == 1 && applied == before_delta);

    // An event from another act and a changed snapshot byte with no event
    // must not raise a notice during recovery.
    host.events = { ev::QuestNews{ kOtherActQuest, 1 } };
    const auto other_act = accept(packet(0));
    assert(other_act == Result::ignored && recovery.waiting);
    host.events.clear();
    host.quest_log[21] = 5;

    encoder.reset();
    auto replacement = packet(kActThree);
    auto bad_keyframe = replacement;
    bad_keyframe.resize(2);
    const auto retry = accept(bad_keyframe);
    assert(retry == Result::ignored && recovery.waiting && requests == 2);

    const auto restored = accept(replacement);
    assert(restored == Result::applied && !recovery.waiting && client.events.empty());
    assert(displayed[Bird::kQuest] == 7 && displayed[kOtherActThreeQuest] == 3 && displayed[21] == 5);
    assert((notices == std::vector<int>{ Bird::kQuest, kOtherActThreeQuest }));
    notices.clear();

    // A repeat with the same state is still a new notice.
    host.events = { ev::QuestNews{ Bird::kQuest, 7 } };
    rejected = packet(kActThree);
    rejected.resize(2);
    const auto repeated = accept(rejected);
    assert(repeated == Result::ignored && recovery.waiting);
    host.events.clear();
    encoder.reset();
    const auto restored_repeat = accept(packet(kActThree));
    assert(restored_repeat == Result::applied && (notices == std::vector<int>{ Bird::kQuest }));
    notices.clear();

    // A live notice in the replacement is left to the normal event path.
    rejected = packet(kActThree);
    rejected.resize(2);
    const auto before_live = accept(rejected);
    assert(before_live == Result::ignored && recovery.waiting);
    host.events = { ev::QuestNews{ Bird::kQuest, 7 } };
    encoder.reset();
    const auto restored_live = accept(packet(kActThree));
    assert(restored_live == Result::applied && notices.empty() && client.events.size() == 1);
    const auto* live_news = std::get_if<ev::QuestNews>(&client.events.front());
    assert(live_news && live_news->quest == Bird::kQuest);

    rejected = packet(kActThree);
    rejected.resize(2);
    const auto waiting = accept(rejected);
    assert(waiting == Result::ignored && recovery.waiting && requests == 5);
    send_ok = false;
    encoder.reset();
    bad_keyframe = packet(kActThree);
    bad_keyframe.resize(2);
    const auto lost = accept(bad_keyframe);
    assert(lost == Result::disconnected && requests == 6);
}

void check_panel_recovery() {
    using Result = d2d::client::LanViewResult;
    constexpr int kOrifice = 42;
    GameData data;
    data.town.id = 75;
    View host, client;
    host.level = &data.town;
    ViewEncoder encoder;
    d2d::client::LanPanelHistory history;
    d2d::client::LanRecovery recovery;
    d2d::rules::QuestLogStates displayed{};
    std::vector<Event> recovered;
    const auto packet = [&](bool stash_open, int orifice) {
        history.record(host, stash_open, orifice);
        return encode_view(data, host, encoder);
    };
    const auto accept = [&](std::span<const std::uint8_t> bytes) {
        return recovery.receive(bytes, client, displayed,
            [&](std::span<const std::uint8_t> payload) { return apply_view(data, payload, client); },
            [] { return true; }, [] { return 2; }, [](int) {},
            [&](const Event& event) { recovered.push_back(event); });
    };
    const auto reject = [&](bool stash_open, int orifice) {
        auto bytes = packet(stash_open, orifice);
        bytes.resize(2);
        const auto result = accept(bytes);
        assert(result == Result::ignored && recovery.waiting);
    };
    const auto drop = [&](bool stash_open, int orifice) {
        const auto result = accept(packet(stash_open, orifice));
        assert(result == Result::ignored && recovery.waiting);
        host.events.clear();
    };
    const auto replace = [&](bool stash_open, int orifice) {
        encoder.reset();
        const auto result = accept(packet(stash_open, orifice));
        assert(result == Result::applied && !recovery.waiting);
    };

    replace(false, -1);
    reject(false, -1);
    host.events = { ev::OpenUI{ ev::OpenUI::stash }, ev::ServiceResult{ kOrifice, 0 } };
    drop(true, kOrifice);
    replace(true, kOrifice);
    assert(client.events.empty() && recovered.size() == 2);
    const auto* stash = std::get_if<ev::OpenUI>(&recovered[0]);
    const auto* opened = std::get_if<ev::ServiceResult>(&recovered[1]);
    assert(stash && stash->kind == ev::OpenUI::stash);
    assert(opened && opened->npc == kOrifice && opened->kind == 0);

    // Keep an already handled stash open from being replayed again while
    // delivering the missed staff acceptance that closes the Orifice panel.
    recovered.clear();
    reject(true, kOrifice);
    host.events = { ev::ServiceResult{ kOrifice, 5 } };
    drop(true, -1);
    replace(true, -1);
    assert(client.events.empty() && recovered.size() == 1);
    const auto* accepted = std::get_if<ev::ServiceResult>(&recovered.front());
    assert(accepted && accepted->npc == kOrifice && accepted->kind == 5);

    // A replacement may carry live events. The caller handles those once.
    recovered.clear();
    reject(false, -1);
    host.events = { ev::OpenUI{ ev::OpenUI::stash }, ev::ServiceResult{ kOrifice, 0 } };
    replace(true, kOrifice);
    assert(recovered.empty() && client.events.size() == 2);
    host.events.clear();

    // If the host has since closed either interaction, its earlier open
    // must not be replayed to the client.
    reject(false, -1);
    host.events = { ev::OpenUI{ ev::OpenUI::stash }, ev::ServiceResult{ kOrifice, 0 } };
    drop(true, kOrifice);
    replace(false, -1);
    assert(client.events.empty() && recovered.empty());
}

}  // namespace

int main() try {
    check_recovery(Bird::kFigurine, 1);
    check_recovery(Bird::kBird, 3);
    check_recovery_keyframe();
    check_panel_recovery();
    check_final_save_after_failed_resync();
    check_rejoin_recovers_initial_notice();

    Bird imported;
    const bool joined = imported.join_more(true, false);
    const bool left = imported.carrier_left(true, false);
    assert(!joined && !left && imported.quest_items == 0);

    std::puts("OK: stock Golden Bird leave and rejoin logs reach the observer");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_golden_bird_recovery: %s\n", error.what());
    return 1;
}
