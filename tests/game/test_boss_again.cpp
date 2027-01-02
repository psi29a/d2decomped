// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A quest's boss with nowhere to stand comes later, as game.exe's callers ask again: an Ancient's statue and a seal's
// flash 10 frames on till he's made (event 7 again: World::rite_update, act4_update); Nihlathak and the Gidbinn's
// guardians as their object's room is freed and comes up. Each room is filled with monsters, then cleared.
// Needs the game data; SKIPs without it.
#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <npc.hpp>
#include <object_ids.hpp>
#include <quests_act3.hpp>
#include <quests_act5.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {
int failed = 0;
void check(bool good, const char* what) {
    std::printf("%s: %s\n", good ? "ok" : "FAIL", what);
    failed += !good;
}

// A monster on every subtile within `reach` of (x, y).
void fill(const GameData& data, World& world, float x, float y, int reach) {
    d2d::rules::Rng rng{ 3 };
    const auto monster = make_monster(data, int(data.monsters.by_id.at("zombie1")), 0, 0, rng, 0);
    const int mid_x = int(x * 5), mid_y = int(y * 5);
    for (int row = -reach; row <= reach; ++row)
        for (int column = -reach; column <= reach; ++column) {
            auto& made = world.fight.monsters.emplace_back(monster);
            made.unit.x = (float(mid_x + column) + 0.5f) / 5;
            made.unit.y = (float(mid_y + row) + 0.5f) / 5;
        }
}

// An object of the quest's stood at the spot `world` came to on `level` (its own preset may not be in the map's rooms up).
int stand_object(const Level& level, int object_id, float x, float y) {
    Npc object;
    object.root = "objects";
    object.object_id = object_id;
    object.x = x;
    object.y = y;
    const_cast<Level&>(level).npcs.push_back(std::move(object));   // GameData owns its levels mutable
    return int(level.npcs.size()) - 1;
}

int count_super(const World& world, int superunique) { return int(std::ranges::count(world.fight.monsters, superunique, &Monster::super)); }
}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto fresh = new_character(data, d2d::d2s::kSorceress, "Again", false, true, rng);
    character.character_class = d2d::d2s::kSorceress;
    character.name = "Again";
    character.header = std::move(fresh.header);
    character.stats = fresh.stats;
    character.items = std::move(fresh.items);
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    constexpr std::uint32_t kAgain = 10 * kTickMs;
    std::uint32_t now = 100000;

    {
        using Rite = d2d::rules::RiteQuest;
        const auto* summit = data.level(Rite::kSummit);
        world->arrive(summit, float(summit->ds1.width()) / 2, float(summit->ds1.height()) / 2, "a test");   // its objects are laid as it's come to
        std::array<int, 3> statues{};
        for (std::size_t which = 0; which < 3; ++which)
            statues[which] = int(std::ranges::find(summit->npcs, Rite::kStatues[which], &Npc::object_id) - summit->npcs.begin());
        if (std::ranges::max(statues) >= int(summit->npcs.size())) { std::puts("FAIL: no statues"); return 1; }
        const auto standing = [&] {
            int out = 0;
            for (const int super : Rite::kSuperuniques) out += count_super(*world, super);
            return out;
        };
        const auto woken = [&] {
            return std::ranges::count_if(statues, [&](int statue) {
                const auto state = world->doors.find({ summit, statue });
                return state != world->doors.end() && state->second.mode == 4;
            });
        };
        world->fight.monsters.clear();
        for (const int statue : statues) fill(data, *world, summit->npcs[std::size_t(statue)].x, summit->npcs[std::size_t(statue)].y, 18);   // radius 5: rings to 15
        world->statues_at.fill(now);
        for (int ask = 0; ask < 3; ++ask, now += kAgain) world->rite_update(now);
        check(standing() == 0 && woken() == 0 && world->rite.made == 0, "the Ancients crowded out three times: none, no statue woken");
        world->fight.monsters.clear();
        world->rite_update(now - 1);
        check(standing() == 0, "not before the 10 frames are up");
        // Room by one statue alone: who fits comes, and the rest once it's clear.
        const auto& first = summit->npcs[std::size_t(statues[0])];
        for (const int statue : statues) fill(data, *world, summit->npcs[std::size_t(statue)].x, summit->npcs[std::size_t(statue)].y, 18);
        std::erase_if(world->fight.monsters, [&](const Monster& monster) { return std::abs(float(monster.unit.x) - first.x) < 1.1f && std::abs(float(monster.unit.y) - first.y) < 1.1f; });
        world->rite_update(now);
        const int some = standing();
        check(some > 0 && some < 3 && woken() == some && world->rite.made == some, "room by one statue: not all, and only theirs woken");
        std::erase_if(world->fight.monsters, [](const Monster& monster) { return monster.super < 0; });
        now += kAgain;
        world->rite_update(now);
        check(standing() == 3 && woken() == 3 && world->rite.made == 3, "all free: all three, once each");
        now += kAgain;
        world->rite_update(now);
        check(standing() == 3 && world->statues_at == std::array<std::uint32_t, 3>{}, "no more after that");
        // Each statue has its own event 7: one whose Ancient came and fell isn't asked again with those still waiting.
        world->rite.made = world->rite.alive = 0;
        world->rite.statue_mode = {};
        world->doors.clear();
        world->fight.monsters.clear();
        for (const int statue : { statues[1], statues[2] }) fill(data, *world, summit->npcs[std::size_t(statue)].x, summit->npcs[std::size_t(statue)].y, 18);
        std::erase_if(world->fight.monsters, [&](const Monster& monster) { return std::abs(float(monster.unit.x) - first.x) < 1.1f && std::abs(float(monster.unit.y) - first.y) < 1.1f; });
        world->statues_at.fill(now += kAgain);
        world->rite_update(now);
        check(count_super(*world, Rite::kSuperuniques[0]) == 1 && world->rite.made < 3, "the first statue's Ancient made, not all");
        world->fight.monsters.clear();                         // he falls, and his statue comes back
        world->rite.statue_mode[0] = 2;
        world->doors[{ summit, statues[0] }] = { 2, now };
        const int others = 3 - world->rite.made;
        now += kAgain;
        world->rite_update(now);
        check(count_super(*world, Rite::kSuperuniques[0]) == 0 && standing() == others && world->rite.made == 3, "the others come, he doesn't come twice");
    }
    {
        const auto* sanctuary = data.level(d2d::rules::level_ids::kChaosSanctuary);
        const auto [mid_x, mid_y] = sanctuary->nearest_free(float(sanctuary->ds1.width()) / 2, float(sanctuary->ds1.height()) / 2);
        world->arrive(sanctuary, mid_x, mid_y, "a test");
        world->fight.monsters.clear();
        fill(data, *world, mid_x, mid_y, 45);                  // the whole room: De Seis has AutoPos
        world->seal_bosses = { { 0x25, int(mid_x * 5), int(mid_y * 5), now } };
        world->act4_update(now);
        check(count_super(*world, 0x25) == 0 && world->seal_bosses.size() == 1 && world->seal_bosses[0].at == now + kAgain, "a seal's boss crowded out: due again 10 frames on");
        world->fight.monsters.clear();
        now += kAgain;
        world->act4_update(now);
        check(count_super(*world, 0x25) == 1 && world->seal_bosses.empty(), "its room clear: he comes");
    }
    {
        const auto* halls = data.level(d2d::rules::level_ids::kHallsOfVaught);
        const auto [throne_x, throne_y] = halls->nearest_free(float(halls->ds1.width()) / 2, float(halls->ds1.height()) / 2);
        constexpr int kBoss = d2d::rules::PrisonQuest::kNihlathakBoss;
        world->prison.town_left = true;
        world->nihlathak_made = true;                          // not as the level is come to
        world->arrive(halls, throne_x, throne_y, "a test");
        world->nihlathak_made = false;
        const int throne = stand_object(*halls, d2d::rules::PrisonQuest::kNihlathakMarker, throne_x, throne_y);
        check(std::ranges::find(halls->npcs, d2d::rules::PrisonQuest::kNihlathakMarker, &Npc::object_id) - halls->npcs.begin() == throne, "one marker");
        world->fight.monsters.clear();
        fill(data, *world, throne_x, throne_y, 45);
        world->prison_update(now);
        check(count_super(*world, kBoss) == 0 && !world->nihlathak_made, "Nihlathak crowded out");
        world->fight.monsters.clear();
        world->prison_update(now += kTickMs);
        check(count_super(*world, kBoss) == 0, "nothing asks again while his room stays up");
        const std::array freed{ std::pair{ halls, std::size_t(room_of(*halls, throne_x, throne_y)) } };
        world->quest_rooms_gone(freed);
        world->prison_update(now += kTickMs);
        check(count_super(*world, kBoss) == 1 && world->nihlathak_made, "his room freed and up again: he comes");
    }
    {
        const auto* jungle = data.level(d2d::rules::BladeQuest::kFlayerJungle);
        // The altar is laid as its room comes up: walk the level for it.
        const auto find_altar = [&] { return std::ranges::find(jungle->npcs, d2d::rules::operate_fn::kGidbinnAltar, &Npc::operate_fn); };
        world->arrive(jungle, float(jungle->ds1.width()) / 2, float(jungle->ds1.height()) / 2, "a test");
        for (const auto& room : jungle->rooms)
            if (find_altar() == jungle->npcs.end())
                world->fight.rooms_up(*jungle, float(room.x) + float(room.width) / 2, float(room.y) + float(room.height) / 2, true);
        if (find_altar() == jungle->npcs.end()) { std::puts("FAIL: no altar"); return 1; }
        const float altar_x = find_altar()->x, altar_y = find_altar()->y;
        world->gidbinn_level = jungle;
        world->arrive(jungle, altar_x, altar_y, "a test");
        world->fight.rooms_up(*jungle, altar_x, altar_y, true);
        world->gidbinn_altar = int(find_altar() - jungle->npcs.begin());
        check(find_altar() != jungle->npcs.end(), "the altar laid");
        world->fight.monsters.clear();
        fill(data, *world, altar_x, altar_y, 45);
        world->blade.used = true;
        world->gidbinn_due = true;
        world->act3_update(now += kTickMs);
        check(!world->blade.spawned && !world->gidbinn_due, "the Gidbinn's guardians crowded out");
        world->fight.monsters.clear();
        world->act3_update(now += kTickMs);
        check(!world->blade.spawned, "nothing asks again while the altar's room stays up");
        const auto room = std::size_t(room_of(*jungle, altar_x, altar_y));
        world->quest_rooms_gone(std::array{ std::pair{ jungle, room + 1 } });
        world->act3_update(now += kTickMs);
        check(!world->blade.spawned, "nor as another room goes");
        world->quest_rooms_gone(std::array{ std::pair{ jungle, room } });
        world->act3_update(now += kTickMs);
        check(world->blade.spawned && !world->fight.monsters.empty() && world->blade.guardian == world->fight.monsters[0].id, "the altar's room freed and up again: they come");
    }
    return failed ? 1 : 0;
} catch (const std::exception& error) {
    std::printf("test_boss_again: %s\n", error.what());
    return 1;
}
