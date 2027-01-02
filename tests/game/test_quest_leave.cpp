// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player leaving runs every quest record's leave hook (+0xc8, from
// FUN_00543bd0 -> FUN_005438e0(1, 0)). tools/emu/quest_leave.py runs each
// hook on game.exe, one list filled at a time, for each pair of the
// quest's bits 0 and 1 and with or without the Thawing Potion; here each
// row's list, where d2d keeps it, is filled the same way in a World, the
// player leaves, and the leaver must be out of it exactly when game.exe
// took them out. Rows for lists d2d doesn't keep are skipped (the ponytail
// in World::quests_left). Andariel's hook is there only after her death
// (0x5967d1), and the player who stays keeps every place. Made-up data
// (test_data.hpp), so it runs without the MPQs.

#include "../test_data.hpp"

#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/cain.hpp>
#include <act1/den.hpp>
#include <act1/tower.hpp>
#include <act2/arcane.hpp>
#include <act2/horadric_staff.hpp>
#include <act2/opening.hpp>
#include <act2/radament.hpp>
#include <act2/seven_tombs.hpp>
#include <act2/summoner.hpp>
#include <act2/tainted_sun.hpp>
#include <act3/blackened_temple.hpp>
#include <act3/golden_bird.hpp>
#include <act3/guardian.hpp>
#include <act3/lam_esen.hpp>
#include <act4/hellforge.hpp>
#include <act4/izual.hpp>
#include <act5/prison.hpp>
#include <character.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <quest.hpp>
#include <world.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <utility>

using namespace d2d::game;
namespace rules = d2d::rules;
using rules::quest::Players;

namespace {

struct Case { std::uint32_t hook; int probe, bits, carries, removed, d8; };
constexpr Case kCases[] = {
#include "../quest_leave_cases.inc"
};
static_assert(std::size(kCases) == 26 * 12 * 8);

constexpr int kPotionsProbe = 0;
constexpr std::uint32_t kPrisonHook = 0x589d20;

// A record's hook, the quest word its "if done" reads, and the list d2d
// keeps for one of the oracle's probes (quest_leave.py PROBES).
using Pick = Players& (*)(World&);
struct Kept { std::uint32_t hook; int word, probe; Pick list; };
const Kept kKept[] = {
    { 0x5901f0, rules::DenQuest::kQuest, 2, [](World& world) -> Players& { return world.den.participants; } },
    { 0x590c10, rules::BurialQuest::kQuest, 1, [](World& world) -> Players& { return world.burial.rewarded; } },
    { 0x592cf0, rules::CainQuest::kQuest, 1, [](World& world) -> Players& { return world.cain.rewarded; } },
    { 0x592cf0, rules::CainQuest::kQuest, 8, [](World& world) -> Players& { return world.cain.missed; } },
    { 0x592cf0, rules::CainQuest::kQuest, 9, [](World& world) -> Players& { return world.cain.thanked; } },
    { 0x594bb0, rules::TowerQuest::kQuest, 10, [](World& world) -> Players& { return world.tower.told; } },
    { 0x594bb0, rules::TowerQuest::kQuest, 11, [](World& world) -> Players& { return world.tower.due; } },
    { 0x5961c0, rules::AndyQuest::kQuest, 1, [](World& world) -> Players& { return world.andy.rewarded; } },
    { 0x5961c0, rules::AndyQuest::kQuest, 2, [](World& world) -> Players& { return world.andy.cain; } },
    { 0x5961c0, rules::AndyQuest::kQuest, 5, [](World& world) -> Players& { return world.andy.akara; } },
    { 0x5961c0, rules::AndyQuest::kQuest, 7, [](World& world) -> Players& { return world.andy.kashya; } },
    { 0x5987b0, rules::ActTwoOpening::kQuest, 2, [](World& world) -> Players& { return world.opening2.told; } },
    { 0x598980, rules::RadamentQuest::kQuest, 1, [](World& world) -> Players& { return world.radament.rewarded; } },
    { 0x599a10, rules::HoradricStaffQuest::kQuest, 1, [](World& world) -> Players& { return world.staff.rewarded; } },
    { 0x599fb0, rules::TaintedSunQuest::kQuest, 1, [](World& world) -> Players& { return world.tainted.rewarded; } },
    { 0x59ad40, rules::ArcaneQuest::kQuest, 1, [](World& world) -> Players& { return world.arcane.rewarded; } },
    { 0x59bf70, rules::SummonerQuest::kQuest, 1, [](World& world) -> Players& { return world.summoner.rewarded; } },
    { 0x59c6b0, rules::SevenTombsQuest::kQuest, 1, [](World& world) -> Players& { return world.tombs.rewarded; } },
    { 0x5b7610, rules::LamEsenQuest::kQuest, 1, [](World& world) -> Players& { return world.lam_esen.rewarded; } },
    { 0x5b7610, rules::LamEsenQuest::kQuest, 4, [](World& world) -> Players& { return world.lam_esen.holders_list; } },
    { 0x5ba990, rules::GoldenBirdQuest::kQuest, 1, [](World& world) -> Players& { return world.golden_bird.rewarded; } },
    { 0x5bb400, rules::BlackenedTempleQuest::kQuest, 1, [](World& world) -> Players& { return world.temple.rewarded; } },
    { 0x5bc710, rules::GuardianQuest::kQuest, 1, [](World& world) -> Players& { return world.guardian.rewarded; } },
    { 0x5b3e30, rules::IzualQuest::kQuest, 1, [](World& world) -> Players& { return world.izual.rewarded; } },
    { 0x5b6050, rules::HellforgeQuest::kQuest, 1, [](World& world) -> Players& { return world.hellforge.rewarded; } },
};

// The visitor joins with the row's bits 0 and 1 in `word` and, if the row
// says, the Thawing Potion; their unit id.
int visit(World& world, const Character& character, int word, const Case& row) {
    auto& visitor = world.join(character);
    auto& bits = visitor.character.header.quests[0];
    rules::quest::set(bits, word, 0, (row.bits & 1) != 0);
    rules::quest::set(bits, word, 1, (row.bits & 2) != 0);
    if (row.carries != 0) {
        d2d::d2s::Item potion;
        potion.code = rules::PrisonQuest::kPotionCode;
        potion.id = 9;
        visitor.character.items.push_back(std::move(potion));
    }
    return visitor.id;
}

}  // namespace

int main() try {
    d2d::test::TestData test;   // no rows: the hooks read no table, and an item with no Items row counts as carried
    Character character;
    character.character_class = 1;
    character.name = "Stayer";
    character.stats.values[d2d::d2s::kLevel] = 1;
    character.stats.values[d2d::d2s::kLife] = character.stats.values[d2d::d2s::kMaxLife] = std::int64_t(50) << 8;

    World world(&test.data, -1, -1);
    Level open;
    open.ds1 = d2d::ds1::Map(32, 32, 1, 1);
    open.walk.assign(std::size_t(160) * std::size_t(160), 0);
    world.level = &open;
    world.fight.enter(&open);
    world.actor->character = character;
    const int stayer = world.lead().id;

    // Before Andariel dies her record has no leave hook: her lists keep the leaver.
    {
        const Case done{ 0x5961c0, 1, 3, 0, 0, 0 };
        const int id = visit(world, character, rules::AndyQuest::kQuest, done);
        world.andy.rewarded.add(id);
        world.andy.cain.add(id);
        const auto why = world.leave(id);
        assert(why == "no character store");
        assert(world.andy.rewarded.has(id) && world.andy.cain.has(id));
        world.andy.rewarded.clear();
        world.andy.cain.clear();
        std::puts("OK: Andariel alive, her record has no leave hook");
    }
    world.andy.leave_hook = true;

    // A later joiner's Thawing Potion counts (LAB_0058a1e0: data +0xd8 + 1 at
    // 0x58a1fc), so their leave with it (0x589d6d) brings the count back.
    {
        world.prison.potions = 0;
        auto carrier = character;
        carrier.name = "Carrier";
        d2d::d2s::Item potion;
        potion.code = rules::PrisonQuest::kPotionCode;
        potion.id = 9;
        carrier.items.push_back(std::move(potion));
        const int id = world.join(carrier).id;
        assert(world.prison.potions == 1);
        const auto why = world.leave(id);
        assert(why == "no character store");
        assert(world.prison.potions == 0);
        std::puts("OK: a joiner's potion counts, and leaves with them");
    }

    int checked = 0, skipped = 0;
    for (const auto& row : kCases) {
        if (row.removed == 2) { ++skipped; continue; }   // the probe lay over another list's count (quest_leave.py)
        if (row.probe == kPotionsProbe) {
            if (row.hook != kPrisonHook) continue;
            world.prison.potions = 2;
            const int id = visit(world, character, rules::PrisonQuest::kQuest, row);
            const auto why = world.leave(id);
            assert(why == "no character store");
            if (world.prison.potions != row.d8) {
                std::fprintf(stderr, "prison potions: carries %d, d2d %d, game.exe %d\n", row.carries, world.prison.potions, row.d8);
                return 1;
            }
            ++checked;
            continue;
        }
        const Kept* kept = nullptr;
        for (const auto& entry : kKept)
            if (entry.hook == row.hook && entry.probe == row.probe) kept = &entry;
        if (kept == nullptr) { ++skipped; continue; }
        auto& list = kept->list(world);
        list.clear();
        list.add(stayer);
        const int id = visit(world, character, kept->word, row);
        list.add(id);
        const auto why = world.leave(id);
        assert(why == "no character store");
        const bool removed = !kept->list(world).has(id);
        if (removed != (row.removed == 1) || !kept->list(world).has(stayer)) {
            std::fprintf(stderr, "hook %#x probe %d bits %d carries %d: d2d %s, game.exe %s\n", row.hook, row.probe, row.bits, row.carries,
                         removed ? "removed" : "kept", row.removed == 1 ? "removed" : "kept");
            return 1;
        }
        kept->list(world).clear();
        ++checked;
    }
    std::printf("OK: %d game.exe rows match (%d on lists d2d doesn't keep, or overlapping probes)\n", checked, skipped);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_quest_leave: %s\n", error.what());
    return 1;
}
