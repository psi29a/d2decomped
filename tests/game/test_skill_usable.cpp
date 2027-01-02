// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// FUN_005fd470, a skill usable gate across ZakarumPriest (0xb8 MonTeleport),
// SandLeaper (srvdofunc 77/78 Leap), ClawViper (srvdofunc 67 Charge),
// DesertTurret (0xcb), and FallenShaman/FetishShaman (TgtPlaceCheck).
// Game-world checks need the data and SKIP without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <ds1.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <npc.hpp>
#include <rules.hpp>
#include <think_scratch.hpp>
#include <thinks.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <sstream>
#include <string>
#include <vector>

using namespace d2d::game;

namespace {

constexpr const char* kOracleCases[] = {
#include <skill_usable_cases.inc>
};

bool expect_skill_usable(const std::string& kind, int alive, int has_target, int in_room, int in_town, int dest_blk, int line_blk) {
    const bool is_leap = kind == "leap77" || kind == "leap78";
    const bool needs_spot = is_leap || kind == "mon_teleport";
    if (is_leap && (!alive || !has_target)) return false;
    if (!in_room || in_town) return false;
    if (needs_spot && dest_blk) return false;
    return !line_blk;
}

void check_oracle_cases() {
    auto away = [](int, bool) { return false; };
    for (const char* line : kOracleCases) {
        std::istringstream stream{ line };
        std::string kind;
        int alive = 0, has_target = 0, in_room = 0, in_town = 0, dest_blk = 0, line_blk = 0;
        int self_x = 0, self_y = 0, target_x = 0, target_y = 0, want = 0;
        const bool parsed = bool(stream >> kind >> alive >> has_target >> in_room >> in_town >> dest_blk >> line_blk
                                 >> self_x >> self_y >> target_x >> target_y >> want);
        assert(parsed);

        const bool usable = expect_skill_usable(kind, alive, has_target, in_room, in_town, dest_blk, line_blk);
        assert(int(usable) == want);

        d2d::rules::ThinkIn think{};
        ThinkScratch scratch;
        scratch.point(think);
        think.frame = 1000;
        think.self_x = self_x;
        think.self_y = self_y;
        think.target_x = target_x;
        think.target_y = target_y;
        think.skill = { true, false, true };
        think.usable = usable;

        std::array<int, 8> aip{};
        std::array<bool, 8> rays{};
        d2d::rules::Rng roll(1);

        if (kind == "mon_teleport") {
            aip = { 0, 0, 0, 0, 20, 0, 0, 0 };
            think.aip = aip;
            think.got_hit = true;
            think.life_pct = 10;
            const auto out = d2d::rules::mon_think("ZakarumPriest", think, roll, away);
            assert((out.act == d2d::rules::MonAct::skill && out.n == 2) == (want == 1));
        } else if (kind == "leap77" || kind == "leap78") {
            aip = { 100, 0, 0, 0, 0, 0, 0, 0 };
            think.aip = aip;
            think.dist = 3;
            const auto out = d2d::rules::mon_think("SandLeaper", think, roll, away);
            assert((out.act == d2d::rules::MonAct::skill && out.n == 0) == (want == 1));
        } else if (kind == "charge") {
            aip = { 100, 50, 0, 0, 10, 0, 0, 0 };
            think.aip = aip;
            think.dist = 10;
            const auto out = d2d::rules::mon_think("ClawViper", think, roll, away);
            assert((out.act == d2d::rules::MonAct::skill && out.n == 0) == (want == 1));
        } else {
            assert(kind == "turret");
            aip = { 10, 5, 20, 40, 2, 0, 0, 0 };
            rays.fill(usable);
            think.aip = aip;
            *think.state = 1;
            think.dist = 12;
            think.ray_clear = rays;
            const auto out = d2d::rules::mon_think("DesertTurret", think, roll, away);
            assert((out.act == d2d::rules::MonAct::skill && out.n == 0) == (want == 1));
        }
    }
}

Level make_open_level(int id = d2d::rules::level_ids::kBloodMoor) {
    Level here;
    here.id = id;
    here.ds1 = d2d::ds1::Map(16, 16, 1, 1);                       // 80x80 tiles -> rooms over subtiles [0..74]
    here.walk.assign(80 * 80, 0);
    return here;
}

float sub_centre(int subtile) { return (float(subtile) + 0.5f) / 5.f; }

template <class Setup>
Monster run_probe(const GameData& data, const Level& lvl, int monster_id, int self_x, int target_x, int target_y, const UnitState* blocker,
                  Setup&& setup) {
    Crowd crowd;
    if (blocker) crowd.units.push_back(blocker);
    std::vector<Missile> shots;
    std::array<Foe, 1> player{};
    player[0].x = sub_centre(target_x);
    player[0].y = sub_centre(target_y);
    d2d::rules::Rng rng(7);
    d2d::rules::Rng spawn{ 0x5eed };
    std::vector<Monster> pack{ make_monster(data, monster_id, sub_centre(self_x), sub_centre(target_y), spawn, 0) };
    pack[0].aware = true;
    setup(pack[0]);
    monster_update(data, lvl, pack[0], player, rng, 40000, 0.04f, crowd, shots, pack);
    return pack[0];
}

}  // namespace

int main() try {
    // Rules: Shaman's Resurrect only when usable, plus all 227 Game.exe FUN_005fd470 oracle rows.
    {
        d2d::rules::ThinkIn shaman;
        ThinkScratch scratch;
        scratch.point(shaman);
        std::array<int, 8> aip{ 100, 0, 0, 0, 0, 0, 0, 0 };
        shaman.aip = aip;
        shaman.corpse = true;
        shaman.skill = { true, true, false };
        bool rally = false;
        shaman.rally = &rally;
        d2d::rules::Rng roll(7);
        auto away = [](int, bool) { return false; };
        assert(d2d::rules::mon_think("FallenShaman", shaman, roll, away).act == d2d::rules::MonAct::skill);
        shaman.usable = false;
        assert(d2d::rules::mon_think("FallenShaman", shaman, roll, away).act != d2d::rules::MonAct::skill);
    }
    check_oracle_cases();

    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's MonStats: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }

    // 1. ClawViper Charge (srvdofunc 67): clear line, wall 0xc01, out-of-rooms, and town.
    const auto viper = data->monsters.by_id.find("clawviper1");
    assert(viper != data->monsters.by_id.end());
    auto& viper_body = const_cast<d2d::rules::MonType&>(data->monsters.types[viper->second]);
    viper_body.diff[0].aip[0] = 100;
    viper_body.diff[0].aip[1] = 60;
    const auto viper_charges = [&](const Level& lvl, int self_x, int target_x) {
        return run_probe(*data, lvl, int(viper->second), self_x, target_x, 40, nullptr, [](Monster&) {}).charging >= 0;
    };
    {
        Level here = make_open_level();
        assert(viper_charges(here, 15, 30));
        for (int at_y = 0; at_y < 80; ++at_y) here.walk[std::size_t(at_y) * 80 + 22] = 0x0400;
        assert(!viper_charges(here, 15, 30));
        assert(!viper_charges(make_open_level(), 65, 76));        // target outside ds1 rooms (>= 75)
        assert(!viper_charges(make_open_level(d2d::rules::level_ids::kRogueEncampment), 15, 30));
        // Caster walked into a linked neighbouring level while still owned by `here`.
        Level base = make_open_level();
        Level next = make_open_level(d2d::rules::level_ids::kColdPlains);
        next.world_x = 16;
        base.nearby.push_back({ &next, 16, 0 });
        assert(viper_charges(base, 95, 110));
        next.id = d2d::rules::level_ids::kRogueEncampment;
        assert(!viper_charges(base, 95, 110));
    }

    // 2. ZakarumPriest MonTeleport (skill 0xb8): clear, melee/hit shifts, 0x3c01 spot, crowd, 0xc01 wall, out-of-rooms, town.
    const auto priest_row = data->monsters.by_id.find("cantor1");
    assert(priest_row != data->monsters.by_id.end());
    auto& priest_body = const_cast<d2d::rules::MonType&>(data->monsters.types[priest_row->second]);
    priest_body.diff[0].aip = { 0, 0, 0, 0, 20, 0, 0, 0 };
    const auto priest_teleports = [&](const Level& lvl, int self_x, int target_x, bool hit_only, const UnitState* blocker) {
        return run_probe(*data, lvl, int(priest_row->second), self_x, target_x, 30, blocker, [&](Monster& mon) {
            mon.hit_points = std::max(mon.stats.hit_points / 10, 1);
            if (hit_only) mon.left_mode = "GH";
        }).skill >= 0;
    };
    {
        Level here = make_open_level();
        // Melee: self=30, target=31 -> dest=31 + 4*(31 - 30) = 35
        assert(priest_teleports(here, 30, 31, false, nullptr));
        // Got-hit out of melee (shift=0): self=30, target=37 -> dest=44
        assert(priest_teleports(here, 30, 37, true, nullptr));
        // Crowd blocking exact landing (35, 30)
        UnitState blocker{ .x = Fine::centre(35), .y = Fine::centre(30), .shape = UnitShape::monster(1, false, false, false) };
        assert(!priest_teleports(here, 30, 31, false, &blocker));
        // Dest wall (0x3c01) at (35, 30)
        Level dest_wall = make_open_level();
        dest_wall.walk[30 * 80 + 35] = 0x0400;
        assert(!priest_teleports(dest_wall, 30, 31, false, nullptr));
        // Sight line wall (0xc01) at (33, 30) between 30 and 35
        Level line_wall = make_open_level();
        line_wall.walk[30 * 80 + 33] = 0x0400;
        assert(!priest_teleports(line_wall, 30, 31, false, nullptr));
        // Dest out of rooms: self=64, target=67 -> dest=79 >= 75
        assert(!priest_teleports(here, 64, 67, false, nullptr));
        // Town
        assert(!priest_teleports(make_open_level(d2d::rules::level_ids::kRogueEncampment), 30, 31, false, nullptr));
    }

    // 3. SandLeaper Leap (srvdofunc 77/78): exact 2*target - self check (no free_spot_near shift).
    const auto leaper_row = data->monsters.by_id.find("sandleaper1");
    assert(leaper_row != data->monsters.by_id.end());
    auto& leaper_body = const_cast<d2d::rules::MonType&>(data->monsters.types[leaper_row->second]);
    leaper_body.diff[0].aip = { 100, 0, 0, 0, 0, 0, 0, 0 };
    const auto leaper_leaps = [&](const Level& lvl, int self_x, int target_x) {
        return run_probe(*data, lvl, int(leaper_row->second), self_x, target_x, 30, nullptr, [](Monster&) {}).skill >= 0;
    };
    {
        Level here = make_open_level();
        assert(leaper_leaps(here, 30, 32));                        // exact landing (34, 30) open
        // Block exact (34, 30) only; open neighbors exist at distance 2 (which free_spot_near previously took).
        Level exact_blocked = make_open_level();
        exact_blocked.walk[30 * 80 + 34] = 0x0400;
        assert(!leaper_leaps(exact_blocked, 30, 32));
        // Block 0xc01 line at (31, 30) between 30 and exact dest 36 (30 -> target 33 -> dest 36), leaving 36 clear.
        Level leap_line_wall = make_open_level();
        leap_line_wall.walk[30 * 80 + 31] = 0x0400;
        assert(!leaper_leaps(leap_line_wall, 30, 33));
        assert(!leaper_leaps(here, 68, 72));                       // dest=76 outside rooms
        assert(!leaper_leaps(make_open_level(d2d::rules::level_ids::kRogueEncampment), 30, 32));
    }

    // 4. DesertTurret (skill 0xcb): near-room, non-town, and 0x805 line checks.
    const auto turret_row = data->monsters.by_id.find("turret1");
    assert(turret_row != data->monsters.by_id.end());
    auto& turret_body = const_cast<d2d::rules::MonType&>(data->monsters.types[turret_row->second]);
    turret_body.diff[0].aip = { 10, 5, 20, 40, 2, 0, 0, 0 };
    const auto turret_fires = [&](const Level& lvl, int self_x, int target_x) {
        return run_probe(*data, lvl, int(turret_row->second), self_x, target_x, 30, nullptr, [](Monster& mon) {
            mon.ai_state = 1;
            mon.ai_state3 = 7;                                     // step 7 is east (+1, 0) toward target
        }).skill >= 0;
    };
    {
        Level here = make_open_level();
        assert(turret_fires(here, 30, 40));
        Level wall805 = make_open_level();
        wall805.walk[30 * 80 + 35] = 0x0004;                       // 0x805 sight block between 30 and 40
        assert(!turret_fires(wall805, 30, 40));
        assert(!turret_fires(here, 70, 78));                       // target outside ds1 rooms
        assert(!turret_fires(make_open_level(d2d::rules::level_ids::kRogueEncampment), 30, 40));
        // Ray endpoint out of rooms (68 + 10 = 78 >= 75) while target (72) is inside rooms.
        turret_body.diff[0].aip[4] = 10;
        assert(turret_fires(here, 58, 72));                        // 58 + 10 = 68 < 75 and target 72 < 75
        assert(!turret_fires(here, 68, 72));                       // ray 68 + 10 = 78 >= 75, target 72 < 75
        turret_body.diff[0].aip[4] = 2;
    }

    // 5. FetishShaman TgtPlaceCheck corpse raise unchanged.
    const auto shaman_row = data->monsters.by_id.find("fetishshaman1");
    const auto fetish_row = data->monsters.by_id.find("fetish1");
    assert(shaman_row != data->monsters.by_id.end() && fetish_row != data->monsters.by_id.end());
    auto& shaman_body = const_cast<d2d::rules::MonType&>(data->monsters.types[shaman_row->second]);
    shaman_body.diff[0].aip = { 100, 1, 100, 0, 20, 0, 0, 0 };
    Level moor = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(moor.walk, std::uint16_t(0));
    const float room_x = float(moor.rooms[0].x) + 2.1f, room_y = float(moor.rooms[0].y) + 2.1f;
    std::array<Foe, 1> far_player{};
    far_player[0].x = room_x + 6.f;
    far_player[0].y = room_y;
    const auto raises = [&](bool with_corpse) {
        const Crowd empty_crowd;
        std::vector<Missile> shots;
        d2d::rules::Rng rng(7);
        d2d::rules::Rng spawn{ 0x5eed };
        std::vector<Monster> pack{ make_monster(*data, int(shaman_row->second), room_x, room_y, spawn, 0) };
        if (with_corpse) {
            pack.push_back(make_monster(*data, int(fetish_row->second), room_x, room_y + 1.f, spawn, 0));
            pack.back().hit_points = 0;
            pack.back().mode = "DD";
        }
        pack[0].aware = true;
        monster_update(*data, moor, pack[0], far_player, rng, 40000, 0.04f, empty_crowd, shots, pack);
        return pack[0].mode != "NU";
    };
    assert(!raises(false) && raises(true));
    std::puts("OK: FUN_005fd470 usable gates verified for ZakarumPriest, SandLeaper, ClawViper, DesertTurret, and FetishShaman");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_usable: %s\n", error.what());
    return 1;
}
