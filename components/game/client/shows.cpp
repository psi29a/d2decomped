// SPDX-License-Identifier: GPL-3.0-or-later
// The shows a boss's death or a quest puts on (tools/emu/client_shows.py runs game.exe's): each draw on the missile's
// client seed, in its order. A control is an unseen missile (CelFile null); its pieces find it by its client function.
#include "client/shows.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "level.hpp"
#include "npc.hpp"

#include <client/missiles.hpp>
#include <gamedata.hpp>
#include <missiles.hpp>
#include <motion.hpp>
#include <rules.hpp>
#include <shake.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <optional>
#include <utility>

namespace d2d::game {

namespace {

using Row = GameData::MissileInfo;
using Triple = std::array<std::int32_t, 3>;

int subtile(float cells) { return int(std::floor(cells * 5)); }
float centre(int spot) { return (float(spot) + 0.5f) / 5; }
int age_of(const ClientMissiles& client, const Missile& missile) { return int(client.now_ms - missile.born) / 40; }
int frames_left(const ClientMissiles& client, const Missile& missile) { return int((missile.dies - std::min(client.now_ms, missile.dies)) / 40); }

d2d::rules::Rng& seed_of(const ClientMissiles& client, Missile& missile) {
    if (!missile.client_seeded) {
        missile.client_seed = client_unit_seed(client.level, room_of(client.level, missile.x, missile.y));
        missile.client_seeded = true;
    }
    return missile.client_seed;
}

const Row* row_of(const Missile& missile, std::size_t which) {
    return which < missile.info->clt_rows.size() ? missile.info->clt_rows[which] : nullptr;
}

// Its path velocity, 256ths of a subtile a frame (FUN_00648690).
void paced(Missile& missile, int velocity) {
    const float length = std::max(std::hypot(float(missile.way_x), float(missile.way_y)), 0.01f), speed = missile_speed(velocity);
    missile.velocity_x = float(missile.way_x) / length * speed;
    missile.velocity_y = float(missile.way_y) / length * speed;
}

// In flight, sent at the subtile (off_x, off_y) from its own (FUN_00648ad0).
void aimed(Missile& missile, int off_x, int off_y) {
    const float speed = std::hypot(missile.velocity_x, missile.velocity_y), length = std::max(std::hypot(float(off_x), float(off_y)), 0.01f);
    missile.way_x = off_x; missile.way_y = off_y;
    missile.velocity_x = float(off_x) / length * speed; missile.velocity_y = float(off_y) / length * speed;
    missile.retarget = std::pair{ centre(subtile(missile.x) + off_x), centre(subtile(missile.y) + off_y) };
    missile.dir = missile_facing(missile.x, missile.y, float(off_x), float(off_y));
}

// Its motion record set anew at this frame, from where it stands.
d2d::rules::MotionRecord& moved(const ClientMissiles& client, Missile& missile, const Triple& velocity) {
    const int age = age_of(client, missile);
    const auto place = d2d::rules::motion_after(missile.motion, age).place;
    auto motion = d2d::rules::MotionRecord{ .position = { place[0], place[1], place[2] }, .velocity = velocity, .limit = missile.motion.limit, .until_over = missile.motion.until_over, .from = age };
    return missile.motion = motion;
}

// FUN_004cd540: `row` from the subtile (at_x, at_y) off the missile's, sent (to_x, to_y) on from there; nowhere, a flier
// goes by the facing of what laid it (FUN_004c51e0).
Missile& lay(const ClientMissiles& client, const Missile& from, const Row& row, int at_x = 0, int at_y = 0, int to_x = 0, int to_y = 0) {
    static constexpr std::array<int, 8> kOnX{ 0, -1, -2, -1, 0, 1, 2, 1 }, kOnY{ 2, 1, 0, -1, -2, -1, 0, 1 };
    const float x = at_x == 0 && at_y == 0 ? from.x : centre(subtile(from.x) + at_x), y = at_x == 0 && at_y == 0 ? from.y : centre(subtile(from.y) + at_y);
    auto& made = client.laid.emplace_back(missile_from(from, row, x, y, 0, 0, client.now_ms));
    made.visual_only = true;
    made.target_x = from.target_x; made.target_y = from.target_y;
    if (row.vel <= 0) return made;
    const auto facing = std::size_t(from.dir >> 3 & 7);
    made.way_x = to_x != 0 || to_y != 0 ? to_x : kOnX[facing];
    made.way_y = to_x != 0 || to_y != 0 ? to_y : kOnY[facing];
    paced(made, d2d::rules::missile_velocity(row.vel, row.vel_lev, from.level));
    made.dir = missile_facing(x, y, float(made.way_x), float(made.way_y));
    made.aim_at = offset_target(x, y, made.way_x, made.way_y);
    return made;
}

void lasts(Missile& made, int frames) { made.dies = made.born + std::uint32_t(std::max(frames, 1)) * 40; }
void turned(const ClientMissiles& client, Missile& made) { made.dir = seed_of(client, made)(64); }   // flag 0x2000
bool free_at(const ClientMissiles& client, const Missile& missile, int off_x, int off_y, std::uint16_t mask) {
    return !client.level.blocked(centre(subtile(missile.x) + off_x), centre(subtile(missile.y) + off_y), mask);
}
void quakes(const ClientMissiles& client, const d2d::rules::Quake& quake) {
    if (client.quakes) client.quakes->push_back(quake);
}

// The control a piece belongs to.
const Missile* control_of(const ClientMissiles& client, int clt_do) {
    if (!client.flying) return nullptr;
    const auto found = std::ranges::find_if(*client.flying, [&](const Missile& other) { return other.info && other.info->clt_do == clt_do; });
    return found == client.flying->end() ? nullptr : &*found;
}

// FUN_004d6680, FUN_004d19d0 (do 38, hfcontrol: the Hellforge): fourteen shards thrown out ten frames on.
void hellforge(const ClientMissiles& client, Missile& control) {
    static constexpr std::array<std::pair<int, int>, 14> kSpots{ { { -4, 6 }, { 2, 4 }, { 4, -4 }, { -3, -2 }, { -2, 1 }, { 3, 7 }, { 5, 0 }, { -3, 3 }, { -5, -4 }, { 5, -3 }, { -6, 4 }, { -1, -5 }, { 0, 5 }, { 6, -3 } } };
    const auto* shard = row_of(control, 0);
    if (!shard || age_of(client, control) != 10) return;
    for (const auto& [off_x, off_y] : kSpots) {
        const int across = std::abs(off_x), along = std::abs(off_y), apart = (off_x >= off_y ? across + 2 * along : along + 2 * across) >> 1;
        auto& piece = lay(client, control, *shard, 0, 0, off_x, off_y);
        lasts(piece, shard->range * apart / 6);
        toss(client.level, piece, 0);
        piece.clt_count[1] = seed_of(client, control)(35) + 10;
    }
    quakes(client, { 4, 80, 80, 400 });
}

// FUN_004d65e0, FUN_004d16c0 (do 40, the shards as they lie): a soul each time its count is out, the next 10..44 frames on.
void forge_souls(const ClientMissiles& client, Missile& shard) {
    if (shard.clt_count[1] == 0) {
        if (const auto* soul = row_of(shard, 0)) lay(client, shard, *soul).motion.velocity = { 0, 0, 2 };
        shard.clt_count[1] = seed_of(client, shard)(35) + 10;
    }
    --shard.clt_count[1];
}

// FUN_004d6590 (do 41, a soul): from its eighth frame it speeds up, its picture at half the rate, and from the 35th at twice
// that, so as it began.
void forge_soul(const ClientMissiles& client, Missile& soul) {
    const int age = age_of(client, soul), rate = soul.anim_rate != 0 ? soul.anim_rate : soul.info->anim_speed * 16;
    if (age == 8) {
        moved(client, soul, soul.motion.velocity).pull = 0x100;
        soul.anim_rate = rate >> 1;
    } else if (age == 35) soul.anim_rate = rate * 2;
}

// FUN_004d7710, FUN_004d2190, FUN_004d2400 (do 62, nehlithakcontrol): two pieces a frame, bone (the four after it by number) or swoosh,
// which go round it (missile_flight.hpp `circle`); lightning from the 60th; the hole at the 25th. Rows: the swoosh, the bones, the
// lightning, the hole's light, the hole.
void nihlathak_torn(const ClientMissiles& client, Missile& control) {
    if (control.info->clt_rows.size() < 8) return;
    auto& seed = seed_of(client, control);
    const int age = age_of(client, control);
    for (int swirl = 0; swirl < 2; ++swirl) {
        const int height = seed(125), way = seed(4), pick = seed(30);
        const int off_x = way == 0 ? 1 : way == 2 ? -1 : 0, off_y = way == 1 ? 1 : way == 3 ? -1 : 0;
        const auto* row = row_of(control, pick < 4 ? std::size_t(pick) + 1 : 0);
        if (!row) continue;
        auto& piece = lay(client, control, *row, off_x, off_y, off_y, -off_x);
        piece.target_x = control.x; piece.target_y = control.y;
        piece.motion.position = { 0, 0, height };
    }
    if (age > 60 && age % 20 == 0) {
        int off_x = 20 - seed(40);
        const int off_y = 20 - seed(40);
        if (off_x == 0 && off_y == 0) off_x = seed(19) + 1;
        if (const auto* bolt = row_of(control, 5)) lay(client, control, *bolt, 0, 0, off_x, off_y).motion.position = { 0, 0, -10 };
    }
    if (age == 25)
        for (const std::size_t which : { 6, 7 }) if (const auto* row = row_of(control, which)) lay(client, control, *row, 2, 2);
}

// FUN_004d2520: a piece of the roof at the spot, if it's free. `rows`: where the control keeps the three.
void roof_falls(const ClientMissiles& client, Missile& control, int off_x, int off_y, std::size_t rows) {
    if (!free_at(client, control, off_x, off_y, 0x01)) return;
    const auto* row = row_of(control, rows + std::size_t(seed_of(client, control)(3)));
    if (!row) return;
    auto& piece = lay(client, control, *row, off_x, off_y);
    turned(client, piece);
    lasts(piece, 25);
    piece.motion.position = { 0, 0, 250 };
    piece.motion.velocity = { 0, 0, -10 };
    piece.anim_rate = 0x80;
}

// FUN_004d7930 (do 64, baalfx control), by its frames left: the spirits that stream out of him, told to go (clt_count[0] 2) with
// 210 left; the swirl and the three heads; the roof about Tyrael (target_x, target_y) once he has come (clt_count[1]).
void baal_ends(const ClientMissiles& client, Missile& control) {
    const int left = frames_left(client, control);
    auto& seed = seed_of(client, control);
    if (left > 270 && left <= 420 && left % 5 == 0) {          // 0x6db908's later rows are never reached
        static_cast<void>(seed.next());
        const int off_x = seed(40) - 20, off_y = seed(40) - 20;
        if (const auto* spirit = row_of(control, 0)) lay(client, control, *spirit, 0, 0, off_x, off_y).turn = int(client.now_ms / 40 & 2);
    }
    control.clt_count[0] = left < 210 ? 2 : 1;
    struct Sight { int left; std::size_t row; int off; };
    for (const auto& [when, which, off] : { Sight{ 325, 4, 0 }, Sight{ 375, 3, 0 }, Sight{ 425, 2, 0 }, Sight{ 450, 1, 1 } })
        if (const auto* row = row_of(control, which); row && left == when) lay(client, control, *row, off, off);
    if (control.clt_count[1] == 0) return;
    const int off_x = seed(10) - 5 + subtile(control.target_x) - subtile(control.x);
    const int off_y = seed(10) - 5 + subtile(control.target_y) - subtile(control.y);
    roof_falls(client, control, off_x, off_y, 5);
}

// FUN_004d7e00 (do 65, a spirit): it starts one frame in ten, half of them rising, goes round him (half the other way), and leaves
// for the act's subtile (0x3b1f, 0x170c) once told, one in twenty-five a frame.
void baal_spirit(const ClientMissiles& client, Missile& spirit) {
    const auto* control = control_of(client, 64);
    auto& seed = seed_of(client, spirit);
    auto& state = spirit.clt_count[1];
    if (const int told = control ? control->clt_count[0] : 0; told != state && told >= 2 && seed(25) == 0) {
        state = told;
        aimed(spirit, 0x3b1f - client.level.world_x * 5 - subtile(spirit.x), 0x170c - client.level.world_y * 5 - subtile(spirit.y));
        paced(spirit, 0xf00);
    } else if (state == 0) {
        if (seed.next() % 10 != 0) return;
        state = 1;
        paced(spirit, 0xf00);
        if (seed(2) != 0) moved(client, spirit, { 0, 0, 1 });
    } else if (state == 1 && control) {
        const int off_x = subtile(control->x) - subtile(spirit.x), off_y = subtile(control->y) - subtile(spirit.y), side = spirit.turn != 0 ? -1 : 1;
        if (off_x != 0 || off_y != 0) aimed(spirit, side * off_y, -side * off_x);
    }
}

// FUN_004d2610 (do 66, worldstone shake, on its player): a quake on its first frame and one in 64, the roof one in ten.
void worldstone_shakes(const ClientMissiles& client, Missile& control) {
    auto& seed = seed_of(client, control);
    if (control.clt_count[0] == 0 || (seed.next() & 0x3f) == 0) {
        quakes(client, { 6, 2000, 3000, 2000 });
        control.clt_count[0] = 1;
    }
    if (seed.next() % 10 != 0) return;
    const int off_x = seed(60) - 30, off_y = seed(60) - 30;
    roof_falls(client, control, off_x, off_y, 0);
}

// FUN_004d8000, FUN_004d2990 (do 54, anya center): the magic, steam over the block and vents round it. Rows: 532, 597, 615, 616.
void anya_thaws(const ClientMissiles& client, Missile& control) {
    if (control.info->clt_rows.size() < 4) return;
    const int age = age_of(client, control);
    auto& seed = seed_of(client, control);
    if (age == 0 && row_of(control, 0)) lay(client, control, *row_of(control, 0));
    if (age < 110 && row_of(control, 1))
        for (int puff = 0; puff < (age < 50 ? 8 : age < 80 ? 5 : 1); ++puff) {
            auto& steam = lay(client, control, *row_of(control, 1), 2, 2);
            const int off_x = 50 - seed(100), off_y = 50 - seed(100);
            steam.motion.position = { off_x, off_y, 0 };
            steam.motion.velocity = { 0, 0, seed(8) + 2 };
        }
    if (age == 5) quakes(client, { 3, 600, 4000, 3000 });
    if (age >= 200 || age % 7 != 0) return;
    for (int tried = 0; tried < 4; ++tried) {
        const int off_x = 17 - seed(34), off_y = 17 - seed(34);
        if ((off_x >= -1 && off_x <= 1 && off_y >= -1) || !free_at(client, control, off_x, off_y, 0x04)) continue;
        for (const std::size_t which : { 2, 3 }) if (const auto* row = row_of(control, which)) lay(client, control, *row, off_x, off_y);
        return;
    }
}

// FUN_004d7690, FUN_004d1fa0, FUN_004cd2d0 (do 61, overseercontrol): a catapult's ball, ice or fire, down near it, from the side
// its boss's MonStats TransLvl names (clt_count[1]); the wait shorter as it goes on.
void overseer_falls(const ClientMissiles& client, Missile& control) {
    if (control.clt_count[0] == 0) {
        auto& seed = seed_of(client, control);
        const auto* row = row_of(control, (seed.next() & 1) != 0 ? 0 : 1);
        const int off_x = seed(20) - 10, off_y = seed(20) - 10, age = age_of(client, control);
        if (row) catapult_fall(lay(client, control, *row, off_x, off_y), control.clt_count[1], 16);
        control.clt_count[0] = age < 150 ? 20 : age < 200 ? 15 : age < 225 ? 10 : age < 375 ? 5 : 25;
    }
    --control.clt_count[0];
}

// FUN_004d6d40 (do 33, taintedsuncontrol), by its frames left: the flashes off the altar, and what it tells the balls (clt_count[0]):
// 2 with 74 left, 3 with 24.
void sun_tainted(const ClientMissiles& client, Missile& control) {
    const int left = frames_left(client, control);
    auto& seed = seed_of(client, control);
    if (const int every = left > 350 ? 10 : left > 300 ? 5 : left > 200 ? 4 : 3; left > 175 && left % every == 0) {
        const int across = seed(10) - 5, along = seed(10) - 5;
        const int off_x = std::abs(across) < 2 ? 5 : across, off_y = std::abs(along) < 2 ? 5 : along;
        if (const auto* flash = row_of(control, 0)) lay(client, control, *flash, 2 * off_x, 2 * off_y);
    }
    if (left < 75) control.clt_count[0] = left < 25 ? 3 : 2;
}

// FUN_004d6fa0 (do 34, taintedsunball): in to the altar, round it rising, up and then down as it's told, and out.
void sun_ball(const ClientMissiles& client, Missile& ball) {
    const auto* control = control_of(client, 33);
    auto& seed = seed_of(client, ball);
    auto& state = ball.clt_count[1];
    const int told = control ? control->clt_count[0] : 0;
    const int off_x = control ? subtile(control->x) - subtile(ball.x) : 0, off_y = control ? subtile(control->y) - subtile(ball.y) : 0;
    const int across = std::abs(off_x), along = std::abs(off_y), apart = (2 * std::max(across, along) + std::min(across, along)) >> 1;
    int close = int(seed.next() % 5);
    close = close < 2 ? 1 : int(seed.next() % 5);
    if (state == told || told < 2) {
        if (apart < close && state == 0) {
            state = 1;
            moved(client, ball, { 0, 0, 1 });
        } else if (state == 1 && (off_x != 0 || off_y != 0)) {
            aimed(ball, off_y, -off_x);
            paced(ball, 0xa00);
        } else if (state == 3) {
            aimed(ball, off_x, off_y);
            paced(ball, 0x200);
        }
        return;
    }
    state = told;
    if (told == 2) {
        auto& motion = moved(client, ball, { 0, 0, 6 });
        motion.limit = { 0, 0, seed(40) + 170 };
        motion.until_over = true;
        aimed(ball, off_x, off_y);
        paced(ball, 0x300);
    } else if (told == 3) {
        auto& motion = moved(client, ball, { 0, 0, -6 });
        motion.limit = { 0, 0, seed(40) };
        motion.until_over = false;
    } else if (told == 4) {
        auto& motion = moved(client, ball, { 0, 0, 20 });
        motion.limit = { 0, 0, 400 };
        motion.until_over = true;
    }
}

// FUN_004cea00: one of the three rocks of Andariel's roof within `radius`, in four tries; the near ones from twice as high.
void fire_debris(const ClientMissiles& client, Missile& control, int radius) {
    auto& seed = seed_of(client, control);
    const auto* row = row_of(control, std::size_t(seed(int(std::max<std::size_t>(control.info->clt_rows.size(), 1)))));
    for (int tried = 0; tried < 4; ++tried) {
        const int off_x = seed(2 * radius + 1) - radius, off_y = seed(2 * radius + 1) - radius;
        if (off_x * off_x + off_y * off_y > radius * radius || !free_at(client, control, off_x, off_y, 0x01)) continue;
        if (!row) return;
        const int twice = radius == 6 ? 2 : 1;
        auto& rock = lay(client, control, *row, off_x, off_y);
        rock.motion.position = { 0, 0, twice * row->clt_params[0] };
        rock.motion.velocity = { 0, 0, -twice * row->clt_params[1] };
        return;
    }
}

// FUN_004d5310, FUN_004ce650, FUN_004ce850, FUN_004cecc0, FUN_004cc950 (do 29, andycontrol0): the columns of fire that climb over
// her, wider to the 85th frame and closing over the last 50, the fires that run along the floor, the roof. Its quake is QuestQuake::andariel.
void andariel_burns(const ClientMissiles& client, Missile& control) {
    const auto& info = *control.info;
    const int age = age_of(client, control), end = info.range;
    const auto *base = info.clt_sub_info, *runner = info.clt_sub2_info, *column = base ? base->clt_sub_info : nullptr;
    auto& seed = seed_of(client, control);
    const int size = age > 0x1d && age < 0x55 ? (age - 15) / 4 : age > 0x54 && age < end ? 12 - std::max(age - (end - 50), 0) / 4 : 1;
    if (age > 10) {
        const int spread = 7 * size;
        for (int flame = 0; flame < std::min(spread, 8); ++flame) {
            const int off_x = seed(spread) - spread / 2, off_y = seed(spread) - spread / 2, rise = column ? seed(column->clt_params[1]) : 0;
            if (!column) continue;
            auto& made = lay(client, control, *column);
            made.motion.position = { off_x, off_y, column->clt_params[0] };
            made.motion.velocity = { 0, 0, rise };
            made.motion.pull = column->clt_params[2] << 11;
            if (flame == 0 && age == 0x13b) made.birth_sound = base->prog_sound;
        }
        if (age % (size < 3 ? 16 : 2) == 0) {
            const int wide = size < 3 ? 1 : size < 6 ? 2 : size < 9 ? 3 : 4;
            const int off_x = wide > 1 ? seed(wide) - wide / 2 : 0, off_y = wide > 1 ? seed(wide) - wide / 2 : 0;
            if (base) lay(client, control, *base, off_x, off_y);
        }
    }
    if (age % std::max(info.clt_params[0], 1) == 0) {
        int off_x = seed(41) - 20;
        const int off_y = seed(41) - 20;
        if (off_x == 0 && off_y == 0) off_x = seed(20) + 1;
        if (runner) lay(client, control, *runner, 0, 0, off_x, off_y);
    }
    if (age < 116 || age > 314) return;
    if (age >= 201 && age <= 224) {
        fire_debris(client, control, 6);
        fire_debris(client, control, 6);
    } else if (age % 4 == 0) fire_debris(client, control, 20);
}

// FUN_004ce4b0: it comes down from its CltParam1, CltParam2 pixels a frame, and lasts until it's there.
void drops(Missile& bolt) {
    const int height = bolt.info->clt_params[0], fall = bolt.info->clt_params[1];
    if (fall <= 0) return;
    bolt.motion.position = { 0, 0, height };
    bolt.motion.velocity = { 0, 0, -fall };
    lasts(bolt, height / fall);
}

// FUN_004d4bb0 (do 24, cairnstones), by its frames left: bolts about the Cairn Stones (client_shard_drop),
// then one on each stone a frame, and each eighth a spark from every stone to the one it remembers (clt_count[0], by class), which one in
// four makes the next to be remembered, a draw on that stone's client seed. The client's stands on StoneAlpha (LAB_0046aee0) and goes by
// its room's stones; the server's, which d2d draws, is beside StoneLambda.
void cairn_stones(const ClientMissiles& client, Missile& control) {
    constexpr int kStoneAlpha = 17, kStoneLambda = 21, kStoneFrames = 125;
    const auto& stones = client.level.npcs;
    const auto alpha = std::ranges::find(stones, kStoneAlpha, &Npc::object_id);
    if (alpha == stones.end()) return;
    const auto& info = *control.info;
    const auto *bolt = info.clt_sub_info, *spark = info.clt_sub2_info;
    const int age = age_of(client, control), left = frames_left(client, control), first = info.clt_params[0];
    const int from_x = subtile(alpha->x) - subtile(control.x), from_y = subtile(alpha->y) - subtile(control.y);
    if (bolt && left > first && left < info.range - first) {
        const int act_x = client.level.world_x * 5 + subtile(control.x), act_y = client.level.world_y * 5 + subtile(control.y);
        const auto drop = d2d::rules::client_shard_drop(seed_of(client, control), 0, 0, act_x + from_x, act_y + from_y, age, info.clt_params[1], info.clt_params[2]);
        if (drop.spot && free_at(client, control, drop.spot->x - act_x, drop.spot->y - act_y, 0x04)) {
            auto& made = lay(client, control, *bolt, drop.spot->x - act_x, drop.spot->y - act_y);
            turned(client, made);
            drops(made);
        }
    }
    if (left <= first || left >= first + kStoneFrames) return;
    for (const auto& stone : stones) {
        if (stone.object_id < kStoneAlpha || stone.object_id > kStoneLambda || stone.room != alpha->room) continue;
        const int off_x = subtile(stone.x) - subtile(control.x), off_y = subtile(stone.y) - subtile(control.y);
        if (bolt) drops(lay(client, control, *bolt, off_x, off_y));
        if (!spark || left % 8 != 0) continue;
        if (const auto told = std::ranges::find_if(stones, [&](const Npc& other) { return other.object_id == control.clt_count[0] && other.room == alpha->room; }); told != stones.end()) {
            auto& made = lay(client, control, *spark, off_x, off_y);
            const int to_x = subtile(told->x) - subtile(stone.x), to_y = subtile(told->y) - subtile(stone.y);
            if (to_x == 0 && to_y == 0) made.velocity_x = made.velocity_y = 0;
            else aimed(made, to_x, to_y);
            made.aim_at = std::exchange(made.retarget, std::nullopt);
            land_at_aim(made);
            if (told->client_seed(4) != 0) continue;
        }
        control.clt_count[0] = stone.object_id;
    }
}

}  // namespace

bool client_show_do(const ClientMissiles& client, Missile& missile) {
    switch (missile.info->clt_do) {
        case 24: cairn_stones(client, missile); return true;
        case 29: andariel_burns(client, missile); return true;
        case 33: sun_tainted(client, missile); return true;
        case 34: sun_ball(client, missile); return true;
        case 38: hellforge(client, missile); return true;
        case 39: missile.anim_rate = 1; return true;         // FUN_004d6660: its picture held on the first frame
        case 40: forge_souls(client, missile); return true;
        case 41: forge_soul(client, missile); return true;
        case 54: anya_thaws(client, missile); return true;
        case 61: overseer_falls(client, missile); return true;
        case 62: nihlathak_torn(client, missile); return true;
        case 64: baal_ends(client, missile); return true;
        case 65: baal_spirit(client, missile); return true;
        case 66: worldstone_shakes(client, missile); return true;
        default: return false;
    }
}

bool client_show_hit(const ClientMissiles& client, Missile& missile, bool on_unit) {
    const auto& info = *missile.info;
    switch (info.clt_hit) {
        case 9:                                              // FUN_004cf3c0 (holybolt): teethexplode, row 204 whatever row the column names
            if (const auto* puff = row_of(missile, 0); on_unit && missile.holy_puff && info.clt_hit_subs[0] && puff) lay(client, missile, *puff);
            return true;
        case 37: {                                           // FUN_004d1bd0 -> FUN_004d1be4 (radamenthandofgod): its count of holy bolts, on {its frames left, 666}
            const auto* bolt = row_of(missile, 0);
            if (on_unit || !bolt) return true;
            auto& seed = seed_of(client, missile);
            seed = d2d::rules::Rng{ std::uint32_t(missile.clt_count[1]) };
            for (int made = 0; made < missile.clt_count[0]; ++made) {
                int off_x = 0, off_y = 0;
                while (off_x == 0 && off_y == 0) {
                    off_x = int(seed.next() % 20) - 10;
                    off_y = int(seed.next() % 20) - 10;
                }
                lay(client, missile, *bolt, 0, 0, off_x, off_y).bolt = 0;
            }
            return true;
        }
        case 38: {                                           // FUN_004d1d70 (taintedsunflash): the ball it becomes, for as long as the altar's show
            const auto* control = control_of(client, 33);
            const auto* ball = row_of(missile, 0);
            if (on_unit || !control || !ball) return true;
            auto& made = lay(client, missile, *ball, 0, 0, subtile(control->x) - subtile(missile.x), subtile(control->y) - subtile(missile.y));
            turned(client, made);
            lasts(made, frames_left(client, *control));
            return true;
        }
        case 42:                                             // FUN_004d1820 (hffragment1)
            if (const auto* lying = row_of(missile, 0)) lay(client, missile, *lying);
            return true;
        case 43:                                             // FUN_004d1890 (hffragment2): the shard lies there as long as hfcontrol's Range
            if (const auto *lying = row_of(missile, 0), *control = row_of(missile, 1); lying && control) {
                auto& shard = lay(client, missile, *lying);
                lasts(shard, control->range);
                shard.clt_count[1] = seed_of(client, missile)(35) + 10;
            }
            return true;
        case 60:                                             // FUN_004d1240 (nihlithak1): what's left of him, the chips over it
            if (info.clt_hit_subs[0]) lay(client, missile, *info.clt_hit_subs[0]);
            if (info.clt_hit_subs[1]) lay(client, missile, *info.clt_hit_subs[1]).motion.position = { 0, 0, info.clt_hit_pars[0] };
            return true;
        default: return false;
    }
}

}  // namespace d2d::game
