// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The weapon switch (FUN_005616a0) forgets what the hand-skill pass kept:
// FUN_006231a0 / FUN_00623120 (0x56174f, 0x56175d) reset both throwing-potion
// kept skills (player data +0x74 / +0x70) to Attack and the kept weapon
// (+0x90) to none, then FUN_00622f80 / FUN_00622ff0 keep the pair in use for
// the other set. Made-up rows (test_data.hpp): the rule, not the game's numbers.

#include <protocol.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

using namespace d2d::game;

int main() try {
    d2d::test::TestData test;
    constexpr int kAttack = 0, kThrow = 2, kInnerSight = 8;
    test.skill(kAttack, "Attack").leftskill = true;
    test.skill(kThrow, "Throw").leftskill = true;
    test.skill(kInnerSight, "Inner Sight");
    World world(&test.data, -1, -1);
    auto& actor = *world.actor;
    auto& header = actor.character.header;
    actor.character.expansion = true;
    header.left_skill = kThrow;
    header.right_skill = kInnerSight;
    header.left_swap = header.right_swap = kAttack;
    actor.kept_left = kInnerSight;                            // what a throwing potion took the place of
    actor.kept_right = kThrow;
    actor.kept_weapon = 5;                                    // a unit id ReEquip would put back on
    constexpr std::uint32_t now = 1000;
    world.apply(cmd::SwapWeapons{}, now);
    assert(actor.kept_left == std::uint32_t(kAttack) && actor.kept_right == std::uint32_t(kAttack));
    assert(actor.kept_weapon == 0);
    assert(header.left_swap == std::uint32_t(kThrow) && header.right_swap == std::uint32_t(kInnerSight));   // the pair in use, kept
    std::puts("OK: FUN_005616a0's switch clears the kept hand skills and the kept weapon");
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
