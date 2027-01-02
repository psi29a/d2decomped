// SPDX-License-Identifier: GPL-3.0-or-later
// The World (world.hpp): what each client is sent, and the save. The rest is in this
// directory.
#include "world.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "effect_policy.hpp"
#include "fight.hpp"
#include "gamedata.hpp"
#include "internal.hpp"
#include "inventory.hpp"
#include "level.hpp"
#include "log.hpp"
#include "protocol.hpp"

#include <act1/cain.hpp>
#include <act1/den.hpp>
#include <act2/seven_tombs.hpp>
#include <act4/terror.hpp>
#include <act5/betrayal.hpp>
#include <act5/rescue.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <compcode.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>
#include <hotkey.hpp>
#include <layer_effect.hpp>
#include <light.hpp>
#include <merc.hpp>
#include <merc_sheet.hpp>
#include <monsters.hpp>
#include <player_relations.hpp>
#include <quest.hpp>
#include <quest_log.hpp>
#include <quest_log_send.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <wear.hpp>
#include <world/events.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <ctime>
#include <exception>
#include <expected>
#include <format>
#include <iterator>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::game {

// What a client draws this frame. Another player is hostile as our relation
// flag 8 toward them says (FUN_004dc440).
namespace {

Rush charge_toward(const UnitState& unit, float to_x, float to_y, std::uint32_t now) {
    const float off_x = to_x - unit.x, off_y = to_y - unit.y, length = std::hypot(off_x, off_y);
    if (length <= 0) return {};
    return { Rush::charge, std::int8_t(std::lround(off_x / length * 32)), std::int8_t(std::lround(off_y / length * 32)),
             std::uint8_t(std::clamp(int(now - unit.mode_ms) / 40, 0, 2)) };
}

Rush rush_of(const GameData& game_data, const World::Player& player, std::uint32_t now) {
    const auto& move = player.smove;
    const auto* skill = move.active && !move.fly ? game_data.skills.get(player.swing_skill) : nullptr;
    if (!skill) return {};
    if (skill->srvdofunc == d2d::rules::ServerDoFunction::kWhirlwind) {
        const auto& unit = player.player;
        return { .kind = Rush::whirl, .facing = std::uint8_t(missile_facing(unit.x, unit.y, move.target_x - unit.x, move.target_y - unit.y)) };
    }
    if (skill->srvdofunc != d2d::rules::ServerDoFunction::kCharge) return {};
    return move.route.empty() ? charge_toward(player.player, move.target_x, move.target_y, now)
                              : charge_toward(player.player, move.route.front().first, move.route.front().second, now);
}

}  // namespace

int View::monster(int id) const {
    const auto found = std::ranges::find(monsters, id, &Monster::id);
    return id < 0 || found == monsters.end() ? -1 : int(found - monsters.begin());
}

auto shot_of(const Missile& missile) -> View::Shot {
    return { missile.look ? missile.look : missile.info, missile.x, missile.y, missile.dir, missile.born, missile.sound, missile.anim_rate, missile.motion_z, missile.dies,
             missile.client_seeded ? std::optional{ missile.client_seed } : std::nullopt, missile.motion, missile.light, missile.born };
}

auto World::view() const -> View {
        View view;
        view.level = level;
        view.player = actor->player;
        if (actor->pmode < 0) view.player.cast_light = 0;
        view.player.rush = rush_of(*game_data, *actor, now);
        view.path_target_x = actor->target_x; view.path_target_y = actor->target_y;
        view.running = actor->running;
        view.dead = fight.dead();
        view.poisoned = std::ranges::any_of(actor->regen, [](const Fight::Regen& regen_entry) { return regen_entry.poison; });
        view.chilled = fight.chill_rate(now) != 0;
        view.stamina_shrine = now < actor->boost.until && shrine_code(actor->boost.shrine) == 14;   // 14: the stamina shrine (state 0x88)
        view.stamina_blue = now < actor->stamina_pot.until || view.stamina_shrine
                         || std::ranges::any_of(actor->potion_states, [&](const Fight::PotionState& state) { return state.state == "staminapot" && now < state.until; });   // a pSpell 6 potion's
        view.uninterruptable = fight.uninterruptable();
        // The globes' preview: the client's stat 0x4a / 0x1a, S->C 0x18's
        // percents as last sent (life_update_frame) plus the gear's regen,
        // while the healthpot / manapot state is on.
        const auto potion_on = [&](bool life) {
            return std::ranges::any_of(actor->regen, [&](const Fight::Regen& entry) { return !entry.poison && now < entry.until && (life ? entry.life > 0 : entry.mana > 0); });
        };
        if (potion_on(true)) view.life_preview = actor->life_sent.life_percent + actor->player_combat.life_regen;
        if (potion_on(false)) view.mana_preview = actor->life_sent.mana_percent + int(actor->psum[d2d::d2s::kManaRecovery]);
        view.curse = now < actor->curses[0].until ? actor->curses[0].skill : -1;
        view.one_shots = actor->one_shots;
        view.stunned = now < actor->stunned;
        view.pmode = actor->pmode;
        view.prate = actor->prate;
        view.pmode_until = actor->pmode_until; view.knocked = actor->knock.has_value(); view.fhr = actor->player_combat.fhr;
        view.walk_percent = walk_percent(*actor, now);
        view.stance_rate = std::clamp(actor->other_rate, 15, 175);
        // The player's Maul or Feral Rage charges (their states' setfunc 16, FUN_004d9480): one at a time, one group.
        const auto stacks_of = [&](const Player& player) {
            for (const auto& own : player.self_states) {
                const auto* skill = now < own.until ? game_data->skills.get(own.skill) : nullptr;
                if (!skill) continue;
                if (const auto state = game_data->states.find(skill->aurastate); state != game_data->states.end() && state->second.set_func == 16)
                    return View::Stacks{ own.level, own.most };
            }
            return View::Stacks{};
        };
        view.stacks = stacks_of(*actor);
        view.armor_pool = actor->absorb_pool * 256 + actor->absorb_frac; view.armor_max = actor->absorb_max;
        view.seq.assign(actor->seq.begin(), actor->seq.end()); view.seq_frame_ms = actor->seq_frame_ms; view.seq_loop = actor->seq_loop;
        view.gfx = fight.gfx();
        // The friendly auras over a unit (do 65, FUN_005cf010) from every player here: its own, its merc's and its
        // totems', each its aurafilter takes on that unit (FUN_0056b7e0 -> FUN_0056b3e0) as `owner`'s side. FUN_00554de0
        // stands a pet or merc for its owner; two players are one side when the same or in one party.
        const auto allied = [](const Player& one, const Player& other) { return &one == &other || (one.party >= 0 && one.party == other.party); };
        // `gear`: whose gear's enemy auras also show their aurastate on it (Fight::gear_aura_states), -1 none, 0 the player, 1 its merc.
        const auto states_over = [&](float x, float y, int own_aura, const Player& owner, const Monster* pet, bool dead, int gear = -1) {
            std::vector<Fight::AuraOn> auras;
            for (const auto& source : players)
                if (here(*source)) {
                    const bool ally = allied(*source, owner);
                    auto found = fight.auras_of(*source, x, y, false, [&](const d2d::rules::Skill& skill, const Monster* /*holder*/, float from_x, float from_y) {
                        return pet ? fight.aura_takes(skill, *pet, from_x, from_y, ally) : fight.player_takes(skill.aura_filter, x, y, dead, ally, from_x, from_y);
                    });
                    std::ranges::move(found, std::back_inserter(auras));
                }
            auto states = fight.aura_states_of(own_aura, auras);
            if (gear >= 0)
                for (const auto state : fight.gear_aura_states(owner, gear == 1))
                    if (!std::ranges::contains(states, state)) states.push_back(state);
            return states;
        };
        // A merc's: the auras over it, then its own casts' that still run (Fight::merc_add_state: Treachery's Fade).
        const auto merc_states_over = [&](const Player& owner) {
            auto states = states_over(owner.merc->unit.x, owner.merc->unit.y, owner.merc_aura, owner, &*owner.merc, false, 1);
            for (const auto& own : owner.merc_self_states)
                if (const auto* skill = now < own.until ? game_data->skills.get(own.skill) : nullptr; skill && !skill->aurastate.empty() && !std::ranges::contains(states, std::string_view(skill->aurastate)))
                    states.emplace_back(skill->aurastate);
            return states;
        };
        if (actor->merc && actor->merc_npc) {
            view.merc = View::Merc{ actor->merc->unit, actor->merc_npc, actor->merc->mode, 0, actor->merc->one_shots, {}, actor->merc->id, actor->merc->type };
            if (actor->merc->alive() && actor->merc->mode != "DT")   // its own aura runs while it lives (Fight::auras_at)
                view.merc->states = merc_states_over(*actor);
            const auto fighter = fight.merc_fighter();
            view.merc->fhr = fighter.fhr;
            const auto gear = fight.merc_gear();
            const auto& stats = actor->merc_st;
            View::MercSheet sheet;
            sheet.level = stats.level;
            sheet.str = int(stats.str + gear.sum[std::size_t(d2d::d2s::kStr)]);
            sheet.dex = int(stats.dex + gear.sum[std::size_t(d2d::d2s::kDex)]);
            sheet.min = fighter.min; sheet.max = fighter.max; sheet.defense = fighter.defense; sheet.res = fighter.res;
            sheet.life = actor->merc->hit_points; sheet.max_life = fight.merc_max_life();
            sheet.exp = actor->character.header.merc_exp;
            if (const auto* row = d2d::rules::hireling_row(game_data->rules, actor->character.header.expansion(), int(actor->character.header.merc_type), 1)) {
                sheet.next = std::int64_t(stats.level + 2) * row->exp_per_level * (stats.level + 1) * (stats.level + 1);   // the merc_stats level rule's next step
                if (const auto* at_level = d2d::rules::hireling_row(game_data->rules, actor->character.header.expansion(), int(actor->character.header.merc_type), stats.level)) sheet.cls = at_level->cls;
            }
            // FUN_0048a990 reads the unit's whole stats against its base: its states' lists count with its gear's.
            auto added = gear.sum;
            fight.merc_state_stats(added);
            d2d::rules::MercSheetUnit sheet_unit{ .gear = &added, .armor_defense = gear.item_def, .res = sheet.res, .max_life = sheet.max_life, .base_life = actor->merc_st.life };
            if (gear.weapon)
                if (const auto base = game_data->rules.item_base.find(gear.weapon->code); base != game_data->rules.item_base.end()) sheet_unit.weapon_min = base->second.min_1h;
            // Its PanelColour bits from every state on it: the auras over it, a monster's curse, its potions',
            // its gear's casts', its own cast's and a war cry's, its poison.
            // 0x63a380, 0x63a3a0, 0x63a3c0, 0x63a3e0, 0x63a5f0: whether any is on it, a colour each.
            std::vector<std::string_view> merc_states = view.merc->states;
            const auto skill_state = [&](int skill_id, std::uint32_t until, bool target) {
                if (now >= until) return;
                if (const auto* skill = skill_id >= 0 ? game_data->skills.get(skill_id) : nullptr)
                    merc_states.emplace_back(target ? skill->auratarget : skill->aurastate);
            };
            skill_state(actor->curses[1].skill, actor->curses[1].until, true);
            for (const auto& state : actor->merc_potion_states)
                if (now < state.until) merc_states.emplace_back(state.state);
            for (const auto& state : actor->merc_self_states) skill_state(state.skill, state.until, false);
            skill_state(actor->merc_buff.skill, actor->merc_buff.until, false);
            skill_state(actor->merc_cry.skill, actor->merc_cry.until, false);
            if (now < actor->merc_poison_until) merc_states.emplace_back("poison");
            for (const auto name : merc_states)
                if (const auto found = game_data->states.find(std::string(name)); found != game_data->states.end()) {
                    sheet_unit.blue |= found->second.panel_blue;
                    sheet_unit.red |= found->second.panel_red;
                }
            sheet.colour = d2d::rules::merc_sheet_colours(sheet_unit);
            view.merc_sheet = sheet;
        }
        // Only MonProp's irongolem row has a fade over 15, so only a golem's item is asked (rules::fade_effect). No 1.14d MonStats row names it.
        const auto pet_fade = [](const Fight::Pet& pet) { return d2d::rules::fade_effect(false, pet.monster.props.fade, pet.golem_item && pet.golem_item->ethereal); };
        const auto pet_states = [&](const Fight::Pet& pet, const Player& owner) {
            std::vector<std::string_view> states;
            if (!pet.monster.alive()) return states;
            states = states_over(pet.monster.unit.x, pet.monster.unit.y, pet.aura, owner, &pet.monster, false);
            for (const auto& buff : pet.buffs)
                if (const auto* skill = now < buff.until ? game_data->skills.get(buff.skill) : nullptr; skill && !std::ranges::contains(states, std::string_view(skill->aurastate)))
                    states.push_back(skill->aurastate);
            return states;
        };
        for (const auto& pet : actor->pets)
            if (pet.where == level) {
                const auto* skill = game_data->skills.get(pet.skill);
                view.pets.push_back({ pet.monster.npc, pet.monster.unit, pet.monster.mode, skill ? std::string_view(skill->pettype) : std::string_view{},
                                      std::clamp(pet.monster.hit_points * 100 / std::max(pet.monster.stats.hit_points, 1), 0, 100),
                                      pet.monster.one_shots, 0,
                                      pet_states(pet, *actor),
                                      pet.monster.id, std::uint32_t(actor->id), pet.monster.type, pet_fade(pet) });
                view.pets.back().npc.colour = monster_colour(pet.monster, true);
            }
        const auto hostile_to = [&](const Player& other) { return actor->relations.get(actor->id, other.id, d2d::rules::kRelationHostile) != 0; };
        for (const auto& player : players) {                  // the party's mercs and summons, as ours
            if (player.get() == actor || !here(*player)) continue;   // split levels: this level's party
            if (player->merc && player->merc_npc) {                // its life isn't shown (our own pets' portraits only)
                const bool live = player->merc->alive() && player->merc->mode != "DT";
                view.party_pets.push_back({ player->merc->npc, player->merc->unit, player->merc->mode, "hireable", 100, {},
                                            int(fight.merc_gear(*player).sum[std::size_t(d2d::d2s::kFasterGetHitRate)]),
                                            live ? merc_states_over(*player) : std::vector<std::string_view>{},
                                            player->merc->id, std::uint32_t(player->id), player->merc->type });
                view.party_pets.back().npc.colour = player->merc_npc->type_colour();
            }
            for (const auto& pet : player->pets)
                if (pet.where == level) {
                    const auto* skill = game_data->skills.get(pet.skill);
                    view.party_pets.push_back({ pet.monster.npc, pet.monster.unit, pet.monster.mode, skill ? std::string_view(skill->pettype) : std::string_view{},
                                                std::clamp(pet.monster.hit_points * 100 / std::max(pet.monster.stats.hit_points, 1), 0, 100), pet.monster.one_shots, 0,
                                                pet_states(pet, *player),
                                                pet.monster.id, std::uint32_t(player->id), pet.monster.type, pet_fade(pet) });
                    view.party_pets.back().npc.colour = monster_colour(pet.monster, !hostile_to(*player));
                }
        }
        // Run on draws RN only while they walk and have stamina (FUN_0057f090), as our own player.
        const auto running = [](const Player& player) { return player.running && player.player.walking && player.character.stats.values[d2d::d2s::kStamina] > 0; };
        for (const auto& player : players)                    // the others in the game, as their client draws them
            if (player.get() != actor && here(*player)) {
                const int cls = std::max(player->character.character_class, 0);
                auto states = states_over(player->player.x, player->player.y, player->aura, *player, nullptr, player->ghost, 0);
                for (const auto& state : player->self_states)
                    if (const auto* skill = now < state.until ? game_data->skills.get(state.skill) : nullptr; skill && !std::ranges::contains(states, std::string_view(skill->aurastate)))
                        states.push_back(skill->aurastate);
                view.others.push_back({ player->player, cls, player->character.name, std::uint32_t(player->id),
                                        player->character.appearance ? *player->character.appearance : game_data->starting_gear[std::size_t(cls)],
                                        player->ghost ? -1 : player->pmode, running(*player), std::move(states), player->ghost,
                                        hostile_to(*player), false, walk_percent(*player, now),
                                        player->one_shots, stacks_of(*player) });
                view.others.back().unit.rush = rush_of(*game_data, *player, now);
                if (player->pmode < 0) view.others.back().unit.cast_light = 0;
            }
        // FUN_0047a560: any roster record whose relation to the local player has bit 8 (FUN_004dc440(record, local, 8)),
        // wherever that player is.
        view.hostile_to_us = std::ranges::any_of(players, [&](const auto& player) {
            return player.get() != actor && player->relations.get(player->id, actor->id, d2d::rules::kRelationHostile) != 0;
        });
        for (const auto& player : players)
            if (player->body && player->body->level == level)
                view.bodies.push_back({ player->body->x, player->body->y, player->body->dir, player->body->gfx, player->id, std::max(player->character.character_class, 0),
                                        player->body->raised, player->body->raisers });
        const auto roster_row = [&](const Player& player) {
            if (&player == actor) return;
            const Level* theirs = level_of(player);
            // 0x7f's life % (FUN_0053cdf0's FUN_00621f20): stat 6's and the
            // maximum's whole points, 0 with no whole maximum.
            const auto& values = player.character.stats.values;
            const auto most = values[d2d::d2s::kMaxLife] >> 8;
            const int life = most != 0 ? int((values[d2d::d2s::kLife] >> 8) * 100 / most) : 0;
            view.roster.push_back({ std::uint32_t(player.id), player.character.name, std::max(player.character.character_class, 0), int(player.character.stats.get(d2d::d2s::kLevel)),
                                    player.party, same_party(player, *actor) && theirs ? theirs->id : 0, actor->relations.party_state(actor->id, player.id), life,
                                    // 0x55b350: the node's flags, 0 for oneself or no node.
                                    actor->relations.get(actor->id, player.id, 0xffff), player.relations.get(player.id, actor->id, 0xffff) });
        };
        for (const auto& player : players) roster_row(*player);
        for (const Player* player : elsewhere) roster_row(*player);
        view.party = actor->party;
        view.ghost = actor->ghost;
        view.all_dead = shared_screen() && !anyone_alive();
        if (level == fight.mon_level) {
            // The client's rooms: the near list of the player's room (unit
            // +0x1b4, d2d_act5_rooms_near). As the player changes rooms,
            // FUN_00537b50 sends the units of each room new to it
            // (FUN_0053a8e0: 0x07, the client into the room's set, FUN_0061a660,
            // then FUN_00571f90 per unit in its list) and hides each room that
            // left it (FUN_0053a9b0, the client out of it, FUN_0061a700), so a client has a
            // monster exactly while it stands in one of those rooms. A level
            // with no rooms (a test's) shows them all. A room is any of the
            // act's (FUN_005545c0), so a chaser that came over an outdoor edge
            // (Fight::monsters_cross) and still stands in the level left is in
            // that level's room, next door (Level::nearby).
            const auto client_rooms = near_rooms(*game_data, *level, actor->player.x, actor->player.y);
            const auto in_client_rooms = [&](const Monster& monster) {
                if (level->rooms.empty()) return true;
                const Level* holder = level;
                int room = room_of(*level, monster.unit.x, monster.unit.y);
                for (std::size_t next = 0; room < 0 && next < level->nearby.size(); ++next) {
                    holder = level->nearby[next].level;
                    room = room_of(*holder, float(monster.unit.x) - float(level->nearby[next].dx), float(monster.unit.y) - float(level->nearby[next].dy));
                }
                return room >= 0 && std::ranges::contains(client_rooms, std::pair<const Level*, int>{ holder, room });
            };
            for (const auto& monster : fight.monsters)
                if (!monster.gone && in_client_rooms(monster)) {
                    view.monsters.push_back(monster);
                    view.monsters.back().npc.colour = monster_colour(monster);
                    if (monster.charging >= 0 && monster.unit.walking && monster.step >= 0 && std::size_t(monster.step) < monster.steps.size()) {
                        const auto [to_x, to_y] = monster.steps[std::size_t(monster.step)];
                        view.monsters.back().unit.rush = charge_toward(monster.unit, (float(to_x) + 0.5f) / 5, (float(to_y) + 0.5f) / 5, now);
                    }
                    if (monster.whirl) view.monsters.back().unit.rush = { .kind = Rush::whirl, .facing = monster.unit.facing.now };   // FUN_004d84c0: a monster's too
                }
            for (const auto& missile : fight.missiles)
                if (missile.info && !missile.unseen)   // the server's alone (Blizzard's shards): the client shows its own
                    view.missiles.push_back(shot_of(missile));
        }
        if (actor->attack_mon >= 0 && std::size_t(actor->attack_mon) < fight.monsters.size()) view.attack = fight.monsters[std::size_t(actor->attack_mon)].id;
        view.attack_skill = actor->attack_skill;
        if (loot.ground_level == level) view.ground = loot.ground;
        for (const auto& fire : fires) if (fire.level == level) view.fires.push_back({ fire.x, fire.y, fire.npc, fire.born });
        for (std::size_t k = 0; k < actor->corpses.size(); ++k)
            if (actor->corpses[k].level == level) view.corpses.push_back({ actor->corpses[k].x, actor->corpses[k].y, actor->corpses[k].dir, actor->corpses[k].gfx, int(k) });
        for (int k = 0; k < int(portal.size()); ++k)
            if (portal[std::size_t(k)].level == level)
                view.portals.push_back({ portal[std::size_t(k)].x, portal[std::size_t(k)].y,
                                         k == 6 ? d2d::rules::SevenTombsQuest::kLair
                                                : portal[std::size_t(k ^ 1)].level ? portal[std::size_t(k ^ 1)].level->id : d2d::rules::CainQuest::kTristram,
                                         portal[std::size_t(k)].born, k });
        if (cain_portal.level == level) view.portals.push_back({ cain_portal.x, cain_portal.y, 1, cain_portal.born, int(kGamePortals), cain_portal_closes });
        for (const auto& gate : cage_portal)
            if (gate.level == level) view.portals.push_back({ gate.x, gate.y, 1, gate.born, int(kGamePortals) });
        const auto keys_of = [&](const Level& listed) {
            for (const auto& npc : listed.npcs) view.npc_keys.push_back({ listed.id, npc.hc_idx, npc.root == "objects" ? npc.object_id : 0, npc.x, npc.y, npc.palace, npc.quest });
        };
        view.npc_states = npc_states;
        grow_states(view.npc_states, *level);
        view.npc_states.resize(level->npcs.size());
        keys_of(*level);
        for (const auto& neighbour : level->nearby) {           // then the neighbours', Level::nearby order
            const auto found = other_npcs.find(neighbour.level);
            auto states = found != other_npcs.end() ? found->second : npc_start(*neighbour.level);
            grow_states(states, *neighbour.level);
            states.resize(neighbour.level->npcs.size());
            view.npc_states.insert(view.npc_states.end(), states.begin(), states.end());
            keys_of(*neighbour.level);
        }
        if (now < actor->boost.until) { view.boost = actor->boost.stats; view.boost_code = shrine_code(actor->boost.shrine); }
        view.tome_counts = actor->tomes.entries;   // the S->C 0x22s the client has had (FUN_0045ddb0: each sets its entry's count)
        if (now < actor->boost.until)
            view.effects.push_back({ 1, shrine_code(actor->boost.shrine), actor->boost.instance, actor->boost.until - now, dismiss_effects && actor->boost.instance != 0 && dismissible_shrine_effect(shrine_code(actor->boost.shrine), actor->boost.stats) });
        for (const auto& state : actor->self_states) {
            if (now >= state.until) continue;
            const auto* skill = game_data->skills.get(state.skill);
            view.effects.push_back({ 0, state.skill, state.instance, state.until - now,
                                     dismiss_effects && state.instance != 0 && skill && dismissible_self_effect(skill->name) });
        }
        view.aura = actor->aura;
        view.aura_states = states_over(actor->player.x, actor->player.y, actor->aura, *actor, nullptr, actor->ghost, 0);
        view.gold_lost = int(actor->gold_lost);
        view.hand_status = actor->hand_status;
        for (const auto& state : actor->self_states) view.buffs.push_back(state.skill);
        view.day = day;
        view.den_cleared = den.state >= 4;
        view.diablo_red = terror.released && (lead().character.header.expansion() || !terror.dead);   // event 13 only in a classic game (LAB_005b5369)
        {   // FUN_00544190: a record's +0xe8 if it has one (Tools), else FUN_00543f90
            // The log as the client has it: what the join sent, then only what a 0x5d sent (the records'
            // FUN_00544300 flag-1 sends, ev::QuestNews: rules::quest_log_sent_by_event), each through FUN_00544190's
            // act test, and the 0x52 an opened log asks for (ev::QuestLogs). The join's own sends (FUN_00546270: its FUN_0053d670 and FUN_00544520 are the 0x28 quest
            // words and the 0x29 game flags, no log) are the first player's two +0xd4 sends (rules::join_log_sends);
            // a later player's +0xd8s send to everyone as the World's. A done quest (bits 0 / 15 without 13 / 14)
            // isn't sent (the records' per-player callbacks), so it reads as 0.
            const auto& quest_bits = actor->character.header.quests[std::size_t(std::clamp(actor->character.header.active_difficulty(), 0, 2))];
            d2d::rules::QuestLogStates worked_out{};
            act1_log(worked_out, quest_bits);
            act2_log(worked_out, quest_bits);
            act3_log(worked_out, quest_bits);
            act4_log(worked_out, quest_bits);
            act5_log(worked_out, quest_bits);
            for (int quest = 1; quest < int(worked_out.size()); ++quest) {
                const bool bit0 = d2d::rules::quest::bit(quest_bits, quest, 0) || d2d::rules::quest::bit(quest_bits, quest, 15);
                if (bit0 && !d2d::rules::quest::bit(quest_bits, quest, 13) && !d2d::rules::quest::bit(quest_bits, quest, 14)) worked_out[std::size_t(quest)] = 0;
            }
            if (!std::exchange(actor->sent_log_joined, true)) {
                actor->sent_log = actor->later_join ? d2d::rules::QuestLogStates{} : d2d::rules::join_log_sends(quest_bits, betrayal.open);
                for (int quest = 1; quest < int(actor->sent_log.size()); ++quest)
                    if (!d2d::rules::quest_log_send_in_act(quest, act())) actor->sent_log[std::size_t(quest)] = 0;
            }
            for (const auto& event : actor->events) {
                if (const auto* logs = std::get_if<ev::QuestLogs>(&event)) actor->sent_log = logs->states;
                if (const auto* news = std::get_if<ev::QuestNews>(&event);
                    // 0x545920
                    news && news->quest > 0 && std::size_t(news->quest) < actor->sent_log.size() && d2d::rules::quest_log_send_in_act(news->quest, act()))
                    actor->sent_log[std::size_t(news->quest)] = news->state >= 0 ? std::uint8_t(news->state) : worked_out[std::size_t(news->quest)];
            }
            view.quest_log = actor->sent_log;
            for (std::size_t quest = 1; quest < view.game_quests.size(); ++quest)
                view.game_quests[quest] = std::uint16_t((game_quest_done(quest) ? 1 << 13 : 0)
                                                        | (closed_at_join[quest] ? 1 << 15 : 0));
        }
        view.den_left = std::max(den_left, 0);
        view.arreat_left = rescue.left();
        {
            d2d::rules::StatSum sum{};
            (void)fight.player_fighter(nullptr, nullptr, nullptr, &sum);
            view.light_bonus = sum.size() > d2d::d2s::kLightRadius ? int(sum[d2d::d2s::kLightRadius]) : 0;
            view.panel = actor->character.panel;
            view.stat_sum.clear();
            for (std::size_t stat = 0; stat < actor->psum.size(); ++stat) if (actor->psum[stat] != 0) view.stat_sum.emplace_back(int(stat), int(actor->psum[stat]));
            if (actor->store.npc >= 0) {
                view.store = actor->store;
                view.store->reduced = int(sum[d2d::d2s::kReducedPrices]);   // the player's gear: off what the store charges
            }
        }
        view.has_character = true;
        view.header = actor->character.header; view.stats = actor->character.stats; view.items = actor->character.items; view.held = actor->held;
        view.merc_items = actor->character.merc_items;
        view.hire_offers = hire_offers(act());
        return view;
    }

// The actor's save header: the held item stowed, Resurrect's hand undone, places, level, time, map and the look
// (FUN_00568f20 -> FUN_0063e510 with the player's class and mode).
auto World::save_header() -> d2d::d2s::Header {
        stow_held(*game_data, actor->character.header.cls, actor->character.items, actor->held);                  // the item in hand goes back first
        auto header = actor->character.header;
        if (header.right_skill == std::uint32_t(kResurrectSkill)) header.right_skill = actor->right_before;   // co-op's only: never in a save
        if (header.right_swap == std::uint32_t(kResurrectSkill)) header.right_swap = 0;
        d2d::d2s::put_places(header, ids_to_places(actor->charged, d2d::rules::save_order(game_data->rules, actor->character.items)));
        header.level = std::uint8_t(std::clamp<std::int64_t>(actor->character.stats.get(d2d::d2s::kLevel), 1, 99));
        header.last_played = std::uint32_t(std::uint64_t(std::time(nullptr)) & 0xffffffffu);   // the save's 32 bits
        header.map_id = game_data->map_seed;
        // The save's tints leave states out (FUN_0062c100's state loop sets no tint byte); its
        // crossbow rule asks the player's mode and a shapeshift (FUN_0063d930 -> FUN_0064f380 with mode -1,
        // FUN_00645270 on the hero's self-cast states: Werewolf, Werebear).
        std::vector<std::string_view> shifted;
        for (const auto& state : actor->self_states)
            if (const auto* skill = game_data->skills.get(state.skill)) shifted.emplace_back(skill->aurastate);
        if (actor->character.appearance)
            header.set_look(game_data->item_pieces.empty() || game_data->comp.empty() ? *actor->character.appearance
                : game_data->look_of(actor->character.items, {}, d2d::compcode::LookTarget::save,
                                       int(actor->character.header.cls), actor->pmode, shifted));
        return header;
    }

// The corpse list holds one (PlrSave2.cpp): rules::corpse_to_save's, by its repair at Malah.
auto World::saved_corpse() -> const std::vector<d2d::d2s::Item>* {
        static const std::vector<d2d::d2s::Item> no_corpse;
        std::vector<const std::vector<d2d::d2s::Item>*> corpses;
        for (const auto& corpse : actor->corpses) corpses.push_back(&corpse.items);
        constexpr int kMalah = 0x201;
        const int kept = d2d::rules::corpse_to_save(game_data->rules, corpses, game_data->mon_npc[std::size_t(game_data->mon_bin[kMalah])].id, actor->character.header, reduced_prices());
        return kept < 0 ? &no_corpse : corpses[std::size_t(kept)];
    }

// The item the save's "kf" keeps (FUN_00569a00): the player's Iron Golem's while they have the skill, by items or not. One not up
// yet is still the save's.
auto World::saved_golem() -> std::optional<d2d::d2s::Item> {
        constexpr int kIronGolem = 0x5a;
        if (actor->kept_golem) return actor->kept_golem;
        for (const auto& pet : actor->pets)
            if (pet.golem_item && pet.monster.alive() && fight.skill_level(kIronGolem) > 0) return pet.golem_item;
        return std::nullopt;
    }

auto World::save_bytes(std::span<const std::byte> raw) -> std::expected<std::vector<std::byte>, std::string> {
        if (!game_data->item_tables) return std::unexpected("no item tables");
        // A save mid game (a joiner's every few minutes): the item in hand stays in hand.
        auto items = actor->character.items;
        auto held = actor->held;
        const auto header = save_header();
        std::swap(items, actor->character.items);
        actor->held = std::move(held);
        try {
            const auto& rules = game_data->rules;
            const auto corpse = d2d::rules::save_order(rules, *saved_corpse()), merc = d2d::rules::save_order(rules, actor->character.merc_items);
            const auto golem = saved_golem();
            auto out = d2d::d2s::write_save(raw, header, fight.own_stats(), d2d::rules::save_order(rules, std::move(items)), *game_data->item_tables,
                                            &corpse, &merc, &golem);
            actor->character.header.last_played = header.last_played;
            return out;
        } catch (const std::exception& error) {
            return std::unexpected(std::string("write failed: ") + error.what());
        }
    }

// The character to the CharacterStore: the save's header with what the
// game changed (level, when last played, the gear's look), its stats and
// items. "" when it's written, else why not.
auto World::save() -> std::string {
        if (!characters) return "no character store";
        const auto header = save_header();
        const auto& rules = game_data->rules;
        const auto corpse = d2d::rules::save_order(rules, *saved_corpse()), merc = d2d::rules::save_order(rules, actor->character.merc_items);
        const auto golem = saved_golem();
        const auto err = characters->save(header, fight.own_stats(), d2d::rules::save_order(rules, actor->character.items), &corpse, &merc, &golem);
        if (err.empty()) actor->character.header.last_played = header.last_played;
        d2d::log::info("save {}: {}", header.name, err.empty() ? "written" : err);
        return err;
    }

}  // namespace d2d::game
