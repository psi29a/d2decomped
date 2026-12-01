// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The shipped rows' damage functions (pSrvDmgFunc, FUN_005adf10) through the fight: Ice Blast and Ice Arrow
// freeze, War Cry, Shock Wave and Twister stun, Fire Arrow's and Lightning Bolt's physical turns, and Molten
// Boulder's hit 47 (FUN_005ac550) bursts on a large monster alone. The functions themselves are
// test_missile_damage's, against game.exe. Needs the 1.14d data.

#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skill_text.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <string>
#include <tuple>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

constexpr std::uint32_t kNow = 100000;

struct Range {
    const GameData& data;
    World& world;

    // A fresh monster of `id` beside the player, with no resistances and life to spare.
    Monster& target(const std::string& id) {
        auto& monsters = world.fight.monsters;
        monsters.clear();
        auto& added = monsters.emplace_back();
        added.type = data.monsters.row(id);
        assert(added.type >= 0);
        added.id = 90000;
        added.stats.level = 1;
        added.stats.hit_points = added.hit_points = 30000;
        added.unit.x = world.actor->player.x + 2;
        added.unit.y = world.actor->player.y;
        return added;
    }

    // `row`, a missile of `skill` at `level`, strikes it; true when it ends there.
    bool hit(const std::string& row, const std::string& skill, int level, std::uint32_t seed = 9) {
        Missile missile;
        missile.info = &data.missiles.at(row);
        missile.skill = data.skills.by_name.at(skill);
        missile.level = level;
        missile.friendly = true;
        missile.caster = world.actor->id;
        missile.x = world.actor->player.x + 2;
        missile.y = world.actor->player.y;
        missile.seed = d2d::rules::Rng{ seed };
        missile.struck = std::make_shared<std::vector<int>>();
        return world.fight.skill_missile_hits(missile, 0, kNow);
    }

    int percent(const std::string& row, const std::string& skill, int level) const {
        const auto& info = data.missiles.at(row);
        assert(info.dmg_calc >= 0);
        return skill_text::miss_operand(data, {}, data.skills.by_name.at(skill), info.id, info.dmg_calc, level);
    }
};

// Frames from kNow to a state's end, 0 when it is over.
std::uint32_t frames(std::uint32_t until) { return until > kNow ? (until - kNow) / 40 : 0; }

void cold_checks(Range& range) {
    const auto& ice = *range.data.skills.get(range.data.skills.by_name.at("Ice Blast"));
    const int length = d2d::rules::elem_length(range.data.skills, ice, {}, 3);
    const auto& frozen = range.target("zombie1");
    range.hit("iceblast", "Ice Blast", 3);
    assert(frames(frozen.frozen_until) == std::uint32_t(length / range.data.freeze_divisor[0]));
    assert(frames(frozen.chill_until) == 0);                        // FUN_005ad290 clears the chill
    const auto& shot = range.target("zombie1");
    range.hit("icearrow", "Ice Arrow", 1);
    assert(frames(shot.frozen_until) > 0);
    const auto& chilled = range.target("zombie1");
    range.hit("coldarrow", "Cold Arrow", 1);
    assert(frames(chilled.frozen_until) == 0);
    std::puts("OK: Ice Blast and Ice Arrow freeze, Cold Arrow doesn't");
}

void stun_checks(Range& range) {
    for (const auto& [row, skill, level, want] : { std::tuple{ "warcry", "War Cry", 1, 25u }, std::tuple{ "warcry", "War Cry", 4, 40u },
                                                   std::tuple{ "shockwave", "Shock Wave", 2, 55u }, std::tuple{ "twister", "Twister", 7, 10u } }) {
        const auto& struck = range.target("zombie1");
        range.hit(row, skill, level);
        assert(frames(struck.stunned_until) == want);
        assert((struck.hit_class & 0x60) == 0x60);
    }
    std::puts("OK: War Cry, Shock Wave and Twister stun");
}

void move_checks(const Range& range) {
    assert(range.percent("firearrow", "Fire Arrow", 1) == 3 && range.percent("firearrow", "Fire Arrow", 5) == 11);
    assert(range.percent("magicarrow", "Magic Arrow", 4) == 4);
    assert(range.percent("coldarrow", "Cold Arrow", 2) == 5);
    assert(range.percent("lightningjavelin", "Lightning Bolt", 1) == 100 && range.percent("lightningjavelin", "Lightning Bolt", 20) == 100);
    std::puts("OK: the arrows' shares by level, Lightning Bolt's whole physical");
}

// Molten Boulder: the burst's fires on a large monster, none on another, which it may knock back.
void boulder_checks(Range& range) {
    auto& types = range.world.fight.game_data->monsters.types;
    const auto large = std::ranges::find_if(types, [](const auto& type) { return type.large && type.can_get_hit && !type.id.empty(); });
    const auto plain = std::ranges::find_if(types, [](const auto& type) { return !type.large && !type.small && type.can_get_hit && type.can_knock_back; });
    assert(large != types.end() && plain != types.end());
    auto& fight = range.world.fight;
    fight.pending.clear();
    range.target(large->id);
    const bool ended = range.hit("moltenboulder", "Molten Boulder", 2);
    assert(ended);
    assert(!fight.pending.empty());
    fight.pending.clear();
    int knocked = 0;
    for (std::uint32_t seed = 1; seed <= 100; ++seed) {
        const auto& struck = range.target(plain->id);
        const bool stopped = range.hit("moltenboulder", "Molten Boulder", 2, seed * 7919);
        assert(!stopped);
        assert(struck.hit_points < 30000);
        knocked += int(struck.mode == "KB");
    }
    assert(fight.pending.empty());
    assert(knocked > 25 && knocked < 75);                           // dParam2 50 %
    std::printf("OK: Molten Boulder bursts on a large monster, rolls through others (%d of 100 knocked back)\n", knocked);
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) { std::puts("FAIL: load_game_data failed"); return 1; }
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng{ 7 };
    constexpr int kDruid = 5;
    auto made = new_character(*data, kDruid, "Striker", false, true, rng);
    Character character;
    character.character_class = kDruid;
    character.name = "Striker";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&*data, -1, -1);
    world->enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world->level = &open;
    world->fight.enter(&open);
    Range range{ *data, *world };
    cold_checks(range);
    stun_checks(range);
    move_checks(range);
    boulder_checks(range);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_missile_damage_hits: %s\n", error.what());
    return 1;
}
