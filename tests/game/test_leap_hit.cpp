// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A leaping monster hits once, at its Leap's first event row (FUN_005d9d50 -> FUN_005d9c80); the later event rows
// of seq_leaperleap only fly it (do 77). tools/emu/monsk_bar_skills.py runs FUN_005d9c80. The real monster_update
// on made-up rows.

#include <ai.hpp>
#include <ai/units.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <vector>

using namespace d2d::game;

int main() try {
    GameData data;
    data.monsters.types.resize(0x4f);
    auto& type = data.monsters.types[0x4e];
    type.id = "sandleaper1"; type.base = 0x4e; type.run = 40; type.melee_rng = 1;
    type.skill[0] = "Leap"; type.sk_mode[0] = "seq_leaperleap"; type.sk_lvl[0] = 1;
    data.mon_npc.resize(0x4f);
    constexpr int kLeap = 142;
    data.skills.rows.resize(std::size_t(kLeap) + 1);
    auto& skill = data.skills.rows[std::size_t(kLeap)];
    skill.id = kLeap;
    skill.srvstfunc = d2d::rules::ServerStartFunction::kLeap;
    skill.srvdofunc = d2d::rules::ServerDoFunction::kLeap;
    data.skills.by_name["Leap"] = kLeap;
    auto& rows = data.mon_seqs["seq_leaperleap"];
    for (int row = 0; row < 20; ++row) rows.push_back({ "A1", row, row == 1 || row == 9 || row == 11 ? 1 : row == 7 ? 2 : 0 });
    Monster leaper;
    leaper.npc.root = "monsters"; leaper.npc.code = "SL"; leaper.npc.base_w = "HTH";
    std::string key = "monsters/SL/A1/HTH";
    for (const auto& component : leaper.npc.comp) key += "/" + component;
    data.npc_timings.emplace(key, GameData::AnimTiming{ .name = "SLA1HTH", .speed = 256, .frames = 20, .action = 5 });
    leaper.type = 0x4e;
    leaper.hit_points = leaper.stats.hit_points = 100;
    leaper.stats.level = 50; leaper.stats.to_hit = 100000; leaper.stats.a1_min = leaper.stats.a1_max = 3;
    constexpr std::uint32_t start = 4000, tick_ms = 40;
    Level level;
    const Crowd crowd;
    d2d::rules::Rng rng{ 7 };
    std::vector<Missile> missiles;
    set_mode(data, leaper, "A1", start);
    leaper.skill = kLeap;
    leaper.unit.x = leaper.leap_from_x = 10.1f; leaper.unit.y = leaper.leap_from_y = 10.1f;
    leaper.leap_to_x = 10.3f; leaper.leap_to_y = 10.1f;
    leaper.leap_pace = leap_cells_per_frame(40);
    leaper.leaping = true;
    leaper.leap_takeoff = start + 1 * tick_ms;
    leaper.leap_until = start + 9 * tick_ms;
    leaper.mode_until = start + 20 * tick_ms;
    leaper.next_act = start + 1000 * tick_ms;
    std::vector<Foe> foes(1);
    foes.front().x = 10.5f; foes.front().y = 10.1f; foes.front().alive = true;
    int hits = 0, strikes_at = -1;
    for (std::uint32_t tick = 0; tick <= 19; ++tick) {
        monster_update(data, level, leaper, foes, rng, start + tick * tick_ms, 0.04f, crowd, missiles);
        if (foes.front().hits > hits && strikes_at < 0) strikes_at = int(tick);
        hits = foes.front().hits;
    }
    std::printf("Leap: %d hit(s), the first on tick %d\n", hits, strikes_at);
    assert(hits == 1 && strikes_at >= 1 && strikes_at < 9);
    std::puts("OK: a leaper hits once, at its first event row");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_leap_hit: %s\n", error.what());
    return 1;
}
