// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_00535060's two arms past the item in the hand: an interaction (+0x6c, FUN_00554100) and the movie
// flag (player data +0x4c). A talk's start (FUN_00548b00 case 1 -> FUN_00573020) goes on only while
// it answers 0. The stash's operate (FUN_00564cd0) sets the interaction till its close button
// (FUN_00564d50, C->S 0x12). Warriv's caravan (FUN_005467e0) sets the movie flag with S->C 0x61 {2};
// it goes off on C->S 0x48 (FUN_005350b0). The real World; the data's part needs the game files.

#include <act1/andariel.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <quest.hpp>
#include <rules.hpp>
#include <world.hpp>
#include <world/events.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <utility>
#include <variant>

using namespace d2d::game;
namespace fs = std::filesystem;

// The stash, a talk and Warriv's movie each make the player busy for a talk's start.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && !data->town.walk.empty());
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto* actor = world.actor;
    assert(world.level == &data->town);

    std::uint32_t now = 1000 * kTickMs;
    // Stand by the NPC of `hc_idx` on the world's level, click it: whether a menu opened.
    const auto talk = [&](int hc_idx) {
        const auto& npcs = world.level->npcs;
        const auto found = std::ranges::find(npcs, hc_idx, &Npc::hc_idx);
        assert(found != npcs.end());
        const int npc = int(found - npcs.begin());
        actor->player.x = world.npc_states[std::size_t(npc)].x + 0.4f;
        actor->player.y = world.npc_states[std::size_t(npc)].y;
        actor->player.walking = false;
        actor->events.clear();
        world.apply(cmd::Interact{ npc }, now);
        for (int tick = 0; tick < 200 && actor->interact_npc >= 0; ++tick) {
            world.tick({}, now + kTickMs, now);
            now += kTickMs;
        }
        assert(actor->interact_npc == -1);
        // Whether the talk's menu opened for the click.
        return std::ranges::any_of(actor->events, [&](const Event& event) {
            const auto* open = std::get_if<ev::OpenUI>(&event);
            return open && open->kind == ev::OpenUI::talk && open->npc == npc;
        });
    };
    const auto end_talk = [&] {   // the client's menu shut: C->S 0x2f -1
        world.apply(cmd::Chat{ -1 }, now);
    };

    // The stash's operate sets the interaction; a talk then doesn't open; its close button resets it.
    const auto stash = std::ranges::find(world.level->npcs, d2d::rules::operate_fn::kStash, &Npc::operate_fn);
    assert(stash != world.level->npcs.end());
    const int stash_npc = int(stash - world.level->npcs.begin());
    actor->player.x = world.npc_states[std::size_t(stash_npc)].x + 0.4f;
    actor->player.y = world.npc_states[std::size_t(stash_npc)].y;
    actor->player.walking = false;
    actor->events.clear();
    world.apply(cmd::Interact{ stash_npc }, now);
    for (int tick = 0; tick < 200 && actor->interact_npc >= 0; ++tick) { world.tick({}, now + kTickMs, now); now += kTickMs; }
    assert(std::ranges::any_of(actor->events, [](const Event& event) {
        const auto* open = std::get_if<ev::OpenUI>(&event);
        return open && open->kind == ev::OpenUI::stash;
    }));
    assert(!talk(d2d::rules::monster_ids::kCharsi));
    world.apply(cmd::CloseStorage{ false }, now);
    assert(talk(d2d::rules::monster_ids::kCharsi));

    // A partner whose stash the screen couldn't show is sent a close (the session's order_as): their
    // interaction ends, so their next talk starts. Without it the stash stays theirs and refuses every talk.
    auto& partner = world.add_player();
    auto* const first = world.actor;
    {
        partner.player.x = world.npc_states[std::size_t(stash_npc)].x + 0.4f;
        partner.player.y = world.npc_states[std::size_t(stash_npc)].y;
        partner.player.walking = false;
        world.actor = &partner;
        world.apply(cmd::Interact{ stash_npc }, now);
        for (int tick = 0; tick < 200 && partner.interact_npc >= 0; ++tick) { world.tick({}, now + kTickMs, now); now += kTickMs; }
        assert(partner.storage_open);
        world.actor = &partner;   // the ticks hand it back to the lead
        world.apply(cmd::CloseStorage{ false }, now);
        assert(!partner.storage_open);
        world.actor = first;
    }

    // Talking is an interaction itself: the same NPC clicked again opens nothing, and nor does another.
    assert(!talk(d2d::rules::monster_ids::kCharsi));
    assert(!talk(d2d::rules::monster_ids::kAkara));
    end_talk();
    assert(talk(d2d::rules::monster_ids::kAkara));
    end_talk();

    // Warriv's caravan to Lut Gholein: S->C 0x61 {2} sets the movie flag; no talk while it plays,
    // and one the tick after the screen took the movie (the client's C->S 0x48).
    d2d::rules::quest::set(world.quests(), d2d::rules::AndyQuest::kQuest, 0);
    const auto warriv = std::ranges::find(world.level->npcs, d2d::rules::monster_ids::kWarriv, &Npc::hc_idx);
    assert(warriv != world.level->npcs.end());
    world.deal(cmd::Caravan{ int(warriv - world.level->npcs.begin()) }, 0);
    assert(world.level->id == d2d::rules::level_ids::kLutGholein);
    assert(first->movie == 2);
    assert(!talk(d2d::rules::monster_ids::kJerhyn));
    assert(first->movie == 2);   // the refused talk's ticks left it as it was: the flag stays while it's pending
    // A partner's movie while this one is pending is theirs: both stand, taken one by one (the shared screen).
    // A second movie for the same player is refused.
    world.actor = &partner;
    world.start_movie(3);
    world.start_movie(4);
    world.actor = first;
    assert(first->movie == 2 && partner.movie == 3 && partner.cutscene);
    assert(world.take_movie() == std::pair(2, first->id));
    assert(world.take_movie() == std::pair(3, partner.id));
    assert(world.take_movie() == std::pair(-1, -1));
    // The same one for two plays once; a LAN joiner gets none, and no flag.
    first->cutscene = partner.cutscene = false;
    world.start_movie(2);
    world.actor = &partner;
    world.start_movie(2);
    partner.own_screen = true;
    partner.cutscene = false; partner.movie = -1;
    world.start_movie(3);
    assert(partner.movie == -1 && !partner.cutscene);
    partner.own_screen = false;
    world.start_movie(2);
    world.actor = first;
    assert(world.take_movie() == std::pair(2, first->id) && partner.movie == -1);
    world.tick({}, now + kTickMs, now);
    now += kTickMs;
    assert(talk(d2d::rules::monster_ids::kJerhyn));
    std::printf("OK: the stash and a talk are interactions, a movie's flag blocks a talk till it ends\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_talk_gate: %s\n", error.what());
    return 1;
}
