// SPDX-License-Identifier: GPL-3.0-or-later
#include "client_missiles.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "level.hpp"

#include <gamedata.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <utility>

namespace d2d::game {

namespace {

using Row = GameData::MissileInfo;

int subtile(float cells) { return int(std::floor(cells * 5)); }
float centre(int spot) { return (float(spot) + 0.5f) / 5; }

// Its client unit's seed (+0x20), taken as the client first sees it.
d2d::rules::Rng& client_seed(const Level& level, Missile& missile) {
    if (!missile.client_seeded) {
        missile.client_seed = client_unit_seed(level, room_of(level, missile.x, missile.y));
        missile.client_seeded = true;
    }
    return missile.client_seed;
}

// FUN_004cd540 for a sight standing at (x, y).
Missile standing(const ClientMissiles& client, const Missile& from, const Row& row, float x, float y) {
    Missile made = missile_from(from, row, x, y, 0, 0, client.now_ms);
    made.visual_only = true;
    return made;
}

// ... flying to the point `off` subtiles from where `from` is (flag 2).
Missile flying(const ClientMissiles& client, const Missile& from, const Row& row, int off_x, int off_y) {
    const float length = std::max(std::hypot(float(off_x), float(off_y)), 0.01f), speed = missile_speed(row, from.level);
    Missile made = missile_from(from, row, from.x, from.y, float(off_x) / length * speed, float(off_y) / length * speed, client.now_ms);
    made.visual_only = true;
    made.aim_at = offset_target(from.x, from.y, off_x, off_y);
    made.way_x = off_x; made.way_y = off_y;
    return made;
}

// It starts `frames` in: its animation there, its Range that much shorter (flag 0x200).
void start_at(Missile& made, int frames) {
    const auto skipped = std::uint32_t(std::max(frames, 0)) * 40;
    made.dies -= std::min(skipped, made.dies - made.born);
    made.born -= std::min(skipped, made.born);
}

// FUN_004ced60 (through FUN_004cef50): `row` on each `stride`th subtile within `radius` of the missile's, a row at a time,
// each on a roll below `odds` being 0 (0: no roll) on the missile's seed, and starting rand(RandStart) frames in.
void disc(const ClientMissiles& client, Missile& missile, const Row* row, int radius, int odds, int stride = 1) {
    if (!row) return;
    const int at_x = subtile(missile.x), at_y = subtile(missile.y);
    for (int off_y = -radius; off_y <= radius; off_y += stride)
        for (int off_x = -radius; off_x <= radius; off_x += stride) {
            if (off_x * off_x + off_y * off_y > radius * radius) continue;
            auto& seed = client_seed(client.level, missile);
            if (odds > 0 && seed(odds) != 0) continue;
            const int start = row->rand_start > 0 ? seed(row->rand_start) : 0;
            Missile made = standing(client, missile, *row, centre(at_x + off_x), centre(at_y + off_y));
            start_at(made, start);
            client.laid.push_back(std::move(made));
        }
}

// FUN_004cddb0: one of `rows` on each free subtile within `radius` of the missile's, a column at a time, `odds` in
// 100, burning frames - 12 + rand(25). A subtile is passed by where the line from it on to twice its offset is
// blocked (FUN_0064e260, mask 4), as game.exe tests it.
template <std::size_t Count>
void scatter(const ClientMissiles& client, Missile& missile, const std::array<const Row*, Count>& rows, int kinds, int radius, int frames, int odds) {
    if (d2d::rules::level_ids::is_town(client.level.id)) return;
    const int at_x = subtile(missile.x), at_y = subtile(missile.y);
    for (int off_x = -radius; off_x <= radius; ++off_x)
        for (int off_y = -radius; off_y <= radius; ++off_y) {
            if (off_x * off_x + off_y * off_y > radius * radius) continue;
            const auto wall = [&](int line_x, int line_y) { return client.level.blocked(centre(line_x), centre(line_y), 0x04); };
            if (d2d::rules::sight_blocked(at_x + off_x, at_y + off_y, 0, at_x + 2 * off_x, at_y + 2 * off_y, 0, wall)) continue;
            auto& seed = client_seed(client.level, missile);
            const int burns = frames != 0 ? seed(25) - 12 + frames : 0;
            const Row* row = rows[std::size_t(seed(kinds))];
            if (seed(100) >= odds || !row) continue;
            Missile made = standing(client, missile, *row, centre(at_x + off_x), centre(at_y + off_y));
            if (frames != 0) made.dies = client.now_ms + std::uint32_t(std::max(burns, 1)) * 40;
            client.laid.push_back(std::move(made));
        }
}

// It falls from `height` pixels at `drop` a frame, its Range the frames that takes.
void falls(Missile& made, int height, int drop) {
    made.motion.position = { 0, 0, height };
    made.motion.velocity = { 0, 0, -drop };
    made.dies = made.born + std::uint32_t(height / drop) * 40;
}

int age_of(const ClientMissiles& client, const Missile& missile) { return int(client.now_ms - missile.born) / 40; }
int frames_left(const ClientMissiles& client, const Missile& missile) { return int((missile.dies - std::min(client.now_ms, missile.dies)) / 40); }

// FUN_004ce140 (client do 4, the poison clouds; do 45): on a roll below CltParam1 being 0, and on its last frame,
// CltParam2 CltSubMissile1 (poisonpuff) from it, each sent CltParam3 and rand(CltParam3) more off each way.
void puffs(const ClientMissiles& client, Missile& missile) {
    const auto& info = *missile.info;
    if (!info.clt_sub_info) return;
    auto& seed = client_seed(client.level, missile);
    if (frames_left(client, missile) != 0 && info.clt_params[0] > 0 && seed(info.clt_params[0]) != 0) return;
    const int reach = info.clt_params[2];
    const auto away = [&] {
        const int off = seed(2 * reach) - reach;
        return off < 0 ? off - reach : off + reach;
    };
    for (int made = 0; made < info.clt_params[1]; ++made) {
        const int off_x = away(), off_y = away();
        client.laid.push_back(flying(client, missile, *info.clt_sub_info, off_x, off_y));
    }
}

// FUN_004d33e0 (client do 2: blood): it stops where its animation ends.
// ponytail: game.exe keeps it there while its spot is on the screen; here its Range runs out.
void splash(const ClientMissiles& client, Missile& missile) {
    if (age_of(client, missile) * missile.info->anim_speed / 16 >= missile.info->anim_len - 1) missile.velocity_x = missile.velocity_y = 0;
}

// FUN_004d44b0 (client do 17: a curse's cursecenter, Mind Blast's centre): before age CltParam1, every third frame its
// row (Fight::ring_sight's, `sub`) over the disc of its radius, one in radius of the subtiles; over 4, one in half
// that of every other one.
void ring(const ClientMissiles& client, Missile& missile) {
    const int age = age_of(client, missile), radius = missile.clt_count[0];
    const auto* row = missile.sub ? missile.sub : missile.info->clt_sub_info;
    if (!row || radius <= 0 || age >= missile.info->clt_params[0]) {
        missile.dies = client.now_ms;                    // FUN_004cd390: gone, with no hit function
        missile.unseen = true;
        return;
    }
    if (age % 3 == 0) disc(client, missile, row, radius, radius > 4 ? radius / 2 : radius, radius > 4 ? 2 : 1);
}

// FUN_004d4590 (client do 18: the bone spears): from age InitSteps, on a frame its flight entered a new subtile,
// CltSubMissile1 where it is, facing its way.
void spear_trail(const ClientMissiles& client, const Missile& missile) {
    const auto& info = *missile.info;
    if (!info.clt_sub_info || missile.flight.crossed.empty() || age_of(client, missile) < info.init_steps) return;
    Missile trail = standing(client, missile, *info.clt_sub_info, missile.x, missile.y);
    trail.dir = missile.dir;
    client.laid.push_back(std::move(trail));
}

// FUN_004d48b0 (client do 21: brdeathcontrol): its count out (data +0x28, 50 as Blood Raven's death makes it), a
// CltSubMissile1 (brdeathlightningbolt) from it, sent rand(2n + 1) - n off each way, n CltParam1 (both 0: x
// rand(n) + 1), its way that offset; the next in 25 frames, 10 from age 125, 3 from 175 and 15 from 300
// (FUN_004cc910).
void raven_bolts(const ClientMissiles& client, Missile& missile) {
    const auto& info = *missile.info;
    if (!info.clt_sub_info) return;
    if (missile.clt_count[0] == 0) {
        auto& seed = client_seed(client.level, missile);
        const int reach = info.clt_params[0];
        int off_x = seed(2 * reach + 1) - reach;
        const int off_y = seed(2 * reach + 1) - reach;
        if (off_x == 0 && off_y == 0) off_x = seed(reach) + 1;
        client.laid.push_back(flying(client, missile, *info.clt_sub_info, off_x, off_y));
        const int age = age_of(client, missile);
        missile.clt_count[0] = age < 125 ? 25 : age < 175 ? 10 : age > 299 ? 15 : 3;
    }
    --missile.clt_count[0];
}

// FUN_004d49f0 (client do 22: brdeathlightningbolt): on a frame its flight entered a new subtile a CltSubMissile1
// (brdeathlightninghit) where it is, set up as client do 8's (FUN_004cc870: facing its way, rand(AnimLen) frames
// in on its own seed); every CltParam1 frames a client seed step turns its way an eighth, to one side or the other,
// and the flight is re-aimed at its subtile plus that.
void raven_bolt(const ClientMissiles& client, Missile& missile) {
    const auto& info = *missile.info;
    if (const auto* spark = info.clt_sub_info; spark && !missile.flight.crossed.empty()) {
        if (spark->clt_params[1] > 0) static_cast<void>(client_seed(client.level, missile)(spark->clt_params[1]));   // its height, put back to the bolt's
        Missile made = standing(client, missile, *spark, missile.x, missile.y);
        made.dir = missile.dir;
        const int frames_in = client_seed(client.level, made)(std::max(spark->anim_len, 1));
        made.born -= std::min(std::uint32_t(frames_in) * 40, made.born);
        client.laid.push_back(std::move(made));
    }
    if (age_of(client, missile) % std::max(info.clt_params[0], 1) != 0) return;
    const bool other = (client_seed(client.level, missile).next() & 1) != 0;
    const int way_x = missile.way_x, way_y = missile.way_y;
    missile.way_x = (other ? way_x - way_y : way_x + way_y) * 3 / 4;
    missile.way_y = (other ? way_y + way_x : way_y - way_x) * 3 / 4;
    if (missile.way_x == 0 && missile.way_y == 0) return;
    missile.retarget = std::pair{ centre(subtile(missile.x) + missile.way_x), centre(subtile(missile.y) + missile.way_y) };
}

// FUN_004d5200 (client do 28: mephistodonotdraw): at age CltParam1 four CltSubMissile1 (corpseexplosion) a subtile
// off it (0x6db7e0 / 0x6db7d0), each facing rand(64) on its own seed (flag 0x2000).
void four_blasts(const ClientMissiles& client, const Missile& missile) {
    static constexpr std::array<std::pair<int, int>, 4> kRound{ { { -1, 0 }, { 0, -1 }, { 1, 0 }, { 0, 1 } } };
    const auto& info = *missile.info;
    if (!info.clt_sub_info || age_of(client, missile) != info.clt_params[0]) return;
    for (const auto& [off_x, off_y] : kRound) {
        Missile blast = standing(client, missile, *info.clt_sub_info, centre(subtile(missile.x) + off_x), centre(subtile(missile.y) + off_y));
        blast.dir = client_seed(client.level, blast)(64);
        client.laid.push_back(std::move(blast));
    }
}

// FUN_004d7400 (client do 36: durieldeathcontrol), by its frames left: 0x6db8cc's first entry under them gives how
// often an explodingarrowexp (row 42) goes off and a durieldeathrock (row 364) falls (z 150, 10 a frame, its
// animation at half speed), each rand(40) - 20 off it across then down, facing rand(64) on its own seed.
// ponytail: its quake with 325 frames left (FUN_00476a80(6000, 0)) isn't made.
void cave_in(const ClientMissiles& client, Missile& missile) {
    static constexpr std::array<std::array<int, 3>, 5> kFalls{ { { 350, 3, 5 }, { 300, 2, 3 }, { 200, 3, 2 }, { 175, 5, 1 }, { 0, 100, 5 } } };
    const int left = frames_left(client, missile);
    const auto entry = std::ranges::find_if(kFalls.begin(), kFalls.end() - 1, [&](const auto& row) { return row[0] < left; });
    const auto drop = [&](std::size_t which) -> Missile* {
        if (which >= missile.info->clt_rows.size() || !missile.info->clt_rows[which]) return nullptr;
        auto& seed = client_seed(client.level, missile);
        const int at_x = subtile(missile.x) + int(seed.next() % 40) - 20, at_y = subtile(missile.y) + int(seed.next() % 40) - 20;
        auto& made = client.laid.emplace_back(standing(client, missile, *missile.info->clt_rows[which], centre(at_x), centre(at_y)));
        made.dir = client_seed(client.level, made)(64);
        return &made;
    };
    if (left % (*entry)[1] == 0) drop(0);
    if (left % (*entry)[2] == 0)
        if (auto* rock = drop(1)) {
            falls(*rock, 150, 10);
            rock->anim_rate = 0x80;
        }
}

}  // namespace

void client_missile_do(const ClientMissiles& client, Missile& missile) {
    if (!missile.info || missile.unseen) return;
    switch (missile.info->clt_do) {
        case 2: splash(client, missile); break;
        case 4: case 45: puffs(client, missile); break;
        case 17: ring(client, missile); break;
        case 18: spear_trail(client, missile); break;
        case 21: raven_bolts(client, missile); break;
        case 22: raven_bolt(client, missile); break;
        case 28: four_blasts(client, missile); break;
        case 36: cave_in(client, missile); break;
        default: break;
    }
}

// FUN_004d3630 (client do 6): the client lays its own, a third of the time each CltSubMissile2 and 3 for the
// row it's laid with (the two alone by halves, when there's no third), and lit only on a roll below CltParam1 being 0.
void fire_look(const Level& level, Missile& maker, Missile& fire) {
    if (!maker.info || maker.info->clt_do != 6) return;
    const auto& info = *maker.info;
    auto& seed = client_seed(level, maker);
    if (info.clt_sub2_info) {
        const int pick = seed(info.clt_sub3_info ? 3 : 2);
        if (pick == 0) fire.look = info.clt_sub2_info;
        else if (pick == 1 && info.clt_sub3_info) fire.look = info.clt_sub3_info;
    }
    if (info.clt_params[0] == 0 || seed(info.clt_params[0]) != 0) fire.light = 0;
}

void client_missile_hit(const ClientMissiles& client, Missile& missile, bool on_unit) {
    if (!missile.info || missile.unseen) return;
    const auto& info = *missile.info;
    const auto& subs = info.clt_hit_subs;
    const auto here = [&](const Row* row) -> Missile* {
        return row ? &client.laid.emplace_back(standing(client, missile, *row, missile.x, missile.y)) : nullptr;
    };
    // A sub the server's own hit function lays there too (d2d draws that one) isn't laid twice.
    const auto client_only = [&](const Row* row) { return row != info.hit_sub_info ? row : nullptr; };
    switch (info.clt_hit) {
        case 1:                                    // FUN_004cf250 (fireball, explodingarrow): fireexplosion2 (row 265 whatever the column says)
            disc(client, missile, subs[0], info.clt_hit_pars[0], info.clt_hit_pars[1]);
            break;
        case 3:                                    // FUN_004cf300 (the fire potions): its blast, and one of CltHitSubMissile2..3 by number
            here(subs[0]);
            if (!info.clt_rows.empty()) here(info.clt_rows[std::size_t(info.clt_rows.size() > 1 ? client_seed(client.level, missile)(int(info.clt_rows.size())) : 0)]);
            break;
        case 12:                                   // FUN_004cf500 (immolationarrow), its radius and frames as Fight::burst read them
            if (missile.clt_burn) scatter(client, missile, subs, 3, missile.clt_burn->first, missile.clt_burn->second, info.clt_hit_pars[1]);
            break;
        case 19:                                   // 0x4cfc80 (the blizzards' shards, Andariel's debris): one of CltHitSubMissile1..2 by number
            if (!info.clt_rows.empty()) here(info.clt_rows[std::size_t(info.clt_rows.size() > 1 ? client_seed(client.level, missile)(int(info.clt_rows.size())) : 0)]);
            break;
        case 31:                                   // FUN_004d14a0 (the ice chunks, the catapult's): what they melt into, at half speed
            if (on_unit) break;
            if (auto* melt = here(info.clt_rows.empty() ? nullptr : info.clt_rows[0])) {
                melt->dir = missile.dir;
                melt->anim_rate = 0x80;
            }
            break;
        case 32:                                   // FUN_004d06f0 (firehead)
            here(subs[0]);
            disc(client, missile, subs[1], info.clt_hit_pars[0], info.clt_hit_pars[1]);
            break;
        case 36:                                   // 0x4d0920 (hellmeteordown): fires (0x72a33c: rows 69, 104, 105, its three subs) three in four
            if (!on_unit && !client.level.blocked(missile.x, missile.y, 0x01)) scatter(client, missile, subs, 3, info.param1, 25, 75);
            break;
        case 44: case 56:                          // 0x4d09e0 (the spikes, bombs and what fades), FUN_004d1110 (recycler vine)
            if (on_unit && info.clt_hit == 44) break;
            if (auto* made = here(client_only(subs[0]))) made->dir = missile.dir;
            break;
        case 55:                                   // FUN_004d1040 (volcano debris 2, the Armageddon rocks)
            for (std::size_t slot = 0; slot < 3; ++slot) here(client_only(subs[slot]));
            break;
        case 57:                                   // FUN_004d11d0 (baal spawn monsters)
            if (!on_unit) disc(client, missile, subs[0], info.clt_hit_pars[0], info.clt_hit_pars[1]);
            break;
        default: break;
    }
}

}  // namespace d2d::game
