// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Telekinesis's do (FUN_005c98f0) as game.exe ran it (tools/emu/telekinesis_do.py): through Fight::spot on the
// real row, the draws it takes from the caster's seed (a corpse cast at takes them too: the do asks only who
// is hostile), whether it knocks back and the lightning it deals.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>

using namespace d2d::game;

namespace {

constexpr int kTelekinesis = 43, kLife = 100000;

struct Case { int level; std::uint32_t seed; int dead, knockback, damage; std::uint32_t low, high; };

constexpr Case kCases[] = {
#include "../telekinesis_do_cases.inc"
};

}  // namespace

int main() try {
    namespace fs = std::filesystem;
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    d2d::rules::Rng rng{ 7 };
    Character character;
    const auto made = new_character(*data, 1, "Headless", false, true, rng);
    character.character_class = 1;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world{ &*data, -1, -1 };
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;
    auto& actor = *world.actor;
    const auto* skill = data->skills.get(kTelekinesis);
    assert(skill && skill->srvdofunc == d2d::rules::ServerDoFunction::kTelekinesis);
    const auto& types = data->monsters.types;
    const auto knocked_type = std::ranges::find_if(types, [](const auto& type) { return type.can_get_hit && type.can_knock_back; });
    assert(knocked_type != types.end());
    std::uint32_t now = 1000 * kTickMs;
    int failed = 0;
    for (const auto& want : kCases) {
        const int level = want.level;
        fight.skill_level = [level](int) { return level; };
        fight.skill_base = fight.skill_level;
        fight.monsters.clear();
        auto& target = fight.monsters.emplace_back();
        target.type = int(knocked_type - types.begin());
        target.id = 7;
        target.stats.hit_points = kLife;
        target.hit_points = want.dead ? 0 : kLife;
        target.mode = want.dead ? "DD" : "NU";
        target.unit.x = actor.player.x + 2;
        target.unit.y = actor.player.y;
        const float stood_x = target.unit.x, stood_y = target.unit.y;
        actor.attack_mon = 0;
        actor.seed = d2d::rules::Rng(want.seed);
        now += kTickMs;
        fight.spot(*skill, now, fight.player_caster(kTelekinesis));
        const int lost = want.dead ? 0 : kLife - fight.monsters[0].hit_points;
        const bool seed_ok = actor.seed.low == want.low && actor.seed.high == want.high;
        // The record's damage is in 256ths; life loses its whole points and at most one carried from the fraction.
        const bool life_ok = want.dead ? fight.monsters[0].hit_points == 0 : lost >= (want.damage >> 8) && lost <= ((want.damage + 255) >> 8);
        // A corpse is rolled for but stays as it lies.
        const bool knocked = fight.monsters[0].mode == "KB";
        const bool knock_ok = want.dead ? fight.monsters[0].mode == "DD" && fight.monsters[0].unit.x == stood_x && fight.monsters[0].unit.y == stood_y
                                        : knocked == (want.knockback != 0);
        if (!seed_ok || !life_ok || !knock_ok) {
            if (failed++ < 8)
                std::printf("level %d seed %u dead %d: seed %u/%u, game.exe %u/%u; lost %d, record %d/256; knockback %d, game.exe %d\n", want.level,
                            want.seed, want.dead, actor.seed.low, actor.seed.high, want.low, want.high, lost, want.damage, int(knocked), want.knockback);
        }
    }
    // A converted monster isn't hostile: no roll, no blow, alive or dead (the oracle's `hostile` gate).
    for (const bool dead : { false, true }) {
        auto& target = fight.monsters[0];
        target.align = 2;
        target.hit_points = dead ? 0 : kLife;
        target.mode = dead ? "DD" : "NU";
        actor.attack_mon = 0;
        actor.seed = d2d::rules::Rng(1234);
        now += kTickMs;
        fight.spot(*skill, now, fight.player_caster(kTelekinesis));
        if (actor.seed.low == 1234 && fight.monsters[0].hit_points == (dead ? 0 : kLife) && fight.monsters[0].mode == (dead ? "DD" : "NU")) continue;
        ++failed;
        std::printf("a converted monster (dead %d) is rolled for: seed %u\n", int(dead), actor.seed.low);
    }
    if (failed) { std::printf("%d of %zu differ\n", failed, std::size(kCases) + 2); return 1; }
    std::printf("OK: %zu Telekinesis dos as game.exe\n", std::size(kCases));
    return 0;
} catch (const std::exception& error) {
    std::printf("FAIL: %s\n", error.what());
    return 1;
}
