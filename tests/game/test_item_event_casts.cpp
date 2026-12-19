// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The item stats that cast a skill (FUN_005c0470, FUN_005c05a0) from the events that raise them: skill on hit
// (198) as a blow that raises the striker's event 5 / 6 lands (FUN_0057c6c0), skill on attack (195) on the melee
// swing's event 7 hit or miss, before the take (FUN_0057d4f0 0x57d60d), skill on kill (196) on event 9 with no
// record or a weapon's (hit flag 0x20) and not another's, skill when struck (201) on the struck player's or merc's
// event 1 / 2 with result flag 4 (FUN_0057c6c0 0x57c7f3); skill on death (197, FUN_005c0670) on the dying
// player's event 10 before its death mode, skill on level-up (199) on event 12 after the refill (FUN_0057e510
// 0x57e58a). Each here is a Nova at a chance of 100: with the item flag (on hit, attack, kill) its ring is centred
// on the other unit (ItemEffect 36, FUN_005d4db0); when struck, on death and on level-up (flag 0) on the wearer.
// Needs the game data; SKIPs without it.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_events.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    auto loaded = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!loaded) { std::puts("SKIP: no game data"); return D2D_TEST_SKIPPED; }
    const auto& data = *loaded;
    const int nova = data.skills.by_name.at("Nova");
    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(data, d2d::d2s::kSorceress, "Mira", true, true, rng);
    character.name = "Mira";
    character.header = made.header;
    character.stats = made.stats;
    character.items = std::move(made.items);
    const auto staff = std::ranges::find(character.items, std::string("sst"), &d2d::d2s::Item::code);
    assert(staff != character.items.end());
    const auto staff_index = std::size_t(staff - character.items.begin());
    character.panel = panel_stats(data, character.header, character.items, character.stats);
    auto world = std::make_unique<World>(&data, -1, -1);
    world->enter(character);
    Level open = *data.level(d2d::rules::level_ids::kBloodMoor);
    world->level = &open;
    world->fight.enter(&open);
    auto& fight = world->fight;
    auto* actor = world->actor;
    const std::uint32_t now = 100000;
    // The worn staff's one event stat: a Nova at level 5, always.
    const auto wear = [&](int stat) {
        auto& props = actor->character.items[staff_index].props;
        std::erase_if(props, [](const d2d::d2s::ItemProp& prop) { return prop.stat >= d2d::rules::kStatSkillOnAttack && prop.stat <= d2d::rules::kStatSkillOnGetHit; });
        props.push_back(d2d::d2s::ItemProp{ .stat = stat, .param = nova << 6 | 5, .value = 100 });
    };
    const auto zombie = [&]() -> Monster& {
        fight.monsters.clear();
        auto& monster = fight.monsters.emplace_back();
        monster.type = data.monsters.row("zombie1");
        if (monster.type < 0) throw std::invalid_argument("no MonStats row zombie1");
        monster.npc = data.mon_npc[std::size_t(monster.type)];
        monster.id = 9100;
        monster.stats.level = 1;
        monster.hit_points = monster.stats.hit_points = 5000;
        monster.unit.x = actor->player.x + 0.6f; monster.unit.y = actor->player.y + 0.6f;
        set_mode(data, monster, "NU", now);
        fight.pending.clear();
        return monster;
    };
    // The ring's centre: its missiles' mean start.
    const auto ring_at = [&](float x, float y) {
        if (fight.pending.size() != 64) return false;
        float sum_x = 0, sum_y = 0;
        for (const auto& missile : fight.pending) { sum_x += missile.x; sum_y += missile.y; }
        return std::hypot(sum_x / 64 - x, sum_y / 64 - y) < 0.05f;
    };

    // On hit: a landed blow that raises the striker's event 5; none from one that doesn't.
    wear(d2d::rules::kStatSkillOnHit);
    d2d::rules::Blow blow{ .hit = true };
    blow.striker_events = blow.weapon = true;
    {
        auto& target = zombie();
        fight.land(0, blow, true, now, fight.player_foe_id());
        assert(ring_at(target.unit.x, target.unit.y));
    }
    {
        zombie();
        auto spell = blow;
        spell.striker_events = spell.weapon = false;
        fight.land(0, spell, true, now, fight.player_foe_id());
        assert(fight.pending.empty());
    }

    // On attack: the melee swing at its target, whatever it rolled.
    wear(d2d::rules::kStatSkillOnAttack);
    {
        auto& target = zombie();
        actor->attack_mon = 0;
        fight.hit(now, 5.f);
        assert(ring_at(target.unit.x, target.unit.y));
    }
    // A killing swing raises it before FUN_0057cee0 takes the life (0x57d60d, 0x57d658), so before the kill's
    // event 9: the attack's Nova is made before the kill's Frost Nova.
    {
        auto& props = actor->character.items[staff_index].props;
        props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatSkillOnKill, .param = data.skills.by_name.at("Frost Nova") << 6 | 5, .value = 100 });
        bool killed = false;
        for (int swing = 0; swing < 64 && !killed; ++swing) {
            auto& target = zombie();
            target.hit_points = 1;
            actor->attack_mon = 0;
            fight.hit(now, 5.f);
            killed = !target.alive();
        }
        assert(killed && fight.pending.size() > 64);
        assert(fight.pending.front().info->name == "nova" && fight.pending.back().info->name == "frostnova");
    }

    // On kill: with no record or a weapon's record, not with another's.
    wear(d2d::rules::kStatSkillOnKill);
    for (const auto record : { Fight::KillRecord::no_record, Fight::KillRecord::weapon, Fight::KillRecord::other }) {
        auto& victim = zombie();
        victim.hit_points = 0;
        set_mode(data, victim, "DT", now);
        fight.killed(0, now, true, record);
        assert(record == Fight::KillRecord::other ? fight.pending.empty() : ring_at(victim.unit.x, victim.unit.y));
    }

    // When struck: a record with result flag 4, the wearer's own ring (flag 0); none without it.
    wear(d2d::rules::kStatSkillOnGetHit);
    {
        const auto& striker = zombie();
        d2d::rules::StruckBlow struck;
        struck.damage = 5;
        struck.striker = striker.id;
        fight.struck_events(struck, now);
        assert(ring_at(actor->player.x, actor->player.y));
        fight.pending.clear();
        struck.landed = false;
        fight.struck_events(struck, now);
        assert(fight.pending.empty());
    }
    // The merc's gear too (FUN_00573cb0 installs the same stat hook): a record on it in hurt_side, its own ring.
    {
        const auto& striker = zombie();
        actor->merc = Monster{};
        actor->merc->mode = "NU";
        actor->merc_st = {};
        actor->merc_st.level = 20;
        actor->merc_st.life = 1000;
        actor->merc->set_life_fine(1000 << 8);
        actor->merc->unit.x = actor->player.x - 2.f; actor->merc->unit.y = actor->player.y;
        d2d::d2s::Item armor;
        armor.location = d2d::d2s::item_location::kEquipped;
        armor.slot = d2d::d2s::body_location::kTorso;
        armor.props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatSkillOnGetHit, .param = nova << 6 | 5, .value = 100 });
        actor->character.merc_items = { std::move(armor) };
        std::array<Foe, 2> side{};
        side[1] = fight.merc_foe(now);
        d2d::rules::StruckBlow struck;
        struck.damage = 5;
        struck.striker = striker.id;
        side[1].blows.push_back(struck);
        fight.hurt_side(side, now);
        assert(ring_at(actor->merc->unit.x, actor->merc->unit.y));
        actor->merc.reset();
        actor->character.merc_items.clear();
        fight.pending.clear();
    }
    // The merc's skill on death (197): its killed event (10) as the killing hit takes its life, before DT, its own ring.
    {
        const auto& striker = zombie();
        actor->merc = Monster{};
        actor->merc->mode = "NU";
        actor->merc_st = {};
        actor->merc_st.level = 20;
        actor->merc_st.life = 10;
        actor->merc->set_life_fine(10 << 8);
        actor->merc->unit.x = actor->player.x - 2.f; actor->merc->unit.y = actor->player.y;
        d2d::d2s::Item armor;
        armor.location = d2d::d2s::item_location::kEquipped;
        armor.slot = d2d::d2s::body_location::kTorso;
        armor.props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatSkillOnDeath, .param = nova << 6 | 5, .value = 100 });
        actor->character.merc_items = { std::move(armor) };
        std::array<Foe, 2> side{};
        side[1] = fight.merc_foe(now);
        d2d::rules::StruckBlow killing;
        killing.damage = 50;
        killing.striker = striker.id;
        side[1].blows.push_back(killing);
        side[1].striker_id = striker.id;
        side[1].damage = 50; side[1].hits = 1;
        fight.hurt_side(side, now);
        assert(actor->merc->mode == "DT" && ring_at(actor->merc->unit.x, actor->merc->unit.y));
        actor->merc.reset();
        actor->character.merc_items.clear();
        fight.pending.clear();
    }

    // ItemTarget 3 (Poison Explosion): FUN_0056e390's walk takes the first corpse in the room's newest-first order
    // within 10 subtiles, not the nearest: the later corpse, though the earlier lies closer. The do takes that
    // corpse (FUN_00553540), not another on the same spot.
    for (const float first_off : { 0.6f, 1.f }) {
        const int explosion = data.skills.by_name.at("Poison Explosion");
        assert(data.skills.get(explosion)->item_target == 3);
        fight.monsters.clear();
        fight.pending.clear();
        for (const float off : { first_off, 1.f }) {
            auto& corpse = fight.monsters.emplace_back();
            corpse.type = data.monsters.row("zombie1");
            corpse.npc = data.mon_npc[std::size_t(corpse.type)];
            corpse.id = 9200 + int(fight.monsters.size());
            corpse.stats.hit_points = 50;
            corpse.hit_points = 0;
            corpse.unit.x = actor->player.x + off; corpse.unit.y = actor->player.y;
            set_mode(data, corpse, "DD", now);
        }
        assert(room_of(open, fight.monsters[0].unit.x, fight.monsters[0].unit.y) == room_of(open, fight.monsters[1].unit.x, fight.monsters[1].unit.y));
        const bool cast = fight.item_cast({ .skill = explosion, .level = 5, .item_flag = true }, now);
        assert(cast && !fight.monsters[0].corpse_used && fight.monsters[1].corpse_used);
        fight.monsters.clear();
        fight.pending.clear();
    }

    // On level-up: after the refill, with no other.
    wear(d2d::rules::kStatSkillOnLevelUp);
    {
        fight.pending.clear();
        const auto before = actor->character.stats;
        fight.levelled_up(before, now);
        assert(ring_at(actor->player.x, actor->player.y));
    }

    // On death: as the killing blow takes the life, before the death mode; the killer is the other.
    wear(d2d::rules::kStatSkillOnDeath);
    {
        const auto& killer = zombie();
        actor->struck_by = { 1, killer.id };
        fight.die(now);
        assert(ring_at(actor->player.x, actor->player.y) && fight.dead());
    }
    // A killer that crossed an edge and came back is in the list twice (monsters_cross): a skill at it (Meteor,
    // do 28 at the target's spot) goes at the copy still here, not the `gone` one it left.
    {
        actor->pmode = kModeNU;
        auto& props = actor->character.items[staff_index].props;
        std::erase_if(props, [](const d2d::d2s::ItemProp& prop) { return prop.stat == d2d::rules::kStatSkillOnDeath; });
        props.push_back(d2d::d2s::ItemProp{ .stat = d2d::rules::kStatSkillOnDeath, .param = data.skills.by_name.at("Meteor") << 6 | 5, .value = 100 });
        auto& left = zombie();
        left.gone = true;
        auto here = left;
        here.gone = false;
        here.unit.x = actor->player.x + 3; here.unit.y = actor->player.y - 2;
        const float here_x = here.unit.x, here_y = here.unit.y;
        fight.monsters.push_back(std::move(here));
        actor->struck_by = { 1, 9100 };
        fight.die(now);
        assert(!fight.pending.empty() && std::hypot(fight.pending.back().x - here_x, fight.pending.back().y - here_y) < 0.05f);
    }
    // ItemTarget 4 (Fist of the Heavens) with no target: the unit that last struck the wearer (+0xa0, FUN_00553010),
    // none before one.
    {
        actor->pmode = kModeNU;
        fight.pending.clear();
        const int fist = data.skills.by_name.at("Fist of the Heavens");
        actor->struck_by = {};
        static_cast<void>(fight.item_cast({ .skill = fist, .level = 1 }, now));   // the do finds no unit: nothing laid
        assert(fight.pending.empty());
        const auto& striker = zombie();
        actor->struck_by = { 1, striker.id };
        static_cast<void>(fight.item_cast({ .skill = fist, .level = 1 }, now));
        assert(!fight.pending.empty() && std::hypot(fight.pending.back().x - striker.unit.x, fight.pending.back().y - striker.unit.y) < 0.05f);
        fight.pending.clear();
    }
    // An object that blew up (a soul trap's blast: kind 2) is the killer too: the skill goes at it (FUN_005fdca0),
    // not at the player's own spot.
    {
        actor->pmode = kModeNU;
        fight.pending.clear();
        const float trap_x = actor->player.x - 4, trap_y = actor->player.y + 1;
        actor->struck_by = { 2, 7, trap_x, trap_y };
        fight.die(now);
        assert(!fight.pending.empty() && std::hypot(fight.pending.back().x - trap_x, fight.pending.back().y - trap_y) < 0.05f);
    }
    std::puts("OK: skill on hit, attack, kill, when struck, on death and on level-up (FUN_005c0470, FUN_005c05a0, FUN_005c0670)");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_item_event_casts: %s\n", error.what());
    return 1;
}
