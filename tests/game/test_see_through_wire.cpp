// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What a look adds to the save's bytes crosses the view codec: its ethereal
// layers and Holy Shield's shield (FUN_004db360, FUN_004dad80); a monster's MonProp fade, a pet's effect and a ground item's quality and row.
// Every View goes through it, a local game's too.

#include <gamedata.hpp>
#include <replication.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <string_view>
#include <utility>

using namespace d2d::game;

int main() try {
    GameData game_data;
    game_data.monsters.types.resize(1);
    game_data.fade_states = { "fade" };
    View sent;
    sent.level = &game_data.town;
    sent.gfx.ethereal = 1u << 5;
    View::Pet pet{};
    pet.fade = 1;
    sent.pets.push_back(std::move(pet));
    auto& other = sent.others.emplace_back();
    other.gfx.ethereal = 1u << 7;
    other.gfx.holy_shield = true;
    auto& body = sent.bodies.emplace_back();
    body.gfx.ethereal = 1u << 6;
    auto& corpse = sent.corpses.emplace_back();
    corpse.gfx.ethereal = 0x8001;
    auto& monster = sent.monsters.emplace_back();
    monster.id = 7;
    monster.type = 0;
    monster.props.fade = 2;
    // A ground item's quality, and its row once it's identified (FUN_0062cbe0): its picture's and tint's.
    const auto lie = [&](int quality, int row, bool identified) {
        auto& lying = sent.ground.emplace_back();
        lying.id = int(sent.ground.size());
        lying.item.code = "cm1";
        lying.item.quality = quality;
        (quality == 5 ? lying.item.set_id : lying.item.unique_id) = row;
        lying.item.identified = identified;
    };
    lie(7, 381, true);
    lie(7, 381, false);
    lie(5, 12, true);
    lie(2, -1, true);

    ViewEncoder encoder;
    View received;
    const bool applied = apply_view(game_data, encode_view(game_data, sent, encoder), received);
    assert(applied);
    assert(received.gfx.ethereal == 1u << 5 && !received.gfx.holy_shield);
    assert(received.pets.size() == 1 && received.pets[0].fade == 1);
    assert(received.others.size() == 1 && received.others[0].gfx.ethereal == 1u << 7 && received.others[0].gfx.holy_shield);
    assert(received.bodies.size() == 1 && received.bodies[0].gfx.ethereal == 1u << 6);
    assert(received.corpses.size() == 1 && received.corpses[0].gfx.ethereal == 0x8001);
    assert(received.monsters.size() == 1 && received.monsters[0].props.fade == 2);

    assert(received.ground.size() == 4);
    assert(received.ground[0].item.quality == 7 && received.ground[0].item.unique_id == 381 && received.ground[0].item.code == "cm1");
    assert(received.ground[1].item.quality == 7 && received.ground[1].item.unique_id == -1);
    assert(received.ground[2].item.quality == 5 && received.ground[2].item.set_id == 12 && received.ground[2].item.unique_id == -1);
    assert(received.ground[3].item.quality == 2 && received.ground[3].item.unique_id == -1);

    const std::string_view faded[] = { "holyfire", "fade" }, plain[] = { "holyfire" };
    assert(game_data.fades(faded) && !game_data.fades(plain) && !game_data.fades({}));
    std::printf("OK: see-through layers and fades round-trip the view codec\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
