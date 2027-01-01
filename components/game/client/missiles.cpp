// SPDX-License-Identifier: GPL-3.0-or-later
#include "client/missiles.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "client/shows.hpp"
#include "level.hpp"

#include <gamedata.hpp>
#include <level_ids.hpp>
#include <missile_hits.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <optional>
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

// ... none off: a point by the facing of what laid it (FUN_004c51e0), as FUN_004cd540 aims one sent nowhere.
Missile flying_on(const ClientMissiles& client, const Missile& from, const Row& row, int off_x, int off_y) {
    static constexpr std::array<int, 8> kOnX{ 0, -1, -2, -1, 0, 1, 2, 1 }, kOnY{ 2, 1, 0, -1, -2, -1, 0, 1 };
    const auto facing = std::size_t(from.dir >> 3 & 7);
    return off_x != 0 || off_y != 0 ? flying(client, from, row, off_x, off_y) : flying(client, from, row, kOnX[facing], kOnY[facing]);
}

// Its path velocity set to `velocity`, 256ths of a subtile (FUN_00648690).
void paced(Missile& made, int velocity) {
    const float length = std::max(std::hypot(float(made.way_x), float(made.way_y)), 0.01f), speed = missile_speed(velocity);
    made.velocity_x = float(made.way_x) / length * speed;
    made.velocity_y = float(made.way_y) / length * speed;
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

// FUN_004ce140 (client do 4, the poison clouds; do 45): on a roll below CltParam1 being 0 (or with no frames left,
// a Range of 0 only: FUN_004d30c0 takes a missile off in the step its count reaches 0),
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

// FUN_004d33e0 (client do 2: blood): with its client px (the path's +8 / +0xc: (x - y) 80, (x + y) 40 over the act's
// tiles) from the screen's top left in 0..width and 0..height + 0x40 its Range is put back to 0x80 (0x80 less this
// frame's step) and it steps as FUN_004d30c0; off it, it is taken off (FUN_004d2d70, no unit, no hit). That end lays
// nothing and plays nothing for any of the six rows of do 2 (tools/emu/blood_end.py). It stops where its animation
// ends. ponytail: with no view given (a LAN host's, ClientMissiles::view) it isn't culled off screen: its Range runs out.
void splash(const ClientMissiles& client, Missile& missile) {
    if (client.view) {
        const auto& view = *client.view;
        const float across = missile.x + float(client.level.world_x), down = missile.y + float(client.level.world_y);
        const int from_left = int(std::lround((across - down) * 80)) - view.left, from_top = int(std::lround((across + down) * 40)) - view.top;
        if (from_left < 0 || from_left > view.width || from_top < 0 || from_top > view.height + 0x40) {
            missile.dies = client.now_ms;
            missile.unseen = true;
            return;
        }
        missile.dies = client.now_ms + 0x7f * 40u;
    }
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

// FUN_004d4180 (client do 15: the Finger Mages' spider): every CltParam1'th of its frames left another stands where it is,
// for CltParam2 frames and one more. (Its homing is the server's do 11.)
void spider_trail(const ClientMissiles& client, const Missile& missile) {
    const auto& info = *missile.info;
    if (missile.visual_only || missile.level <= 0 || !info.clt_sub_info || frames_left(client, missile) % std::max(info.clt_params[0], 1) != 0) return;
    Missile left = standing(client, missile, *info.clt_sub_info, missile.x, missile.y);
    left.dir = missile.dir;
    left.dies = left.born + std::uint32_t(info.clt_params[1] + 1) * 40;
    client.laid.push_back(std::move(left));
}

// FUN_004d3c40 (client do 10: monblizcenter): the shards a client sees of MonBlizzard, as Blizzard's (client_shard), more
// often and wider by CltParam3 levels; the server's (do 8) go unseen.
void monster_shards(const ClientMissiles& client, Missile& centre) {
    const auto& params = centre.info->clt_params;
    if (centre.info->clt_sub_rows.empty()) return;
    const int levels = centre.level / std::max(params[2], 1);
    if (auto shard = client_shard(client.level, centre, params[0] + std::max(levels, 2), std::max(params[1] - levels, 3), age_of(client, centre), client.now_ms))
        client.laid.push_back(std::move(*shard));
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

// FUN_004ce050 (client do 3, 0x4d3460: the poison javelins, the trap poison balls): on a frame its flight entered a
// new subtile, CltSubMissile1 standing there for its Range and the loops CltCalc1 gives it (Missile::trail_loops). The
// trap balls' and Plague Javelin's (server do 3) are the client's alone; where do 2 lays the same row, that one is drawn.
void cloud_trail(const ClientMissiles& client, const Missile& missile) {
    const auto& info = *missile.info;
    if (!info.clt_sub_info || missile.flight.crossed.empty() || (info.srv_do == 2 && info.subs[0] == info.clt_sub_info)) return;
    Missile cloud = standing(client, missile, *info.clt_sub_info, centre(subtile(missile.x)), centre(subtile(missile.y)));
    cloud.dies += std::uint32_t(std::max(missile.trail_loops, 0)) * 40;
    client.laid.push_back(std::move(cloud));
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
// Its quake with 325 frames left (0x4d741e: FUN_00476a80 strength 0x14, no ramp, 6000 held, no fade) is the
// session's (rules::QuestQuake::duriel, from the World's ev::QuestQuake at the kill).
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

// FUN_004d72c0 (client do 35: queendeathcenter): on every fourth of its frames left a queendeathglob (row 354) thrown
// to rand(12) short of it across and rand(13) - 6 off down.
void queen_globs(const ClientMissiles& client, Missile& missile) {
    if (missile.info->clt_rows.empty() || frames_left(client, missile) % 4 != 0) return;
    auto& seed = client_seed(client.level, missile);
    const int off_x = -int(seed.next() % 12), off_y = int(seed.next() % 13) - 6;
    auto glob = flying_on(client, missile, *missile.info->clt_rows[0], off_x, off_y);
    static_cast<void>(client_seed(client.level, glob)(64));      // its facing (flag 0x2000), which the throw sets again
    lob(client.level, glob, 0);
    client.laid.push_back(std::move(glob));
}

// FUN_004d66e0 (client do 42: izual control): each frame an izual mist loop (row 380) sent rand(20) - 10 off each way
// (FUN_004d1300); while its frames left are between Range - Param2 and Range - Param1 (both out) an izual lightning
// (row 382) sent rand(10) - 5 off each way, thrown over 15 frames at a pull of 3..5 whole units.
void izual_storm(const ClientMissiles& client, Missile& missile) {
    const auto& info = *missile.info;
    if (info.clt_rows.size() < 2) return;
    auto& seed = client_seed(client.level, missile);
    const int mist_x = seed(20) - 10, mist_y = seed(20) - 10;
    client.laid.push_back(flying_on(client, missile, *info.clt_rows[0], mist_x, mist_y));
    const int left = frames_left(client, missile);
    if (left >= info.range - info.param1 || left <= info.range - info.param2) return;
    const int off_x = seed(10) - 5, off_y = seed(10) - 5;
    auto& bolt = client.laid.emplace_back(flying_on(client, missile, *info.clt_rows[1], off_x, off_y));
    bolt.motion.toss = { 0, 15, -(seed(3) + 3) * 2048, false };
}

// FUN_004c7700 with a standing missile: `count` of `row` thrown to rules::scatter_targets round its own subtile.
void burst_apart(const ClientMissiles& client, Missile& missile, const Row* row, int count, int radius) {
    if (!row) return;
    const int at_x = client.level.world_x * 5 + subtile(missile.x), at_y = client.level.world_y * 5 + subtile(missile.y);
    for (const auto& [spot_x, spot_y] : d2d::rules::scatter_targets(client_seed(client.level, missile), { at_x, at_y }, { at_x, at_y }, count, radius)) {
        auto piece = flying(client, missile, *row, spot_x - at_x, spot_y - at_y);
        lob(client.level, piece);
        client.laid.push_back(std::move(piece));
    }
}

// FUN_004d0b90: cHitPar1 = n tries of a `rock` thrown at cHitPar2 a frame to rand(4n + 1) - 2n off each way, over 3
// away, then a `fire` on each of the eighteen spots 0x6db540 / 0x6db588.
void rock_burst(const ClientMissiles& client, Missile& missile, const Row* rock, const Row* fire) {
    const int tries = missile.info->clt_hit_pars[0];
    auto& seed = client_seed(client.level, missile);
    for (int tried = 0; rock && tried < tries; ++tried) {
        const int off_x = seed(4 * tries + 1) - 2 * tries, off_y = seed(4 * tries + 1) - 2 * tries;
        if (d2d::rules::ai_distance(off_x, off_y) <= 3) continue;
        auto piece = flying(client, missile, *rock, off_x, off_y);
        paced(piece, d2d::rules::missile_velocity(missile.info->clt_hit_pars[1], 0, 1));
        lob(client.level, piece, 0);
        client.laid.push_back(std::move(piece));
    }
    if (!fire) return;
    for (const auto& [off_x, off_y] : d2d::rules::kMeteorFires)
        client.laid.push_back(standing(client, missile, *fire, centre(subtile(missile.x) + off_x), centre(subtile(missile.y) + off_y)));
}

// FUN_004d2760 (client hit 48: catapult cold ball): a freezingarrowexp1 (row 88) on it, and at each of the eight round
// it a freezingarrowexp2 (89) facing there and a catapult cold explosion (417) sent there at any part of its pace,
// thrown over all but rand(half) of its frames.
void cold_burst(const ClientMissiles& client, Missile& missile) {
    static constexpr std::array<std::pair<int, int>, 8> kRound{ { { 0, 1 }, { 1, 1 }, { 1, 0 }, { 1, -1 }, { 0, -1 }, { -1, -1 }, { -1, 0 }, { -1, 1 } } };
    const auto& rows = missile.info->clt_rows;
    if (rows.size() < 3) return;
    client.laid.push_back(standing(client, missile, *rows[0], missile.x, missile.y));
    auto& seed = client_seed(client.level, missile);
    for (const auto& [off_x, off_y] : kRound) {
        client.laid.emplace_back(standing(client, missile, *rows[1], missile.x, missile.y)).dir = missile_facing(missile.x, missile.y, float(off_x) / 5, float(off_y) / 5);
        auto chunk = flying(client, missile, *rows[2], off_x, off_y);
        const int whole = frames_left(client, chunk), frames = std::max(whole - (whole > 1 ? seed(whole / 2) : 0), 1);
        chunk.dies = chunk.born + std::uint32_t(frames) * 40;
        paced(chunk, seed(d2d::rules::missile_velocity(rows[2]->vel, rows[2]->vel_lev, missile.level)));
        chunk.motion.toss = { kLobHeight, frames };
        client.laid.push_back(std::move(chunk));
    }
}

// FUN_004cf640 (client hit 14: freezingarrow, glacialspike, monglacialspike): a freezingarrowexp1 on it, and
// CltHitSubMissile2 there for each way of one of three sets (0x6db008: a count, then the ways), all turned by the same
// eighth, facing the subtile next to it that way (0x6dafc8 / 0x6dafe8, FUN_00649ef0). They stand: both rows have no Vel.
void ice_burst(const ClientMissiles& client, Missile& missile) {
    static constexpr std::array<std::array<int, 4>, 3> kWays{ { { 0, 1, 4, 5 }, { 0, 2, 4, 6 }, { 0, 3, 5, -1 } } };
    static constexpr std::array<int, 8> kWayX{ 0, 1, 1, 1, 0, -1, -1, -1 }, kWayY{ 1, 1, 0, -1, -1, -1, 0, 1 };
    const auto &blast = missile.info->clt_hit_subs[0], &spray = missile.info->clt_hit_subs[1];
    if (blast) client.laid.push_back(standing(client, missile, *blast, missile.x, missile.y));
    if (!spray) return;
    auto& seed = client_seed(client.level, missile);
    const auto& ways = kWays[seed.next() % kWays.size()];
    const auto turned = seed.next() & 7;
    for (const int way : ways) {
        if (way < 0) break;
        const auto facing = std::size_t(way + turned) & 7;
        client.laid.emplace_back(standing(client, missile, *spray, missile.x, missile.y)).dir =
            missile_facing(missile.x, missile.y, float(kWayX[facing]) / 5, float(kWayY[facing]) / 5);
    }
}

// Re-aimed at its subtile plus (off_x, off_y) (FUN_00648ad0, FUN_00649970).
void turn_to(Missile& missile, int off_x, int off_y) {
    missile.retarget = std::pair{ centre(subtile(missile.x) + off_x), centre(subtile(missile.y) + off_y) };
}

// The client's do 60 (FUN_004d8400, Hurricane's debris; do 63, FUN_004d7880, Nihlathak's bones, every frame): on an
// even age a quarter turn on round its centre (data +0x28 / +0x2c: target_x / target_y), so it goes round, facing
// the way it's turned (FUN_0064fe40 -> FUN_006485f0).
void circles(Missile& missile) {
    const int off_x = subtile(missile.x) - subtile(missile.target_x), off_y = subtile(missile.y) - subtile(missile.target_y);
    turn_to(missile, off_y, -off_x);
    missile.dir = missile_facing(missile.x, missile.y, float(off_y), float(-off_x));
}

// The client's do 27 (FUN_004d5090, mephistofirewallmaker): its CltSubMissile1 (mephistofirewall) on a subtile the last
// step entered (path flag 8); every CltParam1 frames of its age, the first too, a client seed step turns its way: & 3 == 0
// to ((x - y) x 3 / 4, (y + x) x 3 / 4), == 2 to ((x + y) x 3 / 4, (y - x) x 3 / 4), else on, and it's re-aimed that way.
void fire_maker(const ClientMissiles& client, Missile& missile, int age) {
    const auto& info = *missile.info;
    const int at_x = subtile(missile.x), at_y = subtile(missile.y);
    if (info.clt_sub_info && !missile.flight.crossed.empty()) client.laid.push_back(standing(client, missile, *info.clt_sub_info, centre(at_x), centre(at_y)));
    if (age % std::max(info.clt_params[0], 1) != 0) return;
    const std::uint32_t pick = client_seed(client.level, missile).next() & 3;
    const int way_x = missile.way_x, way_y = missile.way_y;
    if (pick == 0) { missile.way_x = (way_x - way_y) * 3 / 4; missile.way_y = (way_y + way_x) * 3 / 4; }
    else if (pick == 2) { missile.way_x = (way_x + way_y) * 3 / 4; missile.way_y = (way_y - way_x) * 3 / 4; }
    turn_to(missile, missile.way_x, missile.way_y);
}

// The client's do 51 (FUN_004d5dd0, the recycler delays): at age CltParam1 (row +0x58) its CltSubMissile1 (+0x1e, the
// recycler vine, flags 0x2001) where it is, then CltParam3 (+0x60) more each at x / y less CltParam4 (+0x64) plus a draw
// below 2 x CltParam4 + 1 (x's first) on its client seed (+0x20, FUN_0045c390); at age CltParam2 (+0x5c) its CltSubMissile2
// (+0x20, recycler explosion, flags 0x2000 on its unit) with its own ProgSound (+0x34) on that, and that unit's +0xc8
// gains 0x40000: the corpse hidden (Monster::corpse_hide_at, set as the cast makes it).
void recycles(const ClientMissiles& client, Missile& missile, int age) {
    const auto& info = *missile.info;
    if (const auto* vine = info.clt_sub_info; vine && age == info.clt_params[0]) {
        client.laid.push_back(standing(client, missile, *vine, missile.x, missile.y));
        const int spread = info.clt_params[3];
        const int from_x = subtile(missile.x) - spread, from_y = subtile(missile.y) - spread;
        for (int more = 0; more < info.clt_params[2]; ++more) {
            auto& seed = client_seed(client.level, missile);
            const int at_x = from_x + seed(2 * spread + 1), at_y = from_y + seed(2 * spread + 1);
            client.laid.push_back(standing(client, missile, *vine, centre(at_x), centre(at_y)));
        }
    }
    if (const auto* blast = info.clt_sub2_info; blast && age == info.clt_params[1])
        client.laid.emplace_back(standing(client, missile, *blast, missile.x, missile.y)).birth_sound = info.prog_sound;
}

}  // namespace

// Client do 13 (FUN_004d3f10, table 0x72a398 + 4 x 13): Blizzard's centre as the client's own (Skills.txt
// cltdofunc 28, cltmissilea blizzardcenter) runs it, and its shards are all a client sees of the skill: each
// frame a row by Id from CltSubMissile1 to 2 (blizzard1..4) and on some a spot, on the centre's client seed
// (rules::client_shard_drop; calc1 / calc2 through FUN_00646ca0), unless that subtile blocks missiles
// (FUN_0064cb30, mask 4). The shard (FUN_004cd540, flags 0x2003) stands there facing rand(64) on its own new client seed
// (flag 0x2000, 0x4cd9a5). FUN_004ce420 gives it z = max(CltParam1, CltParam2) (+0x58 / +0x5c, the step
// at least 1; FUN_004da1d0) and a drop of CltParam2 (FUN_004da200), its Range and frames left z / step
// (FUN_0064a2b0 / FUN_0064a330): 120 / 5 = 24 frames. The client's unit tick (FUN_00480810) steps that
// motion every frame before the do (FUN_004da350), so the shard falls to the ground over its life.
// Its frames out, FUN_004d2d70 runs with no unit: the row's AlwaysExplode is 1, so its client hit 19 breaks it on
// the ground (client/missiles.cpp).
std::optional<Missile> client_shard(const Level& level, Missile& centre, int radius, int every, int age, std::uint32_t now_ms) {
    if (!centre.client_seeded) {
        centre.client_seed = client_unit_seed(level, room_of(level, centre.x, centre.y));
        centre.client_seeded = true;
    }
    const auto& rows = centre.info->clt_sub_rows;
    const int cell_x = level.world_x * 5 + int(std::floor(centre.x * 5)), cell_y = level.world_y * 5 + int(std::floor(centre.y * 5));
    const auto [pick, spot] = d2d::rules::client_shard_drop(centre.client_seed, 0, int(rows.size()) - 1, cell_x, cell_y, age, every, radius);
    const auto* row = rows[std::size_t(pick)];
    if (!row || !spot) return std::nullopt;
    const float at_x = (float(spot->x - level.world_x * 5) + 0.5f) / 5, at_y = (float(spot->y - level.world_y * 5) + 0.5f) / 5;
    if (level.blocked(at_x, at_y, 0x04)) return std::nullopt;
    Missile shard;
    shard.info = row;
    shard.x = at_x; shard.y = at_y;
    shard.level = centre.level;
    shard.visual_only = true;
    shard.client_seed = client_unit_seed(level, room_of(level, at_x, at_y));
    shard.client_seeded = true;
    shard.dir = shard.client_seed(64);
    const int step = std::max(row->clt_params[1], 1), height = std::max(row->clt_params[0], step);
    shard.born = now_ms;
    shard.dies = now_ms + std::uint32_t(height / step) * 40;
    shard.motion.position = { 0, 0, height };
    shard.motion.velocity = { 0, 0, -step };
    return shard;
}

// Its age (FUN_0064a3b0) is the frames it has run: 0 on its first, which here is the frame after it's made (these
// three rows are only made in a frame's `laid` or `pending`). tools/emu/client_missile_lives.py runs all three.
// ponytail: FUN_004d30c0 steps the local player's own missile twice on its first frame (0x4d331a, game types 0, 1, 6
// and 8: 0x4d33d4), so game.exe draws their Hurricane's debris a frame further round, and all they shoot.
void client_missile_start(const ClientMissiles& client, Missile& missile) {
    if (!missile.info || missile.unseen) return;
    const int age = age_of(client, missile) - 1;
    switch (missile.info->clt_do) {
        case 27: fire_maker(client, missile, age); break;
        case 51: recycles(client, missile, age); break;
        case 60: if (missile.visual_only && age % 2 == 0) circles(missile); break;
        case 63: if (missile.visual_only) circles(missile); break;
        default: break;
    }
}

void client_missile_do(const ClientMissiles& client, Missile& missile) {
    if (!missile.info || missile.unseen || client_show_do(client, missile)) return;
    switch (missile.info->clt_do) {
        case 2: splash(client, missile); break;
        case 3: cloud_trail(client, missile); break;
        case 4: case 45: puffs(client, missile); break;   // 0x4d34e0
        case 10: monster_shards(client, missile); break;
        case 15: spider_trail(client, missile); break;
        case 17: ring(client, missile); break;
        case 18: spear_trail(client, missile); break;
        case 21: raven_bolts(client, missile); break;
        case 22: raven_bolt(client, missile); break;
        case 28: four_blasts(client, missile); break;
        case 35: queen_globs(client, missile); break;
        case 36: cave_in(client, missile); break;
        case 42: izual_storm(client, missile); break;
        default: break;
    }
}

// FUN_004d3630 (client do 6, and Molten Boulder's 47 through it): the client lays its own, a third of the time each CltSubMissile2 and 3 for the
// row it's laid with (the two alone by halves, when there's no third), and lit only on a roll below CltParam1 being 0.
void fire_look(const Level& level, Missile& maker, Missile& fire) {
    if (!maker.info || (maker.info->clt_do != 6 && maker.info->clt_do != 47)) return;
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
    if (!missile.info || missile.unseen || client_show_hit(client, missile, on_unit)) return;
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
        case 14: ice_burst(client, missile); break;
        case 19:                                   // 0x4cfc80 (the blizzards' shards, Andariel's debris): one of CltHitSubMissile1..2 by number
            if (!info.clt_rows.empty()) here(info.clt_rows[std::size_t(info.clt_rows.size() > 1 ? client_seed(client.level, missile)(int(info.clt_rows.size())) : 0)]);
            break;
        case 29:                                   // FUN_004d0380 (Grim Ward's totem, as it ends; its start's totem is the server's)
            if (missile.clt_hit_range <= 0) break;   // no skill row: nothing
            if (auto* piece = here(client_only(subs[0]))) {
                // Its Range, or its animation's end when that comes first (its client do 11, 0x4d3d00).
                const int shown = piece->info->clt_do == 11 ? piece->info->anim_len * 16 / std::max(piece->info->anim_speed, 1) : missile.clt_hit_range;
                piece->dir = missile.dir;
                piece->dies = piece->born + std::uint32_t(std::max(std::min(missile.clt_hit_range, shown), 1)) * 40;
            }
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
        case 34:                                   // 0x4ccca0 (mephistodonotdraw, as it ends): its unit (FUN_004639d0) not drawn
            if (missile.owner >= 0) client.undrawn.push_back(missile.owner);
            break;
        case 36:                                   // 0x4d0920 (hellmeteordown): fires (0x72a33c: rows 69, 104, 105, its three subs) three in four
            if (!on_unit && !client.level.blocked(missile.x, missile.y, 0x01)) scatter(client, missile, subs, 3, info.param1, 25, 75);
            break;
        case 39: {                                 // FUN_004d1ec0 (queendeathglob): half of them leave one of the two rows after it, facing its way
            auto& seed = client_seed(client.level, missile);
            if ((seed.next() & 1) != 0) break;
            if (const auto pick = std::size_t(seed.next() & 1); pick < info.clt_rows.size()) here(info.clt_rows[pick])->dir = missile.dir;
            break;
        }
        case 41:                                   // 0x4d1f50 (durieldeathrock): three durieldeathdebris (row 365) and a durieldeathsmoke (366)
            if (on_unit || info.clt_rows.size() < 2) break;
            burst_apart(client, missile, info.clt_rows[0], 3, 6);
            here(info.clt_rows[1]);
            break;
        case 47:                                   // FUN_004d0a80 (catapult spike ball): its spikes are the server's, thrown (hit 40)
            here(subs[1]);
            break;
        case 48: cold_burst(client, missile); break;
        case 50:                                   // 0x4d0db0 (catapult meteor ball)
            rock_burst(client, missile, subs[0], missile.friendly ? client_only(subs[1]) : subs[1]);
            break;
        case 52:                                   // FUN_004d0e00 (moltenboulder): on a large monster or none
            here(subs[0]);
            rock_burst(client, missile, subs[1], client_only(subs[2]));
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
