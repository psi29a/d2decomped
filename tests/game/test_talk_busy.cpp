// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A talk's start lists the player among the NPC's talkers (FUN_00572c10) unless the player is busy:
// FUN_00535060 answers 1 for an item in the hand (FUN_0063c1e0 of the inventory). And Tristram Cain
// takes no new talker once a talk with him closed (FUN_005921b0 sets a1q4 +0x93, FUN_00594610 reads it).
// A refused talk doesn't open (FUN_00572c10 sends the menu only for a talker it adds).
// The real World::tick and CainQuest; the World's part needs the data.

#include <act1/cain.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <monster_ids.hpp>
#include <npc.hpp>
#include <npc_talkers.hpp>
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

int main() try {
    {
        d2d::rules::CainQuest cain;
        d2d::rules::QuestBits bits{};
        cain.talk_closed(bits, d2d::rules::CainQuest::kAkara);
        assert(!cain.tristram_talked);
        cain.talk_closed(bits, d2d::rules::CainQuest::kCain);
        assert(cain.tristram_talked);
    }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: the World's part, no d2data.mpq in %s\n", data_dir.string().c_str()); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && !data->town.walk.empty());
    if (!data->patched) { std::printf("SKIP: the World's part needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return 0; }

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
    auto& town = data->town;
    assert(world.level == &town);
    const auto charsi = std::ranges::find(town.npcs, d2d::rules::monster_ids::kCharsi, &Npc::hc_idx);
    assert(charsi != town.npcs.end());
    const int npc = int(charsi - town.npcs.begin());

    std::uint32_t now = 1000 * kTickMs;
    struct Talk { bool listed = false, opened = false; };
    const auto talk = [&] {   // stand by her, start a talk: whether it listed the player, whether it opened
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
        const auto talkers = world.npc_talkers.find({ town.id, npc });
        Talk result;
        result.listed = talkers != world.npc_talkers.end() && talkers->second.has(actor->id);
        result.opened = std::ranges::any_of(actor->events, [&](const Event& event) {
            const auto* open = std::get_if<ev::OpenUI>(&event);
            return open && open->kind == ev::OpenUI::talk && open->npc == npc;
        });
        return result;
    };
    assert(!actor->character.items.empty());
    actor->held = actor->character.items.front();
    const Talk busy = talk();             // an item in the hand
    assert(!busy.listed && !busy.opened);
    actor->held.reset();
    const Talk free_hands = talk();
    assert(free_hands.listed && free_hands.opened);
    std::printf("OK: a player with an item in hand joins no talk and none opens; Tristram Cain's closed talk is kept\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_talk_busy: %s\n", error.what());
    return 1;
}
