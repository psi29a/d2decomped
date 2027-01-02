// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The day's clock crosses the view codec, and one out of its range is held to it (as Day::set holds S->C 0x53's):
// the light's colours index by its phase (Day::colour).

#include <gamedata.hpp>
#include <light.hpp>
#include <replication.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <cassert>
#include <climits>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    GameData game_data;
    View sent;
    sent.level = &game_data.town;
    sent.day.phase = 4; sent.day.time = 185 * d2d::rules::kDayScale; sent.day.dimmed = 90; sent.day.environment = 70;
    ViewEncoder encoder;
    View received;
    assert(apply_view(game_data, encode_view(game_data, sent, encoder), received));
    assert(received.day.phase == 4 && received.day.time == sent.day.time && received.day.dimmed == 90 && received.day.environment == 70);

    sent.day.phase = 6; sent.day.time = INT_MAX; sent.day.dimmed = 256; sent.day.environment = 4000;
    assert(apply_view(game_data, encode_view(game_data, sent, encoder), received));
    assert(received.day.phase == 5 && received.day.time == 360 * d2d::rules::kDayScale && received.day.dimmed == 255 && received.day.environment == 255);
    static_cast<void>(received.day.colour(0, 1));

    sent.day.phase = -1; sent.day.time = INT_MIN; sent.day.dimmed = -1; sent.day.environment = -1;
    assert(apply_view(game_data, encode_view(game_data, sent, encoder), received));
    assert(received.day.phase == 0 && received.day.time == 0 && received.day.dimmed == 0 && received.day.environment == 0);
    std::printf("OK: the day's clock crosses the view codec, in its range\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
