// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The lightning at the Cairn Stones as they open (client do 24, components/game/client/shows.cpp) against game.exe's own
// FUN_004d4bb0 and FUN_004ce4b0 (cairn_stones_cases.inc: tools/emu/cairn_stones.py): each piece's row, spot, aim, height,
// fall and frames, the stone remembered, the seeds after. d2d's missile stands off StoneAlpha, so it does here.

#include <ai/units.hpp>
#include <client/missiles.hpp>
#include <ds1.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kAtX = 60, kAtY = 70, kActX = 1000, kActY = 2000;   // StoneAlpha's subtile in the level, and in the act
constexpr std::uint32_t kNow = 1'000'000;
constexpr std::array<std::pair<int, int>, 5> kStones{ { { 0, 0 }, { 3, -2 }, { -4, 1 }, { 2, 5 }, { -3, -6 } } };

float centre(int subtile) { return (float(subtile) + 0.5f) / 5; }
int subtile(float cells) { return int(std::floor(cells * 5)); }

std::string shown(const Missile& piece) {
    const bool flies = piece.info->vel > 0;
    const int aim_x = flies && piece.aim_at ? subtile(piece.aim_at->first) - subtile(piece.x) : 0, aim_y = flies && piece.aim_at ? subtile(piece.aim_at->second) - subtile(piece.y) : 0;
    int frames = int(piece.dies - piece.born) / 40;
    // game.exe's missile maker with flag 0x400: the frames to its aim at its path velocity (three quarters of Vel, 0x4cd6d9), at least one.
    const int velocity = d2d::rules::missile_velocity(piece.info->vel, piece.info->vel_lev, 1);
    if (flies && frames == std::max((std::max(d2d::rules::ai_distance(aim_x, aim_y), 1) << 16) / (velocity << 4), 1)) frames = -2;
    else if (frames == piece.info->range) frames = -1;
    // Under one frame's fall game.exe has 0, which its first step ends as it does 1 (0x4d31cb..0x4d31dd).
    else if (frames == 1 && piece.motion.position[2] < -piece.motion.velocity[2]) frames = 0;
    std::string text = std::to_string(piece.info->id);
    for (const int number : { subtile(piece.x) - kAtX, subtile(piece.y) - kAtY, aim_x, aim_y, piece.motion.position[2], piece.motion.velocity[2], frames }) text += "," + std::to_string(number);
    return text;
}

bool same(const std::string& given, const std::string& pieces, const std::string& after) {
    std::istringstream input(given);
    std::uint32_t low = 0;
    int age = 0, left = 0, told = 0, walls = 0, height = 0, fall = 0, apart = 0;
    if (!(input >> low >> age >> left >> told >> walls >> height >> fall >> apart)) throw std::invalid_argument("no case in: " + given);
    Level level;
    level.ds1 = d2d::ds1::Map(40, 40, 1, 1);
    level.world_x = (kActX - kAtX) / 5; level.world_y = (kActY - kAtY) / 5;
    level.walk.assign(200 * 200, 0);
    for (int y = 0; walls != 0 && y < 200; ++y)
        for (int x = 0; x < 200; ++x)
            if (((kActX - kAtX + x) * 7 + (kActY - kAtY + y) * 13) % 5 < 2) level.walk[std::size_t(y) * 200 + std::size_t(x)] = 0xffff;
    const auto place = [&](int object_id, int off_x, int off_y, int room) {
        auto& npc = level.npcs.emplace_back();
        npc.object_id = object_id; npc.room = room;
        npc.x = centre(kAtX + off_x); npc.y = centre(kAtY + off_y);
        npc.client_seed.low = low ^ std::uint32_t(object_id); npc.client_seed.high = 666;
        npc.client_seeded = true;
    };
    place(16, 9, 9, 3);
    for (std::size_t stone = 0; stone < kStones.size(); ++stone) place(17 + int(stone), kStones[stone].first * apart, kStones[stone].second * apart, 3);
    place(22, 9, 9, 3);
    place(18, 1, 1, 4);                                    // one of another room's
    GameData::MissileInfo control_row, bolt, spark;
    bolt.id = 384; bolt.range = 1000; bolt.clt_params = { height, fall, 0, 0, 0 };
    spark.id = 290; spark.range = 1000; spark.vel = 20;
    control_row.id = 288; control_row.range = 300; control_row.clt_do = 24; control_row.clt_params = { 40, 2, 17, 0, 0 };
    control_row.clt_sub_info = &bolt; control_row.clt_sub2_info = &spark;
    Missile control;
    control.info = &control_row;
    control.x = centre(kAtX + 11); control.y = centre(kAtY - 4);
    control.born = kNow - std::uint32_t(age) * 40; control.dies = kNow + std::uint32_t(left) * 40;
    control.client_seed.low = low; control.client_seed.high = 666;
    control.client_seeded = true;
    control.clt_count[0] = told;
    std::vector<Missile> laid;
    std::vector<int> undrawn;
    client_missile_do({ level, kNow, laid, undrawn }, control);
    std::string made, end = std::to_string(control.clt_count[0]) + " " + std::to_string(control.client_seed.low);
    for (const auto& piece : laid) made += (made.empty() ? "" : " ") + shown(piece);
    for (const auto& npc : level.npcs)
        if (npc.room == 3 && npc.object_id >= 17 && npc.object_id <= 21) end += " " + std::to_string(npc.client_seed.low);
    if (made == pieces && end == after) return true;
    std::printf("%s\ngame.exe %s | %s\nd2d      %s | %s\n", given.c_str(), pieces.c_str(), after.c_str(), made.c_str(), end.c_str());
    return false;
}

}  // namespace

int main() try {
    static constexpr std::array<const char*, 3> kCases[] = {
#include "cairn_stones_cases.inc"
    };
    int differ = 0;
    for (const auto& [given, pieces, after] : kCases) differ += int(!same(given, pieces, after));
    std::printf("%zu cases, %d differ\n", std::size(kCases), differ);
    return differ == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cairn_stones: %s\n", error.what());
    return 1;
}
