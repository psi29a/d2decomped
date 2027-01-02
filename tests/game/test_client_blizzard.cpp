// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Client do 13 (FUN_004d3f10 -> FUN_004ce320): Blizzard's centre picks a row from CltSubMissile1..2 each
// frame and, on an age calc2 divides, drops a client shard (r - 1) - rand(2(r - 1)) subtiles off on each
// axis, on its client seed (rules::client_shard_drop), against stock 1.14d's own run by
// tools/emu/client_blizzard.py (client_blizzard_cases.inc). With a file argument (its `gen` cases) it
// prints each line as the oracle's `game` does, to diff. Then, with the game data, Blizzard through the
// real Fight: the four shard rows (blizzard1..4) loaded and dropped, each falling 24 frames to the ground
// (FUN_004ce420, stepped by FUN_00480810), -5..6 off the centre; the server's own shards (blizzard1, not
// ClientSend) in no view.

#include <ai/units.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <missiles.hpp>
#include <motion.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

struct Case {
    std::uint32_t seed_low, seed_high;
    int sub1, sub2, cell_x, cell_y, age, every, radius, made, row, x, y;
    std::uint32_t low_after, high_after;
};

d2d::rules::ShardDrop drop_of(std::uint32_t seed_low, std::uint32_t seed_high, int sub1, int sub2, int cell_x, int cell_y, int age, int every, int radius,
                              d2d::rules::Rng& seed) {
    seed = d2d::rules::Rng{ seed_low };
    seed.high = seed_high;
    return d2d::rules::client_shard_drop(seed, sub1, sub2, cell_x, cell_y, age, every, radius);
}

void oracle_cases() {
    const Case cases[] = {
#include "../client_blizzard_cases.inc"
    };
    for (const auto& row : cases) {
        d2d::rules::Rng seed;
        const auto drop = drop_of(row.seed_low, row.seed_high, row.sub1, row.sub2, row.cell_x, row.cell_y, row.age, row.every, row.radius, seed);
        const bool same = drop.spot.has_value() == (row.made != 0) && seed.low == row.low_after && seed.high == row.high_after
                          && (!drop.spot || (drop.row == row.row && drop.spot->x == row.x && drop.spot->y == row.y));
        if (!same) std::fprintf(stderr, "FAIL: seed {%u, %u} subs %d..%d cell %d,%d age %d every %d radius %d\n", row.seed_low, row.seed_high, row.sub1, row.sub2, row.cell_x, row.cell_y, row.age, row.every, row.radius);
        assert(same);
    }
    std::printf("OK: %zu client do 13 frames as game.exe's\n", sizeof(cases) / sizeof(cases[0]));
}

// Blizzard cast through the real Fight on an open Blood Moor; SKIP without the 1.14d data.
int real_fight() {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    const auto& centre_row = data->missiles.at("blizzardcenter");
    assert(centre_row.clt_do == 13 && centre_row.clt_sub_rows.size() == 4);
    for (std::size_t k = 0; k < 4; ++k) {
        const auto* shard_row = centre_row.clt_sub_rows[k];
        assert(shard_row && shard_row->name == "blizzard" + std::to_string(k + 1));
    }

    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    int at_x = -1, at_y = -1;
    for (int y = 20; y < 400 && at_x < 0; ++y)
        for (int x = 20; x < 400 && at_x < 0; ++x)
            if (std::ranges::all_of(std::array<std::pair<int, int>, 5>{ { { 0, 0 }, { 8, 0 }, { -8, 0 }, { 0, 8 }, { 0, -8 } } },
                                    [&](auto off) { return !missile_rooms(*data, open, float(x + off.first) + 0.5f, float(y + off.second) + 0.5f).empty(); }))
                at_x = x * 5 + 2, at_y = y * 5 + 2;
    assert(at_x >= 0);
    world.actor->player.x = (float(at_x) + 0.5f) / 5;
    world.actor->player.y = (float(at_y) + 0.5f) / 5;
    const Crowd crowd;
    std::uint32_t now = 1000 * kTickMs;
    const auto& skill = *data->skills.get(data->skills.by_name.at("Blizzard"));
    std::set<std::string> rows_seen;
    std::set<int> offsets;
    int client_shards = 0, server_shards = 0, impacts = 0;
    for (int cast = 0; cast < 40; ++cast) {
        world.fight.monsters.clear(); world.fight.missiles.clear(); world.fight.pending.clear();
        world.fight.missile_frame = -1;
        Fight::Caster caster;
        caster.x = world.actor->player.x; caster.y = world.actor->player.y; caster.level = 1 + cast % 20;
        caster.to_x = (float(at_x + cast % 7 - 3) + 0.5f) / 5; caster.to_y = (float(at_y + cast % 5 - 2) + 0.5f) / 5;
        world.fight.fire(skill, now, caster);
        // A cast's missile joins the flight at the end of its own frame (Fight::world), so its first run is the next one.
        std::ranges::move(world.fight.pending, std::back_inserter(world.fight.missiles));
        world.fight.pending.clear();
        for (int frame = 1; frame <= 110; ++frame) {
            now += kTickMs;
            world.fight.world(true, now, 0.04f, crowd);
            const auto centre = std::ranges::find(world.fight.missiles, &centre_row, &Missile::info);
            int seen_shards = 0;
            for (const auto& missile : world.fight.missiles) {
                if (!missile.info || !missile.info->name.starts_with("blizzard") || missile.info == &centre_row) continue;
                if (!missile.visual_only) {
                    assert(missile.unseen && missile.info->name == "blizzard1");   // the server's: SubMissile1, no client sees it
                    if (missile.born == now) ++server_shards;
                    continue;
                }
                ++seen_shards;
                if (missile.born != now) continue;
                // A shard down (its row's AlwaysExplode) breaks into one of blizzardexplode1..3 (client hit 19, 0x4cfc80).
                if (missile.info->name.starts_with("blizzardexplode")) { ++impacts; continue; }
                ++client_shards;
                rows_seen.insert(missile.info->name);
                assert(missile.dies - missile.born == 24 * kTickMs && missile.motion_z == 0 && missile.dir >= 0 && missile.dir < 64);
                // FUN_004ce420's fall, CltParam1 up and CltParam2 a frame down: on the ground as its 24 frames end.
                const int step = std::max(missile.info->clt_params[1], 1);
                assert(missile.motion.position == (std::array<std::int32_t, 3>{ 0, 0, std::max(missile.info->clt_params[0], step) }));
                assert(missile.motion.velocity == (std::array<std::int32_t, 3>{ 0, 0, -step }));
                assert(d2d::rules::motion_draw(missile.motion, 24).z == 0 && d2d::rules::motion_draw(missile.motion, 23).z == -step);
                if (centre == world.fight.missiles.end()) continue;   // its last frame's drop: the centre's gone since
                offsets.insert(int(std::floor(missile.x * 5)) - int(std::floor(centre->x * 5)));
                offsets.insert(int(std::floor(missile.y * 5)) - int(std::floor(centre->y * 5)));
            }
            const auto view = world.view();
            const auto shown = std::ranges::count_if(view.missiles, [](const View::Shot& shot) { return shot.info && shot.info->name.starts_with("blizzard") && shot.info->name != "blizzardcenter"; });
            assert(shown == seen_shards);
        }
        now += 100 * kTickMs;
    }
    std::printf("casts 40: client shards %d (rows %zu), %d impacts, server shards %d, offsets %d..%d\n", client_shards, rows_seen.size(), impacts, server_shards,
                *offsets.begin(), *offsets.rbegin());
    assert(client_shards > 0 && server_shards > 0 && rows_seen.size() == 4);
    assert(impacts == client_shards * 22 / 25);                  // drops on 0, 4 .. 96 frames passed, 24 to fall: the last 3 of 25 still do as 110 end
    assert(*offsets.begin() >= -5 && *offsets.rbegin() <= 6 && offsets.contains(6));   // radius 7: -(r - 2)..(r - 1)
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error(std::string("can't open the case file ") + argv[1]);
        long long id = 0;
        std::uint32_t seed_low = 0, seed_high = 0;
        int sub1 = 0, sub2 = 0, cell_x = 0, cell_y = 0, age = 0, every = 0, radius = 0;
        while (d2d::test::read_case(input, id, seed_low, seed_high, sub1, sub2, cell_x, cell_y, age, every, radius)) {
            d2d::rules::Rng seed;
            const auto drop = drop_of(seed_low, seed_high, sub1, sub2, cell_x, cell_y, age, every, radius, seed);
            if (drop.spot) std::printf("%lld %d %d %d %u %u\n", id, drop.row, drop.spot->x, drop.spot->y, seed.low, seed.high);
            else std::printf("%lld - - - %u %u\n", id, seed.low, seed.high);
        }
        return 0;
    }
    oracle_cases();
    // The game-data half skipped (no MPQs): the oracle cases above still passed, so the test passes.
    const int fight = real_fight();
    return fight == D2D_TEST_SKIPPED ? 0 : fight;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
