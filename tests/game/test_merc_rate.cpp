// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A merc attacks and casts at its own gear's rate (FUN_00623f50: stats 93 and 68,
// its weapon's speed in it, and 105 for a cast); its Jab's sequence rows go at
// game.exe's default AnimData record (speed 256: FUN_00620f00 for mode 14,
// tools/emu/sq_record.py), not its first row's mode's. Needs the data.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string_view>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

d2d::d2s::Item worn(const char* code, int slot) {
    d2d::d2s::Item item;
    item.code = code;
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = std::uint8_t(slot);
    item.max_durability = item.durability = 50;
    item.identified = true;
    return item;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    namespace slots = d2d::d2s::body_location;

    d2d::rules::Rng rng(7);
    auto made = new_character(*data, 0, "Archer", false, true, rng);
    Character character;
    character.character_class = 0;
    character.name = "Archer";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    auto& fight = world.fight;
    auto& actor = *world.actor;

    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor);
    Level open = *moor;
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    const Crowd crowd;
    const auto hire = [&](std::string_view id) {
        for (const auto& [row, merc] : data->mercs)
            if (merc.npc.id == id) {
                actor.character.header.merc_type = std::uint16_t(row);
                actor.character.header.merc_seed = 7;
                actor.character.header.merc_dead = false;
                world.spawn_merc();
                return actor.merc.has_value();
            }
        return false;
    };
    // Its shot (A1) at its own rate: the mode's end and the arrow's frame. `list_level`: a boss's Holy Freeze
    // list on it at that level (Hero::merc_holy_freeze), whose attackrate its stat 68 takes (FUN_00623f50 0x624202).
    const int holy_freeze = data->skills.by_name.at("Holy Freeze");
    const auto shot = [&](int ias, int wanted_rate, int list_level = 0) {
        actor.character.merc_items.clear();
        auto bow = worn("lbb", slots::kRightArm);                             // the long battle bow: speed 10
        if (ias) bow.props.push_back({ .stat = d2d::d2s::kFasterAttackRate, .value = ias });
        actor.character.merc_items.push_back(std::move(bow));
        const bool hired = hire("roguehire");
        assert(hired);
        if (list_level) actor.merc_holy_freeze = { holy_freeze, list_level, 1, 0xffffff00u };
        auto& merc = *actor.merc;
        actor.player.x = merc.unit.x = merc.unit.y = 10.5f;
        actor.player.y = 9.5f;
        fight.monsters.clear();
        d2d::rules::Rng make_rng{ 3 };
        fight.monsters.push_back(make_monster(*data, int(data->monsters.by_id.at("zombie1")), 15.5f, 10.5f, make_rng, 0));
        fight.monsters.back().stats.hit_points = fight.monsters.back().hit_points = 1000000;
        for (int frame = 0; frame < 200 && merc.mode != "A1"; ++frame) fight.merc_turn(40000 + std::uint32_t(frame) * 40, 0.04f, crowd, false);
        assert(merc.mode == "A1");
        const auto& timing = data->npc_timing(merc.npc, "A1");
        const int speed = int(timing.speed ? timing.speed : timing.cof_speed), rate = speed * wanted_rate / 100;
        assert(merc.mode_until - merc.unit.mode_ms == std::uint32_t(d2d::rules::frame_tick(int(timing.frames ? timing.frames : timing.cof_frames), 0, rate)) * 40);
        assert(merc.scheduled_action_ms && *merc.scheduled_action_ms - merc.unit.mode_ms == std::uint32_t(d2d::rules::frame_tick(timing.action, 0, rate)) * 40);
        assert(merc.unit.rate_pct == wanted_rate - 100);
        return merc.mode_until - merc.unit.mode_ms;
    };
    const int wsm = data->rules.item_base.at("lbb").speed;
    assert(wsm == 10);
    const auto plain = shot(0, 100 - wsm), fast = shot(60, 100 - wsm + 40);       // 60 IAS is 40 effective
    assert(fast < plain);
    const auto capped = shot(2000, 175);                                          // 113 effective: 175 at most
    assert(capped < fast);
    // Holy Freeze at level 5 puts -42 on stats 67..69: the shot goes 100 - 10 - 42 = 48 % (rate_pct -52), and its
    // other modes' rate (other_animrate, FUN_00623f50 0x624336) is -42.
    const auto frozen = shot(0, 100 - wsm - 42, 5);
    assert(frozen > plain && actor.merc->anim_pct == -42);
    std::puts("OK: a rogue's shot goes at 100 - its bow's speed + its effective IAS %, 175 at most; a Holy Freeze list slows it");

    // A cast (SC) goes by faster cast rate alone: rules::monster_mode_rate's, a monster unit's.
    actor.character.merc_items.clear();
    auto shield = worn("buc", slots::kLeftArm);
    shield.props.push_back({ .stat = d2d::d2s::kFasterCastRate, .value = 60 });
    actor.character.merc_items.push_back(std::move(shield));
    actor.character.header.merc_exp = 5000000;                                    // a level with its spells
    const bool mage = hire("act3hire");
    assert(mage);
    const auto fighter = fight.merc_fighter();
    assert(fighter.fcr == 60);
    auto& merc = *actor.merc;
    merc.unit.x = merc.unit.y = 10.5f;
    for (int frame = 0; frame < 400 && merc.mode != "SC"; ++frame) fight.merc_turn(80000 + std::uint32_t(frame) * 40, 0.04f, crowd, false);
    assert(merc.mode == "SC" && merc.unit.rate_pct == 40);
    std::puts("OK: an Iron Wolf's cast goes 40 % faster with 60 FCR");

    // A desert guard's Jab: each of its sequence's rows a frame at speed 256 on its SQ rate, 40 ms at 0 %.
    actor.character.merc_items.clear();
    actor.character.merc_items.push_back(worn("spr", slots::kRightArm));          // the spear: speed 0
    bool jabbed = false;
    for (std::uint32_t seed = 1; seed < 40 && !jabbed; ++seed) {
        const bool guard = hire("act2hire");
        assert(guard);
        auto& jab = *actor.merc;
        jab.unit.x = jab.unit.y = 10.5f;
        actor.player.x = 10.5f; actor.player.y = 9.5f;
        fight.monsters.clear();
        d2d::rules::Rng make_rng{ seed };
        fight.monsters.push_back(make_monster(*data, int(data->monsters.by_id.at("zombie1")), 11.3f, 10.5f, make_rng, 0));
        fight.monsters.back().stats.hit_points = fight.monsters.back().hit_points = 1000000;
        for (int frame = 0; frame < 400 && !actor.merc_seq; ++frame) fight.merc_turn(120000 + seed * 40000 + std::uint32_t(frame) * 40, 0.04f, crowd, false);
        if (!actor.merc_seq) continue;
        jabbed = true;
        const auto rows = std::uint32_t(actor.merc_seq->size());
        assert(rows > 1 && jab.mode == actor.merc_seq->front().mode);
        assert(jab.mode_until - jab.unit.mode_ms == rows * std::max<std::uint32_t>(4000u / std::uint32_t(100 + jab.unit.rate_pct), 1));
    }
    assert(jabbed);
    std::puts("OK: a desert guard's Jab goes a row a frame at speed 256 on its rate");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_merc_rate: %s\n", error.what());
    return 1;
}
