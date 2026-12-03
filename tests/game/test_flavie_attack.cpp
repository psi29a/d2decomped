// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Flavie (FUN_005e7e20) asks FUN_005ddc30 for her second target (second_target: a primary, threat 2 or more,
// before a secondary) and starts A1 through FUN_005ddf90 when that target's unit distance is below 25; a nearer
// secondary doesn't stand in for a primary out of reach. At A1's action frame her MissA1 (rogue1, FUN_005a7670 ->
// FUN_005a6d50) flies at it, hers (alignment 2), and a kill by it is no player's. Needs the game data; SKIPs
// without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <npc.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <span>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

constexpr std::uint32_t kFrameMs = 40;

Monster& monster_at(const GameData& data, std::vector<Monster>& monsters, const char* row, int id, float x, float y) {
    auto& monster = monsters.emplace_back();
    monster.type = data.monsters.row(row);
    if (monster.type < 0) throw std::invalid_argument(std::string("no MonStats row ") + row);
    monster.npc = data.mon_npc[std::size_t(monster.type)];
    monster.id = id;
    monster.stats.hit_points = monster.hit_points = 1;
    monster.mode = "NU";
    monster.unit.x = x; monster.unit.y = y;
    monster.unit.shape.size = std::uint8_t(data.monsters.types[std::size_t(monster.type)].size);
    monster.frozen_until = 0xffffffffu;
    return monster;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded || !loaded->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    auto& data = *loaded;
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    // Flavie as her room populates (FUN_006664a0's preset, MonStats 266), here in the middle of a room of the moor.
    // A spot with nothing blocking (mask 0xff) from 2 cells west of it to 8 east, two cells either side.
    const auto clear = [&](float x, float y) {
        for (int sub_x = -10; sub_x <= 40; ++sub_x)
            for (int sub_y = -10; sub_y <= 10; ++sub_y)
                if (open.blocked(x + float(sub_x) / 5, y + float(sub_y) / 5, 0xff) || room_of(open, x + float(sub_x) / 5, y + float(sub_y) / 5) < 0) return false;
        return true;
    };
    float her_x = -1, her_y = -1;
    for (int cell_y = 2; cell_y < int(open.ds1.height()) - 2 && her_x < 0; ++cell_y)
        for (int cell_x = 2; cell_x < int(open.ds1.width()) - 9 && her_x < 0; ++cell_x)
            if (clear(float(cell_x) + 0.5f, float(cell_y) + 0.5f)) { her_x = float(cell_x) + 0.5f; her_y = float(cell_y) + 0.5f; }
    if (her_x < 0) throw std::runtime_error("no clear spot on the moor");
    {
        auto& npc = open.npcs.emplace_back(data.mon_npc[data.mon_bin[std::size_t(d2d::rules::monster_ids::kFlavie)]]);
        npc.x = her_x; npc.y = her_y;
        if (npc.town_ai != TownAi::navi) throw std::runtime_error("MonStats 266 isn't Navi");
    }
    const std::size_t flavie = open.npcs.size() - 1;

    // The pick: a secondary (threat 1) 2 cells off, a primary 8 off (unit distance 25 or more, under 0x31): she
    // heeds the primary, so she stands; with the primary gone the secondary is hers.
    {
        const int secondary = data.monsters.row("fallen1");
        if (secondary < 0) throw std::invalid_argument("no MonStats row fallen1");
        const int kept_threat = data.monsters.types[std::size_t(secondary)].threat;
        data.monsters.types[std::size_t(secondary)].threat = 1;
        std::vector<Monster> monsters;
        monster_at(data, monsters, "zombie1", 1, her_x + 8, her_y);
        monster_at(data, monsters, "fallen1", 2, her_x - 2, her_y);
        const auto think = [&](std::span<const Monster> about) -> UnitState {
            auto states = npc_start(open);
            states[flavie].filed = true;
            states[flavie].wait_until = 1000;
            npc_patrol(data, open, states, { -1, -1, -1 }, 1000, 0.04f, {}, {}, false, about);
            return std::move(states[flavie]);   // the rest of the states are dropped
        };
        const auto both = think(monsters);
        std::printf("a primary out of reach, a secondary near: mode '%.*s', A1 at %d\n", int(both.mode.size()), both.mode.data(), both.shot_at);
        assert(both.mode.empty() && both.wait_until == 1000 + 50 * kFrameMs);
        const auto alone = think(std::span<const Monster>(monsters).subspan(1));
        assert(alone.mode == "A1" && alone.shot_at == 2);
        data.monsters.types[std::size_t(secondary)].threat = kept_threat;
    }

    // The arrow: in a game, a zombie by her; her rogue1 flies at it, strikes it, and its death gives no experience.
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kAmazon, "Watcher", false, true, rng);
    character.name = "Watcher";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    world->level = &open;
    world->fight.enter(&open);
    world->npc_states = npc_start(open);
    world->actor->player.x = her_x; world->actor->player.y = her_y + 6;
    auto& fight = world->fight;
    fight.monsters.clear();
    constexpr int kZombie = 9000;
    monster_at(data, fight.monsters, "zombie1", kZombie, her_x + 2, her_y);
    const auto exp_before = world->actor->character.stats.get(d2d::d2s::kExp);
    std::uint32_t now = 100000;
    bool shot = false, attacked = false, dead = false;
    for (int frame = 0; frame < 1500 && !dead; ++frame) {
        world->tick({}, now + kFrameMs, now);
        now += kFrameMs;
        attacked = attacked || world->npc_states[flavie].mode == "A1";
        shot = shot || std::ranges::any_of(fight.missiles, [](const Missile& missile) {
            return missile.info && missile.info->name == "rogue1" && missile.owner >= 0x40000000 && missile.owner_align == 2;
        });
        const auto zombie = std::ranges::find(fight.monsters, kZombie, &Monster::id);
        dead = zombie == fight.monsters.end() || !zombie->alive();
    }
    std::printf("Flavie's A1 %d, her arrow %d, the zombie dead %d, experience %lld -> %lld\n", int(attacked), int(shot), int(dead),
                static_cast<long long>(exp_before), static_cast<long long>(world->actor->character.stats.get(d2d::d2s::kExp)));
    std::fflush(stdout);
    assert(attacked && shot && dead);
    assert(world->actor->character.stats.get(d2d::d2s::kExp) == exp_before);
    std::puts("OK: Flavie heeds her primary target and shoots her MissA1 at it; its kills are nobody's (FUN_005ddc30, FUN_005a6d50)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_flavie_attack: %s\n", error.what());
    return 1;
}
