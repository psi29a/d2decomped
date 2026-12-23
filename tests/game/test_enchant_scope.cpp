// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Who Enchant and Unsummon take, on made-up rows (test_cast_on_ally has the game's): Enchant one's own pet or merc, a
// party member and their pets, never anyone outside the party (FUN_00554de0); Unsummon one's own pet whose PetType
// row has unsummon (0x56cba0). What Enchant gives reaches a summon's blows, a Shadow's and a revived monster's.
// Leap Attack at a spot strikes the lowest id in melee reach where it lands (FUN_005da490); at a hostile player in reach strikes them plainly, and one pulled back by co-op's leash ends.

#include "../test_data.hpp"

#include <ai/units.hpp>
#include <combat.hpp>
#include <compcode.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <player_relations.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>

namespace {
using namespace d2d::game;
using d2d::rules::ServerDoFunction;
using d2d::rules::ServerStartFunction;
constexpr int kEnchant = 1, kGolem = 2, kHydra = 3, kLeapAttack = 4;

struct Rig {
    d2d::test::TestData made;
    Level field;
    World world{ &made.data, 5, 5 };
    World::Player* caster = nullptr;
    World::Player* other = nullptr;
    Rig() {
        auto& data = made.data;
        made.monster(0, "golem");
        made.skill(0, "Attack").srvdofunc = ServerDoFunction::kAttack;
        auto& enchant = made.skill(kEnchant, "Enchant");
        enchant.srvdofunc = ServerDoFunction::kEnchant;
        enchant.aurastate = "enchant";
        enchant.auralen = d2d::rules::compile_calc("100", data.skills.names);
        const std::array stats{ d2d::d2s::kFireMinDamage, d2d::d2s::kFireMaxDamage, d2d::d2s::kToHitPercent };
        const std::array<const char*, 3> values{ "10", "20", "50" };
        for (std::size_t i = 0; i < stats.size(); ++i) {
            enchant.aurastat[i] = stats[i];
            enchant.aura_calc[i] = d2d::rules::compile_calc(values[i], data.skills.names);
        }
        made.skill(kGolem, "Golem").pettype = "golem";
        made.skill(kHydra, "Hydra").pettype = "hydra";
        auto& leap = made.skill(kLeapAttack, "Leap Attack");
        leap.srvstfunc = ServerStartFunction::kLeapAttack;
        leap.srvdofunc = ServerDoFunction::kLeapAttack;
        leap.anim = "SQ";
        leap.seqnum = 14;
        data.pet_types = { { .type = "none" }, { .type = "golem", .unsummon = true }, { .type = "hydra" } };
        for (const int mode : { kModeA1, kModeSC }) {
            std::array<std::uint8_t, 19> key{ 0, std::uint8_t(mode) };
            key[18] = std::uint8_t(d2d::compcode::wclass_id("hth"));
            data.composite_timings.emplace(key, GameData::AnimTiming{ .speed = 256, .frames = 4, .action = 2 });
        }
        field.id = d2d::rules::level_ids::kBloodMoor;
        field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        field.walk.assign(80 * 80, 0);
        world.level = &field;
        world.fight.enter(&field);
        world.fight.skill_level = [](int) { return 1; };
        caster = world.actor;
        other = &world.add_player();
        world.act_as(*caster);
        for (auto* player : { caster, other }) {
            player->player.x = player->player.y = 4.1f;
            player->character.stats.values[d2d::d2s::kLife] = 100 << 8;
        }
    }
    static Fight::Pet& pet(Fight::Hero& owner, const Level* where, int id, int skill) {
        auto& owned = owner.pets.emplace_back();
        owned.skill = skill;
        owned.where = where;
        owned.monster.id = id;
        owned.monster.type = 0;
        owned.monster.mode = "NU";
        owned.monster.hit_points = owned.monster.stats.hit_points = 100;
        owned.monster.stats.to_hit = owned.to_hit_unscaled = 100;
        return owned;
    }
    bool enchant(int unit, int unit_type) {
        caster->cast_unit = unit;
        caster->cast_unit_type = unit_type;
        return world.fight.enchant_unit(*made.data.skills.get(kEnchant), 1, 1000);
    }
};
}  // namespace

int main() try {
    {
        Rig rig;
        Rig::pet(*rig.caster, &rig.field, 71, kGolem);
        Rig::pet(*rig.other, &rig.field, 72, kGolem);
        assert(rig.enchant(71, 1) && rig.caster->pets[0].buffs.size() == 1);
        assert(!rig.enchant(72, 1) && !rig.enchant(rig.other->id, 0) && !rig.enchant(99, 1));   // no party
        rig.caster->party = 1; rig.other->party = 2;
        assert(!rig.enchant(72, 1) && !rig.enchant(rig.other->id, 0));                           // another party's
        rig.other->party = 1;
        assert(rig.enchant(72, 1) && rig.enchant(rig.other->id, 0));
        assert(rig.other->pets[0].buffs.size() == 1 && rig.other->self_states.size() == 1);

        // Its bonuses: a summon's swing, a Shadow's fighter, a revived monster's stats.
        const auto& golem = rig.caster->pets[0];
        assert(Fight::pet_fire(golem) == std::pair(10, 20) && rig.world.fight.pet_swing(golem).ar_base == 150);
        const auto shadow = Fight::shadow_fighter(golem, d2d::rules::Fighter{});
        assert(shadow.elem[0] == std::pair(10, 20));
        d2d::rules::Blow blow{ .hit = true };
        Fight::add_pet_fire(rig.caster->pets[0], blow, 0);
        assert(blow.damage >= 10 && blow.damage <= 20);
        rig.caster->pets[0].mirror = true;                                                          // a Shadow's is in its fighter
        d2d::rules::Blow plain{ .hit = true };
        Fight::add_pet_fire(rig.caster->pets[0], plain, 0);
        assert(plain.damage == 0);
        std::puts("OK: Enchant's reach and what it gives");
    }
    {
        Rig rig;
        Rig::pet(*rig.caster, &rig.field, 71, kGolem);
        Rig::pet(*rig.caster, &rig.field, 73, kHydra);
        Rig::pet(*rig.other, &rig.field, 72, kGolem);
        auto& fight = rig.world.fight;
        assert(fight.unsummonable(71) && !fight.unsummonable(72) && !fight.unsummonable(73) && !fight.unsummonable(99));
        rig.caster->pets[0].monster.hit_points = 0;
        assert(!fight.unsummonable(71));
        std::puts("OK: Unsummon's pets");
    }
    {
        Rig rig;
        auto& leaper = *rig.caster;
        rig.other->player.x = 4.5f;
        leaper.relations.add(leaper.id, rig.other->id, false);
        leaper.relations.set(leaper.id, rig.other->id, d2d::rules::kRelationHostile, true);
        leaper.attack_mon = -1; leaper.attack_player = rig.other->id; leaper.attack_skill = kLeapAttack;
        leaper.character.stats.values[d2d::d2s::kLevel] = rig.other->character.stats.values[d2d::d2s::kLevel] = 20;
        const bool started = rig.world.fight.start_swing(1000);
        assert(started && leaper.swing_skill == 0 && !leaper.landing_held);
        for (std::uint32_t now = 1000; leaper.pmode >= 0 && now < 3000; now += kTickMs) rig.world.fight.player_modes(false, now, float(kTickMs) / 1000.f);
        assert(leaper.pstruck);

        leaper.attack_player = rig.other->id; leaper.attack_skill = kLeapAttack;
        rig.other->player.x = 7.1f;
        const bool leapt = rig.world.fight.start_swing(4000);
        assert(leapt && leaper.landing_held);
        leaper.stop_leap();
        assert(!leaper.landing_held && leaper.pmode < 0 && leaper.seq.empty() && !leaper.smove.active);
        std::puts("OK: Leap Attack at a player in reach, and one cut off");
    }
    for (const bool foe_there : { true, false }) {
        Rig rig;
        auto& leaper = *rig.caster;
        auto& fight = rig.world.fight;
        rig.field.rooms.push_back({ .x = 0, .y = 0, .width = 16, .height = 16 });
        fight.monsters.clear();
        for (const auto& [unit_id, x] : { std::pair{ 90, 7.3f }, std::pair{ 88, 7.3f }, std::pair{ 80, 12.f } }) {
            auto& monster = fight.monsters.emplace_back();
            monster.type = 0; monster.id = unit_id;
            monster.unit.x = foe_there ? x : 14.f; monster.unit.y = 4.1f;
            monster.hit_points = monster.stats.hit_points = 100000;
        }
        leaper.character.stats.values[d2d::d2s::kLevel] = 20;
        leaper.attack_mon = leaper.attack_player = -1; leaper.attack_skill = kLeapAttack;
        leaper.move_x = 7.1f; leaper.move_y = 4.1f;
        const bool leapt = fight.start_direct_swing(1000);
        assert(leapt);
        int picked = -1;
        for (std::uint32_t now = 1000; leaper.pmode >= 0 && now < 5000; now += kTickMs) {
            fight.player_modes(false, now, float(kTickMs) / 1000.f);
            if (leaper.pmode >= 0) picked = std::max(picked, leaper.attack_mon);
        }
        assert(picked == (foe_there ? 1 : -1));
        std::printf("OK: Leap Attack at a spot, %s\n", foe_there ? "the lowest id beside it struck" : "nobody by it");
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_enchant_scope: %s\n", error.what());
    return 1;
}
