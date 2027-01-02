// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): a joined game: what's sent, and the host's NPCs, items, overlays and
// quests. The rest is in this directory.
#include "session.hpp"

#include "common.hpp"
#include "panels/panels.hpp"
#include "platform.hpp"
#include "render/ingame.hpp"
#include "scene.hpp"
#include "session/host_leap.hpp"
#include "session/host_npcs.hpp"
#include "session/host_shows.hpp"
#include "session/worn_frw.hpp"
#include "ui.hpp"

#include <ai/units.hpp>
#include <client/ask.hpp>
#include <client/missiles.hpp>
#include <colour_text.hpp>
#include <combat.hpp>
#include <compcode.hpp>
#include <cues.hpp>
#include <d2gs/c2s.hpp>
#include <d2s_items.hpp>
#include <item_price.hpp>
#include <leap.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <light.hpp>
#include <log.hpp>
#include <missile_flight.hpp>
#include <missiles.hpp>
#include <monster_ids.hpp>
#include <monsters.hpp>
#include <quests.hpp>
#include <quests_act5.hpp>
#include <rules.hpp>
#include <sequences.hpp>
#include <skills.hpp>
#include <spawning.hpp>
#include <uniques.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <format>
#include <initializer_list>
#include <iterator>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {

namespace {

// FUN_004aff60 uses the active skill instance's mode. MonStats and
// Hireling skills have a mode on that instance even when monanim is xx.
int host_cast_mode(const Scene& scene, int monster_class, const d2d::rules::Skill& skill) {
    const auto& monster = scene.monsters.types[std::size_t(monster_class)];
    for (std::size_t slot = 0; slot < monster.skill.size(); ++slot)
        if (monster.skill[slot] == skill.name)
            return d2d::game::monster_mode(monster.sk_mode[slot]);
    for (const auto& hireling : scene.rules.hirelings)
        if (hireling.cls == monster_class)
            for (const auto& entry : hireling.skills)
                if (entry.name == skill.name) return entry.mode;
    return d2d::game::monster_mode(skill.monanim, -1);
}

float host_cell(float subtile, int origin) {
    return (subtile + 0.5f) / 5.f - float(origin);
}

std::vector<d2d::d2s::Item> worn_items(const NetGame::Unit& unit) {
    std::vector<d2d::d2s::Item> worn;
    worn.reserve(unit.worn.size());
    for (const auto& entry : unit.worn) worn.push_back(entry.second);
    return worn;
}

// What a monster's mode shoots on its action frame (FUN_0063e6b0, table 0x6ea938), none for a mode with no missile.
const std::string* mode_missile(const d2d::rules::MonType& type, std::string_view mode) {
    const auto* name = mode == "A1" ? &type.miss_a1 : mode == "A2" ? &type.miss_a2 : mode == "S1" ? &type.miss_s1 : mode == "SC" ? &type.miss_c : nullptr;
    return name && !name->empty() ? name : nullptr;
}

d2d::game::Missile host_missile(const d2d::game::GameData::MissileInfo& row, int level, float x, float y,
                               float aim_x, float aim_y, std::uint32_t born) {
    const auto range = std::uint32_t(std::max(d2d::rules::missile_range(row.range, row.lev_range, level), 1));
    const bool same_subtile = aim_x == x && aim_y == y;
    const float dx = same_subtile ? 0.2f : aim_x - x, dy = same_subtile ? 0.2f : aim_y - y;
    const auto distance = std::max(std::hypot(dx, dy), 0.01f);
    const auto speed = d2d::game::missile_speed(row, level);
    d2d::game::Missile missile{ &row, x, y, dx / distance * speed, dy / distance * speed,
        d2d::game::missile_facing(x, y, dx, dy), born, born + range * 40u };
    missile.aim_at = {aim_x, aim_y};
    missile.level = level;
    return missile;
}

}

void ClientSession::net_launch_missile(const NetGame::Unit& caster, const std::string& name, int skill_level, std::uint32_t born, bool lobbed) {
    // FUN_004c6680 uses CltMissile and FUN_004af2e0 uses the mode's
    // missile field. Both send the client missile toward its current target.
    // 0x4c57b0: the row's CltMissile, sent at the do.
    const auto row = scene->missiles.find(name);
    if (!caster.attack_aim || row == scene->missiles.end() || row->second.clt_do != 1) return;
    // FUN_004af2e0: a slinger's potion (rows 238, 239) goes only at a unit, lobbed.
    const bool slung = row->second.id == 0xee || row->second.id == 0xef;
    if (slung && !caster.cast_target) return;
    auto aim = *caster.attack_aim;
    if (caster.cast_target) {
        const auto target = net_game->units.find(*caster.cast_target);
        if (target == net_game->units.end()) return;
        aim = {target->second.x, target->second.y};
    }
    auto missile = host_missile(row->second, skill_level,
        host_cell(caster.x, level->world_x), host_cell(caster.y, level->world_y),
        host_cell(aim.first, level->world_x), host_cell(aim.second, level->world_y), born);
    missile.client_seed = d2d::game::client_unit_seed(*level, d2d::game::room_of(*level, missile.x, missile.y));
    missile.client_seeded = true;
    if (slung || lobbed) d2d::game::lob(*level, missile);
    net_missiles.push_back({std::move(missile), caster.cast_target, born});
}

// The client's start of Leap (FUN_004c83c0) or Leap Attack: its landing found here as the host finds it, from the same map.
void ClientSession::net_start_leap(std::uint64_t unit_key, NetGame::Unit& unit, const d2d::rules::Skill& skill) {
    using d2d::rules::ServerDoFunction;
    if (skill.srvdofunc != ServerDoFunction::kLeap && skill.srvdofunc != ServerDoFunction::kLeapAttack) return;
    net_leaps.erase(unit_key);
    if (d2d::rules::level_ids::is_town(level->id) || (unit.type == 1 && std::size_t(unit.cls) >= scene->monsters.types.size())) return;
    d2d::game::UnitState body;
    body.x = host_cell(unit.x, level->world_x); body.y = host_cell(unit.y, level->world_y);
    const int from_x = body.x.subtile(), from_y = body.y.subtile();
    const int to_x = int(std::floor(host_cell(unit.skill_x, level->world_x) * 5)), to_y = int(std::floor(host_cell(unit.skill_y, level->world_y) * 5));
    std::span<const d2d::rules::SeqFrame> rows;
    std::vector<d2d::rules::SeqFrame> monster_rows;
    int velocity = 0;
    std::uint32_t row_ms = 40;
    if (unit.type == 0) {
        const auto look = scene->look_of(worn_items(unit));
        const auto& attack = scene->composite(unit.cls, kModeA1, look);
        std::string weapon_class = attack.name.size() >= 7 ? attack.name.substr(4) : "hth";
        std::ranges::transform(weapon_class, weapon_class.begin(), [](unsigned char letter) { return char(std::tolower(letter)); });
        rows = d2d::rules::sequence(skill.seqnum, weapon_class);
        if (rows.empty()) return;
        // Neither leap's row has UseAttackRate, so FUN_00623f50 rates them by the unit's stat 69 alone, which the
        // client has: 100 (FUN_00460bf0) and its states' stat lists' (0xa8 / 0xaa). No attack speed is read.
        const auto& get_hit = scene->composite(unit.cls, d2d::game::kModeGH, look);
        const int rate = d2d::rules::other_rate_speed(int(get_hit.speed ? get_hit.speed : 256), 100 + unit.animation_stats().other_rate);
        const int ticks = d2d::rules::attack_ticks(int(rows.size()), rate, 0, 0);
        row_ms = std::uint32_t(ticks) * 40 / std::uint32_t(rows.size());
        velocity = scene->run_velocity[std::size_t(std::clamp(unit.cls, 0, 6))];
    } else {
        const auto& type = scene->monsters.types[std::size_t(unit.cls)];
        const auto* found = d2d::game::skill_seq(*scene, type, skill.id);
        if (!found) return;
        for (const auto& row : *found) monster_rows.push_back({ 0, 0, std::uint8_t(row.event) });
        rows = monster_rows;
        velocity = type.run;
    }
    const auto [takeoff, landing] = leap_rows(rows);
    if (landing < 0) return;
    const auto centre = [](int subtile) { return (float(subtile) + 0.5f) / 5; };
    const auto clear = [&](int at_x, int at_y) {
        return !d2d::rules::sight_blocked(from_x, from_y, 0, at_x, at_y, 0, [&](int wall_x, int wall_y) { return level->blocked(centre(wall_x), centre(wall_y), 0x804); });
    };
    const d2d::game::Crowd nobody;
    std::optional<std::pair<int, int>> spot;
    if (unit.type == 1 && skill.srvdofunc == ServerDoFunction::kLeap)       // FUN_005d9d50: as far again past its target
        spot = d2d::game::free_spot_near(*level, nobody, &body, 2 * to_x - from_x, 2 * to_y - from_y, body.shape.size, 0x3c01);
    else if (skill.srvdofunc == ServerDoFunction::kLeap)
        spot = d2d::rules::leap_landing(from_x, from_y, to_x, to_y, d2d::rules::eval_calc(scene->skills, skill.aurarange, {}, skill.id, std::max(unit.cast_level, 1)),
            [&](int at_x, int at_y) { return d2d::game::free_spot_near(*level, nobody, &body, at_x, at_y, 2, 0x1c09); }, clear);
    else spot = d2d::game::leap_attack_spot(*level, nobody, body, to_x, to_y);
    if (!spot) return;
    unit.moving = false;                                     // its path is the leap's now (FUN_004c85b0)
    const auto began = world_ms - std::min(world_ms, net_game->steady_now() - unit.skill_ms);
    net_leaps.insert_or_assign(unit_key, NetLeap{ HostLeap({ float(body.x), float(body.y) }, { centre(spot->first), centre(spot->second) }, takeoff, landing,
                                                           int(rows.size()), row_ms, velocity, began), unit.type == 0 ? rows : std::span<const d2d::rules::SeqFrame>{}, skill.id, unit.x, unit.y });
}

// Where its leap has it, or none: the host moved it, killed it or sent it on, or the leap is over.
std::optional<LeapPose> ClientSession::net_leap_pose(std::uint64_t unit_key, NetGame::Unit& unit) {
    const auto found = net_leaps.find(unit_key);
    if (found == net_leaps.end()) return std::nullopt;
    const auto& leap = found->second;
    const auto pose = leap.flight.at(world_ms);
    const bool stopped = unit.moving || unit.life == 0 || unit.mode == 8 || unit.mode == 9 || unit.skill != leap.skill || unit.x != leap.host_x || unit.y != leap.host_y;
    if (!stopped && !pose.over) return pose;
    if (!stopped) {                                          // the client's unit stands there till the host says otherwise
        unit.x = (pose.x + float(level->world_x)) * 5 - 0.5f;
        unit.y = (pose.y + float(level->world_y)) * 5 - 0.5f;
    }
    net_leaps.erase(found);
    return std::nullopt;
}

void ClientSession::net_step_missiles() {
    const auto reach = [&](float x, float y) {
        return d2d::game::missile_rooms(*scene, *level, x, y, &world.fight.spawning);
    };
    std::vector<HostMissile> effects;
    const auto step = [&](HostMissile& shown, bool make_impact) {
        auto& missile = shown.missile;
        while (std::int32_t(world_ms - shown.stepped) >= 40) {
            shown.stepped += 40;
            if (shown.stepped >= missile.dies) return true;
            if (missile.info->vel <= 0) continue;
            const bool flying = d2d::game::missile_fly(*level, missile, reach);
            const auto target = shown.target ? net_game->units.find(*shown.target) : net_game->units.end();
            bool hit = false;
            // The joined view knows the aimed unit's network position and
            // life. Collision here only spends the visual missile.
            if (flying && target != net_game->units.end() && target->second.life != 0) {
                const auto& unit = target->second;
                const int size = unit.type == 1 && std::size_t(unit.cls) < scene->mon_npc.size()
                    ? scene->mon_npc[std::size_t(unit.cls)].size_x : 2;
                hit = d2d::game::missile_struck(*level, missile,
                    host_cell(unit.x, level->world_x), host_cell(unit.y, level->world_y), size);
            }
            if (flying && (!hit || !missile.info->collide_kill)) continue;
            if (make_impact && missile.info->clt_hit == 14) {
                std::vector<d2d::game::Missile> laid;
                std::vector<int> undrawn;
                d2d::game::client_missile_hit({ *level, shown.stepped, laid, undrawn }, missile, hit);
                for (auto& made : laid) effects.push_back({ std::move(made), std::nullopt, shown.stepped });
            }
            return true;
        }
        return false;
    };
    std::erase_if(net_missiles, [&](HostMissile& shown) { return step(shown, true); });
    // Glacial Spike's impact rows are terminal effects. Catch up each one
    // from its birth tick before adding it to the render view.
    std::erase_if(effects, [&](HostMissile& shown) { return step(shown, false); });
    std::ranges::move(effects, std::back_inserter(net_missiles));
    for (const auto& shown : net_missiles) {
        const auto& missile = shown.missile;
        view.missiles.push_back({missile.info, missile.x, missile.y, missile.dir, missile.born,
                                 missile.sound, missile.anim_rate, missile.motion_z, missile.dies,
                                 std::nullopt, missile.motion, missile.light, missile.born});
    }
}

void ClientSession::net_show_cast(const NetGame::Unit& caster, std::vector<d2d::d2s::Item> worn) {
    if (!net_shows) net_shows = std::make_unique<HostShows>(*scene);
    const bool at_monster = caster.cast_target && *caster.cast_target >> 32 == 1;
    net_shows->cast({ .id = caster.id, .cls = caster.cls, .level = std::max(caster.level, 1), .worn = std::move(worn),
                      .x = host_cell(caster.x, level->world_x), .y = host_cell(caster.y, level->world_y) },
                    { .skill = caster.skill, .level = caster.cast_level, .target = at_monster ? int(std::uint32_t(*caster.cast_target)) : -1,
                      .to_x = host_cell(caster.skill_x, level->world_x), .to_y = host_cell(caster.skill_y, level->world_y), .at_ms = world_ms });
}

void ClientSession::net_show_cast(const NetGame::Unit& caster, const Monster& monster, std::string_view mode, bool sequence) {
    if (!net_shows) net_shows = std::make_unique<HostShows>(*scene);
    const bool at_player = caster.cast_target && *caster.cast_target >> 32 == 0;
    const auto aim = caster.attack_aim.value_or(std::pair{ caster.x, caster.y });
    const bool skill = caster.mode == 0x15 || caster.mode == 0x16;
    net_shows->cast(monster, { .skill = skill ? caster.skill : -1, .mode = mode, .sequence = sequence, .target = at_player ? int(std::uint32_t(*caster.cast_target)) : -1,
                               .to_x = host_cell(aim.first, level->world_x), .to_y = host_cell(aim.second, level->world_y), .at_ms = world_ms });
}

void ClientSession::net_step_shows() {
    if (!net_shows) return;
    std::vector<HostShows::Spot> players{ { .id = int(net_game->self_id), .x = hero.player.x, .y = hero.player.y } };
    for (const auto& other : view.others) players.push_back({ .id = int(other.id), .x = other.unit.x, .y = other.unit.y });
    net_shows->step(*level, world.fight.spawning, view.monsters, players, world_ms);
    for (const auto& missile : net_shows->missiles())
        if (missile.info && !missile.unseen) view.missiles.push_back(World::shot(missile));
    std::ranges::move(net_shows->take_cues(), std::back_inserter(cues.due));
}

// A command to the World, and in a joined game to the host as game.exe's
// client sends it: walks and runs (0x01 / 0x03) to the same act subtile
// d2d's player heads for, the run toggle (0x53 / 0x54). The World still
// walks the player here; the host walks it there on the same map.
// Skills go by the host's unit ids (d2d's monster ids are those in a
// joined game), a player target as type 0 and a monster as type 1 (C->S
// 0x06 / 0x0d +1, FUN_00461700's target +0); a melee swing walks up here and plays for show, the host
// walks up there and hits. Objects and waypoints by the host unit nearest
// d2d's.
// NPC talk and trade stay local (the host's gold and items don't follow);
// belt, item moves, stat and skill points aren't sent: net-join-plan.md M9.
auto ClientSession::send(const Command& command) -> void {
        // A pick-up asks for the hand while the inventory's open (C->S 0x16's third word,
        // FUN_00480930 0x480afd: FUN_004538d0(1)). game.exe's client reads it as it sends,
        // once up to the item; d2d's host walks the player there, so it's read at the click.
        if (const auto* pickup = std::get_if<cmd::Pickup>(&command); pickup && pickup->to_cursor != inv_open) {
            send(cmd::Pickup{ pickup->item, inv_open });
            return;
        }
        if (lan_client) { if (!lan_client->send_command(d2d::game::encode(command))) lan_lost = "the host stopped answering"; return; }
        if (!net_game || !level) { net.send(command); return; }
        // No D2GS form. Applying it here would equip on this machine while the host kept the old gear.
        if (std::holds_alternative<cmd::EquipFromBag>(command)) return;
        auto subtile_x = [&](float cell_x) { return (cell_x + float(level->world_x)) * 5.f; };
        auto subtile_y = [&](float cell_y) { return (cell_y + float(level->world_y)) * 5.f; };
        if (const auto* move = std::get_if<cmd::Move>(&command)) {
            net_game->move_to(subtile_x(move->x), subtile_y(move->y), view.running);
            net_clicked_walk = true;
            net_clicked_ms = net_game->steady_now();
        } else if (const auto* run = std::get_if<cmd::Run>(&command)) {
            net_game->set_running(run->running);
        } else if (std::holds_alternative<cmd::SwapWeapons>(command)) {
            net_game->swap_weapons();
        } else if (const auto* merc_item = std::get_if<cmd::MercItem>(&command)) {
            net_game->merc_item(std::uint16_t(merc_item->slot));
        } else if (const auto* use = std::get_if<cmd::UseSkill>(&command)) {
            // game.exe's client gates the click on its own copy of the mode before anything (FUN_00464600: FUN_004629a0,
            // FUN_00462a20 drop it on false): none in a get-hit, block, swing or cast, a sequence's from its seqinput
            // frame on. Ours is the World's swing for show (display_swing), so Fight::press_open reads it as the
            // host's World::apply reads its own.
            if (!world.fight.press_open(world_ms)) return;
            // game.exe's client asks first (FUN_004610c0 -> FUN_004d9fc0, Fight::skill_status: mana and startmana from
            // the host's 0x95, the weapon, the charged entry's own level and no mana for it): status 1, 2 or 4 on a skill
            // with AttackNoMana asks again for Attack (LAB_00461101), which goes in its place, silently; 0 or 5 goes,
            // 1 voices needmana, 2..4 impossible, the rest nothing. Skilldelay (FUN_006478f0) is the host's state 121
            // on our player (States.txt sends it), not the local World's; and FUN_004d9fc0 turns a 0 into 8 while
            // the client's own guard runs (net_skill_guard).
            d2d::game::ChargedSkill asked_entry;
            if (use->item >= 0) {
                const auto entries = d2d::game::charged_skills(hero.character.items);
                const auto found = std::ranges::find_if(entries, [&](const auto& had) { return had.item == use->item && had.skill == use->skill; });
                if (found == entries.end()) return;               // no entry: FUN_004c6140 starts nothing
                asked_entry = *found;
            }
            constexpr int kSkillDelayState = 121;
            const auto [asked, status] = d2d::game::client_ask(world.fight, use->skill, asked_entry,
                                                              std::ranges::contains(net_game->self_states, kSkillDelayState), net_skill_guard, world_ms);
            if (status != 0 && status != 5) {
                if (status == 1) world.fight.need_mana(world_ms);
                else if (status >= 2 && status <= 4) world.fight.impossible(world_ms);
                return;
            }
            if (asked != use->skill) {
                auto attack = *use;
                attack.skill = 0;
                attack.item = -1;
                send(attack);
                return;
            }
            const auto* skill = scene->skills.get(use->skill);
            const bool melee = skill && !self_cast(*skill) && !world.fight.missile_skill(*skill) && !Fight::spot_skill(*skill) && !world.fight.summon_skill(*skill);
            const auto monster_target = use->unit >= 0 && use->unit_type == 1 ? net_monsters.find(std::uint32_t(use->unit)) : net_monsters.end();
            const auto player_target = use->unit >= 0 && use->unit_type == 0
                ? std::ranges::find(view.others, std::uint32_t(use->unit), &View::OtherPlayer::id) : view.others.end();
            // Our merc, by the host's id (net_overlay keeps it out of net_monsters, drawn as view.merc).
            const bool merc_target = use->unit >= 0 && use->unit_type == 1 && view.merc && net_game->merc_id != 0
                                     && std::uint32_t(use->unit) == net_game->merc_id;
            // At the ground or an item nothing is cast here, so the charge is spent here (the monster
            // path's local UseSkill spends it): the shown count drops and the picker drops the entry at 0.
            const auto spend_charge = [&] {
                if (use->item < 0) return;
                for (const auto& entry : d2d::game::charged_skills(hero.character.items))
                    if (entry.item == use->item && entry.skill == use->skill) { static_cast<void>(d2d::game::use_charge(hero.character.items, entry)); break; }
            };
            std::uint32_t item = 0xffffffff;                // a charged entry's item, as the host knows it
            if (use->item >= 0) {
                // No host id for it: nothing sent, or the host would cast the character's own
                // skill of that id, at its own level and for mana.
                const auto local = std::ranges::find(character.items, use->item, &d2d::d2s::Item::id);
                if (local == character.items.end()) return;
                item = net_game->host_item(*local);
                if (item == 0) return;
            }
            // Iron Golem at a ground item: the host's id, type 4 (FUN_00467490 leaves the item the target);
            // the host's do 57 takes it (FUN_005c32a0), nothing plays here.
            if (use->unit >= 0 && use->unit_type == 4 && net_game->ground.contains(std::uint32_t(use->unit))) {
                net_attack = -1;
                net_game->skill_on(use->skill, use->left, 4, std::uint32_t(use->unit), item);
                spend_charge();
                return;
            }
            if (monster_target != net_monsters.end() || player_target != view.others.end() || merc_target) {
                // The host drops a skill that comes mid-swing (FUN_0057edd0:
                // modes A1 / A2 / SC / TH take one only once FUN_0057ed70 says
                // the swing can end), so repeats are harmless; the same
                // target again once the swing here is over, as game.exe's
                // client, which runs its own copy of the mode.
                const bool again = use->unit == net_attack && use->unit_type == net_attack_type && use->skill == net_attack_skill;
                if (!again || hero.pmode < 0) net_game->skill_on(use->skill, use->left, use->unit_type, std::uint32_t(use->unit), item);
                net_attack = use->unit;
                net_attack_type = use->unit_type;
                net_attack_skill = use->skill;
                const UnitState& target_unit = monster_target != net_monsters.end() ? monster_target->second.unit
                                               : merc_target                        ? view.merc->unit
                                                                                    : player_target->unit;
                if (melee) {
                    if (std::hypot(target_unit.x - hero.player.x, target_unit.y - hero.player.y) > 1.6f) net.send(cmd::Move{ target_unit.x, target_unit.y, use->left });
                    else world.display_swing(use->skill, target_unit.x, target_unit.y, world_ms);
                    return;
                }
                net.send(cmd::UseSkill{ use->skill, target_unit.x, target_unit.y, -1, use->left, use->item });   // the missile flies at it here, for show
                return;
            }
            net_attack = -1;
            net_game->skill_at(use->skill, use->left, subtile_x(use->x), subtile_y(use->y), item);
            // No mode plays here for it, so no local do: the client's guard as its do would have set it.
            if (const auto guard = world.fight.ground_cast_guard(use->skill, world_ms); guard > net_skill_guard) net_skill_guard = guard;
            spend_charge();
        } else if (const auto* pickup = std::get_if<cmd::Pickup>(&command)) {
            // A host item: the host takes it only within 5 subtiles and doesn't
            // walk us up for it (FUN_00548b00 case 4), so we walk there, it
            // with us (0x01), and ask when close (walk()); it lands in the bags
            // when the host says so.
            if (const auto found = net_game->ground.find(std::uint32_t(pickup->item)); found != net_game->ground.end()) {
                const float to_x = (float(found->second.x) + 0.5f) / 5.f - float(level->world_x), to_y = (float(found->second.y) + 0.5f) / 5.f - float(level->world_y);
                net.send(cmd::Move{ to_x, to_y, true });
                net_game->move_to(float(found->second.x), float(found->second.y), view.running);
                net_pick = int(found->first);
            }
            return;
        } else if (const auto* trade = std::get_if<cmd::OpenTrade>(&command); trade && trade->npc >= 0 && std::size_t(trade->npc) < level->npcs.size()) {
            // The host's NPC nearest d2d's (a vendor walks): talk, then trade (0x38).
            const auto& npc = level->npcs[std::size_t(trade->npc)];
            if (const auto* vendor = net_npc(trade->npc)) {
                // The host talks within 6 subtiles only: walk its player 3 from
                // the NPC on our side, then ask (walk()).
                const float from_x = net_game->host_x - vendor->x, from_y = net_game->host_y - vendor->y, apart = std::max(std::hypot(from_x, from_y), 1.f);
                net_game->move_to(vendor->x + from_x / apart * 3.f, vendor->y + from_y / apart * 3.f, view.running);
                net_game->store_items.clear();
                net_store_shown = 0;
                net_interact_pending = -1;                    // a newer NPC action wins
                net_trade_pending = int(vendor->id);
                net_trade_kind = trade->gamble ? 2 : 1; net_trade_extra = 0;
                net_trade_ms = frame_now;
            } else {
                net_game->log.note("no host NPC near " + npc.name + " to trade with");
            }
        } else if (const auto* caravan = std::get_if<cmd::Caravan>(&command); caravan && caravan->npc >= 0 && std::size_t(caravan->npc) < level->npcs.size()) {
            // Travel (Warriv, Meshif): the host's NPC as a trade's, then 0x38
            // kind 0 with the handler's level (0x4b5140 / 0x4b51a0 / 0x4b5260 /
            // 0x4b52c0); the host moves us (FUN_00579d60).
            namespace monster_ids = d2d::rules::monster_ids;
            const int hc_idx = level->npcs[std::size_t(caravan->npc)].hc_idx;
            if (const auto* host_npc = net_npc(caravan->npc)) {
                const float from_x = net_game->host_x - host_npc->x, from_y = net_game->host_y - host_npc->y, apart = std::max(std::hypot(from_x, from_y), 1.f);
                net_game->move_to(host_npc->x + from_x / apart * 3.f, host_npc->y + from_y / apart * 3.f, view.running);
                net_interact_pending = -1;                    // a newer NPC action wins
                net_trade_pending = int(host_npc->id);
                net_trade_kind = 0;
                net_trade_extra = hc_idx == monster_ids::kMeshif ? 0x4b : hc_idx == monster_ids::kWarrivAct2 ? 1 : 0x28;
                net_trade_ms = frame_now;
            } else {
                net_game->log.note("no host NPC near " + level->npcs[std::size_t(caravan->npc)].name + " to travel with");
            }
            return;                                         // the host moves us, not the local World
        } else if ((std::holds_alternative<cmd::Buy>(command) || std::holds_alternative<cmd::Sell>(command) || std::holds_alternative<cmd::Repair>(command))
                   && !net_game->trade_npc) {
            net_game->log.note("a trade with no host NPC: not made (d2d's own store would make it here only)");
            return;
        } else if (const auto* buy = std::get_if<cmd::Buy>(&command); buy && net_game->trade_npc) {
            const auto& tab = hero.store.tabs[std::size_t(std::clamp(store.tab, 0, 3))];
            if (const auto found = std::ranges::find(tab, buy->item, &d2d::d2s::Item::id); found != tab.end()) {
                const auto& item = *found;
                const int cost = d2d::rules::item_price(scene->rules, item, hero.store.npc_id, false, hero.store.header, store.reduced);
                net_game->buying = true;
                net_game->send_items({ d2d::net::d2gs::c2s::buy(net_game->trade_npc, std::uint32_t(item.id), buy->fill ? 0x80000000u : 0u, std::uint32_t(cost)) });
            }
            return;                                         // the host's item comes to us; its gold change too
        } else if (const auto* sell = std::get_if<cmd::Sell>(&command); sell && net_game->trade_npc) {
            auto found = std::ranges::find(hero.character.items, sell->item, &d2d::d2s::Item::id);
            const d2d::d2s::Item* item = found != hero.character.items.end() ? &*found : hero.held && hero.held->id == sell->item ? &*hero.held : nullptr;
            if (const std::uint32_t id = item ? net_game->host_item(*item) : 0) {
                const int cost = d2d::rules::item_price(scene->rules, *item, hero.store.npc_id, true, hero.store.header);
                net_game->send_items({ d2d::net::d2gs::c2s::sell(net_game->trade_npc, id, 0, std::uint32_t(cost)) });
                if (found != hero.character.items.end()) hero.character.items.erase(found);
                else hero.held.reset();
                net_cursor = 0;
            }
            return;                                         // gold from the host
        } else if (std::holds_alternative<cmd::CloseTrade>(command) && net_game->trade_npc) {
            net_game->send_items({ d2d::net::d2gs::c2s::npc_chat(false, 1, net_game->trade_npc) });
            if (net_chat_npc == net_game->trade_npc) net_chat_npc = 0;
            net_game->trade_npc = 0;
            net_game->store_items.clear();
        } else if (const auto* hover = std::get_if<cmd::DoorHover>(&command)) {
            // C->S 0x3d {the host's object} (FUN_00478680); the host's door mode comes back to us.
            if (hover->npc >= 0 && std::size_t(hover->npc) < level->npcs.size()) {
                const auto& door = level->npcs[std::size_t(hover->npc)];
                if (const auto* object = net_game->nearest(2, -1, subtile_x(door.x), subtile_y(door.y), 4.f))
                    net_game->send_plain({ d2d::net::d2gs::c2s::door_hover(object->id) });
            }
            return;
        } else if (const auto* panel_use = std::get_if<cmd::ObjectItem>(&command)) {
            // An object's item panel (FUN_00478700): C->S 0x44 {our unit, the host's
            // object, the cursor item or 0, the action: 3 place, 2 shut}; the host answers S->C 0x58.
            const std::uint32_t item = panel_use->place && hero.held && hero.held->id == panel_use->item ? (net_cursor ? net_cursor : net_game->host_item(*hero.held)) : 0;
            if (net_object_panel && (!panel_use->place || item))
                net_game->send_items({ d2d::net::d2gs::c2s::object_item(net_game->self_id, net_object_panel, item, panel_use->place ? 3U : 2U) });
            else {
                net_game->log.note("an object's item panel with no host object or cursor item: not sent");
                if (panel_use->place) use_item_reply(4);   // no answer is coming: the wait box down, the staff still in the slot
            }
            return;
        } else if (const auto* imbue = std::get_if<cmd::Imbue>(&command)) {
            // An NPC's service (the item panel's first button, FUN_004bfaf0): C->S 0x38
            // kind 0 {its unit, the cursor item} (FUN_004b2370 -> FUN_004786d0); the
            // host makes it and answers S->C 0x58 (FUN_00579d60).
            const auto* host_npc = net_npc(imbue->npc);
            const std::uint32_t item = hero.held && hero.held->id == imbue->item ? (net_cursor ? net_cursor : net_game->host_item(*hero.held)) : 0;
            if (host_npc && item) net_game->send_items({ d2d::net::d2gs::c2s::npc_action(0, host_npc->id, item) });
            else net_game->log.note("an NPC service with no host NPC or cursor item: not sent");
            return;                                         // the host's item comes back to us
        } else if (const auto* stat_point = std::get_if<cmd::StatPoint>(&command)) {
            for (int left = stat_point->count; left > 0; left -= 32) net_game->send_plain({ d2d::net::d2gs::c2s::stat_points(std::uint8_t(stat_point->stat), std::min(left, 32)) });
        } else if (const auto* skill_point = std::get_if<cmd::SkillPoint>(&command)) {
            const auto& ids = scene->skills.class_ids[std::size_t(std::clamp(int(hero.character.header.cls), 0, 6))];
            if (skill_point->skill >= 0 && std::size_t(skill_point->skill) < ids.size())
                net_game->send_plain({ d2d::net::d2gs::c2s::skill_point(std::uint16_t(ids[std::size_t(skill_point->skill)])) });
        } else if (const auto* identify = std::get_if<cmd::IdentifyWith>(&command)) {
            const auto host_id = [&](int item_id) -> std::uint32_t {
                const auto found = std::ranges::find(hero.character.items, item_id, &d2d::d2s::Item::id);
                return found != hero.character.items.end() ? net_game->host_item(*found) : 0;
            };
            const auto target = host_id(identify->item), reader = host_id(identify->scroll);
            if (!target || !reader) return;                       // the host can't: nor does the local World
            net_game->send_items({ d2d::net::d2gs::c2s::identify_with(target, reader) });
        } else if (const auto* read = std::get_if<cmd::ReadScroll>(&command)) {
            // C->S 0x3e {u32 the item} (FUN_0049ff90); the host's order comes as S->C 0x50 subtype 4.
            const auto found = std::ranges::find(hero.character.items, read->item, &d2d::d2s::Item::id);
            if (const std::uint32_t id = found != hero.character.items.end() ? net_game->host_item(*found) : 0) net_game->send_items({ d2d::net::d2gs::c2s::item_id_packet(0x3e, id) });
            return;
        } else if (std::holds_alternative<cmd::UseItem>(command) || std::holds_alternative<cmd::UseBelt>(command) || std::holds_alternative<cmd::ToCursor>(command)
                   || std::holds_alternative<cmd::ToGrid>(command) || std::holds_alternative<cmd::ToBody>(command) || std::holds_alternative<cmd::ToBelt>(command)
                   || std::holds_alternative<cmd::AutoBelt>(command)
                   || std::holds_alternative<cmd::Drop>(command) || std::holds_alternative<cmd::Socket>(command) || std::holds_alternative<cmd::ScrollToBook>(command)
                   || std::holds_alternative<cmd::Stack>(command) || std::holds_alternative<cmd::ToCube>(command)) {
            if (!net_items(command)) return;                  // the host can't make it: nor does the local World
        } else if (const auto* interact = std::get_if<cmd::Interact>(&command); interact && interact->npc >= 0 && std::size_t(interact->npc) < level->npcs.size()) {
            const auto& npc = level->npcs[std::size_t(interact->npc)];
            // The host walks us there only for a skill: d2d walks us up and
            // the host's player follows (walk()); it talks only within 6
            // subtiles (FUN_00548b00 case 1), so the trade's 0x13 comes again
            // once the menu's up (OpenTrade).
            if (npc.root == "objects") {
                if (const auto* object = net_game->nearest(2, -1, subtile_x(npc.x), subtile_y(npc.y), 4.f)) { net_operate_type = 2; net_operate = object->id; net_operate_ms = frame_now; net_operate_moves = false; net_operate_waypoint = -1; }
                else if (const auto* closest = net_game->nearest(2, -1, subtile_x(npc.x), subtile_y(npc.y), 40.f))
                    d2d::log::info("net: no host object within 4 of {} at ({:.0f}, {:.0f}); nearest is {} (row {}) at ({:.0f}, {:.0f})", npc.name, subtile_x(npc.x), subtile_y(npc.y), closest->id, closest->cls, closest->x, closest->y);
                else d2d::log::info("net: no host object near {} at ({:.0f}, {:.0f})", npc.name, subtile_x(npc.x), subtile_y(npc.y));
            } else if (const auto* host_npc = net_npc(interact->npc)) {
                // A talk as a trade's (kind -1): the host takes 0x13 only
                // within 6 and standing, then 0x2f on its NPC info heals
                // (live, 2026-10-18: an 0x13 while walking was dropped).
                net_interact_pending = -1;                    // a newer NPC action wins
                net_trade_pending = int(host_npc->id);
                net_trade_kind = -1; net_trade_extra = 0;
                net_trade_ms = frame_now;
                net_trade_asked = false;
            } else {                                         // the host hasn't sent it (0x0a'd, out of its sight): walk there, 0x13 once it shows
                net_game->move_to(subtile_x(npc.x), subtile_y(npc.y), view.running);
                net_interact_pending = interact->npc;
                net_game->log.note("no host unit for " + npc.name + " yet: walking there");
            }
        } else if (interact && interact->npc <= -3000 && std::size_t(-3000 - interact->npc) < hero.corpses.size()) {
            // Our corpse: the host's corpse unit (0x8e) nearest d2d's, its
            // items back as the host hands them (FUN_00548b00 case 0).
            const auto& corpse = hero.corpses[std::size_t(-3000 - interact->npc)];
            float best = 10.f;
            for (const std::uint32_t id : net_game->corpses)
                if (const auto unit = net_game->units.find(id); unit != net_game->units.end())
                    if (const float apart = std::hypot(unit->second.x - subtile_x(corpse.x), unit->second.y - subtile_y(corpse.y)); apart < best) {
                        best = apart; net_operate_type = 0; net_operate = id; net_operate_ms = frame_now; net_operate_moves = false; net_operate_waypoint = -1;
                    }
        } else if (interact && interact->npc <= -2000 && interact->npc > -2000 - int(d2d::game::World::kGamePortals)) {
            // A town portal: ours by the host's id for this end (0x82), else the
            // host's object nearest d2d's (they open apart: deviations.md) of
            // the slot's class (World::portal: 59 a town portal, 60 the quest
            // portals, 100 the true tomb's way down); operated once the host
            // has us there, as it warps us (0x15); d2d takes its own here.
            const int which = -2000 - interact->npc;
            if (which < 2 && net_game->portal_here != 0) {
                net_operate_type = 2; net_operate = net_game->portal_here; net_operate_ms = frame_now; net_operate_moves = true; net_operate_waypoint = -1;
            } else if (const auto& entry = world.portal[std::size_t(which)]; entry.level) {
                if (const auto* host_portal = net_game->nearest(2, d2d::game::World::portal_object(std::size_t(which)),(entry.x + float(entry.level->world_x)) * 5.f, (entry.y + float(entry.level->world_y)) * 5.f, 10.f)) {
                    net_operate_type = 2; net_operate = host_portal->id; net_operate_ms = frame_now; net_operate_moves = true; net_operate_waypoint = -1;
                } else {
                    net_game->log.note(std::format("no host portal near ({:.0f}, {:.0f})", (entry.x + float(entry.level->world_x)) * 5.f, (entry.y + float(entry.level->world_y)) * 5.f));
                }
            }
        } else if (interact && interact->npc <= -4000 && std::size_t(-4000 - interact->npc) < view.others.size()) {
            if (net_game->trade.state != 0) return;            // one trade at a time
            // Another player: walk up, then 0x13 on them asks for a trade
            // (FUN_00548b00 case 0); their game.exe shows the request.
            const auto& other = view.others[std::size_t(-4000 - interact->npc)];
            net.send(cmd::Move{ other.unit.x, other.unit.y, true });
            net_operate_type = 0; net_operate = other.id; net_operate_ms = frame_now; net_operate_moves = false; net_operate_waypoint = -1;
            return;
        } else if (const auto* heard = std::get_if<cmd::QuestMessage>(&command); heard && heard->npc >= 0 && std::size_t(heard->npc) < level->npcs.size()) {
            // The host's quests hear it (0x31): its NPC's id, or for an object
            // (the Moldy Tome) the host's object there.
            const auto& npc = level->npcs[std::size_t(heard->npc)];
            const NetGame::Unit* unit = npc.root == "objects" ? net_game->nearest(2, -1, subtile_x(npc.x), subtile_y(npc.y), 4.f) : net_npc(heard->npc);
            if (unit) net_game->send_items({ d2d::net::d2gs::c2s::quest_message(unit->id, std::uint32_t(heard->string)) });
            else net_game->log.note(std::format("no host unit for {}'s quest message {}", npc.name, heard->string));
        } else if (const auto* watched = std::get_if<cmd::QuestWatched>(&command)) {
            net_game->send_items({ d2d::net::d2gs::c2s::quest_watched(std::uint16_t(watched->quest)) });
        } else if (std::holds_alternative<cmd::UpdateQuests>(command)) {
            net_game->send_items({ d2d::net::d2gs::c2s::update_quests() });
        } else if (std::holds_alternative<cmd::Resurrect>(command)) {
            net_game->send_items({ d2d::net::d2gs::c2s::resurrect() });   // the host respawns us in town (0x15)
        } else if (const auto* travel = std::get_if<cmd::Waypoint>(&command); travel && travel->npc >= 0 && std::size_t(travel->npc) < level->npcs.size()) {
            const auto& npc = level->npcs[std::size_t(travel->npc)];
            if (const auto* object = net_game->nearest(2, -1, subtile_x(npc.x), subtile_y(npc.y), 4.f); object && net_game->waypoint_menu == object->id) {
                // The host has its menu open for us (0x63: we're in its reach), so
                // the 0x49 goes now; walk()'s retries
                // cover a drop. Not walking up first: our spot comes only with
                // the host's 0x96, ~3 s apart (live 2026-11-23: a 5 s wait).
                net_game->waypoint(object->id, travel->level);
                net_game->waypoint_menu = 0;
                net_waypoint_object = object->id; net_waypoint_level = travel->level; net_waypoint_ms = frame_now; net_waypoint_tries = 0;
                net_warp_to = travel->level;                        // the host's reassign takes us there
            } else if (object) {
                net_operate_type = 2; net_operate = object->id; net_operate_ms = frame_now; net_operate_moves = true;   // once the host has us there, stopped
                net_operate_waypoint = travel->level;
                net_warp_to = travel->level;                        // the host's reassign takes us there
                const auto [free_x, free_y] = level->nearest_free(npc.x + 0.5f, npc.y + 1.5f);   // beside it, as d2d's own walk-up
                net_warp_x = subtile_x(free_x); net_warp_y = subtile_y(free_y);
            } else {
                net_game->log.note(std::format("no host waypoint near ({:.0f}, {:.0f})", subtile_x(npc.x), subtile_y(npc.y)));
            }
        }
        net.send(command);
    }

// The host's NPC for d2d's NPC `index`: a unit of the same MonStats Id
// (Akara for Akara), the nearest if several (rogues); nullptr while the
// host hasn't sent it (out of range).
// The stock item under the cursor goes by its unit id (C->S 0x32 +5, FUN_004b2650): the World's, or the host's in a
// joined game (its 0x9c stock items, net_items).
auto ClientSession::buy_stock(int index, bool fill) -> void {
        const auto& tab = store.tabs[std::size_t(std::clamp(store.tab, 0, 3))];
        if (index >= 0 && std::size_t(index) < tab.size()) send(cmd::Buy{ tab[std::size_t(index)].id, fill });
    }

auto ClientSession::net_npc(int index) const -> const NetGame::Unit* {
        if (!net_game || !level || index < 0 || std::size_t(index) >= level->npcs.size()) return nullptr;
        const auto& npc = level->npcs[std::size_t(index)];
        const float at_x = (npc.x + float(level->world_x)) * 5.f, at_y = (npc.y + float(level->world_y)) * 5.f;
        const NetGame::Unit* found = nullptr;
        float best = 1e9f;
        for (const auto& [unit_key, unit] : net_game->units) {
            if (unit.type != 1 || unit.cls < 0 || std::size_t(unit.cls) >= scene->monsters.types.size() || scene->monsters.types[std::size_t(unit.cls)].id != npc.id) continue;
            if (const float distance = std::hypot(unit.x - at_x, unit.y - at_y); distance < best) { best = distance; found = &unit; }
        }
        return found;
    }

// Our item moves and uses to the host, by its ids for d2d's items (the
// same code in the same place: NetGame::host_item); d2d still makes the
// move here. An item the host doesn't know is skipped and logged.
auto ClientSession::net_items(const Command& command) -> bool {
        using namespace d2d::d2s;
        namespace c2s = d2d::net::d2gs::c2s;
        auto local = [&](int id) -> const Item* {
            const auto found = std::ranges::find(hero.character.items, id, &Item::id);
            return found == hero.character.items.end() ? nullptr : &*found;
        };
        auto host = [&](const Item* item) -> std::uint32_t {
            const std::uint32_t id = item ? net_game->host_item(*item) : 0;
            if (item && !id) net_game->log.note("no host id for our " + item->code + " (not sent)");
            return id;
        };
        const std::uint32_t held_id = hero.held ? (net_cursor ? net_cursor : net_game->host_item(*hero.held)) : 0;
        if (const auto* use = std::get_if<cmd::UseItem>(&command)) {
            const auto* item = local(use->item);
            if (const auto id = host(item); id && item->location == item_location::kBelt) net_game->send_items({ c2s::use_belt(id) });
            else if (id) net_game->send_items({ c2s::use_item(id, std::uint16_t((hero.player.x + float(level->world_x)) * 5.f), std::uint16_t((hero.player.y + float(level->world_y)) * 5.f)) });
        } else if (const auto* belt_use = std::get_if<cmd::UseBelt>(&command)) {
            const auto found = std::ranges::find_if(hero.character.items, [&](const Item& item) { return item.location == item_location::kBelt && item.column == belt_use->slot; });
            if (found != hero.character.items.end()) if (const auto id = host(&*found)) net_game->send_items({ c2s::use_belt(id) });
        } else if (const auto* to_cursor = std::get_if<cmd::ToCursor>(&command)) {
            const auto* item = local(to_cursor->item);
            if (const auto id = host(item)) {
                if (item->location == item_location::kEquipped) net_game->send_items({ c2s::body_to_cursor(std::uint16_t(item->slot)) });
                else net_game->send_items({ c2s::item_id_packet(item->location == item_location::kBelt ? 0x24 : 0x19, id) });
                net_cursor = id;
            }
        } else if (const auto* to_grid = std::get_if<cmd::ToGrid>(&command); to_grid && held_id) {
            // What's under the held item's footprint there: a swap (0x1f).
            const auto info = scene->rules.item_info.find(hero.held->code);
            const int width = info != scene->rules.item_info.end() ? info->second.width : 1, height = info != scene->rules.item_info.end() ? info->second.height : 1;
            const Item* under = nullptr;
            for (const auto& item : hero.character.items) {
                if (item.location != item_location::kStored || item.panel != to_grid->panel) continue;
                const auto item_size = scene->rules.item_info.find(item.code);
                const int item_w = item_size != scene->rules.item_info.end() ? item_size->second.width : 1, item_h = item_size != scene->rules.item_info.end() ? item_size->second.height : 1;
                if (item.column < to_grid->col + width && to_grid->col < item.column + item_w && item.row < to_grid->row + height && to_grid->row < item.row + item_h) { under = &item; break; }
            }
            const std::uint32_t buffer = to_grid->panel == item_panel::kStash ? 4 : to_grid->panel == item_panel::kCube ? 3 : 0;
            if (under) { if (const auto target = host(under)) net_game->send_items({ c2s::swap_grid(held_id, target, std::uint32_t(to_grid->col), std::uint32_t(to_grid->row)) }); net_cursor = net_game->host_item(*under); }
            else { net_game->send_items({ c2s::cursor_to_grid(held_id, std::uint32_t(to_grid->col), std::uint32_t(to_grid->row), buffer) }); net_cursor = 0; }
        } else if (const auto* to_body = std::get_if<cmd::ToBody>(&command); to_body && held_id) {
            const auto worn_in = [&](int slot) { return std::ranges::find_if(hero.character.items, [&](const Item& item) { return item.location == item_location::kEquipped && item.slot == slot; }); };
            const auto worn = worn_in(to_body->slot);
            const bool swap = worn != hero.character.items.end();
            // The client's code (FUN_0063dd90) by the move d2d makes: none
            // made (code 0, no room), nothing sent; the other hand's item off
            // (code 2 / 7), 0x1b / 0x1e.
            const int cls = hero.character.header.cls;
            const auto worn_by = d2d::game::wearer(*scene, cls, hero.character.items, hero.character.stats);
            const auto& layout = scene->layouts().inv_layout[std::size_t(cls)];
            auto trial_items = hero.character.items;
            auto trial_held = hero.held;
            if (!d2d::rules::equip(scene->rules, trial_items, trial_held, to_body->slot, worn_by, d2d::game::required_level(*scene, *hero.held, cls), layout.cols, layout.rows)) return true;
            if (const int stack = d2d::rules::hand_stack(scene->rules, hero.character.items, *hero.held, to_body->slot); stack >= 0) {   // code 6
                const auto target = host(&hero.character.items[std::size_t(stack)]);
                if (!target) return false;                    // the host can't make it: nor does the local World
                net_game->send_items({ c2s::stack(held_id, target) });
                net_cursor = trial_held ? held_id : 0;
                return true;
            }
            const bool hand = to_body->slot == body_location::kRightArm || to_body->slot == body_location::kLeftArm;
            const auto other = hand ? worn_in(body_location::kRightArm + body_location::kLeftArm - to_body->slot) : hero.character.items.end();
            const bool other_off = other != hero.character.items.end() && !d2d::rules::hands_ok(scene->rules, *hero.held, *other, worn_by);
            net_game->send_items({ c2s::equip(held_id, std::uint32_t(to_body->slot), swap, other_off) });
            net_cursor = swap ? net_game->host_item(*worn) : other_off ? net_game->host_item(*other) : 0;
        } else if (const auto* auto_belt = std::get_if<cmd::AutoBelt>(&command); auto_belt && !hero.held) {
            const auto id = host(local(auto_belt->item));
            if (!id) return false;
            net_game->send_items({ c2s::auto_belt(id) });
        } else if (const auto* to_belt = std::get_if<cmd::ToBelt>(&command); to_belt && held_id) {
            net_game->send_items({ c2s::cursor_to_belt(held_id, std::uint32_t(to_belt->box)) });
            net_cursor = 0;
        } else if (const auto* to_book = std::get_if<cmd::ScrollToBook>(&command); to_book && held_id) {
            const auto target = host(local(to_book->book));
            if (!target) return false;
            net_game->send_items({ c2s::scroll_to_book(held_id, target) });
            net_cursor = 0;
        } else if (const auto* socket = std::get_if<cmd::Socket>(&command); socket && held_id) {
            const auto target = host(local(socket->item));
            if (!target) return false;
            net_game->send_items({ c2s::insert_socket(held_id, target) });
            net_cursor = 0;
        } else if (const auto* stack = std::get_if<cmd::Stack>(&command); stack && held_id) {
            const auto* onto = local(stack->item);
            const auto target = host(onto);
            if (!target) return false;
            net_game->send_items({ c2s::stack(held_id, target) });
            auto trial_target = *onto;                      // past the target's most, the rest stays held
            auto trial_held = hero.held;
            d2d::rules::stack_onto(scene->rules, trial_target, trial_held);
            net_cursor = trial_held ? held_id : 0;
        } else if (const auto* to_cube = std::get_if<cmd::ToCube>(&command); to_cube && held_id) {
            const auto target = host(local(to_cube->cube));
            if (!target) return false;
            net_game->send_items({ c2s::to_cube(held_id, target) });
            net_cursor = 0;
        } else if (std::holds_alternative<cmd::Drop>(command) && held_id) {
            net_game->send_items({ c2s::item_id_packet(0x17, held_id) });
            net_cursor = 0;
        }
        return true;
    }

// A joined game: the host's monsters stand in for the World's (it makes
// none: Fight::remote_monsters) and its other players are drawn, each hostile
// when our S->C 0x8c relation flags toward it have bit 8 (FUN_004dc440); act
// subtiles to the level's cells (a subtile's centre: d2d's x.5 is a cell's). The host's NPCs (MonStats npc rows)
// aren't monsters here: each of d2d's level NPCs is drawn where the host's of its class nearest its spot is, as it
// walks there (each host unit taken once, in the level's NPC order).
auto ClientSession::net_overlay() -> void {
        if (!level || !scene) return;
        // The World's do for our player set its skilldelay (Fight::start_delay, the action frame): the client's own
        // guard runs from here min(delay, 12) frames (FUN_004c6680, 0x4c68b8..0x4c68da), any skill's status 0 an 8.
        // A cast at the ground plays no mode here (only the host casts it): its send starts the guard
        // (Fight::ground_cast_guard).
        if (hero.skill_delay != net_seen_delay) {
            net_seen_delay = hero.skill_delay;
            // The larger stays: a ground cast's guard (no mode here) isn't cut short by a local do after it.
            if (hero.skill_delay > world_ms)
                if (const auto guard = d2d::game::client_skill_guard(hero.skill_delay, world_ms); guard > net_skill_guard) net_skill_guard = guard;
        }
        if (net_missile_level != level) {
            net_missile_level = level;
            net_missiles.clear();
            net_leaps.clear();
        }
        auto cell_x = [&](float subtile_x) { return (subtile_x + 0.5f) / 5.f - float(level->world_x); };
        auto cell_y = [&](float subtile_y) { return (subtile_y + 0.5f) / 5.f - float(level->world_y); };
        view.tome_counts = net_game->tome_counts;   // the host's 0x22s, not the local World's
        view.monsters.clear();
        view.others.clear();
        {
            std::vector<d2d::client::NpcSpot> spots;
            for (std::size_t index = 0; index < level->npcs.size(); ++index) {
                const auto& npc = level->npcs[index];
                spots.push_back({ npc.id, (npc.x + float(level->world_x)) * 5.f, (npc.y + float(level->world_y)) * 5.f,
                                  npc.root == "objects" || index >= view.npc_states.size() || view.npc_states[index].hidden });
            }
            std::vector<const NetGame::Unit*> units;
            std::vector<d2d::client::HostNpc> hosts;
            for (const auto& [unit_key, unit] : net_game->units)
                if (unit.type == 1 && unit.cls >= 0 && std::size_t(unit.cls) < scene->monsters.types.size()) {
                    units.push_back(&unit);
                    hosts.push_back({ scene->monsters.types[std::size_t(unit.cls)].id, unit.x, unit.y });
                }
            const auto paired = d2d::client::pair_host_npcs(spots, hosts);
            for (std::size_t index = 0; index < paired.size(); ++index) {
                if (paired[index] < 0) continue;
                const auto& host = *units[std::size_t(paired[index])];
                auto& state = view.npc_states[index];
                state.x = cell_x(host.x);
                state.y = cell_y(host.y);
                state.walking = host.moving;
                if (host.moving) state.dir = direction16(host.goal_x - host.x, host.goal_y - host.y);
            }
        }
        auto host_states = [&](const std::vector<int>& rows) {
            std::vector<std::string_view> names;
            for (const int row : rows) if (std::size_t(row) < scene->state_names.size()) names.emplace_back(scene->state_names[std::size_t(row)]);
            return names;
        };
        // A host monster's (or our merc's) unit command as a mode
        // (DAT_006da4d8, net-packets.md "The unit command"): dying plays DT
        // once, then lies DD; an act plays its mode for its animation's length,
        // then stands or walks again: the host sends decisions, not frames, and
        // the client plays the mode it sets (FUN_004aff60).
        const auto commanded_mode = [](const NetGame::Unit& unit) -> std::string_view {
            static constexpr std::array<std::string_view, 0x1e> kCommandMode = {
                "WL", "WL", "", "", "SC", "SC", "GH", "NU", "DT", "DD", "A1", "A1", "S1", "S1", "S2", "S2",
                "A2", "A2", "BL", "", "KB", "SQ", "SQ", "RN", "RN", "S1", "S3", "S3", "S4", "S4" };
            return unit.mode >= 0 && std::size_t(unit.mode) < kCommandMode.size() ? kCommandMode[std::size_t(unit.mode)] : "";
        };
        auto host_mode = [&](const NetGame::Unit& unit, const auto& npc) -> std::string_view {
            const auto since = net_game->steady_now() - unit.mode_ms;
            const auto commanded = commanded_mode(unit);
            if (unit.mode == 8 || unit.mode == 9) return unit.mode == 8 && since < 1500 ? "DT" : "DD";
            if (unit.life == 0) return "DD";
            if (!commanded.empty() && commanded != "WL" && commanded != "NU") {
                const auto& anim = scene->npc_anim(npc, commanded);   // a mode it lacks (no frames): none
                if ((anim.frames != 0 || anim.cof_frames != 0) && since < anim.length_ms()) return commanded;
            }
            return unit.moving ? "WL" : "NU";
        };
        for (auto& [unit_key, unit] : net_game->units) {
            // FUN_004c6eb0 / FUN_004c6f40 enter FUN_004c6140 for a host skill.
            // Its cast overlay is independent of the caster's animation mode.
            for (const int skill : unit.cast_starts)
                if (const auto* row = scene->skills.get(skill)) {
                    world.fight.start_cast_overlay(*row, false, unit.cast_overlays, world_ms);
                    net_start_leap(unit_key, unit, *row);
                }
            unit.cast_starts.clear();
            if (unit.type == 0) {
                if (unit.id == net_game->self_id) continue;
                View::OtherPlayer other{ .cls = unit.cls, .name = unit.name, .id = unit.id };
                auto worn = worn_items(unit);
                other.states = host_states(unit.states);
                other.stacks = host_stacks(*scene, unit);
                other.gfx = scene->look_of(worn, other.states, d2d::compcode::LookTarget::sprite, unit.cls);
                const auto leap = net_leap_pose(unit_key, unit);   // first: over, it leaves the unit where it landed
                other.unit.x = cell_x(unit.x);
                other.unit.y = cell_y(unit.y);
                other.unit.walking = unit.moving;
                other.running = unit.moving && unit.running;
                if (unit.moving) other.unit.dir = direction16(unit.goal_x - unit.x, unit.goal_y - unit.y);
                // A skill (0x4c / 0x4d) plays its Skills.txt anim once, facing
                // where it went (A1 / TH an attack, else a cast, as ours).
                auto& shown = net_other_modes[unit.id];
                auto started = world_ms;
                if (const auto* skill_row = unit.skill >= 0 ? scene->skills.get(unit.skill) : nullptr) {
                    const int mode = skill_row->anim == "TH" ? d2d::game::kModeTH : skill_row->anim == "A1" ? kModeA1 : kModeSC;
                    const auto elapsed = net_game->steady_now() - unit.skill_ms;
                    if (elapsed < scene->composite(unit.cls, mode, other.gfx).length_ms()) {
                        other.mode = mode;
                        other.unit.dir = direction16(unit.skill_x - unit.x, unit.skill_y - unit.y);
                        if (unit.skill_ms != shown.skill_ms) {
                            started -= std::min(started, elapsed);
                            net_show_cast(unit, std::move(worn));
                        }
                    }
                }
                if (net_shows && (unit.moving || unit.mode == 8 || unit.mode == 9)) net_shows->interrupt(unit.id);
                if (leap) {
                    other.unit.x = leap->x; other.unit.y = leap->y;
                    other.unit.jump = leap->jump; other.unit.jump_step = leap->jump_step;
                }
                if (other.mode != shown.mode || (other.mode >= 0 && unit.skill_ms != shown.skill_ms)) shown.since = started;
                shown.mode = other.mode;
                shown.skill_ms = unit.skill_ms;
                other.unit.mode_ms = shown.since;
                if (leap) {                                 // the sequence's own row, as Fight::seq_view
                    const auto& row = net_leaps.at(unit_key).rows[std::size_t(leap->row)];
                    const auto mpf = scene->composite(unit.cls, row.mode, other.gfx).ms_per_frame();
                    other.mode = row.mode;
                    other.unit.mode_ms = world_ms - mpf * row.frame - mpf / 2;
                }
                other.hostile = (unit.flags & 8) != 0;
                other.dead = unit.mode == 8 || unit.mode == 9;
                other.one_shots = unit.cast_overlays;
                // Its walk's % (FUN_00623f50 on its client unit's stats): its class's run / walk, the host's chill (state 11),
                // FRW (stat 96) and velocitypercent (stat 67). Its worn items carry their props in their 0x9d stream, the
                // active set's (slots 0xb / 0xc, the switch, aren't), and the states' stat lists (0xa8 / 0xaa) theirs.
                const auto state_stats = unit.animation_stats();
                other.walk_percent = World::walk_percent(*world.game_data, unit.cls, other.running, d2d::client::worn_frw(unit.worn, state_stats.frw),
                                                         std::ranges::find(other.states, std::string_view("cold")) != other.states.end(), state_stats.velocity);
                view.others.push_back(std::move(other));
                continue;
            }
            if (unit.type == 1 && unit.id == net_game->merc_id && unit.id != 0) {   // ours: the World's merc, drawn where the host has it
                if (view.merc) {
                    if (unit.moving) view.merc->unit.dir = direction16(unit.goal_x - unit.x, unit.goal_y - unit.y);
                    view.merc->unit.x = cell_x(unit.x);
                    view.merc->unit.y = cell_y(unit.y);
                    view.merc->unit.walking = unit.moving;
                    view.merc->one_shots = unit.cast_overlays;
                    if (const auto mode = view.merc->npc ? host_mode(unit, *view.merc->npc) : view.merc->mode; mode != view.merc->mode) { view.merc->mode = mode; view.merc->unit.mode_ms = world_ms; }
                }
                continue;
            }
            if (unit.type != 1 || unit.cls < 0 || std::size_t(unit.cls) >= scene->monsters.types.size()) continue;   // objects and warps: d2d's own
            if (std::size_t(unit.cls) < scene->mon_is_npc.size() && scene->mon_is_npc[std::size_t(unit.cls)]) continue;
            auto found = net_monsters.find(unit.id);
            if (found == net_monsters.end()) {
                found = net_monsters.emplace(unit.id, make_monster(*scene, unit.cls, cell_x(unit.x), cell_y(unit.y), rng, net_game->difficulty)).first;
                // The host's boss as its 0xac says: name, colour, mods. An act
                // boss (Andariel, Blood Raven) comes as unique with no mods: a
                // boss still, under its MonStats name, as game.exe's client runs
                // the naming mod handlers only for a nonempty list (FUN_004ad020).
                using d2d::rules::Boss;
                const Boss kind = unit.boss_flags & 4 ? Boss::superunique : unit.boss_flags & 2 ? Boss::unique : unit.boss_flags & 1 ? Boss::champion : unit.boss_flags & 8 ? Boss::minion : Boss::none;
                if (kind != Boss::none) {
                    std::string plain_name = found->second.npc.name;   // kept: make_boss renames it
                    make_boss(*scene, found->second, kind, unit.mods, unit.super, unit.name_seed, net_game->difficulty, rng);
                    if (kind == Boss::unique && unit.mods.empty()) found->second.npc.name = std::move(plain_name);
                }
            }
            auto& monster = found->second;
            monster.id = int(unit.id);
            const auto leap = net_leap_pose(unit_key, unit);       // first: over, it leaves the unit where it landed
            if (unit.moving) monster.unit.dir = direction16(unit.goal_x - unit.x, unit.goal_y - unit.y);
            monster.unit.x = cell_x(unit.x);
            monster.unit.y = cell_y(unit.y);
            monster.unit.walking = unit.moving;
            monster.scheduled_anim_position.reset();
            int pose_mode = -1;
            const d2d::rules::Skill* cast = nullptr;
            if (unit.life != 0) {
                if (d2d::rules::monster_ids::is_council(unit.cls) && unit.mode >= 10 && unit.mode <= 13)
                    pose_mode = unit.mode <= 11 ? 4 : 8;
                else if (const auto mode = commanded_mode(unit); (mode == "A1" || mode == "A2" || mode == "S1" || mode == "SC")
                         && mode_missile(scene->monsters.types[std::size_t(unit.cls)], mode))
                    pose_mode = d2d::game::monster_mode(mode);   // till attack_pose runs out, at its own rate
                if (unit.mode == 0x15 || unit.mode == 0x16)
                    if ((cast = scene->skills.get(unit.skill)))
                        pose_mode = host_cast_mode(*scene, unit.cls, *cast);
            }
            if (cast && d2d::game::skill_seq(*scene, scene->monsters.types[std::size_t(unit.cls)], cast->id) && !std::exchange(unit.cast_action, true)) net_show_cast(unit, monster, "S1", true);   // its sequence's rows say when
            if (pose_mode >= 0 && pose_mode < int(d2d::game::kMonsterModes.size()) && pose_mode != 14) {
                // FUN_00623f50 derives each rate from the client unit's stats;
                // FUN_00623e00 advances the existing pose at that rate.
                const auto mode = d2d::game::kMonsterModes[std::size_t(pose_mode)];
                const auto& anim = scene->npc_anim(monster.npc, mode);
                const auto& type = scene->monsters.types[std::size_t(monster.type)];
                const auto stats = unit.animation_stats();
                // FUN_004b13a0 skips the living monster's step in state 1.
                const auto rate = std::ranges::contains(unit.states, 1) ? 0 : d2d::rules::monster_mode_rate({
                    .mode = pose_mode,
                    .speed = int(anim.speed ? anim.speed : anim.cof_speed),
                    .base = {type.walk_base, type.run_base},
                    .velocity_pct = unit.animation_base_velocity.value_or(d2d::game::kMonsterVelocityPct + monster.boss_speed)
                        + stats.velocity,
                    .frw = stats.frw, .ias = monster.props.ias + stats.ias,
                    .attack_rate = 100 + stats.attack_rate,
                });
                const auto elapsed = net_game->steady_now() - unit.mode_ms;
                const auto before = unit.attack_pose.position;
                const auto before_tick = unit.attack_pose.ticks;
                monster.scheduled_anim_position = unit.attack_pose.advance(
                    elapsed, std::uint32_t(rate), anim.frames ? anim.frames : anim.cof_frames);
                monster.mode = monster.scheduled_anim_position ? mode : unit.moving ? "WL" : "NU";
                const auto action = std::uint64_t(std::max(anim.action, 0)) * 256;
                if (!unit.cast_action && before < action && unit.attack_pose.position >= action && rate > 0) {
                    unit.cast_action = true;
                    const auto action_tick = before_tick + std::uint32_t((action - before + std::uint32_t(rate) - 1) / std::uint32_t(rate));
                    const auto born = world_ms - std::min(world_ms, (unit.attack_pose.ticks - action_tick) * 40u);
                    const auto flies_straight = [&](const std::string& name) {
                        const auto row = scene->missiles.find(name);
                        return row == scene->missiles.end() || row->second.clt_do == 1;
                    };
                    if (cast && cast->clt_do_func == 0 && flies_straight(cast->clt_missile)) net_launch_missile(unit, cast->clt_missile, unit.cast_level, born, cast->lob);
                    else if (cast) net_show_cast(unit, monster, mode, false);
                    if (const auto* shot = mode_missile(type, mode); shot && flies_straight(*shot)) net_launch_missile(unit, *shot, 1, born);   // FUN_004af2e0
                    else if (shot && !cast) net_show_cast(unit, monster, mode, false);
                }
            } else {
                monster.mode = host_mode(unit, monster.npc);
            }
            if ((monster.scheduled_anim_position || monster.mode == "A1" || monster.mode == "A2" || monster.mode == "S1")
                && unit.attack_aim) {
                const auto [aim_x, aim_y] = *unit.attack_aim;
                if (aim_x != unit.x || aim_y != unit.y) monster.unit.dir = direction16(aim_x - unit.x, aim_y - unit.y);
            }
            monster.unit.jump = {};
            monster.seq_frame = -1;
            if (leap) {
                monster.unit.x = leap->x; monster.unit.y = leap->y;
                monster.unit.jump = leap->jump; monster.unit.jump_step = leap->jump_step;
                if (const auto* rows = d2d::game::skill_seq(*scene, scene->monsters.types[std::size_t(unit.cls)], unit.skill); rows && std::size_t(leap->row) < rows->size()) {
                    monster.seq_mode = (*rows)[std::size_t(leap->row)].mode;
                    monster.seq_frame = int((*rows)[std::size_t(leap->row)].frame);
                }
            }
            if (monster.mode != monster.last_mode) monster.unit.mode_ms = world_ms;   // the animation starts over
            monster.hit_points = unit.life == 0 ? 0 : std::max(1, monster.stats.hit_points * unit.life / 128);
            monster.host_states = host_states(unit.states);
            monster.one_shots = unit.cast_overlays;
            monster.align = std::ranges::contains(monster.host_states, std::string_view("conversion")) ? 2 : 0;   // the host converted it: no target, as Fight::monster_states
            // The host sends no MonSounds: game.exe's client plays them itself, from the unit's
            // mode (FUN_004cc410, FUN_004cb890), its first showing (FUN_004cc380), Neutral
            // (FUN_004cb460) and footsteps (FUN_004caf60). The same path as single player's,
            // which moves last_mode on; the impact on GH / KB / DT from the last 0x0c's hit
            // class (unit +0xb0, FUN_004cc410).
            monster.hit_class = unit.hit_class;
            world.fight.monster_sounds(monster, world_ms);
            monster.npc.colour = world.monster_colour(monster, net_game->friendly_pet(unit.id));
            view.monsters.push_back(monster);
        }
        net_step_missiles();
        net_step_shows();
        // A unit the host has removed is gone here too: one that comes back is
        // a new unit, its Init again, as game.exe frees and makes it anew.
        std::erase_if(net_monsters, [&](const auto& entry) { return !net_game->units.contains(std::uint64_t(1) << 32 | entry.first); });
        std::erase_if(net_other_modes, [&](const auto& entry) { return !net_game->units.contains(entry.first); });
        cues.take_releases(world.cues);
        std::ranges::move(world.cues.due, std::back_inserter(cues.due));
        world.cues.due.clear();
        // The host's ground items, named as d2d names its own (labels kept by id).
        view.ground.clear();
        for (const auto& [id, lying] : net_game->ground) {
            auto& shown = net_ground[id];
            if (shown.id < 0) {
                shown.id = int(id);
                shown.item = lying.item;
                shown.gold = lying.gold;
                shown.now_ms = world_ms;
                if (lying.item.code == "gld") shown.label = std::to_string(lying.gold) + " Gold";
                else {
                    const auto label = item_label(*scene, lying.item, character.header.active_difficulty());
                    shown.label = d2d::tbl::colour_code(label.colour) + label.text;
                    shown.rgb = d2d::game::text_rgb(label.colour);
                }
            }
            shown.x = cell_x(float(lying.x));
            shown.y = cell_y(float(lying.y));
            view.ground.push_back(shown);
        }
        std::erase_if(net_ground, [&](const auto& entry) { return !net_game->ground.contains(entry.first); });
        // The host monster being attacked: held, the attack goes on (input); not once it's converted.
        const int attacked = net_attack >= 0 && net_attack_type == 1 ? view.monster(net_attack) : -1;
        if (attacked >= 0 && view.monsters[std::size_t(attacked)].alive() && !view.monsters[std::size_t(attacked)].ally_not_interact(*scene, level ? level->id : 0)) {
            view.attack = net_attack;
            view.attack_skill = net_attack_skill;
        } else if (net_attack_type == 1) {
            net_attack = -1;
            view.attack = -1;
        } else {
            const auto attacked_player = std::ranges::find(view.others, std::uint32_t(net_attack), &View::OtherPlayer::id);
            if (attacked_player == view.others.end() || attacked_player->ghost || attacked_player->dead || !attacked_player->hostile) net_attack = -1;
            view.attack = -1;
        }
    }

// A quest message for the player plays at once (FUN_004a10e0 on the first
// kind-0 one, FUN_00661400; hearing it is what the server acts on), the menu after it.
auto ClientSession::take_npc_quest(int npc, std::vector<d2d::rules::QuestMsg> lines, std::uint32_t frame_ms) -> void {
        npc_quest = std::move(lines);
        d2d::rules::sort_messages(npc_quest);
        for (const auto& message : npc_quest)
            if (message.greet) {
                npc_menu = {};
                speech = start_speech(*scene, npc, std::uint16_t(message.string), frame_ms);
                send(cmd::QuestMessage{ npc, message.string });
                menu_after_speech = npc;
                return;
            }
    }

// A joined game's quest talk (the host runs the quests): each NPC's lines
// as it sends them (0x27 mode 1) — the one we're talking to takes them
// now, one that comes first waits for d2d's menu — and its "!" (0x8a):
// npcalert over that NPC, as game.exe's client puts the looping overlay
// on (FUN_004b3380 -> FUN_00470390, overlay 0x48). The palace guard's
// then says "Halt" (ArcaneQuest::guard_halts, net-packets.md 0x8a).
// The "!" stays until an NPC's talk opens (0x28: FUN_004b6dd0 -> FUN_004b2390 removes overlay 0x48
// from every NPC); FUN_00470c30 never ends a kind-3 loop.
// The guard's harem blocker check (LAB_004b3360): any host object of class 318 in mode 2, its mode
// from its 0x51 (+0xc) and every 0x0e since.
auto ClientSession::net_quests(std::uint32_t frame_ms) -> void {
        for (auto& host_quest : net_game->npc_quests) {
            const auto* host_npc = npc_menu.npc >= 0 ? net_npc(npc_menu.npc) : nullptr;
            if (host_npc && host_npc->id == host_quest.id) take_npc_quest(npc_menu.npc, std::move(host_quest.lines), frame_ms);
            else { net_early_quest = std::move(host_quest); net_early_ms = world_ms; }
        }
        net_game->npc_quests.clear();
        // The log as the host has it (0x52 / 0x5d / 0x29): the View's are d2d's own records'.
        if (net_game->quest_log_known) {
            view.quest_log = net_game->quest_log;
            view.game_quests = net_game->game_quests;
            if (std::exchange(net_game->quest_log_answer, false)) quest_log_answered(quest_log, quest_bits(), quest_state());
        }
        view.den_left = net_game->den_left;
        view.arreat_left = net_game->arreat_left;
        if (net_game->sky) { world.day.set(net_game->sky->phase, net_game->sky->time, net_game->sky->eclipse); net_game->sky.reset(); }
        // The item panel's answer (S->C 0x58: an NPC's service done or refused).
        if (const int kind = std::exchange(net_game->use_item_reply, -1); kind >= 0) {
            // Kind 5, the staff went into the object (FUN_005852e0): the host's 0x42 drops its
            // cursor item, so ours goes too.
            if (kind == 5 && use_item.open() && use_item.kind == 0) { hero.held.reset(); net_cursor = 0; }
            use_item_reply(kind);
        }
        // The host opened an object's item panel (S->C 0x58 UI 0, the orifice): on
        // d2d's object nearest its unit; 0x44 goes back by the host's id.
        if (const std::uint32_t host_object = std::exchange(net_game->object_panel, 0); host_object && level)
            if (const auto unit = net_game->units.find(std::uint64_t(2) << 32 | host_object); unit != net_game->units.end()) {
                int nearest = -1;
                float best = 1e9f;
                for (std::size_t index = 0; index < level->npcs.size(); ++index) {
                    const auto& object = level->npcs[index];
                    if (object.root != "objects") continue;
                    const float distance = std::hypot(unit->second.x - (object.x + float(level->world_x)) * 5.f, unit->second.y - (object.y + float(level->world_y)) * 5.f);
                    if (distance < best) { best = distance; nearest = int(index); }
                }
                if (nearest >= 0) { net_object_panel = host_object; open_object_item(nearest); }
            }
        // The Cube: the host opens it (0x77 0x15); shut here, the host's shuts too (0x4f 0x17).
        if (std::exchange(net_game->cube_opened, false)) { cube_open = net_cube_open = true; inv_open = true; stash_open = char_open = false; }
        if (net_cube_open && !cube_open) { net_game->send_items({ d2d::net::d2gs::c2s::button(0x17) }); net_cube_open = false; }
        // An NPC's talk opened (0x28): FUN_004b6dd0 runs FUN_004b2390 over the monsters, which takes
        // overlay 0x48 off each NPC; the alerts of this same frame's packets come after it.
        if (std::exchange(net_game->npc_talk_opened, false)) net_alerts.talk_opened();
        for (const std::uint32_t id : net_game->npc_alerts) {
            net_alerts.ring(id, world_ms);
            if (const auto host = net_game->units.find(std::uint64_t(1) << 32 | id);   // a prisoner's 0x8a: its help-me line, no "!"
                host != net_game->units.end() && host->second.cls == d2d::rules::RescueQuest::kPrisoner && level)
                cues.cue_on(d2d::game::unit_key(d2d::game::kSoundOnMonster, int(id)), d2d::rules::RescueQuest::kHelpMe, frame_ms,
                            (host->second.x + 0.5f) / 5.f - float(level->world_x), (host->second.y + 0.5f) / 5.f - float(level->world_y));
        }
        const bool talk_open = npc_menu.npc >= 0 || speech.npc >= 0 || store.npc >= 0;   // FUN_004b1620: a talk with anyone
        const bool harem_open = NetGame::object_in_mode(net_game->units, d2d::rules::ArcaneQuest::kHaremBlocker, 2);
        const auto& quest_bits = hero.character.header.quests[std::size_t(std::clamp(hero.character.header.active_difficulty(), 0, 2))];
        for (std::size_t i = 0; level && i < view.npc_states.size() && i < level->npcs.size(); ++i) {
            const auto* host_npc = level->npcs[i].root != "objects" ? net_npc(int(i)) : nullptr;
            if (host_npc && level->npcs[i].hc_idx == d2d::rules::ArcaneQuest::kGuard && std::ranges::contains(net_game->npc_alerts, host_npc->id)
                && d2d::rules::ArcaneQuest::guard_halts(talk_open, quest_bits, harem_open))
                cues.cue_on(d2d::game::unit_key(d2d::game::kSoundOnMonster, -1 - int(i)), d2d::rules::ArcaneQuest::kGuardHalt, frame_ms, view.npc_states[i].x, view.npc_states[i].y);
            view.npc_states[i].alert = host_npc && net_alerts.start(host_npc->id);
        }
        net_game->npc_alerts.clear();
    }

/** What's in the hand, into our offer of the trade that's on (C->S 0x18, buffer 2). */
void ClientSession::trade_offer(int column, int row) {
    if (!net_game || !hero.held) return;
    const std::uint32_t held_id = net_cursor ? net_cursor : net_game->host_item(*hero.held);
    if (!held_id) return;
    net_game->send_items({ d2d::net::d2gs::c2s::cursor_to_grid(held_id, std::uint32_t(column), std::uint32_t(row), 2) });
    auto offered = *hero.held;
    offered.location = d2d::d2s::item_location::kStored;
    offered.panel = 101;
    offered.column = column;
    offered.row = row;
    offered.id = int(held_id);
    net_game->trade.ours.push_back(std::move(offered));
    hero.held.reset();
    net_cursor = 0;
}

auto ClientSession::trade_partner() const -> std::string {
    if (!net_game) return {};
    const auto& trade = net_game->trade;
    if (!trade.with_name.empty()) return trade.with_name;
    const auto partner = net_game->units.find(trade.with);
    return partner == net_game->units.end() || partner->second.name.empty() ? "Another player" : partner->second.name;
}

}  // namespace d2d::client
