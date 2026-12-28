// SPDX-License-Identifier: GPL-3.0-or-later
// A missile's flight — game.exe 1.14d: FUN_0059fa30 makes it, its
// srvdofunc 1 (FUN_005ae1f0 -> FUN_00554ca0 -> FUN_00650840) moves it a
// frame at a time on its dynamic path (Path.cpp). docs/research/re/missiles.md;
// tools/emu/missiles.py runs game.exe's own flights against this.
#pragma once

#include "monsters.hpp"
#include "rules.hpp"
#include "weather.hpp"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <optional>
#include <span>
#include <utility>
#include <vector>

namespace d2d::rules {

// The unit vectors (x 4096) of FUN_0064fc60, by the smaller delta x 127 /
// the larger: {smaller axis, larger axis} (the table at 0x6eb7e0, 12-byte
// rows whose third word is the eighth direction64 counts).
inline constexpr std::array<std::array<int, 2>, 128> kMissileAim{ {
    { 0, 4096 }, { 32, 4095 }, { 64, 4095 }, { 96, 4094 }, { 128, 4093 }, { 161, 4092 }, { 193, 4091 }, { 225, 4089 },
    { 257, 4087 }, { 289, 4085 }, { 321, 4083 }, { 353, 4080 }, { 385, 4077 }, { 417, 4074 }, { 448, 4071 }, { 480, 4067 },
    { 511, 4063 }, { 543, 4059 }, { 574, 4055 }, { 606, 4050 }, { 637, 4046 }, { 668, 4041 }, { 699, 4035 }, { 729, 4030 },
    { 760, 4024 }, { 791, 4018 }, { 821, 4012 }, { 851, 4006 }, { 881, 3999 }, { 911, 3993 }, { 941, 3986 }, { 971, 3979 },
    { 1000, 3971 }, { 1030, 3964 }, { 1059, 3956 }, { 1088, 3948 }, { 1117, 3940 }, { 1145, 3932 }, { 1174, 3924 }, { 1202, 3915 },
    { 1230, 3906 }, { 1258, 3897 }, { 1286, 3888 }, { 1313, 3879 }, { 1340, 3870 }, { 1368, 3860 }, { 1394, 3851 }, { 1421, 3841 },
    { 1448, 3831 }, { 1474, 3821 }, { 1500, 3811 }, { 1526, 3800 }, { 1552, 3790 }, { 1577, 3780 }, { 1602, 3769 }, { 1627, 3758 },
    { 1652, 3747 }, { 1677, 3736 }, { 1701, 3725 }, { 1725, 3714 }, { 1749, 3703 }, { 1773, 3692 }, { 1796, 3680 }, { 1820, 3669 },
    { 1843, 3657 }, { 1866, 3646 }, { 1888, 3634 }, { 1911, 3622 }, { 1933, 3610 }, { 1955, 3599 }, { 1977, 3587 }, { 1998, 3575 },
    { 2020, 3563 }, { 2041, 3551 }, { 2062, 3539 }, { 2082, 3526 }, { 2103, 3514 }, { 2123, 3502 }, { 2143, 3490 }, { 2163, 3478 },
    { 2183, 3465 }, { 2202, 3453 }, { 2221, 3441 }, { 2240, 3428 }, { 2259, 3416 }, { 2278, 3403 }, { 2296, 3391 }, { 2314, 3379 },
    { 2332, 3366 }, { 2350, 3354 }, { 2368, 3341 }, { 2385, 3329 }, { 2402, 3317 }, { 2419, 3304 }, { 2436, 3292 }, { 2453, 3279 },
    { 2469, 3267 }, { 2486, 3255 }, { 2502, 3242 }, { 2518, 3230 }, { 2533, 3218 }, { 2549, 3205 }, { 2564, 3193 }, { 2580, 3181 },
    { 2595, 3169 }, { 2609, 3156 }, { 2624, 3144 }, { 2639, 3132 }, { 2653, 3120 }, { 2667, 3108 }, { 2681, 3096 }, { 2695, 3084 },
    { 2709, 3072 }, { 2722, 3060 }, { 2736, 3048 }, { 2749, 3036 }, { 2762, 3024 }, { 2775, 3012 }, { 2788, 3000 }, { 2800, 2988 },
    { 2813, 2977 }, { 2825, 2965 }, { 2837, 2953 }, { 2849, 2942 }, { 2861, 2930 }, { 2873, 2919 }, { 2884, 2907 }, { 2896, 2896 },
} };

// A nova's 64 aims, {x, y} subtiles from the caster: the tables at
// 0x6e1288 / 0x6e1388 (FUN_0056d400: Nova, Frost Nova, war cries, Arcane
// Tower, coldunique), with the same rows at 0x6e2738 / 0x6e2638 (Frozen
// Orb's burst, FUN_005abb00) and 0x6e2b78 / 0x6e2a78 (its spin). Rounded
// points on a circle of 30, so not even angles (0, 3.9, 9.8, 15.9 ...).
inline constexpr std::array<std::array<int, 2>, 64> kNovaRing{ {
    { 30, 0 }, { 29, 2 }, { 29, 5 }, { 28, 8 }, { 27, 11 }, { 26, 14 }, { 24, 16 }, { 23, 19 },
    { 21, 21 }, { 19, 23 }, { 16, 24 }, { 14, 26 }, { 11, 27 }, { 8, 28 }, { 5, 29 }, { 2, 29 },
    { 0, 30 }, { -2, 29 }, { -5, 29 }, { -8, 28 }, { -11, 27 }, { -14, 26 }, { -16, 24 }, { -19, 23 },
    { -21, 21 }, { -23, 19 }, { -24, 16 }, { -26, 14 }, { -27, 11 }, { -28, 8 }, { -29, 5 }, { -29, 2 },
    { -30, 0 }, { -29, -2 }, { -29, -5 }, { -28, -8 }, { -27, -11 }, { -26, -14 }, { -24, -16 }, { -23, -19 },
    { -21, -21 }, { -19, -23 }, { -16, -24 }, { -14, -26 }, { -11, -27 }, { -8, -28 }, { -5, -29 }, { -2, -29 },
    { 0, -30 }, { 2, -29 }, { 5, -29 }, { 8, -28 }, { 11, -27 }, { 14, -26 }, { 16, -24 }, { 19, -23 },
    { 21, -21 }, { 23, -19 }, { 24, -16 }, { 26, -14 }, { 27, -11 }, { 28, -8 }, { 29, -5 }, { 29, -2 },
} };

// The Frozen Orb's last ring (FUN_005af170, the client's own FUN_004d47f0): a bolt's way, turned an eighth and shorter.
[[nodiscard]] constexpr std::pair<int, int> curled_way(int way_x, int way_y) { return { (way_x - way_y) / 2, (way_x + way_y) / 2 }; }

// The missile fan (srvdofunc 8): `count` aims in subtiles, a step apart across the line from the caster's subtile to
// the point's, `mid` unflagged in the middle (0: all), the rest `side` (flag 0x10000).
struct FanShot { int x = 0, y = 0; bool side = false; };
std::vector<FanShot> missile_fan(int from_x, int from_y, int to_x, int to_y, int count, int mid);

// One frame of client do 13 (Blizzard's centre) on the centre's client seed: the row it picks from
// first_row..last_row, and where it drops a shard of it, in act subtiles, from the centre's subtile, its
// age, calc2 (every) and calc1 (radius); no spot on other frames.
struct ShardSpot { int x = 0, y = 0; };
struct ShardDrop { int row = 0; std::optional<ShardSpot> spot; };
ShardDrop client_shard_drop(Rng& seed, int first_row, int last_row, int cell_x, int cell_y, int age, int every, int radius);

// The path velocity FUN_0059fa30 gives every missile it makes:
// ((Vel + VelLev x lvl / 8) << 8) x 75 / 100.
// `slow_pct` >= 0: a CanSlow row off an owner under Slow Missiles (its stat 161), before the x 75 / 100.
int missile_velocity(int vel, int vel_lev, int level, int slow_pct = -1);

// Its life in frames, Range + LevRange x lvl.
int missile_range(int range, int lev_range, int level);

// A guided missile's frame (pSrvDoFunc 7: Guided Arrow, Bone Spirit): it ends, turns to its target, or flies on.
enum class GuidedFrame { ends, turns, flies };
GuidedFrame guided_frame(bool owner_alive, bool town, bool target_foe, int param1, int frames_left, int apart);

// FUN_0059f940: a Pierce row's charges as FUN_0059fa30 makes it (its stat
// 0x148).
int pierce_charges(int chance, std::uint32_t seed);

// The direction within an eighth for each of those rows (the third word,
// 0x6eb7e8): 0..7.
inline constexpr std::array<std::uint8_t, 128> kAimEighth{
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2,
    2, 2, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4,
    4, 4, 4, 4, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6,
    6, 6, 6, 6, 6, 6, 6, 6, 6, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7
};

// FUN_0064fc60's row from 16.16 (x, y) to (to_x, to_y): the smaller delta x
// 127 / the larger (32-bit, as the exe), which axis is the larger, and the
// sides. Those are compared signed: game.exe's places are all under 2^31,
// and d2d's are its level's own, below 0 past the west or north edge.
struct AimRow {
    int row;
    bool steep, west, north;
};
AimRow aim_row(std::uint32_t x, std::uint32_t y, std::uint32_t to_x, std::uint32_t to_y);

// FUN_0064fc60: the unit vector (x 4096) from (x, y) to (to_x, to_y).
std::pair<int, int> missile_aim(std::uint32_t x, std::uint32_t y, std::uint32_t to_x, std::uint32_t to_y);

// The 64-step direction FUN_0064fc60 writes with it (through EDX), 0 screen
// south, clockwise: the row's eighth folded by the larger axis and the
// sides.
int aim_direction(std::uint32_t x, std::uint32_t y, std::uint32_t to_x, std::uint32_t to_y);

// DIFFDIRECTIONS (0x6eb548): a turn's step a frame by how far round its
// goal is, in 64ths.
inline constexpr std::array<std::int8_t, 64> kDiffDirections{
    0, 1, 1, 1, 1, 1, 1, 1, 1, 4, 4, 4, 4, 4, 4, 4, 4, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8,
    -8, -8, -8, -8, -8, -8, -8, -8, -8, -8, -8, -8, -8, -8, -8, -8, -4, -4, -4, -4, -4, -4, -4, -4, -1, -1, -1, -1, -1, -1, -1, -1
};

// A unit's facing in 64 steps (0 screen south, clockwise): path +0x64 the
// one drawn, +0x65 its goal (what the server keeps: FUN_00648810) and +0x66
// the turn's step. tools/emu/facing.py; tests/test_facing.cpp.
struct Facing {
    std::uint8_t now = 0, goal = 0;
    std::int8_t step = 0;
    void aim(int dir64);
    void turn();
};

// Royal Strike's third release: one missile's aim, in subtiles, off the target.
std::pair<int, int> release_spread_offset(Rng& seed);
// Armageddon's pulse (FUN_005c8520): the caster's seed set to {`word`, 666}, rand(1000000) on it the next `word`; then up
// to five spots (from_x, from_y) + rand(2r + 1) - r on each axis, x first, in subtiles: the first `usable` passes (a
// clear line from the caster, mask 0x805, a room, a free subtile), none after five.
template <class Usable>
std::optional<std::pair<int, int>> armageddon_spot(Rng& caster, std::uint32_t& word, int radius, int from_x, int from_y, Usable&& usable) {
    caster = Rng{ word };
    word = std::uint32_t(caster(1000000));
    for (int tries = 0; tries < 5; ++tries) {
        const int spot_x = from_x + caster(2 * radius + 1) - radius;
        const int spot_y = from_y + caster(2 * radius + 1) - radius;
        if (usable(spot_x, spot_y)) return std::pair{ spot_x, spot_y };
    }
    return std::nullopt;
}

// A Volcano's throw (missile do 28, FUN_005afb80): the missile's seed set to {`data`, 666}, rand(2r + 1) - r on each
// axis, x first, in subtiles; `data` (its data +0x28) takes the seed's low word, the next throw's.
std::pair<int, int> volcano_throw(Rng& missile_seed, std::uint32_t& data, int radius);

// A charge-up's scatter release.
std::pair<int, int> release_scatter_offset(Rng& seed, int radius);

// Charged Bolt's path.
std::vector<std::pair<int, int>> wiggle_points(int x, int y, int to_x, int to_y, int steps, Rng seed);

// Do 143's missiles' route.
// `seed` is odd, else -1; turn the next draw % 3 + 2. After
std::vector<std::pair<int, int>> wobble_route(int x, int y, int to_x, int to_y, int count, Rng& seed);

// Blessed Hammer's route (FUN_005d0040 gives its path type 14; FUN_00649760
// -> FUN_0067a140): from subtile (x, y)'s centre, each step 0x2580 (16.16)
// further out and 16 further round on the 512-step sine table (0x707800)
// from angle 0, whatever the aim; a point each time the subtile changes, 77
// (0x4d) of them.
std::vector<std::pair<int, int>> hammer_route(int x, int y);

// A missile of `missile_size` (Missiles.txt Size) at subtile (x, y)
// strikes a unit of `size` at (unit_x, unit_y) (FUN_00641cb0, by unit size
// - 1 + (missile size - 1) x 3): 1 / 1 the same subtile; 1 / 2 and 2 / 1 the
// plus; 1 / 3 and 3 / 1 the 3x3; 2 / 2 two steps off; 2 / 3 and 3 / 2 a 5x3
// or 3x5; 3 / 3 the 5x5. A missile sized outside 1..3 (a blank Size: the
// explosions, trails) strikes none.
bool missile_touches(int x, int y, int unit_x, int unit_y, int size, int missile_size = 1);
// The subtiles round (x, y) a missile of `missile_size` tests for a wall as it flies (FUN_0064d9b0 by its Size):
// 2 the plus, 3 the 3x3, any other the one subtile.
std::span<const std::pair<int, int>> missile_wall_cells(int missile_size);
// A Size 3 missile's rect (left, top)..(right, bottom), subtiles, off its rooms (FUN_0064ceb0's 0x27, blocked):
// `holding(room, x, y)` gives the room rect {x, y, width, height} holding (x, y) as FUN_00463740 finds it from
// `room` (its own rect or its near list's), or nullopt. The room holding the top-left takes the part inside it; the
// part right of it (all the rows), then the part below it, each go round again from that room.
template <class Holding>
bool missile_rect_off(const std::array<int, 4>& room, int left, int top, int right, int bottom, Holding&& holding) {
    const std::optional<std::array<int, 4>> holder = holding(room, left, top);
    if (!holder) return true;
    const int edge_x = (*holder)[0] + (*holder)[2], edge_y = (*holder)[1] + (*holder)[3];
    if (right >= edge_x && missile_rect_off(*holder, edge_x, top, right, bottom, holding)) return true;
    return bottom >= edge_y && missile_rect_off(*holder, left, edge_y, std::min(right, edge_x - 1), bottom, holding);
}

// A missile's dynamic path (unit +0x2c): 16.16 subtiles (+0 / +4), the unit
// vector (+0x6a / +0x6e), velocity (+0x7c, read by FUN_006486c0), MaxVel << 8 (+0x84), Accel
// (+0x88) and its frame count (+0x8c); Charged Bolt's points (+0x9c, the
// index +0x24). `crossed`: the subtiles a frame entered (+0x1d4 / +0x1d8;
// FUN_005ae1f0 and FUN_004d30c0 read them through FUN_00648f40).
struct MissileFlight {
    std::uint32_t x = 0, y = 0;
    int aim_x = 0, aim_y = 4096;
    int velocity = 0, max_velocity = 0, accel = 0, accel_frames = 0;
    std::vector<std::pair<int, int>> points;
    std::size_t point = 0;
    std::vector<std::pair<int, int>> crossed;

    static MissileFlight launch(int x, int y, int to_x, int to_y, int velocity, int max_velocity, int accel);
    [[nodiscard]] int subtile_x() const { return std::int16_t(x >> 16); }   // game.exe's subtiles are shorts
    [[nodiscard]] int subtile_y() const { return std::int16_t(y >> 16); }

    // One frame (FUN_00650840 with 0x400): every fifth frame Accel joins
    // the velocity, up to MaxVel (then Accel stops) or down to 0; the step is
    // the unit vector x velocity x 16 >> 12. A points path snaps onto its
    // next point within a step and turns to the one after (FUN_00650090,
    // FUN_0064fe40), and is over past its last. The step's subtiles are
    // walked (FUN_00650150) and each tested (`blocked(x, y)`: FUN_0064ff90,
    // the 0x04 bit or 0x27 off the rooms): a blocked one snaps the missile
    // to the centre of the last free point, and the flight is over. False:
    // over (a stop snaps to its subtile's centre, FUN_006507b0).
    // `placed(x, y)`: a missile's path (flag 0x40000) takes a subtile it ends
    // on only in its rooms (FUN_0064fb90); else it stays where it was.
    template <class Blocked>
    bool step(Blocked&& blocked) {
        return step(blocked, [](int /*x*/, int /*y*/) { return true; });
    }
    template <class Blocked, class Placed>
    bool step(Blocked&& blocked, Placed&& placed) {
        crossed.clear();
        if (accel != 0 && ++accel_frames > 4) {
            velocity += accel;
            if (velocity > max_velocity) { velocity = max_velocity; accel = 0; }
            else if (velocity < 0) velocity = 0;
            accel_frames = 0;
        }
        const int speed = int(std::uint32_t(velocity) * 0x400u) >> 6;
        int step_x = int(std::uint32_t(aim_x) * std::uint32_t(speed)) >> 12, step_y = int(std::uint32_t(aim_y) * std::uint32_t(speed)) >> 12;
        if (step_x == 0 && step_y == 0) return stop();
        bool snapped = false;
        if (!points.empty() && point < points.size()) {
            const auto [point_x, point_y] = centre(points[point]);
            const int reach = std::max(std::abs(step_x), std::abs(step_y));
            if (std::abs(int(point_x - x)) <= reach && std::abs(int(point_y - y)) <= reach) {
                step_x = int(point_x - x); step_y = int(point_y - y); snapped = true;
            }
        }
        if (!walk(step_x, step_y, blocked, placed)) return false;
        if (!placed(int(std::int16_t((x + std::uint32_t(step_x)) >> 16)), int(std::int16_t((y + std::uint32_t(step_y)) >> 16)))) return stop();
        x += std::uint32_t(step_x); y += std::uint32_t(step_y);
        if (!snapped) return true;
        if (++point >= points.size()) return stop();
        retarget();
        return point < points.size() || stop();
    }

    // FUN_0064fe40: aim at the next point not under it (none left: over).
    void retarget() {
        for (; point < points.size(); ++point) {
            const auto [point_x, point_y] = centre(points[point]);
            if (point_x != x || point_y != y) { std::tie(aim_x, aim_y) = missile_aim(x, y, point_x, point_y); return; }
        }
    }

    bool stop() {
        x = (x & 0xffff0000u) + 0x8000; y = (y & 0xffff0000u) + 0x8000;
        return false;
    }

private:
    static std::pair<std::uint32_t, std::uint32_t> centre(std::pair<int, int> subtile) {
        return { (std::uint32_t(subtile.first) << 16) + 0x8000, (std::uint32_t(subtile.second) << 16) + 0x8000 };
    }
    // FUN_00650150: the step halved (FUN_00678f00) until each part is a
    // subtile at most, walked from here to the step's end subtile; each new
    // subtile tested and kept (ten at most). A blocked one stops it on the
    // last free point when that is `placed`, else where it was.
    template <class Blocked, class Placed>
    bool walk(int step_x, int step_y, Blocked&& blocked, Placed&& placed) {
        int part_x = step_x, part_y = step_y;
        while (part_x > 0x10000 || part_x < -0x10000) { part_x >>= 1; part_y >>= 1; }
        while (part_y > 0x10000 || part_y < -0x10000) { part_x >>= 1; part_y >>= 1; }
        const std::uint32_t end_x = ((x + std::uint32_t(step_x)) >> 16) & 0xffff, end_y = ((y + std::uint32_t(step_y)) >> 16) & 0xffff;
        std::uint32_t at_x = x, at_y = y, here_x = x >> 16, here_y = y >> 16;
        while (here_x != end_x || here_y != end_y) {
            const std::uint32_t next_x = at_x + std::uint32_t(part_x), next_y = at_y + std::uint32_t(part_y);
            const std::uint32_t there_x = next_x >> 16, there_y = next_y >> 16;
            if (there_x != here_x || there_y != here_y) {
                if (blocked(int(std::int16_t(there_x)), int(std::int16_t(there_y)))) {   // FUN_0064ff90 takes them as shorts
                    if (placed(int(std::int16_t(at_x >> 16)), int(std::int16_t(at_y >> 16)))) { x = at_x; y = at_y; }
                    return stop();
                }
                crossed.emplace_back(int(std::int16_t(there_x)), int(std::int16_t(there_y)));
                if (crossed.size() >= 10) break;
            }
            at_x = next_x; at_y = next_y; here_x = there_x; here_y = there_y;
        }
        return true;
    }
};

// A walker's frame (FUN_00650840 past its chase check, FUN_006503f0): from
// 16.16 subtiles (x, y) toward points[point]'s centre at `velocity` (path
// +0x7c: velocity / 4096 subtiles a frame). The aim is taken anew each frame
// and points it stands on are passed (FUN_0064fe40, so a point given twice
// costs no frame); one within the step is landed on and ends the frame
// (FUN_00650090). A new subtile that `blocked(x, y)` (FUN_0064ff90) ends the
// walk on the centre of the last free one (FUN_00650150), `hit` set. False
// when the walk is over: on its subtile's centre (FUN_006507b0), `point`
// past the last. tools/emu/walk_step.py; tests/test_walk_step.cpp.
template <class Blocked>
// 0x650660: a unit's step.
bool walk_frame(std::uint32_t& x, std::uint32_t& y, std::span<const std::pair<int, int>> points, std::size_t& point, int velocity,
                Blocked&& blocked, bool* hit = nullptr) {
    MissileFlight flight;
    flight.x = x; flight.y = y; flight.velocity = velocity;
    flight.points.assign(points.begin(), points.end());
    flight.point = point;
    bool stopped = false;
    flight.retarget();
    bool going = flight.point < points.size() ? flight.step([&](int at_x, int at_y) { return stopped = blocked(at_x, at_y); }) : flight.stop();
    if (going) { flight.retarget(); going = flight.point < points.size() || flight.stop(); }
    x = flight.x; y = flight.y;
    point = going ? flight.point : points.size();
    if (hit) *hit = stopped;
    return going;
}

// The frame a missile that doesn't loop holds after `ticks` client frames at `rate` (256ths a frame).
int held_frame(int ticks, int anim_len, int rate);
// The frame a client do 5 missile (the ground fires.
int ground_fire_frame(int ticks, int life, int anim_len, int sub_start, int sub_stop, bool sub_loop, int rate, Rng& seed);

}  // namespace d2d::rules
