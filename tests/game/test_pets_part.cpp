// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Pets land on their owner's own subtile, all of them (FUN_005754b0 -> FUN_00574cc0: no free spot looked for), and then
// part: a unit's own stamp is off the grid while it paths and steps, and that clears the bit under it whoever set it
// (FUN_0064ec10), so those sharing its spot don't hold it (test_crowd_lift.cpp). Skeletons, a golem and a mercenary by
// a portal, a waypoint or stairs (World::arrive), and alone on a screen of one's own (World::go_alone). In a town too
// they stand apart. Needs the game data; SKIPs without it.
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <set>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    bool good = true;
    for (const bool alone : { false, true })
        for (const int level_id : { int(d2d::rules::level_ids::kColdPlains), int(d2d::rules::level_ids::kRogueEncampment), 9 /* the Cave, by its stairs */ }) {
            d2d::rules::Rng rng{ 7 };
            Character character;
            auto made = new_character(data, d2d::d2s::kNecromancer, "Owner", false, true, rng);
            character.character_class = d2d::d2s::kNecromancer;
            character.name = "Owner";
            character.header = std::move(made.header);
            character.stats = made.stats;
            character.items = std::move(made.items);
            character.panel = panel_stats(data, character.header, character.items, character.stats);
            auto world = std::make_unique<World>(&data, -1, -1);
            world->enter(character);
            auto& owner = world->lead();
            const auto* moor = data.level(d2d::rules::level_ids::kBloodMoor);
            world->arrive(moor, float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2, "a test");
            const auto& raise = *data.skills.get(data.skills.by_name.at("Raise Skeleton"));
            const auto& golem = *data.skills.get(data.skills.by_name.at("Clay Golem"));
            world->fight.skill_level = [&](int id) { return id == raise.id ? 20 : id == golem.id ? 1 : 0; };
            world->fight.skill_base = world->fight.skill_level;
            std::uint32_t now = 100000;
            const auto env = world->fight.calc_env();
            for (int count = 0; count < 6; ++count) world->fight.summon_one(raise, data.monsters.row(raise.summon), 20, env, owner.player.x + 1, owner.player.y, now);
            world->fight.summon_one(golem, data.monsters.row(golem.summon), 1, env, owner.player.x, owner.player.y + 1, now);
            const auto hireling = std::ranges::find(data.mercs, "act2hire", [](const auto& row) { return row.second.npc.id; });
            if (hireling == data.mercs.end()) { std::puts("FAIL: no Act 2 hireling"); return 1; }
            owner.character.header.merc_type = std::uint16_t(hireling->first);
            owner.character.header.merc_seed = 7;
            owner.character.header.merc_dead = false;
            world->spawn_merc();
            const auto followers = [&] {
                std::vector<const Monster*> out;
                for (const auto& pet : owner.pets) out.push_back(&pet.monster);
                if (owner.merc) out.push_back(&*owner.merc);
                return out;
            };
            const auto spots = [&] {
                std::set<std::pair<int, int>> out;
                for (const auto* follower : followers()) out.emplace(follower->unit.x.subtile(), follower->unit.y.subtile());
                return out.size();
            };
            const auto run = [&](int ticks) {
                for (int tick = 0; tick < ticks; ++tick, now += kTickMs) { world->fight.monsters.clear(); world->tick({}, now + kTickMs, now); }
            };
            {   // A crowd in hand follows the list: one summoned since is in the way, one gone isn't (Fight::crowd_pets).
                Crowd crowd;
                world->fight.crowd_pets(crowd);
                const auto stands = [&](const UnitState& unit) { return crowd.at(unit.x, unit.y, unit.shape, nullptr); };
                owner.pets.shrink_to_fit();
                auto late = owner.pets.back();
                late.monster.unit.x += 2;
                const auto unit = late.monster.unit;
                const bool before = stands(unit);
                owner.pets.push_back(std::move(late));
                const bool with_it = stands(unit);
                owner.pets.pop_back();
                if (before || !with_it || stands(unit)) { std::puts("FAIL: the crowd doesn't follow the pets' list"); return 1; }
            }
            run(25);
            world->split_levels = alone;
            const auto* into = data.level(level_id);
            const float start_x = into->start.first >= 0 ? into->start.first : float(into->ds1.width()) / 2, start_y = into->start.first >= 0 ? into->start.second : float(into->ds1.height()) / 2;
            world->arrive(into, start_x, start_y, "a test");
            const std::size_t count = followers().size(), landed = spots();
            int parted = 0;                                      // frames till no two share a spot
            while (parted < 100 && spots() != count) { run(1); ++parted; }
            // The owner walks off, one way then on, and stands: everyone comes along.
            const auto* ground = world->level_of(owner);
            const float from_x = owner.player.x, from_y = owner.player.y;
            for (const auto& [off_x, off_y] : { std::pair{ 6.f, 0.f }, std::pair{ 6.f, 5.f } }) {
                const auto [to_x, to_y] = ground->nearest_free(from_x + off_x, from_y + off_y);
                world->fight.monsters.clear();
                world->tick(std::vector<Order>{ { owner.id, cmd::Move{ to_x, to_y, true } } }, now + kTickMs, now);
                now += kTickMs;
                run(75);
            }
            const auto stragglers = [&] {
                return std::ranges::count_if(followers(), [&](const Monster* follower) { return std::hypot(float(follower->unit.x) - float(owner.player.x), float(follower->unit.y) - float(owner.player.y)) > 5.f; });
            };
            int caught_up = 0;                                   // frames till all are within 5 cells of it
            while (caught_up < 500 && stragglers()) { run(1); ++caught_up; }
            const std::size_t after = spots();
            std::printf("level %3d %s: %zu followers land on %zu spot(s), apart after %d frames; the owner walks %.1f cells, all with it %d frames on, on %zu spots\n",
                        level_id, alone ? "go_alone" : "arrive  ", count, landed, parted,
                        std::hypot(double(owner.player.x) - double(from_x), double(owner.player.y) - double(from_y)), caught_up, after);
            if (count != 8 || landed != 1 || parted == 100 || caught_up == 500 || after != count) good = false;
        }
    if (!good) { std::puts("FAIL: followers held on a shared spot"); return 1; }
    std::puts("OK: followers landing on one spot part (FUN_00574cc0, FUN_0064ec10)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_pets_part: %s\n", error.what());
    return 1;
}
