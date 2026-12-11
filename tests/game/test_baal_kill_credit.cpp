// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Eve of Destruction's credit at Baal's death (FUN_0058df20 -> FUN_0058dea0, LAB_0058dde0): game.exe tests each
// player's OWN level for 132, so a hero on the Throne (131) or in town at the kill gets bit 14, the Chamber's
// get bits 13 and 0 and the progression byte. The rows are game.exe's own code under the emulator (264 cases,
// "killer chamber, other chamber / throne / town"): killer and a second Chamber hero [0, 13] and progression
// 5 x (difficulty + 1), the Throne hero and the town hero [14] and their old progression. In the oracle the
// party walk (FUN_00540510) is stubbed and the party id is a constant, so these rows are the credit without
// any party share; here auto_party is off for the same reason. The oracle's town hero stands in level 1
// (Rogue Encampment), so does this one; a fifth hero in Harrogath (109) is the oracle row "killer in
// Harrogath" ([14], progression unchanged) applied to a non-killer: same per-hero walk, not a separate row.
// Made-up rows (test_data.hpp); split levels: the heroes stand on their own levels, the world's turn is the
// Chamber's.

#include <character.hpp>
#include <ds1.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <quests.hpp>
#include <quests_act5.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cstdio>
#include <exception>
#include <vector>

using namespace d2d::game;
namespace q = d2d::rules::quest;

namespace {

constexpr int kQuest = d2d::rules::EveQuest::kQuest;

std::vector<int> bits_of(const d2d::rules::QuestBits& bits) {
    std::vector<int> out;
    for (int bit = 0; bit < 16; ++bit) if (q::bit(bits, kQuest, bit)) out.push_back(bit);
    return out;
}

struct Row { std::vector<int> bits; int progression; };

int g_bad = 0;
void expect(const char* who, int diff, const World::Player& player, const Row& want) {
    const auto got = bits_of(player.character.header.quests[std::size_t(diff)]);
    const bool ok = got == want.bits && player.character.header.progression == want.progression;
    std::printf("%s difficulty %d: bits [", ok ? "ok  " : "FAIL", diff);
    for (std::size_t i = 0; i < got.size(); ++i) std::printf("%s%d", i ? ", " : "", got[i]);
    std::printf("] progression %d (%s)\n", int(player.character.header.progression), who);
    if (!ok) ++g_bad;
}

}  // namespace

int main() try {
    for (int diff = 0; diff < 3; ++diff) {
        d2d::test::TestData test;
        auto& data = test.data;
        data.mon_bin.resize(0x2c6);                                    // act5_kill also reads the uber rows 0x2c0, 0x2c1, 0x2c5
        for (std::size_t idx = 0; idx < data.mon_bin.size(); ++idx) data.mon_bin[idx] = idx;
        World world(&data, -1, -1);
        Level chamber{}, throne{}, town{}, harrogath{};
        chamber.id = d2d::rules::EveQuest::kChamber;
        throne.id = d2d::rules::EveQuest::kThrone;
        town.id = d2d::rules::level_ids::kRogueEncampment;
        harrogath.id = d2d::rules::level_ids::kHarrogath;
        for (Level* level : { &chamber, &throne, &town, &harrogath }) level->ds1 = d2d::ds1::Map(20, 20, 1, 1);
        world.auto_party = false;                                      // the oracle stubs the party walk: no party share
        world.level = &chamber;
        world.fight.enter(&chamber);
        const auto prepare = [&](Character& hero) {
            hero.header.status = 0x20;                                 // Lord of Destruction
            hero.header.difficulty = {};
            hero.header.difficulty[std::size_t(diff)] = 0x84;          // last played, in Act 5
        };
        prepare(world.actor->character);
        Character chamber_partner, throne_partner, town_partner, harrogath_partner;
        chamber_partner.name = "InChamber"; throne_partner.name = "OnThrone"; town_partner.name = "InTown"; harrogath_partner.name = "InHarrogath";
        for (Character* hero : { &chamber_partner, &throne_partner, &town_partner, &harrogath_partner }) prepare(*hero);
        auto& killer = *world.actor;
        auto& in_chamber = world.join(chamber_partner, true);
        auto& on_throne = world.join(throne_partner, true);
        auto& in_town = world.join(town_partner, true);
        auto& in_harrogath = world.join(harrogath_partner, true);
        world.split_levels = true;
        killer.on_level = in_chamber.on_level = &chamber;
        on_throne.on_level = &throne;
        in_town.on_level = &town;
        in_harrogath.on_level = &harrogath;
        world.act_as(killer);

        world.eve.open = true;
        Fight::Kill kill{ .type = d2d::rules::EveQuest::kBaal, .x = 5, .y = 5, .level = d2d::rules::EveQuest::kChamber, .killer = killer.id };
        world.act5_kill(kill, 1000);

        const int done = 5 * (diff + 1);
        expect("killer, Chamber", diff, killer, { { 0, 13 }, done });
        expect("other hero, Chamber", diff, in_chamber, { { 0, 13 }, done });
        expect("other hero, Throne", diff, on_throne, { { 14 }, 0 });
        expect("other hero, town (level 1)", diff, in_town, { { 14 }, 0 });
        expect("other hero, Harrogath (killer-in-Harrogath row)", diff, in_harrogath, { { 14 }, 0 });
    }
    if (g_bad) { std::printf("%d rows differ from game.exe\n", g_bad); return 1; }
    std::puts("OK: Baal's credit follows each hero's own level");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_baal_kill_credit: %s\n", error.what());
    return 1;
}
