// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// No weapon switch while a skill's in use: C->S 0x60 (FUN_0054ce70) does
// nothing while the player has a current skill (FUN_00620250), which a skill
// holds from its start to its mode's end (tools/emu/plrmsg_verbs.py). The
// lead and a second player alike. The walk up to a skill's target holds no
// skill (FUN_00548a50 starts it with skill 0 and FUN_0057f090 clears the used
// one; tools/emu/skill_walk_hold.py), so it switches. Made-up data (test_data.hpp).

#include <gamedata.hpp>
#include <protocol.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

// Each skill mode refuses the switch (FUN_0054ce70), no skill takes it, the walk up to a target included.
int main() try {
    d2d::test::TestData test;
    test.skill(0, "Attack").leftskill = true;
    World world(&test.data, -1, -1);
    World::Player& second = world.add_player();
    constexpr std::uint32_t now = 1000;
    for (World::Player* player : { world.players.front().get(), &second }) {
        world.act_as(*player);
        auto& header = player->character.header;
        player->character.expansion = true;
        for (const int mode : { kModeA1, kModeA2, kModeSC, kModeTH, kModeKK, kModeS1, kModeS3, kModeS4, kModeSQ }) {
            player->pmode = mode;
            const auto set = header.weapon_set;
            world.apply(cmd::SwapWeapons{}, now);
            assert(header.weapon_set == set);
        }
        for (const int mode : { -1, static_cast<int>(kModeBL) }) {   // no skill: standing, a block
            player->pmode = mode;
            const auto set = header.weapon_set;
            world.apply(cmd::SwapWeapons{}, now);
            assert(header.weapon_set != set);
        }
        // On the way to a skill's target (FUN_00548a50): the switch goes through and the walk stays.
        player->pmode = -1;
        player->attack_mon = 7;
        player->attack_skill = 0;
        player->player.walking = true;
        const auto set = header.weapon_set;
        world.apply(cmd::SwapWeapons{}, now);
        assert(header.weapon_set != set && player->attack_mon == 7 && player->player.walking);
    }
    std::puts("OK: FUN_0054ce70 takes no weapon switch mid-skill");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
