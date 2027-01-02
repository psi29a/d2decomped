// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who a kill's reward reaches by party. A killer in no party takes the experience however far off
// (FUN_0057e990: FUN_00554630 -1 goes to FUN_0057e510, no distance check), and a player near the dead
// but in no party with them takes none. The Countess's quest reaches her killer's party anywhere in Act 1
// (LAB_005953d0 -> LAB_00595370), a partner in camp on another level's turn too. Made-up rows
// (test_data.hpp): the rule, not the game's numbers. Mephisto's and Diablo's kills reach the party in their act
// (FUN_005bc750, FUN_005b4da0), and a stranger there takes bit 14. A joiner's party buttons.

#include <act1/tower.hpp>
#include <act4/terror.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <quest.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    test.monster(1, "rotter");
    test.data.exp_next = { 500, 1500, 3750 };
    test.data.exp_ratio = { 1024, 1024, 1024 };
    Character character;
    character.character_class = 0;
    character.name = "Loner";
    character.stats.values[d2d::d2s::kLevel] = 1;
    character.stats.values[d2d::d2s::kLife] = character.stats.values[d2d::d2s::kMaxLife] = std::int64_t(50) << 8;

    {   // The experience: a killer in no party, 200 subtiles off, takes it all; the player beside the dead, none.
        World world(&test.data, -1, -1);
        Level open;
        open.ds1 = d2d::ds1::Map(32, 32, 1, 1);
        open.walk.assign(160 * 160, 0);
        world.level = &open;
        world.fight.enter(&open);
        world.actor->character = character;
        auto& second = world.join(character, true);
        auto& lead = world.lead();
        lead.party = second.party = -1;
        world.fight.monsters.clear();
        Monster rotter;
        rotter.type = 1; rotter.id = 0x700;
        rotter.unit.x = 20.f; rotter.unit.y = 20.f;
        rotter.hit_points = 0; rotter.stats.hit_points = 100; rotter.stats.level = 1; rotter.stats.exp = 100;
        world.fight.monsters.push_back(std::move(rotter));
        lead.player.x = 60; lead.player.y = 20;                          // 40 tiles: past the party's 80 subtiles
        second.player.x = 20.5f; second.player.y = 20;
        const auto exp_of = [](const Fight::Hero& hero) { return hero.character.stats.values[d2d::d2s::kExp]; };
        const auto lead_before = exp_of(lead), second_before = exp_of(second);
        world.act_as(lead);
        world.fight.killed(0, 40000);
        assert(exp_of(lead) > lead_before && exp_of(second) == second_before);
        std::printf("the killer in no party: +%lld experience from 40 tiles off, none to the player beside it\n",
                    static_cast<long long>(exp_of(lead) - lead_before));
    }
    {   // The Countess: her killer in the cellar, the partner in camp (split levels, another level's turn).
        World world(&test.data, -1, -1);
        Level cellar, camp;
        cellar.id = d2d::rules::TowerQuest::kCellar;
        camp.id = d2d::rules::level_ids::kRogueEncampment;
        cellar.ds1 = camp.ds1 = d2d::ds1::Map(8, 8, 1, 1);
        world.level = &cellar;
        world.actor->character = character;
        auto& partner = world.join(character, true);                     // a joiner: in the lead's party
        assert(partner.party >= 0 && partner.party == world.lead().party);
        world.split_levels = true;
        world.lead().on_level = &cellar;
        partner.on_level = &camp;
        auto away = std::move(world.players.back());
        world.players.pop_back();
        world.elsewhere.push_back(away.get());
        world.act_as(world.lead());
        world.countess_died(0);
        world.elsewhere.clear();
        world.players.push_back(std::move(away));
        const auto& theirs = partner.character.header.quests[std::size_t(partner.character.header.active_difficulty())];
        assert(d2d::rules::quest::bit(theirs, d2d::rules::TowerQuest::kQuest, 13) && d2d::rules::quest::bit(theirs, d2d::rules::TowerQuest::kQuest, 0));
        std::puts("the Countess: her killer's partner in camp takes bits 13 and 0");
    }
    for (const bool mephisto : { true, false }) {   // the killer on the spot, a partner and a stranger in the act's town
        World world(&test.data, -1, -1);
        Level lair, town;
        lair.id = mephisto ? d2d::rules::level_ids::kDuranceOfHateLevel3 : d2d::rules::level_ids::kChaosSanctuary;
        town.id = mephisto ? d2d::rules::level_ids::kKurastDocks : d2d::rules::level_ids::kPandemoniumFortress;
        lair.ds1 = town.ds1 = d2d::ds1::Map(8, 8, 1, 1);
        lair.rooms.push_back({ .x = 0, .y = 0, .width = 8, .height = 8 });
        world.level = &lair;
        world.fight.enter(&lair);
        world.actor->character = character;
        const int partner = world.join(character, true).id, stranger = world.join(character, true).id;
        world.split_levels = true;
        for (auto& player : world.players) {
            player->on_level = player->id == world.lead().id ? &lair : &town;
            if (player->id == stranger) player->party = -1;
        }
        world.lead().player.x = world.lead().player.y = 3;
        std::vector<decltype(world.players)::value_type> away;
        while (world.players.size() > 1) { away.push_back(std::move(world.players.back())); world.players.pop_back(); }
        for (const auto& player : away) world.elsewhere.push_back(player.get());
        world.act_as(world.lead());
        const int quest = mephisto ? 0x16 : 0x1a;
        const Fight::Kill kill{ mephisto ? d2d::rules::monster_ids::kMephisto : d2d::rules::TerrorQuest::kDiablo, 3, 3, 30, -1, 900, world.lead().id };
        if (mephisto) world.mephisto_died(kill, 4000);
        else world.act4_kill(kill, 4000);
        for (const auto& player : away) {
            const auto& theirs = player->character.header.quests[std::size_t(player->character.header.active_difficulty())];
            const bool shares = d2d::rules::quest::bit(theirs, quest, 13) && d2d::rules::quest::bit(theirs, quest, 0);
            assert(shares == (player->id == partner));
            assert(d2d::rules::quest::bit(theirs, quest, 14) == (player->id == stranger));
        }
        world.elsewhere.clear();
        std::printf("%s: the partner in town shares it, the stranger beside them doesn't\n", mephisto ? "Mephisto" : "Diablo");
    }
    {   // A joiner's nodes (FUN_0055b540): INVITE at them for everyone in, no button at one who has a party.
        World world(&test.data, -1, -1);
        Level camp;
        camp.id = d2d::rules::level_ids::kRogueEncampment;
        camp.ds1 = d2d::ds1::Map(8, 8, 1, 1);
        world.level = &camp;
        world.actor->character = character;
        world.auto_party = false;
        auto& alone = world.join(character, true);
        world.lead().party = 3;
        auto& joiner = world.join(character, true);
        const auto button = [](const World::Player& self, const World::Player& other) { return self.relations.party_state(self.id, other.id); };
        assert(joiner.relations.entries().size() == 2 && alone.relations.entries().size() == 2);
        assert(button(joiner, world.lead()) == 1 && button(joiner, alone) == 0);
        assert(button(world.lead(), joiner) == 0 && button(alone, joiner) == 0);
    }
    std::puts("test_party_rewards: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_party_rewards: %s\n", error.what());
    return 1;
}
