// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What a quest gives those beside the one who does it. Act 3: the Golden
// Bird's stages for the talker's party (FUN_005ba290) and the quests Alkor's
// potion opens (FUN_005ba7b0), bit 14 of the Blade for who had no part in it
// (FUN_005b9130), the Council's count (FUN_005bb550). Act 1: the Cow King
// (FUN_00593e70). Act 5: the Ancients for a party member in Harrogath
// (FUN_0058c6d0). The log's done animation kept (FUN_0054c9c0). No game data.
#include <act1/cain.hpp>
#include <act3/blackened_temple.hpp>
#include <act3/blade.hpp>
#include <act3/golden_bird.hpp>
#include <act3/guardian.hpp>
#include <act3/khalim.hpp>
#include <act3/lam_esen.hpp>
#include <act5/rite.hpp>
#include <character.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
#include <quest.hpp>
#include <quest_log.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cstdio>
#include <exception>

using namespace d2d::game;
using Player = World::Player;
namespace quest = d2d::rules::quest;
using Bird = d2d::rules::GoldenBirdQuest;
using Blade = d2d::rules::BladeQuest;
using Cain = d2d::rules::CainQuest;
using Rite = d2d::rules::RiteQuest;

namespace {
int failures = 0;
void check(bool passed, const char* what) {
    if (!passed) { std::fprintf(stderr, "FAIL: %s\n", what); ++failures; }
}

// Two players, the lead on `here` and a joiner on `there`.
struct Pair {
    d2d::test::TestData test;
    World world{ &test.data, -1, -1 };
    Level here{}, there{};
    Player* joiner = nullptr;
    Pair(int lead_level, int joiner_level) {
        here.id = lead_level; there.id = joiner_level;
        for (Level* level : { &here, &there }) level->ds1 = d2d::ds1::Map(20, 20, 1, 1);
        world.level = &here;
        world.fight.enter(&here);
        Character joining;
        joining.name = "Joiner";
        joiner = &world.join(joining, true);
        world.split_levels = true;
        world.lead().on_level = &here;
        joiner->on_level = &there;
    }
    d2d::rules::QuestBits& bits(Player& player) { world.act_as(player); return world.quests(); }
};
}  // namespace

int main() try {
    namespace ids = d2d::rules::level_ids;
    {   // Cain's 527, his 531 and Alkor's 534 heard by one of a party; a stranger hears nothing.
        d2d::rules::QuestBits talker{}, member{};
        d2d::rules::QuestBits game{};
        Bird bird;
        bird.state = 1;
        check(bird.said(talker, game, Bird::kCain, Bird::kCainFigurine, true, false, 1).party_bit == 2, "527's stage is 2");
        check(bird.said(talker, game, Bird::kCain, Bird::kCainBird, false, true, 1).party_bit == 4, "531's stage is 4");
        check(bird.said(talker, game, Bird::kAlkor, Bird::kAlkorTakes, false, true, 1).party_bit == 1, "534's stage is 1");
        Bird::party_heard(member, 1);
        check(quest::bit(member, Bird::kQuest, 1), "the party member has bit 1");
        check(bird.said(member, game, Bird::kAlkor, Bird::kAlkorPotion, false, false, 2).gives_potion, "and a potion of their own");
        Bird::party_heard(member, 2);
        check(!quest::bit(member, Bird::kQuest, 2), "one with bit 0 is left alone");
    }
    {
        Pair pair(ids::kKurastDocks, ids::kKurastDocks);
        auto& world = pair.world;
        world.lead().party = pair.joiner->party = 3;
        world.golden_bird.state = 1;
        world.act_as(world.lead());
        world.act3_said(Bird::kCain, Bird::kCainFigurine);
        check(quest::bit(pair.bits(*pair.joiner), Bird::kQuest, 2), "the World walks the talker's party");
        world.act3_chain();
        check(world.khalim.state == 1 && world.blade.state == 1, "Alkor's potion gives out Khalim's Will and the Blade");
        world.khalim.open = world.blade.open = world.lam_esen.open = world.temple.open = false;
        world.act3_chain();
        check(world.guardian.state == 1, "all of them shut: the Guardian");
    }
    {
        d2d::rules::QuestBits none{}, helped{}, carrying{};
        quest::set(helped, Blade::kQuest, 6);
        Blade::missed(none, false); Blade::missed(helped, false); Blade::missed(carrying, true);
        check(quest::bit(none, Blade::kQuest, 14) && !quest::bit(helped, Blade::kQuest, 14) && !quest::bit(carrying, Blade::kQuest, 14), "bit 14 without the Gidbinn");
        d2d::rules::BlackenedTempleQuest temple;
        d2d::rules::QuestBits game{};
        temple.council_made_one(11, false);
        check(temple.council == 1 && temple.council_died(game).last, "one Council member made and killed ends it");
    }
    {
        Pair pair(ids::kMooMooFarm, ids::kRogueEncampment);
        auto& world = pair.world;
        world.act_as(world.lead());
        Fight::Kill king{ .type = 0, .x = 5, .y = 5, .level = 28, .super = Cain::kCowKing, .id = 9, .killer = world.lead().id };
        world.act1_kill(king, 1000);
        check(!quest::bit(pair.bits(world.lead()), Cain::kQuest, 10) && world.loot.ground.empty(), "the game not won: nothing");
        for (Player* player : { &world.lead(), pair.joiner }) { player->character.expansion = true; quest::set(pair.bits(*player), 0x28, 0); }
        world.act_as(world.lead());
        world.act1_kill(king, 1000);
        check(quest::bit(pair.bits(world.lead()), Cain::kQuest, 10), "his killer has bit 10");
        check(!quest::bit(pair.bits(*pair.joiner), Cain::kQuest, 10), "one in town hasn't");
        check(!Cain::cow_portal_opens(pair.bits(world.lead()), false, true, ids::kRogueEncampment), "the Cube opens no more portals for them");
    }
    {
        Pair pair(Rite::kSummit, ids::kHarrogath);
        auto& world = pair.world;
        for (Player* player : { &world.lead(), pair.joiner }) player->character.stats.values[d2d::d2s::kLevel] = 30;
        const auto fall = [&](int party) {
            pair.joiner->party = party;
            for (Player* player : { &world.lead(), pair.joiner }) pair.bits(*player) = {};
            world.rite = {};
            world.rite.heard = world.rite.awake = true;
            world.rite.alive = 1;
            world.act_as(world.lead());
            world.rite.ancient_died();
        };
        world.lead().party = 2;
        fall(2);
        check(world.rite.done, "the last Ancient");
        world.rite_shares(1000);
        check(quest::bit(pair.bits(world.lead()), Rite::kQuest, 0) && quest::bit(pair.bits(*pair.joiner), Rite::kQuest, 0), "the party member in Harrogath is paid too");
        fall(-1);
        world.rite_shares(1000);
        check(!quest::bit(pair.bits(*pair.joiner), Rite::kQuest, 0) && quest::bit(pair.bits(*pair.joiner), Rite::kQuest, 14), "a stranger there gets bit 14");
    }
    {   // C->S 0x58 (FUN_0054c9c0): a finished quest's animation watched, kept in the words the save writes.
        Pair pair(ids::kRogueEncampment, ids::kRogueEncampment);
        auto& world = pair.world;
        quest::set(pair.bits(world.lead()), 1, 0);
        const auto shown = [&] { return d2d::rules::quest_text(world.quests(), 1, {}).shown; };
        check(shown() == 0, "a quest just done plays its animation");
        world.apply(cmd::QuestWatched{ 1 }, 1000);
        world.apply(cmd::QuestWatched{ 0x2a }, 1000);
        check(shown() == 1 && !quest::bit(world.quests(), 0x2a, 12), "once a character, and only a quest's");
    }
    if (failures) return 1;
    std::puts("ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
