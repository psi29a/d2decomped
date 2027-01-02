// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): input: the mouse, gamepads, local co-op seats and focus. The rest is in
// this directory.
#include "session.hpp"

#include "audio/audio.hpp"
#include "common.hpp"
#include "corpse_select.hpp"
#include "frontend/roster.hpp"
#include "input/gamepad.hpp"
#include "input/gamepad_map.hpp"
#include "input/hand_hold.hpp"
#include "input/key_walk.hpp"
#include "input/keyconfig.hpp"
#include "input/touch/input.hpp"
#include "input/touch/walk_goal.hpp"
#include "internal.hpp"
#include "load.hpp"
#include "near_players.hpp"
#include "panels/belt_popup.hpp"
#include "panels/controls.hpp"
#include "panels/panels.hpp"
#include "panels/party.hpp"
#include "platform.hpp"
#include "render/ingame.hpp"
#include "render/perspective.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "skills/pad.hpp"
#include "ui.hpp"

#include <ai/units.hpp>
#include <click_spot.hpp>
#include <combat.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <inventory.hpp>
#include <item_price.hpp>
#include <item_text.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <log.hpp>
#include <monsters.hpp>
#include <object_ids.hpp>
#include <object_sounds.hpp>
#include <rules.hpp>
#include <search_enemy.hpp>
#include <search_facing.hpp>
#include <search_walk.hpp>
#include <skills.hpp>
#include <transmute_flash.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <format>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {

// This frame's commands from the mouse and keys; a skill's click goes through its own target
// search (FUN_00467880: near_pick, shift_pick, open_spot), its UseSkill naming the target's type.
auto ClientSession::input(const Mouse& mouse, bool over_ui) const -> std::vector<Command> {
        std::vector<Command> out;
        if (view.dead && (!view.ghost || view.all_dead)) {   // a click, once the death has played, respawns
            if (mouse.press_this_frame) out.push_back(cmd::Resurrect{});
            return out;
        }
        if (over_ui) return out;
        // Screen -> world: invert the iso projection around the player,
        // who sits at (kW/2, camera_screen_y()).
        const auto [flat_x, flat_y] = Perspective(ui_width()).cursor(mouse.x, mouse.y);
        const float iso_u = float(flat_x - ui_width() / 2) / (kIsoW / 2);
        const float iso_v = float(flat_y - camera_screen_y()) / (kIsoH / 2);
        const float world_x = cam_x + (iso_u + iso_v) / 2, world_y = cam_y + (iso_v - iso_u) / 2;
        const int hovered_monster_index = hovered_monster();
        const bool live = hovered_monster_index >= 0 && view.monsters[std::size_t(hovered_monster_index)].alive();
        // A hand's skill at the cursor, at `unit` or the ground (-1): the press's FUN_004629a0 (left) /
        // FUN_00462ba0 (right), and a held frame's FUN_00462a20 / FUN_00462c20, all into FUN_004625b0.
        // The skill's own search may name one first (FUN_004621d0 -> FUN_00467880): SearchEnemyNear
        // on any click, and it alone (near_pick); else with no unit there and shift (stand still)
        // held, or for the right button, SearchEnemyXY (shift_pick), then SearchOpenXY. The command says shift was held.
        // None of them runs unless the skill can go now (FUN_004d9fc0 0: View::hand_status), nor on a
        // held frame of the left hand without shift while the player walks (FUN_00467880's first
        // gate: flags 8 and 1, FUN_00622d00; rules::skill_search_goes).
        // A hostile player under the cursor (View::OtherPlayer::hostile: relation bit 8), alive: the hand's
        // skill goes at them as at a monster, a unit of type 0 (the World strikes them: Fight::hit_player).
        const auto* hostile_player = hovered_npc <= -4000 && std::size_t(-4000 - hovered_npc) < view.others.size()
                                         ? &view.others[std::size_t(-4000 - hovered_npc)] : nullptr;
        if (hostile_player && (!hostile_player->hostile || hostile_player->dead || hostile_player->ghost)) hostile_player = nullptr;
        const auto use_hand = [&](bool left, int unit, bool held_frame = false, int unit_kind = 1) {
            const int skill = left ? skillbar.left : skillbar.right;
            const bool stand = function_held(keys::kStandStill);
            int unit_type = unit_kind;
            float at_x = world_x, at_y = world_y;
            if (const auto ally = unit < 0 ? hovered_ally(skill) : std::nullopt) std::tie(unit_type, unit) = *ally;
            const std::uint32_t flags = (held_frame ? d2d::rules::kClickHeld : d2d::rules::kClickPress) | (left ? d2d::rules::kClickLeft : 0) | (stand ? d2d::rules::kClickShift : 0);
            if (d2d::rules::skill_search_goes(flags, view.player.walking) && view.hand_status[left ? 0 : 1] == 0 && !near_pick(skill, unit, unit_type, at_x, at_y)) {
                if (unit < 0 && d2d::rules::search_near(flags, false)) unit = shift_pick(skill);   // shift, or the right button
                if (const auto spot = open_spot(skill, unit, world_x, world_y)) {   // off a wall, at the ground
                    std::tie(at_x, at_y) = *spot;
                    unit = -1;
                }
            }
            out.push_back(cmd::UseSkill{ skill, at_x, at_y, unit, left, left ? skillbar.left_item : skillbar.right_item, stand, unit_type });
        };
        // A held frame (hand_hold.hpp; FUN_00462930 lets it through). False: the left hand walks instead.
        const auto hold_hand = [&](bool left) {
            const int target = view.monster(click_target);
            switch (hand_hold::held(left, target >= 0 && view.monsters[std::size_t(target)].alive(), function_held(keys::kStandStill))) {
                case hand_hold::Held::kLatched: use_hand(left, click_target, true); return true;
                case hand_hold::Held::kSkill: use_hand(left, -1, true); return true;
                case hand_hold::Held::kWalk:  return false;
            }
            return false;
        };
        // The right press: Resurrect (co-op) takes the body nearest the click; any other skill goes at the cursor.
        const auto right_press = [&] {
            if (skillbar.right != kResurrectSkill && !live && hostile_player) use_hand(false, int(hostile_player->id), false, 0);
            else if (skillbar.right != kResurrectSkill) use_hand(false, live ? view.monsters[std::size_t(hovered_monster_index)].id : -1);
            else if (const auto* body = body_near(world_x, world_y, 1.5f)) out.push_back(cmd::UseSkill{ kResurrectSkill, body->x, body->y, body->id });
        };
        if (touch_enabled && last_device == touch::LastDevice::Touch) {
            // Touch stick and ground taps own locomotion; a leftover mouse packet must not click-to-walk.
            if (!(pad_field() && !touch_pointer.active)) return out;
            if (mouse.rpress_this_frame) right_press();
            return out;
        }
        // A walk on the ground (FUN_004623c0): in whole subtiles from the unit's,
        // the spot goes out to a least distance (3 a press, 4 held, 5 running;
        // rules::click_spot), and none goes on the unit's own subtile. The run
        // bit is the run key or toggle with stamina left (FUN_0044bec0,
        // FUN_00462d00), as the run button draws it.
        const auto ground_move = [&](bool press, std::vector<Command>& into) {
            const auto subtile = [](float cells) { return int(std::floor(cells * 5)); };
            const bool run = view.running && character.stats.values[d2d::d2s::kStamina] > 0;
            const std::uint32_t flags = (press ? d2d::rules::kClickPress : d2d::rules::kClickHeld) | (run ? d2d::rules::kClickRun : 0);
            const int click_x = subtile(world_x), click_y = subtile(world_y);
            const auto spot = d2d::rules::click_spot(subtile(view.player.x), subtile(view.player.y), click_x, click_y, flags);
            if (!spot) return;
            if (spot->x == click_x && spot->y == click_y) into.push_back(cmd::Move{ world_x, world_y, press });
            else into.push_back(cmd::Move{ (float(spot->x) + 0.5f) / 5.f, (float(spot->y) + 0.5f) / 5.f, press });   // the spot's subtile centre
        };
        if (view.ghost) {                                    // a ghost only walks
            if (mouse.press_this_frame || mouse.down) ground_move(mouse.press_this_frame, out);
            return out;
        }
        if (mouse.press_this_frame) {   // 0x44bf40: the field's press: 8 a run, 4 standing still
            if (live) use_hand(true, view.monsters[std::size_t(hovered_monster_index)].id);
            else if (hostile_player) use_hand(true, int(hostile_player->id), false, 0);
            else if (hovered_ground() >= 0) out.push_back(cmd::Pickup{ view.ground[std::size_t(hovered_ground())].id });
            else if (hovered_npc >= 0 || (hovered_npc <= -2000 && hovered_npc > -2000 - int(d2d::game::World::kGamePortals)) || (hovered_npc <= -3000 && hovered_npc > -3016)
                     || (hovered_npc <= -4000 && hovered_npc > -4000 - int(view.others.size())))
                out.push_back(cmd::Interact{ hovered_npc });
            else if (function_held(keys::kStandStill)) use_hand(true, -1);   // 0x7a0664: no step, the skill there
            else ground_move(true, out);
        } else if (mouse.down) {                             // held: the attack goes on, else the walk re-aims
            if (!hold_hand(true) && !hold_interact)          // with an interact queued the hold does nothing (FUN_00462a20, LAB_00462b1d)
                ground_move(false, out);
        }
        if (mouse.rpress_this_frame) right_press();
        else if (mouse.rdown && right_hold && skillbar.right != kResurrectSkill) hold_hand(false);
        return out;
    }

// Whether a player is in our party: the roster in a d2d LAN game, the units a game.exe host sent, always on one screen.
auto ClientSession::in_our_party(std::uint32_t player_id) const -> bool {
        if (lan_game()) {                                          // a d2d LAN game: the View's roster
            const auto row = std::ranges::find(view.roster, player_id, &View::RosterRow::id);
            return row != view.roster.end() && view.party >= 0 && row->party == view.party;
        }
        if (!net_game) return true;
        const auto self = net_game->units.find(std::uint64_t(net_game->self_id));
        const auto other = net_game->units.find(std::uint64_t(player_id));
        return self != net_game->units.end() && other != net_game->units.end()
            && self->second.party != 0xffff && self->second.party == other->second.party;
    }

// The merc, a pet or a party member under the cursor, for a hand whose skill takes one: its type and id.
auto ClientSession::hovered_ally(int skill) const -> std::optional<std::pair<int, int>> {
        const auto* row = scene ? scene->skills.get(skill) : nullptr;
        if (!row) return std::nullopt;
        const auto index_from = [this](int first, std::size_t count) { return hovered_npc <= first && std::size_t(first - hovered_npc) < count ? first - hovered_npc : -1; };
        if (row->target_pet) {
            if (hovered_npc == -2 && view.merc)                     // a joined game's by the host's id (net_overlay keeps it out of net_monsters)
                return net_game ? net_game->merc_id != 0 ? std::optional(std::pair{ 1, int(net_game->merc_id) }) : std::nullopt : std::pair{ 1, view.merc->id };
            if (const int index = index_from(kOwnPetNpc, view.pets.size()); index >= 0) return std::pair{ 1, view.pets[std::size_t(index)].id };
        }
        if (row->target_ally) {
            if (const int index = index_from(kPartyPetNpc, view.party_pets.size()); index >= 0) return std::pair{ 1, view.party_pets[std::size_t(index)].id };
            if (const int index = index_from(-4000, view.others.size()); index >= 0 && in_our_party(view.others[std::size_t(index)].id)) return std::pair{ 0, int(view.others[std::size_t(index)].id) };
        }
        return std::nullopt;
    }

// A shift-click at the ground with a SearchEnemyXY skill (Attack, Bash, Jab, Zeal...): game.exe's
// client first takes a monster on one of five spots about 3 subtiles from the player, its facing's
// way first (FUN_00467880 -> FUN_00467660, rules::search_enemy_xy; cursor-units.md "The skill's
// own target search"). A spot counts with a unit's own collision bit on it (0x180: a player's or
// a live monster's plus, a SizeX 3 monster's 3 x 3). The monster's id, or -1.
// Only at skill status 0 (FUN_004d9fc0, View::hand_status: use_hand).
// The facing is FUN_006238c0's (rules::search_facing), the units go in the near rooms' list order
// (FUN_00641cb0, rules::search_enemy_xy_walk: each room's units in the client's own list, unit_filing).
// The pets are monsters there too (near_pets: ours and the party's), their interact bit
// FUN_00465c60's pet arm (pet_interact). It runs with shift, or for the right button with
// no target (rules::search_near).
auto ClientSession::shift_pick(int skill) const -> int {
        const auto* info = scene ? scene->skills.get(skill) : nullptr;
        if (!info || !info->search_enemy_xy) return -1;
        const auto subtile = [](d2d::game::Fine fine) { return int(fine.raw >> 16); };
        const auto cell_subtile = [](float cells) { return int(std::floor(cells * 5)); };
        const int level_id = level ? level->id : 0;
        const auto* left_skill = scene->skills.get(skillbar.left);
        const auto* right_skill = scene->skills.get(skillbar.right);
        const bool target_pet = (left_skill && left_skill->target_pet) || (right_skill && right_skill->target_pet);
        const auto pets = d2d::client::near_pets(view);
        std::vector<d2d::rules::SearchUnit> units;
        std::vector<d2d::rules::RoomUnit> listed;
        units.reserve(view.monsters.size() + pets.size());
        listed.reserve(units.capacity());
        for (const auto& monster : view.monsters) {
            const bool known = monster.type >= 0 && std::size_t(monster.type) < scene->monsters.types.size();
            const bool shift_sel = known && scene->monsters.types[std::size_t(monster.type)].shift_sel;
            units.push_back({ subtile(monster.unit.x), subtile(monster.unit.y), monster.unit.shape.size, 1, monster.alive() ? 1 : 0, monster.targetable(), shift_sel,
                              !monster.ally_not_interact(*scene, level_id) });
            listed.push_back({ level ? d2d::game::room_of(*level, monster.unit.x, monster.unit.y) : -1, true, unit_filing.of(1, std::uint32_t(monster.id)) });
        }
        const bool town = d2d::rules::level_ids::is_town(level_id);
        for (const auto& pet : pets) {
            const bool known = pet.type >= 0 && std::size_t(pet.type) < scene->monsters.types.size();
            const bool shift_sel = known && scene->monsters.types[std::size_t(pet.type)].shift_sel;
            units.push_back({ subtile(pet.unit->x), subtile(pet.unit->y), pet.unit->shape.size, 1, pet.alive ? 1 : 0, pet.alive, shift_sel,
                              d2d::client::pet_interact(town, pet.own, d2d::client::player_hostile(view, pet.owner), target_pet) });
            listed.push_back({ level ? d2d::game::room_of(*level, pet.unit->x, pet.unit->y) : -1, true, unit_filing.of(1, std::uint32_t(pet.id)) });
        }
        // FUN_00641cb0 walks the near list of the player's room, each room's units by their place in its list.
        std::vector<int> rooms;
        if (level)
            for (const auto& [room_level, room] : d2d::game::near_rooms(*scene, *level, view.player.x, view.player.y))
                if (room_level == level) rooms.push_back(room);
        const auto stamped = [&subtile](const UnitState& unit, int spot_x, int spot_y) {
            if (!unit.shape.stamps()) return false;
            const int across = std::abs(spot_x - subtile(unit.x)), down = std::abs(spot_y - subtile(unit.y));
            return unit.shape.box() ? across <= 1 && down <= 1 : across + down <= 1;
        };
        const auto unit_bits = [&](int spot_x, int spot_y) {
            return stamped(view.player, spot_x, spot_y)
                || std::ranges::any_of(view.others, [&](const auto& other) { return !other.ghost && stamped(other.unit, spot_x, spot_y); })
                || std::ranges::any_of(view.monsters, [&](const auto& monster) { return monster.alive() && stamped(monster.unit, spot_x, spot_y); })
                || std::ranges::any_of(pets, [&](const auto& pet) { return pet.alive && stamped(*pet.unit, spot_x, spot_y); });
        };
        // FUN_006238c0: at the path target (+0x10 / +0x12, SP1) use its +0x65;
        // elsewhere use the 64-way direction from the player to that target. The
        // drawn direction repairs +0x65 when the 16-way and 64-way copies differ.
        const auto& self = view.player;
        int facing = self.facing.goal;
        if (d2d::game::missile_direction(self.facing.now, 16) != self.dir) {
            const auto sector = std::ranges::find(d2d::game::kDir16FromSector, self.dir) - std::begin(d2d::game::kDir16FromSector);
            facing = int(sector * 4) & 0x3f;
        }
        facing = d2d::rules::search_facing(subtile(self.x), subtile(self.y),
                                           cell_subtile(view.path_target_x), cell_subtile(view.path_target_y), facing);
        const int pick = d2d::rules::search_enemy_xy_walk(facing, subtile(self.x), subtile(self.y), info->targetable_only, units, listed, rooms, unit_bits);
        if (pick < 0) return -1;
        return std::size_t(pick) < view.monsters.size() ? view.monsters[std::size_t(pick)].id : pets[std::size_t(pick) - view.monsters.size()].id;
    }

// A SearchEnemyNear skill (Raise Skeleton, Corpse Explosion, Iron Golem, Psychic Hammer, Fist of the
// Heavens, Taunt...): game.exe's client takes the unit nearest the click under 10 (FUN_00467880 ->
// FUN_00467490, rules::search_enemy_near; cursor-units.md "The skill's own target search"), from
// the target monster's subtile when there is one: a live monster, or with a TargetCorpse skill a
// corpse in DD; Iron Golem a ground item of a metal base (Items bitfield1 & 2), at any distance.
// None leaves the target and the click as they were. The spot goes to the pick's subtile centre.
// The units go in the near rooms' list order (FUN_0065ac70, rules::search_enemy_near_walk: each
// room's units in the client's own list, unit_filing), so equals tie apart as game.exe's do.
// The other players go in through add_near_players (near_players.cpp: FUN_00465c60's player arm,
// relation bit 8, or FUN_00464f70's TargetAlly party pass), and one picked goes as a type 0 target.
// The ground items go by the order they arrived in their room's list (ground_arrival; only Iron
// Golem's search sees them).
// The pets (near_pets: ours and the party's, and a joined game's monsters with an owner) go
// through FUN_00465c60's pet arm (pet_interact), then FUN_00464ec0's TargetPet pass (ours)
// and FUN_00464f70's TargetAlly pass (an owner in our party; ours while we're in one).
auto ClientSession::near_pick(int skill, int& unit, int& unit_type, float& at_x, float& at_y) const -> bool {
        constexpr int kIronGolemSkill = 0x5a;   // FUN_00467490's FUN_00643ce0 == 0x5a
        const auto* info = scene ? scene->skills.get(skill) : nullptr;
        if (!info || !info->search_enemy_near) return false;
        const auto subtile = [](d2d::game::Fine fine) { return int(fine.raw >> 16); };
        const auto cell_subtile = [](float cells) { return int(std::floor(cells * 5)); };
        const int level_id = level ? level->id : 0;
        const bool iron_golem = skill == kIronGolemSkill;
        const auto* left_skill = scene->skills.get(skillbar.left);
        const auto* right_skill = scene->skills.get(skillbar.right);
        const bool target_ally = (left_skill && left_skill->target_ally)
            || (right_skill && right_skill->target_ally);
        const bool target_pet = (left_skill && left_skill->target_pet)
            || (right_skill && right_skill->target_pet);
        const auto pets = d2d::client::near_pets(view);
        std::vector<d2d::rules::NearUnit> units;
        std::vector<d2d::rules::RoomUnit> listed;
        units.reserve(view.monsters.size() + view.others.size() + (iron_golem ? view.ground.size() : 0) + pets.size());
        listed.reserve(units.capacity());
        // We, as FUN_00464f70 sees our own pet's owner: FUN_0047a520(us, us), in a party.
        const auto in_party = [&] {
            if (lan_game()) return view.party >= 0;
            if (!net_game) return true;
            const auto self = net_game->units.find(std::uint64_t(net_game->self_id));
            return self != net_game->units.end() && self->second.party != 0xffff;
        };
        const bool town = d2d::rules::level_ids::is_town(level_id);
        const auto pet_hit = [&](bool own, std::uint32_t owner) {
            return d2d::client::pet_hit(town, own, d2d::client::player_hostile(view, owner), target_pet, target_ally,
                                        own ? in_party() : in_our_party(owner));
        };
        for (const auto& monster : view.monsters) {
            const bool alive = monster.alive();
            const int mode = alive ? 1 : monster.mode == "DD" ? 0xc : 0;
            const bool known = monster.type >= 0 && std::size_t(monster.type) < scene->monsters.types.size();
            const bool corpse_hit = info->target_corpse && known
                && corpse_cursor_takes(left_skill, right_skill, monster,
                                       scene->monsters.types[std::size_t(monster.type)],
                                       d2d::rules::level_ids::is_town(level_id));
            std::uint32_t owner = 0;
            if (net_game) {
                const auto found = net_game->units.find(std::uint64_t(monster.id));
                if (found != net_game->units.end()) owner = found->second.owner;
            }
            // A joined game's monster with an owner is a pet (FUN_00479150's list).
            const bool interact = owner != 0 ? pet_hit(owner == (net_game ? net_game->self_id : 0), owner)
                                             : !monster.ally_not_interact(*scene, level_id);
            const bool hit = interact && (alive ? monster.targetable() : corpse_hit);
            units.push_back({ 1, subtile(monster.unit.x), subtile(monster.unit.y), mode, false, hit, false });
            listed.push_back({ level ? d2d::game::room_of(*level, monster.unit.x, monster.unit.y) : -1, true, unit_filing.of(1, std::uint32_t(monster.id)) });
        }
        std::vector<std::uint32_t> allied_players;
        if (target_ally)
            for (const auto& other : view.others)
                if (in_our_party(other.id)) allied_players.push_back(other.id);
        add_near_players(view, level, units, listed, allied_players, &unit_filing);
        if (iron_golem)
            for (std::size_t item = 0; item < view.ground.size(); ++item) {
                const auto& ground = view.ground[item];
                const auto base = scene->rules.item_base.find(ground.item.code);
                const bool metal = base != scene->rules.item_base.end() && (base->second.bitfield1 & 2) != 0;
                units.push_back({ 4, cell_subtile(ground.x), cell_subtile(ground.y), 0, false, true, metal });
                // Its place in its room's list: the order it arrived in, the last first (client::GroundArrival, as the
                // Show Items walk); one not seen yet goes by view order, the newest first.
                const std::uint32_t arrived = ground_arrival.of(ground.id);
                listed.push_back({ level ? d2d::game::room_of(*level, ground.x, ground.y) : -1, true, arrived ? arrived : std::uint32_t(view.ground.size() - item) });
            }
        const std::size_t first_pet = units.size();
        for (const auto& pet : pets) {
            units.push_back({ 1, subtile(pet.unit->x), subtile(pet.unit->y), pet.alive ? 1 : 0, false, pet.alive && pet_hit(pet.own, pet.owner), false });
            listed.push_back({ level ? d2d::game::room_of(*level, pet.unit->x, pet.unit->y) : -1, true, unit_filing.of(1, std::uint32_t(pet.id)) });
        }
        // FUN_0065ac70 walks the near list of the local player's room.
        std::vector<int> rooms;
        if (level)
            for (const auto& [room_level, room] : d2d::game::near_rooms(*scene, *level, view.player.x, view.player.y))
                if (room_level == level) rooms.push_back(room);
        int spot_x = cell_subtile(at_x), spot_y = cell_subtile(at_y);
        const int pick = d2d::rules::search_enemy_near_walk(info->target_corpse, iron_golem, d2d::rules::level_ids::is_town(level_id), -1, view.monster(unit),
                                                            spot_x, spot_y, units, listed, rooms);
        if (pick < 0) return true;
        const auto& found = units[std::size_t(pick)];
        if (std::size_t(pick) < view.monsters.size()) {
            unit = view.monsters[std::size_t(pick)].id;
            unit_type = 1;
        } else if (std::size_t(pick) < view.monsters.size() + view.others.size()) {
            unit = int(view.others[std::size_t(pick) - view.monsters.size()].id);
            unit_type = 0;
        } else if (std::size_t(pick) < first_pet) {                   // Iron Golem's item: the target, type 4
            unit = view.ground[std::size_t(pick) - view.monsters.size() - view.others.size()].id;
            unit_type = 4;
        } else {
            const auto& pet = pets[std::size_t(pick) - first_pet];
            // Our merc in a joined game: the host's id for it (net_overlay keeps it out of net_monsters).
            const bool host_merc = net_game && net_game->merc_id != 0 && view.merc && pet.unit == &view.merc->unit;
            unit = host_merc ? int(net_game->merc_id) : pet.id;
            unit_type = 1;
        }
        at_x = (float(found.x) + 0.5f) / 5;
        at_y = (float(found.y) + 0.5f) / 5;
        return true;
    }

// A SearchOpenXY skill (Fire Wall, Meteor, Blizzard, Eruption, Volcano) cast at a wall: game.exe's
// client moves it to the nearest subtile without bit 1 within 7 and drops the target for the
// ground (FUN_00467880 -> FUN_004677b0, game::search_open_xy; cursor-units.md "The skill's own
// target search"). From the target monster's subtile, else the click's. The spot's centre, or none.
// A dead target becoming the ground first (FUN_00467880, FUN_00466de0) can't happen here: the
// client only passes a live monster (hover, or a held frame's latched one while it lives).
auto ClientSession::open_spot(int skill, int unit, float click_x, float click_y) const -> std::optional<std::pair<float, float>> {
        const auto* info = scene ? scene->skills.get(skill) : nullptr;
        if (!info || !info->search_open_xy || !level) return std::nullopt;
        int spot_x = int(std::floor(click_x * 5)), spot_y = int(std::floor(click_y * 5));
        if (const int target = view.monster(unit); target >= 0) {
            const auto& monster = view.monsters[std::size_t(target)].unit;
            spot_x = int(monster.x.raw >> 16);
            spot_y = int(monster.y.raw >> 16);
        }
        const auto flags = [&](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 1) ? 1 : 0; };
        const auto spot = d2d::game::search_open_xy(spot_x, spot_y, flags);
        if (!spot) return std::nullopt;
        return std::pair{ (float(spot->first) + 0.5f) / 5, (float(spot->second) + 0.5f) / 5 };
    }

// Whether the mouse's move goes out, as game.exe's client lets it
// (collision.md "What a held frame sends"). On a warp: a held frame does
// nothing while the player walks (FUN_00462930), and a click goes once
// each 500 ms (FUN_00461dc0's type 5), a held one after a stop as a fresh
// click. On the ground a held frame of a walking player goes each 7 ticks
// (FUN_004623c0). The World tells a warp's click by its spot, so this does.
auto ClientSession::click_goes(cmd::Move& move, std::uint32_t frame_ms) -> bool {
        const int mode = view.player.walking ? 2 : 1;
        if (level && std::ranges::any_of(level->warps, [&](const auto& warp) { return d2d::game::World::warp_clicked(warp, move.x, move.y); })) {
            if (!move.fresh && !d2d::rules::held_frame_goes(d2d::rules::kUnitWarp, mode)) return false;
            if (!d2d::rules::warp_click_goes(frame_ms, warp_click_until)) return false;
            warp_click_until = frame_ms + d2d::rules::kWarpClickWaitMs;
            move.fresh = true;
            return true;
        }
        const std::uint32_t tick = frame_ms / d2d::game::kTickMs;
        if (!d2d::rules::held_walk_goes(move.fresh ? d2d::rules::kClickPress : d2d::rules::kClickHeld, mode, tick, held_walk_tick)) return false;
        held_walk_tick = tick;
        return true;
    }

/** A trade or its question has the screen; by touch the question leaves the game to go on. */
auto ClientSession::trade_covers() const -> bool {
    return net_game && net_game->trade.state != 0 && !(net_game->trade.state < 3 && touch::touch_interface_visible(touch_enabled, last_device));
}

/**
 * Report whether gameplay input owns the field. Open panels, assignment editors, held items,
 * dialogs and chat prevent field actions from leaking through UI interaction.
 */
auto ClientSession::pad_field() const -> bool {
        return have_world && !inv_open && !char_open && !tree_open && !stash_open && !cube_open && !belt_open && !belt_up.shown && !quest_log.open && !hireling.open && !help.open && !party.open
            && !game_menu.open && !controls.open && !waypoint.open && npc_menu.npc < 0 && speech.npc < 0 && store.npc < 0 && !held && identify_with < 0
            && !skillbar.picking && touch_assign == skillpad::kUnset && touch_bind == TouchBindPhase::Off && !chat_typing && !gold_box
            && !trade_covers() && !touch_arranging && !touch_more;
    }

auto ClientSession::pad_walks() const -> bool {
        return have_world && !stash_open && !help.open && !game_menu.open && !controls.open && !waypoint.open && npc_menu.npc < 0 && speech.npc < 0 && store.npc < 0
            && !use_item.open() && !skillbar.picking && !loot_chooser.open && !chat_typing && !coop_typing() && !gold_box
            && touch_assign == skillpad::kUnset && touch_bind == TouchBindPhase::Off && !trade_covers();
    }

auto ClientSession::mini_right() const -> bool {
        if (inv_open || tree_open) return true;
        if (!scene) return false;
        const int boxes = scene->layouts().belts[std::size_t(belt_index(*scene, character.items))].boxes;
        return belt_popup::moves_mini_panel(belt_up, belt_open, boxes);
    }

// What the pad's A would act on now: a monster in reach in the facing (the
// held target first), else, with `uses` (a fresh press), the ground item,
// then the NPC, object, town portal or corpse in reach there.
auto ClientSession::pad_aim(int skill, bool steering, std::string_view name) const -> pad::Aim {
        const auto* info = scene ? scene->skills.get(skill) : nullptr;
        // Skills.txt's range is none / h2h / range / both; spells (Fire Ball: none) fire a missile.
        const bool ranged = info && (!info->srvmissile.empty() || info->range == "range" || (skill == 0 && pad_shoots(name)));
        pad::Aim aim;
        aim.steering = steering;
        aim.angle_weight = steering ? pad::kSteerAngleWeight : 0.f;
        if (!ranged) return pad::assisted(aim, pad_config.aim_assist);
        aim.reach = 12.f;
        aim.sticky_reach = 14.f;
        if (!steering) aim.cone_cos = -2.f;                              // the stick left alone: any way round
        return pad::assisted(aim, pad_config.aim_assist);
    }

auto ClientSession::pad_shoots(std::string_view name) const -> bool {
        const Character* who = name == character.name ? &character : nullptr;
        for (const auto& other : world.players)
            if (!who && other && other->character.name == name) who = &other->character;
        if (!scene || !who) return false;
        return std::ranges::any_of(who->items, [&](const d2d::d2s::Item& item) {
            if (item.location != d2d::d2s::item_location::kEquipped
                || (item.slot != d2d::d2s::body_location::kRightArm && item.slot != d2d::d2s::body_location::kLeftArm)) return false;
            const auto base = scene->rules.item_info.find(item.code);
            return base != scene->rules.item_info.end()
                && (d2d::rules::type_is(scene->rules, base->second.type, "bow") || d2d::rules::type_is(scene->rules, base->second.type, "xbow"));
        });
    }

// What Interact takes on this level, by its ids, and the cave mouths under them (kWarpThings).
auto ClientSession::usable_things() const -> std::vector<pad::Candidate> {
        std::vector<pad::Candidate> things;      // NPCs and objects you can use
        if (level)
            for (std::size_t i = 0; i < level->npcs.size(); ++i) {
                const auto& npc = level->npcs[i];
                const UnitState* state = i < view.npc_states.size() ? &view.npc_states[i] : nullptr;
                if ((state && state->hidden) || npc.name.empty() || std::ranges::contains(unclickable_npcs, int(i))) continue;
                const std::string_view object_mode = state && !state->mode.empty() ? std::string_view(state->mode) : std::string_view(npc.mode);
                if (npc.root == "objects" ? !(npc.selectable >> game::mode_index(object_mode) & 1) : object_mode == "DT" || object_mode == "DD") continue;
                things.push_back({ int(i), state ? state->x : npc.x, state ? state->y : npc.y });
            }
        for (const auto& portal : view.portals)  // Interact's ids, as the mouse's hover names them (Cain's, 8, has no name)
            if (portal.which < int(d2d::game::World::kGamePortals)) things.push_back({ -2000 - portal.which, portal.x, portal.y });
        for (const auto& corpse : view.corpses) things.push_back({ -3000 - corpse.which, corpse.x, corpse.y });
        // A cave mouth or stairs: the mouse clicks its Select box (World::warp_clicked), the pad aims at its tile unit.
        // One with no box goes through the object by it (a trapdoor, the temple stairs), already a thing above.
        if (level)
            for (std::size_t i = 0; i < level->warps.size(); ++i)
                if (d2d::game::World::warp_has_click_box(level->warps[i])) things.push_back({ kWarpThings - int(i), level->warps[i].unit_x, level->warps[i].unit_y });
        return things;
    }

auto ClientSession::pad_pick(const PadPlayer& player_pad, const UnitState& unit, bool uses, const pad::Aim& aim, bool monsters) const -> PadPick {
        const float hero_x = unit.x, hero_y = unit.y, face_x = player_pad.face_x, face_y = player_pad.face_y;
        if (monsters) {
            if (const auto* locked = pad_locked(player_pad, unit)) return { PadPick::kMonster, locked->id, locked->unit.x, locked->unit.y };
            std::vector<pad::Candidate> foes;
            if (&player_pad != &touch_player) foes = pad_foes(0, unit);
            else for (const auto& monster : view.monsters)
                if (monster.alive() && !monster.ally_not_interact(*scene, level ? level->id : 0)) foes.push_back({ monster.id, monster.unit.x, monster.unit.y });   // not a converted one, as the cursor
            if (const int hit = pad::pick_target(hero_x, hero_y, face_x, face_y, foes, player_pad.target, aim); hit >= 0)
                return { PadPick::kMonster, foes[std::size_t(hit)].id, foes[std::size_t(hit)].x, foes[std::size_t(hit)].y };
        }
        if (!uses) return {};
        std::vector<pad::Candidate> drops;
        for (const auto& item : view.ground) drops.push_back({ item.id, item.x, item.y });
        // Touch looks ahead only, and takes any drop first. A pad looks all round, for the nearer of a drop and a thing.
        const bool by_touch = &player_pad == &touch_player;
        const auto aim_for = [&](float reach) { return by_touch ? pad::Aim{ reach, reach, -0.2f } : pad::use_aim(reach); };
        PadPick drop;
        if (const int pick = pad::pick_target(hero_x, hero_y, face_x, face_y, drops, -1, aim_for(3.5f)); pick >= 0)
            drop = { PadPick::kItem, drops[std::size_t(pick)].id, drops[std::size_t(pick)].x, drops[std::size_t(pick)].y };
        if (by_touch && drop.kind == PadPick::kItem) return drop;
        const auto things = usable_things();
        int pick = pad::pick_target(hero_x, hero_y, face_x, face_y, things, -1, aim_for(4.5f));
        // By touch what a quest wants comes before the urns and chests round it: the one button can't choose. Portals and people stay first.
        const auto works_as = [&](int id) { return level && id >= 0 && level->npcs[std::size_t(id)].root == "objects" ? level->npcs[std::size_t(id)].operate_fn : 0; };
        if (by_touch && pick >= 0 && d2d::game::World::operable(works_as(things[std::size_t(pick)].id))) {
            auto wanted = things;                            // the rest out of reach, so the places stay the same
            const bool staff = std::ranges::contains(character.items, "hst", [](const auto& item) { return std::string_view(item.code); });
            for (auto& thing : wanted)
                if (const int works = works_as(thing.id); !d2d::game::World::quest_object(works) || (works == d2d::rules::operate_fn::kOrifice && !staff)) thing.x = thing.y = 1e6f;
            if (const int quest = pad::pick_target(hero_x, hero_y, face_x, face_y, wanted, -1, aim_for(4.5f)); quest >= 0) pick = quest;
        }
        if (pick < 0) return drop;
        const auto& thing = things[std::size_t(pick)];
        if (drop.kind == PadPick::kItem) {
            const std::array<pad::Candidate, 2> both{ pad::Candidate{ 0, drop.x, drop.y }, pad::Candidate{ 1, thing.x, thing.y } };
            if (pad::pick_target(hero_x, hero_y, face_x, face_y, both, -1, pad::use_aim(4.5f)) == 0) return drop;
        }
        if (level && thing.id <= kWarpThings) {
            const int warp = kWarpThings - thing.id;
            const auto [click_x, click_y] = d2d::game::World::warp_click_spot(level->warps[std::size_t(warp)]);
            return { PadPick::kWarp, warp, click_x, click_y };
        }
        return { PadPick::kThing, thing.id, thing.x, thing.y };
    }

auto ClientSession::pad_walk(PadPlayer& player_pad, const UnitState& unit, bool running, bool dead, bool field, const Send& out, bool by_thumb) -> void {
        const bool walk = field && player_pad.move.active && !dead;
        if (const auto run = player_pad.gait.step(running, walk, player_pad.move.tilt, now_ms)) out(cmd::Run{ *run });
        if (walk) {
            const auto step = pad::world_step(player_pad.move.x, player_pad.move.y, kIsoW, kIsoH, by_thumb ? 1.f : 6.f);
            const auto solid = [&](int x, int y) { return view.level && view.level->unit_blocked((float(x) + .5f) / 5.f, (float(y) + .5f) / 5.f, unit.shape); };
            std::optional<std::pair<float, float>> goal{ { unit.x + step.x, unit.y + step.y } };
            if (by_thumb) goal = touch::walk_goal(unit.x.raw, unit.y.raw, step.x, step.y, player_pad.last_walk, solid);
            const bool was_going = player_pad.walking && !player_pad.stands;
            // Walk or run is the run toggle's (R, the left stick's click), as with the mouse; with it on, a slight tilt walks.
            if (goal) out(cmd::Move{ goal->first, goal->second, !was_going });
            else if (was_going || !player_pad.walking) out(cmd::Move{ unit.x, unit.y, true });
            player_pad.stands = !goal;
        } else if (player_pad.walking) {
            out(cmd::Move{ unit.x, unit.y, true });   // stick centred: stop here, not at the old destination
        }
        player_pad.walking = walk;
        if (!walk) { player_pad.stands = false; player_pad.last_walk = {}; }
    }

// d2d's WASD walk (deviations.md improvement 25; game.exe walks by the mouse
// only): the held keys as a stick for the screen's player, through pad_walk,
// so walk or run is the run toggle's and a joined game sends it as the stick's.
// From where the stick walks from: a LAN client's own World never moves, so the host's View there.
// Nothing at all while the toggle is off: key_player never walks, pad_walk sends nothing.
auto ClientSession::key_walk_frame(bool field, bool other_walks, const Send& out) -> void {
        if (!wasd_move) return;
        const key_walk::Held keys_down{ key_held(key_walk::kUp), key_held(key_walk::kLeft), key_held(key_walk::kDown), key_held(key_walk::kRight) };
        const key_walk::Step step = key_walk::direction(wasd_move, field, keys_down);
        key_player.move = PadMove{ step.x, step.y, step.active };
        if (!step.active && key_player.walking && other_walks) { key_player.walking = false; return; }   // the stick's or mouse's walk goes on
        pad_walk(key_player, lan_client ? view.player : focused().player, view.running, view.dead && !view.ghost, field, out);   // a ghost walks
    }

auto ClientSession::toggle_run() -> void {
        if (const auto run = pad.gait.toggle(view.running)) send(cmd::Run{ *run });
    }

auto ClientSession::coop_seat(int seat, int colour, const pad::Sample& pad_now) -> void {
        if (!scene || std::ranges::contains(coop, seat, &CoopPlayer::seat)) return;
        std::vector<std::string> playing;
        for (const auto& in_game : world.players) playing.push_back(in_game->character.name);
        auto& waiting = coop.emplace_back();
        waiting.mapper = pad::Mapper{ pad_config };
        (void)waiting.mapper.step(pad_now, pad::Context::Menu, 0);
        waiting.seat = seat;
        waiting.colour = colour;
        waiting.roster = open_roster(*scene, playing, world.lead().character.header);
    }

auto ClientSession::lead_leaves() -> int {
        // World::leave makes slot [1] the lead: the seat of whoever plays it, so their own pad keeps them.
        if (world.players.size() < 2) return -1;
        const auto next = std::ranges::find(coop, world.players[1]->id, &CoopPlayer::id);
        if (next == coop.end()) return -1;
        take_focus(hero.id);
        if (scene && level) save_automap(automap, automap_dir(world), character.name, automap_seeds(*scene), level->layer);
        if (const auto why = world.leave(hero.id); !why.empty()) d2d::log::warn("{}", why);
        // The next player's character is the screen's now (`hero` is slot [0], theirs).
        static_cast<Character&>(character) = hero.character;
        character.hardcore = hero.character.header.hardcore();
        character.selected = kSaveClassToUi[std::clamp(int(hero.character.header.cls), 0, 6)];
        skillbar.left = int(hero.character.header.left_skill); skillbar.right = int(hero.character.header.right_skill);
        skillbar.take_items(hero.charged);
        skillbar_set = int(hero.character.header.weapon_set);
        const int seat = next->seat;
        lead_colour = next->colour;
        pad = next->pad;
        coop.erase(next);
        view_enc.reset();                             // the next View whole: another player's
        slide_from.clear();                          // a new View, not the next tick: nothing slides into it
        publish();
        return seat;
    }

// The level's objects' sounds as the client plays them (FUN_004cb460's object
// branch): the row a mode plays as an object enters it (none as it first
// shows), and its looping row while it's in that mode in sight (the 14 cells
// view_units draws: the unit is there), started again when it ends.
auto ClientSession::object_sounds(const Audio& audio, std::uint32_t frame_ms, float sight_x, float sight_y) -> void {
        object_loops.clear();
        if (!level || !scene) return;
        if (object_level != level) { object_modes.assign(level->npcs.size(), {}); object_called.assign(level->npcs.size(), 0); object_level = level; }   // a new level: nothing has changed yet
        if (object_modes.size() != level->npcs.size()) { object_modes.resize(level->npcs.size()); object_called.resize(level->npcs.size()); }
        for (std::size_t i = 0; i < level->npcs.size() && i < view.npc_states.size(); ++i) {
            const auto& npc = level->npcs[i];
            const auto& state = view.npc_states[i];
            auto& was = object_modes[i];
            if (npc.root != "objects" || state.hidden || std::abs(state.x - sight_x) >= 14 || std::abs(state.y - sight_y) >= 14) { was = {}; continue; }
            const std::string_view mode = state.mode.empty() ? std::string_view("NU") : std::string_view(state.mode);
            const auto object_unit = d2d::game::unit_key(d2d::game::kSoundOnObject, int(i));
            if (!was.empty() && was != mode)
                cues.cue_on(object_unit, d2d::rules::object_sound(npc.object_id, d2d::game::mode_index(mode), d2d::game::mode_index(was)), frame_ms, state.x, state.y);
            was = mode;
            const auto subtile = [](float value) { return int(std::floor(value * 5)); };
            const int range = d2d::rules::unit_range(subtile(state.x) - subtile(sight_x), subtile(state.y) - subtile(sight_y), npc.size_x, 2);
            if (const int call = d2d::rules::object_call(npc.object_id, d2d::game::mode_index(mode), range, object_called[i] != 0); call > 0) {
                cues.cue_on(object_unit, call, frame_ms, state.x, state.y);
                object_called[i] = 1;
            }
            if (const int loop = d2d::rules::object_loop(npc.object_id, d2d::game::mode_index(mode)); loop > 0) {
                const int owner = -1 - int(i);
                object_loops.push_back(owner);
                if (!audio.owner_playing(owner) && !std::ranges::contains(cues.due, owner, &d2d::game::Cues::Cue::owner)) cues.cue_on(object_unit, loop, frame_ms, state.x, state.y, owner);
            }
        }
        // The river's sound objects, client units of their own (river_up), in NU from the start: their loop alone.
        constexpr int kRiverOwners = 0x100000;                   // owners and sound units past any level's objects
        const int river_loop = d2d::rules::object_loop(d2d::rules::object_ids::kRiverSound, d2d::game::mode_index("NU"));
        for (std::size_t i = 0; river_loop > 0 && i < river_sounds.size(); ++i) {
            const auto& river = river_sounds[i];
            if (std::abs(river.x - sight_x) >= 14 || std::abs(river.y - sight_y) >= 14) continue;
            const int owner = -1 - kRiverOwners - int(i);
            object_loops.push_back(owner);
            if (!audio.owner_playing(owner) && !std::ranges::contains(cues.due, owner, &d2d::game::Cues::Cue::owner))
                cues.cue_on(d2d::game::unit_key(d2d::game::kSoundOnObject, kRiverOwners + int(i)), river_loop, frame_ms, river.x, river.y, owner);
        }
    }

auto ClientSession::set_pad_config(const pad::Config& config) -> void {
        pad.teleport.clear();
        pad_config = config;
        lead_mapper = pad::Mapper{ config };
        for (auto& coop_player : coop) coop_player.mapper = pad::Mapper{ config };
    }

auto ClientSession::coop_join(int seat, const Character& joining) -> void {
        auto found = std::ranges::find(coop, seat, &CoopPlayer::seat);
        if (found == coop.end()) { coop.emplace_back().seat = seat; found = coop.end() - 1; found->mapper = pad::Mapper{ pad_config }; }
        found->id = world.join(joining).id;
        found->roster.reset();
        load_skill_sheet(joining.name);
    }

auto ClientSession::coop_text(std::string_view text, bool backspace) -> void {
        for (auto& coop_player : coop)
            if (coop_player.roster && roster_typing(*coop_player.roster)) { roster_text(*coop_player.roster, text, backspace); return; }
    }

auto ClientSession::coop_typing() const -> bool {
        return std::ranges::any_of(coop, [](const CoopPlayer& coop_player) { return coop_player.roster && roster_typing(*coop_player.roster); });
    }

auto ClientSession::coop_enter() -> void {
        if (!scene) return;
        for (auto& coop_player : coop)
            if (coop_player.roster && roster_typing(*coop_player.roster)) {
                if (const auto choice = roster_input(*coop_player.roster, pad::Actions{ .keys = { pad::Key::Return } }, *scene)) (void)coop_choose(coop_player.seat, *choice);
                return;
            }
    }

auto ClientSession::coop_leave(int seat) -> void {
        const auto found = std::ranges::find(coop, seat, &CoopPlayer::seat);
        if (found == coop.end()) return;
        if (found->id == focus_id()) take_focus(hero.id);   // their screen goes back first
        if (found->id > 0)                              // still choosing: no one in the game to leave
            if (const auto why = world.leave(found->id); !why.empty()) d2d::log::warn("co-op seat {}: {}", seat, why);
        coop.erase(found);
    }

// The last portal's ending taken by a local co-op partner: their client leaves
// (0x4832b7 -> FUN_0044dd60, C->S 0x69), saved; the game goes on. d2d's call: no
// endgame screen, the screen being the others' too.
auto ClientSession::coop_ending(int player_id) -> void {
        const auto found = std::ranges::find(coop, player_id, &CoopPlayer::id);
        if (found == coop.end()) return;
        partner_left = found->seat;                  // their pad logged out (main.cpp)
        coop_leave(partner_left);
    }

auto ClientSession::coop_let_go(int seat) -> void {
        if (seat == focus_seat()) pad.going = {};
        if (seat == 0) lead_field.going = {};
        else if (const auto found = std::ranges::find(coop, seat, &CoopPlayer::seat); found != coop.end()) found->pad.going = {};
    }

auto ClientSession::coop_pad(int seat, const pad::Sample& sample, float seconds) -> void {
        const auto found = std::ranges::find(coop, seat, &CoopPlayer::seat);
        if (found == coop.end()) return;
        auto& coop_player = *found;
        if (coop_player.roster) {                       // still choosing: the pad plays the roster
            const auto actions = coop_player.mapper.step(sample, pad::Context::Menu, seconds);
            if (const auto choice = scene ? roster_input(*coop_player.roster, actions, *scene) : std::nullopt) (void)coop_choose(seat, *choice);
            return;
        }
        const auto in_world = std::ranges::find(world.players, coop_player.id, [](const auto& each) { return each->id; });
        if (in_world == world.players.end() || coop_player.id == focus_id()) return;   // the screen's: main's pad pipeline plays it
        const auto opens = field_play(coop_player.pad, coop_player.mapper, **in_world, sample, seconds,
                                      [&](const Command& command) { coop_player.orders.push_back(command); });
        // This pad's own flag. Another seat's field_play cannot clear it.
        if (std::exchange(coop_player.pad.wants_menus, false) && focus_free()) { take_focus(coop_player.id); open_pad_panel(pad_last_panel); return; }
        // A panel, the game menu or the skill picker: the screen is theirs, when no one else has it.
        if (opens.empty() || !focus_free()) return;
        take_focus(coop_player.id);
        for (const pad::Key key : opens)                // the keys that opened it, for this frame's UI
            if (key == pad::Key::Up) pad_open_picker(); // field_play's stand-in for the picker
            else focus_keys.push_back(pad_keycode(key));
    }

// A seat's roster choice made (in the game or the lobby): a save joins, a
// new character is made and saved at once (as char-create's OK). False
// for a name a player in the game or a save on disk has (char-create's).
auto ClientSession::coop_choose(int seat, const RosterChoice& choice) -> bool {
        if (!scene) return false;
        const auto& lead = world.lead().character.header;
        if (choice.save >= 0) {
            coop_join(seat, character_of_save(*scene, std::size_t(choice.save)));
            return true;
        }
        const auto lower = [](char letter) { return std::tolower(static_cast<unsigned char>(letter)); };
        const auto same = [&](const std::string& name) { return std::ranges::equal(name, choice.name, {}, lower, lower); };
        if (std::ranges::any_of(world.players, [&](const auto& each) { return same(each->character.name); })
            || (world.characters && std::filesystem::exists(world.characters->path(choice.name)))) return false;
        coop_join(seat, made_character(*scene, choice.cls, choice.name, lead.hardcore(), lead.expansion(), rng));
        auto& made = *world.players.back();
        world.each_player([&](World::Player& each) {
            if (&each != &made) return;
            if (const auto why = world.save(); !why.empty()) d2d::log::warn("{}: {}", made.character.name, why);
        });
        return true;
    }

auto ClientSession::lead_pad(const pad::Sample& sample, float seconds) -> void {
        (void)field_play(lead_field, lead_mapper, hero, sample, seconds, [&](const Command& command) { lead_orders.push_back(command); });
        lead_field.wants_menus = false;            // the lead's Start does not take the screen back
    }

/**
 * Resolve controller movement and field action commands for the selected player. A fresh press
 * permits interaction/pickup; held combat does not acquire loot after a kill.
 */
auto ClientSession::field_play(PadPlayer& player_pad, pad::Mapper& mapper, const World::Player& hero_there, const pad::Sample& sample, float seconds,
                      const Send& out) -> std::vector<pad::Key> {
        const auto actions = mapper.step(sample, pad::Context::Game, seconds);
        player_pad.move = { actions.move_x, actions.move_y, actions.move_active, actions.click_press, actions.click_down, actions.rclick_press,
                            actions.aim_active, actions.aim_x, actions.aim_y, actions.aim_magnitude, actions.move_tilt };
        std::vector<pad::Key> opens;
        for (const pad::Key key : actions.keys)
            switch (key) {
                case pad::Key::ToggleRun:
                    if (const auto run = player_pad.gait.toggle(hero_there.running)) out(cmd::Run{ *run });
                    break;
                case pad::Key::Belt1:       out(cmd::UseBelt{ 0 }); break;
                case pad::Key::Belt2:       out(cmd::UseBelt{ 1 }); break;
                case pad::Key::Belt3:       out(cmd::UseBelt{ 2 }); break;
                case pad::Key::Belt4:       out(cmd::UseBelt{ 3 }); break;
                case pad::Key::SwapWeapons: out(cmd::SwapWeapons{}); break;
                case pad::Key::Inventory: case pad::Key::Character: case pad::Key::SkillTree: case pad::Key::QuestLog:
                case pad::Key::Automap: case pad::Key::Escape:
                    opens.push_back(key); break;
                default: break;
            }
        if (actions.skill_picker) opens.push_back(pad::Key::Up);          // the wheel
        if (actions.game_menu) opens.push_back(pad::Key::Escape);
        player_pad.wants_menus = actions.menus;
        const bool dead = hero_there.pmode == game::kModeDT || hero_there.pmode == game::kModeDD;
        const bool field = !game_menu.open;
        pad_walk(player_pad, hero_there.player, hero_there.running, dead && !hero_there.ghost, field, out);   // a ghost walks
        apply_skill_pad(player_pad, hero_there.player, dead, field, hero_there.character.name, int(hero_there.character.header.right_skill),
                        hero_there.character.header.expansion(), actions, out);
        static constexpr std::array<pad::Key, 5> kPanelKeys = {
            pad::Key::Character, pad::Key::Inventory, pad::Key::SkillTree, pad::Key::Automap, pad::Key::QuestLog };
        const int panel = std::exchange(player_pad.wants_panel, -1);
        if (panel >= 0 && panel < int(kPanelKeys.size())) opens.push_back(kPanelKeys[std::size_t(panel)]);
        return opens;
    }

auto ClientSession::focus_id() const -> int { return focus > 0 ? focus : hero.id; }

auto ClientSession::body_near(float x, float y, float reach) const -> const View::Body* {
        const View::Body* best = nullptr;
        for (const auto& body : view.bodies)
            if (const float apart = std::hypot(body.x - x, body.y - y); apart <= reach && (!best || apart < std::hypot(best->x - x, best->y - y))) best = &body;
        return best;
    }

auto ClientSession::focused() -> World::Player& {
        const auto found = std::ranges::find(world.players, focus_id(), [](const auto& each) { return each->id; });
        return found == world.players.end() ? hero : **found;
    }

auto ClientSession::focus_free() const -> bool { return focus_id() == hero.id && pad_field() && !game_menu.open && !automap.open; }

auto ClientSession::focus_seat() const -> int {
        const auto found = std::ranges::find(coop, focus_id(), &CoopPlayer::id);
        return found == coop.end() ? 0 : found->seat;
    }

auto ClientSession::focus_colour() const -> int {
        const auto found = std::ranges::find(coop, focus_id(), &CoopPlayer::id);
        return found == coop.end() ? lead_colour : found->colour;
    }

// Local co-op: the screen (its panels, skill bar and pads' walks) passes to player `id`.
auto ClientSession::take_focus(int id) -> void {
        if (id == focus_id()) return;
        if (key_player.walking) order_as(focus_id(), cmd::Move{ view.player.x, view.player.y, true });   // the last owner's WASD walk stops there
        focused().charged = skillbar.items();         // the last owner's charged entries, kept
        // Whatever the last owner had open shuts (it's theirs, not the next one's).
        inv_open = char_open = stash_open = cube_open = tree_open = belt_open = false;
        waypoint = {};
        report_storage_closes();                      // as the last owner's
        // What the last owner still has queued stays theirs: the tick gives `net` to whoever has the screen then.
        const auto last_seat = std::ranges::find(coop, focus_id(), &CoopPlayer::id);
        auto& last_orders = last_seat == coop.end() ? lead_orders : last_seat->orders;
        for (auto& command : net.receive()) last_orders.push_back(std::move(command));
        quest_log.open = false; automap.open = false; skillbar.picking = 0;
        npc_menu = {}; speech = {}; store = {}; use_item = {}; menu_after_speech = -1;
        focus = id == hero.id ? 0 : id;
        auto& owner = focused();
        static_cast<Character&>(character) = owner.character;
        character.hardcore = owner.character.header.hardcore();
        character.selected = kSaveClassToUi[std::clamp(int(owner.character.header.cls), 0, 6)];
        skillbar.left = int(owner.character.header.left_skill); skillbar.right = int(owner.character.header.right_skill);
        skillbar.take_items(owner.charged);
        skillbar_set = int(owner.character.header.weapon_set);
        quest_log.sent_known = false;
        pad = {};
        pad_items = {};                               // a question asked, an item on its way: the last owner's too
        key_player = {};                              // the WASD walk starts fresh for the next owner
        view_enc.reset();                             // the next View whole: another player's
        slide_from.clear();                          // a new View, not the next tick: nothing slides into it
        publish();
        d2d::log::info("co-op: the screen is {}'s", owner.character.name);
    }

// The screen's player's go on `net` with their panels' other commands, so all run in the order given
// (take_focus moves what's left to them). A LAN client's go through `net` to the host (one player, its own).
auto ClientSession::order_as(int player_id, Command command) -> void {
        if (lan_client || player_id == focus_id()) net.send(command);
        else if (player_id == hero.id) lead_orders.push_back(std::move(command));
        else if (const auto seat = std::ranges::find(coop, player_id, &CoopPlayer::id); seat != coop.end())
            seat->orders.push_back(std::move(command));
        // a partner gone: World dropped their orders as they left
    }

// Shut, by its button or any other way, the World hears it (C->S 0x4f 0x12 / 0x17), sampled
// once a frame after all of the last frame's panel changes, so an open and an Escape on the
// next frame still make a close; and again just before the stash or the Cube opens, so a close
// and a reopen in one frame (the Quest Log's key, then a right-click on the Cube) still make
// one. A joined game's Cube close goes to its host (net.cpp); its stash close isn't sent there.
// The waypoint panel's shutting is heard the same way (C->S 0x49, level 0) and the Cube's opening.
auto ClientSession::report_storage_closes() -> void {
        const bool report = have_world && !net_game;
        if (std::exchange(stash_was_open, stash_open) && !stash_open && report) order_as(focus_id(), cmd::CloseStorage{ false });
        const int waypoint_npc = std::exchange(waypoint_was_npc, waypoint.open ? waypoint.npc : -1);
        if (waypoint_npc >= 0 && !waypoint.open && report) order_as(focus_id(), cmd::Waypoint{ waypoint_npc, 0 });
        const bool cube_opened = !cube_was_open && cube_open;
        const bool cube_closed = std::exchange(cube_was_open, cube_open) && !cube_open;
        if (cube_closed) transmute_flash.stop();                       // FUN_0048a050 clears 0x7bcc10
        if (cube_closed && report) order_as(focus_id(), cmd::CloseStorage{ true });
        // Opened here without a command: the World hears it as the use it is (C->S 0x20). A joined
        // game's host opened it itself.
        if (cube_opened && report)
            if (const auto box = std::ranges::find(character.items, std::string_view("box"), &d2d::d2s::Item::code); box != character.items.end())
                order_as(focus_id(), cmd::UseItem{ box->id });
    }

// FUN_004c2970 -> FUN_0048a540: the client player's Horadric Staff or Khalim's Will put in the Cube (made
// there, or moved in) starts the Transmute flash.
auto ClientSession::watch_transmute_flash(std::uint32_t now) -> void {
        std::vector<std::uint32_t> in_cube;
        for (const auto& item : character.items)
            if (item.location == d2d::d2s::item_location::kStored && item.panel == d2d::d2s::item_panel::kCube && d2d::rules::transmute_flash_item(item.code))
                in_cube.push_back(item.id);
        if (transmute_flash_items_known && std::ranges::any_of(in_cube, [&](std::uint32_t id) { return !std::ranges::contains(transmute_flash_items, id); }))
            transmute_flash.start(now);
        transmute_flash_items = std::move(in_cube);
        transmute_flash_items_known = true;
    }


auto ClientSession::tip_env() const -> d2d::rules::CalcEnv {
        d2d::rules::CalcEnv env{ [this](int id) { return d2d::game::skill_base_level(*scene, character, id); },
                                 [this](int id) { return skillbar.level(id); },   // with the skill shrine's +all skills
                                 {}, int(character.stats.get(d2d::d2s::kLevel)), nullptr };
        auto sum = std::make_shared<d2d::rules::StatSum>();
        for (const auto& [stat, value] : view.stat_sum)
            if (stat >= 0 && std::size_t(stat) < sum->size()) (*sum)[std::size_t(stat)] = value;
        env.stat = [stat_sum = std::move(sum)](int id) { return id >= 0 && std::size_t(id) < stat_sum->size() ? int((*stat_sum)[std::size_t(id)]) : 0; };
        return env;
    }

// The field's View: the skill wheel, or closes it when it is open.
auto ClientSession::pad_open_picker() -> void {
        if (skillbar.picking == 3) { close_assignment(); return; }
        if (!pad_field() && skillbar.picking != 0) return;
        if (!pad_field()) {                                              // from a panel: it closes (the tree comes back after)
            if (!pad_leaves_panel()) return;
            if (help.open) toggle_help();
            inv_open = char_open = quest_log.open = party.open = hireling.open = false;
            sync_panel_cam();
        }
        open_assignment(0);
    }

}  // namespace d2d::client
