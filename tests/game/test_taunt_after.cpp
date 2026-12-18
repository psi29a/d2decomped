// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What Taunt (do 71, FUN_005d8570) leaves on the monster it takes.
// `--taunt-after` is the d2d side of tools/emu/taunt_after.py: it reads its
// cases (`align prior held level pending chase w1 w2 w3`) and prints each
// with `| special think path frames w1 w2 w3`: the monster's special AI, its
// think (`own`, `other` or `sN`), its path target (Monster::chase: `caster`
// the player's foe, `merc` the merc's, `-` none), the frames to its next
// think and its AI words after Fight::spot. The monster is a Zombie the
// player cast at (attack_mon) with the case's state before: nothing (prior
// 0), Dim Vision's at level `held` (special 10), Howl's Terror (skill 77
// level 1, special 11) or Taunt's own at level `held` (special 12).
// Typed-in rows (test_data.hpp); no game data. Without arguments, fixed
// cases.

#include <ai/units.hpp>
#include <case_input.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monsters.hpp>
#include <outdoor.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

using namespace d2d::game;

namespace {

constexpr int kTaunt = 137, kDimVision = 71, kTerror = 77, kZombie = 1, kMapTiles = 100;

// A case (tools/emu/taunt_after.py): the monster's alignment, what it carries before, that state's level,
// Taunt's level, the frames to its queued think, its path target (0 none, 1 the merc) and its AI words.
struct Case { int align = 0, prior = 0, held = 1, level = 1, pending = 1, chase = 0; std::array<int, 3> words{}; };
// What the do leaves: special AI, think (0 own, -1 other, else the special row), path target (0 none, 1 the
// merc, 2 the caster), frames to its next think and the words.
struct After {
    int special = 0, think = 0, path = 0, frames = 0;
    std::array<int, 3> words{};
    bool operator==(const After&) const = default;
};

d2d::test::TestData rows() {
    d2d::test::TestData test;
    auto& taunt = test.skill(kTaunt, "Taunt");
    taunt.auratarget = "taunt";
    taunt.srvdofunc = d2d::rules::ServerDoFunction::kTaunt;
    auto& dim = test.skill(kDimVision, "Dim Vision");
    dim.auratarget = "dimvision";
    dim.srvdofunc = d2d::rules::ServerDoFunction::kCurse;
    test.skill(kTerror, "Terror").auratarget = "terror";
    for (const char* curse : { "taunt", "dimvision", "terror" }) test.state(curse, true);
    auto& zombie = test.monster(kZombie, "zombie1");
    zombie.can_walk = true;
    zombie.switch_ai = true;
    zombie.ai_name = "Zombie";
    return test;
}

// One open level of one room, the player on it.
struct Scene {
    d2d::test::TestData test = rows();
    World world{ &test.data, -1, -1 };
    Level open;
    std::uint32_t now = 400000;
    int level = 1;

    Scene() {
        open.ds1 = d2d::ds1::Map(kMapTiles, kMapTiles, 1, 1);
        open.walk.assign(std::size_t(kMapTiles * 5 * kMapTiles * 5), 0);
        open.rooms.push_back(d2d::drlg::Outdoor::RoomSeed{ .x = 0, .y = 0, .width = kMapTiles, .height = kMapTiles });
        world.level = &open;
        world.fight.enter(&open);
        world.fight.skill_level = [this](int id) { return id == kTaunt ? level : 0; };
    }

    After cast(const Case& input) {
        auto& fight = world.fight;
        auto& actor = *world.actor;
        now += 400000;
        fight.monsters.clear();
        auto& monster = fight.monsters.emplace_back();
        monster.type = kZombie;
        monster.id = 900;
        monster.stats.hit_points = monster.hit_points = 100;
        monster.mode = "NU";
        monster.unit.x = monster.unit.y = (200.0f + 0.5f) / 5;
        monster.align = input.align;
        const std::uint32_t held_until = now + 100000;
        if (input.prior == 10) monster.curse = { kDimVision, input.held, held_until, true };
        if (input.prior == 11) monster.curse = { kTerror, 1, held_until, false };
        if (input.prior == 12) monster.curse = { kTaunt, input.held, held_until, true };
        monster.special = input.prior;
        monster.ai_state = input.words[0]; monster.ai_state2 = input.words[1]; monster.ai_state3 = input.words[2];
        monster.thought_ms = now - 40;
        monster.next_act = now + std::uint32_t(input.pending) * 40;
        monster.chase = input.chase ? fight.merc_foe_id() : -1;   // by Foe::id: the merc
        actor.player.x = actor.player.y = (204.0f + 0.5f) / 5;
        actor.attack_mon = 0;
        level = input.level;
        fight.spot(*test.data.skills.get(kTaunt), now, fight.player_caster(kTaunt));
        const auto& after = fight.monsters[0];
        return { after.special, after.other ? -1 : after.special, after.chase == fight.player_foe_id() ? 2 : after.chase == fight.merc_foe_id() ? 1 : 0,
                 int((after.next_act - now) / 40), { after.ai_state, after.ai_state2, after.ai_state3 } };
    }
};

bool read_case(const std::string& line, Case& out) {
    std::istringstream fields(line);
    return d2d::test::read_in(fields, out.align, 0, 1) && d2d::test::read_in(fields, out.prior, 0, 12)
           && (out.prior == 0 || out.prior == 10 || out.prior == 11 || out.prior == 12) && d2d::test::read_in(fields, out.held, 1, 99)
           && d2d::test::read_in(fields, out.level, 1, 99) && d2d::test::read_in(fields, out.pending, 1, 60)
           && d2d::test::read_in(fields, out.chase, 0, 1) && d2d::test::read_in(fields, out.words[0], 0, 1000)
           && d2d::test::read_in(fields, out.words[1], 0, 1000) && d2d::test::read_in(fields, out.words[2], 0, 1000);
}

// --taunt-after: reads taunt_after.py's cases and prints each with what the do leaves.
int after_cases() {
    Scene scene;
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        Case input;
        if (!read_case(line, input)) {
            std::fprintf(stderr, "malformed case: %s\n", line.c_str());
            return 1;
        }
        const auto after = scene.cast(input);
        const std::string think = after.think < 0 ? "other" : after.think == 0 ? "own" : "s" + std::to_string(after.think);
        constexpr std::array<const char*, 3> kPath{ "-", "merc", "caster" };
        std::printf("%s | %d %s %s %d %d %d %d\n", line.c_str(), after.special, think.c_str(), kPath[std::size_t(after.path)], after.frames,
                    after.words[0], after.words[1], after.words[2]);
    }
    return 0;
}

// game.exe's answers (tools/emu/taunt_after.py inc): the case, then what the do leaves.
struct FrozenCase { Case input; After after; };

const std::vector<FrozenCase> kFrozen = {
#include "../taunt_after_cases.inc"
};

// The fixed cases: a taken put puts the monster on special AI 12 (FUN_005c34b0, 0x5c34fc); put or not, it thinks
// next frame with the caster its path target (0x5d8728..0x5d874b); a refused put (neutral, 0x5c35e4; a higher
// Taunt held) leaves its AI and words.
int checks() {
    Scene scene;
    const After fresh = scene.cast({ .prior = 0, .level = 3, .pending = 9, .words = { 4, 5, 6 } });
    assert((fresh == After{ 12, 12, 2, 1, { 0, 0, 0 } }));
    const After neutral = scene.cast({ .align = 1, .prior = 0, .level = 3, .pending = 9, .chase = 1, .words = { 4, 5, 6 } });
    assert((neutral == After{ 0, 0, 2, 1, { 4, 5, 6 } }));
    const After higher = scene.cast({ .prior = 12, .held = 9, .level = 3, .pending = 9, .words = { 4, 5, 6 } });
    assert((higher == After{ 12, 12, 2, 1, { 4, 5, 6 } }));
    const After howled = scene.cast({ .prior = 11, .level = 3, .pending = 9, .words = { 4, 5, 6 } });
    assert((howled == After{ 12, 12, 2, 1, { 0, 0, 0 } }));
    for (const auto& frozen : kFrozen) assert(scene.cast(frozen.input) == frozen.after);   // game.exe's answer
    std::puts("OK: Taunt's monster goes on special AI 12 at the caster, thinking next frame (FUN_005d8570, FUN_005c34b0)");
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--taunt-after") return after_cases();
    return checks();
} catch (const std::exception& error) {
    std::printf("test_taunt_after: %s\n", error.what());
    return 1;
}
