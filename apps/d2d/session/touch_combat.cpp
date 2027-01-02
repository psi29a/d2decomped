// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/touch/feel.hpp"
#include "session.hpp"

#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/teleport_aim.hpp"
#include "input/touch/gestures.hpp"
#include "input/touch/input.hpp"
#include "render/canvas.hpp"
#include "render/perspective.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "skills/pad.hpp"

#include <fight.hpp>
#include <gamedata.hpp>
#include <level_ids.hpp>
#include <monsters.hpp>
#include <palette.hpp>
#include <skills.hpp>
#include <spawning.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <numbers>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {
constexpr float kStepBackReach = 6.f;                        // tiles: whom a held blow goes back to once the stick is let go
constexpr float kStepUpTiles = 2.f;                          // farther than that, the stick has the hero at once
constexpr float kBesideTiles = 1.3f;                         // run up to with the button held, they're struck once in passing
constexpr float kCloseTiles = 3.f;                           // two or more within it, and a blow in passing would let them close in
constexpr float kBlowReach = 9.f;                            // tiles: as far as a drag's own line on the screen

bool centered_skill(const d2d::rules::Skill& skill) {
    using d2d::rules::ServerDoFunction;
    return self_cast(skill) || skill.srvdofunc == ServerDoFunction::kNova || skill.srvdofunc == ServerDoFunction::kWarCry
        || skill.srvdofunc == ServerDoFunction::kStaticField || skill.srvdofunc == ServerDoFunction::kStateAroundCaster;
}

bool repeatable_skill(const d2d::rules::Skill& skill, const Fight& fight) {
    using d2d::rules::ServerDoFunction;
    if (skill.aura || skill.passive || skill.target_corpse || skill.target_ally || skill.target_pet
        || !skill.summon.empty() || self_cast(skill) || fight.summon_skill(skill)) return false;
    switch (skill.srvdofunc) {
        case ServerDoFunction::kTeleport:
        case ServerDoFunction::kBladeSentinel:
        case ServerDoFunction::kGrimWard:
        case ServerDoFunction::kWakeOfDestruction:
            return false;
        case ServerDoFunction::kNova:
        case ServerDoFunction::kWarCry:
            return (skill.maxdam > 0 || skill.emax > 0) && fight.missile_skill(skill);
        case ServerDoFunction::kAttack:
        case ServerDoFunction::kDoubleThrow:
        case ServerDoFunction::kMindBlast:
        case ServerDoFunction::kPsychicHammer:
        case ServerDoFunction::kStaticField:
        case ServerDoFunction::kThrow:
        case ServerDoFunction::kLeftHandThrow:
            return true;
        default:
            return skill_built(skill) || fight.missile_skill(skill);
    }
}

pad::WorldStep touch_skill_offset(float dx, float dy) {
    // Limit the two-to-one drag to the visible viewport before projecting.
    const float screen_x = std::clamp(dx * 2.f, -touch::kSkillAimX, touch::kSkillAimX);
    const float screen_y = std::clamp(dy * 2.f, -touch::kSkillAimUp, touch::kSkillAimDown);
    return { screen_x / kIsoW + screen_y / kIsoH, screen_y / kIsoH - screen_x / kIsoW };
}

pad::WorldStep touch_facing(const UnitState& unit) {
    const auto sector = std::ranges::find(game::kDir16FromSector, unit.dir) - std::begin(game::kDir16FromSector);
    const float angle = float(sector) * std::numbers::pi_v<float> / 8.f;
    return pad::world_step(-std::sin(angle), std::cos(angle), kIsoW, kIsoH, 1.f);
}

pad::Aim touch_skill_aim(const d2d::rules::Skill& skill, const Fight& fight, bool steering, bool dragged = false) {
    // A blow aimed by a drag goes for whom the thumb points at, walk and all; undragged, for who stands before the hero.
    const bool blow = !fight.missile_skill(skill) && !Fight::spot_skill(skill);
    if (!dragged) return blow ? pad::Aim{} : pad::Aim{ 12.f, 14.f, steering ? pad::Aim{}.cone_cos : -2.f };
    // The thumb's line counts for more than who is nearest: pointing at another takes that one, past them all lets go.
    if (blow) return { .reach = kBlowReach, .sticky_reach = kBlowReach + 2.f, .cone_cos = .8f, .steering = true, .sticky_cos = .7f, .angle_weight = 30.f };
    return { .reach = 12.f, .sticky_reach = 14.f, .cone_cos = .6f, .steering = true, .sticky_cos = .45f, .angle_weight = 16.f };
}

std::vector<pad::Candidate> touch_skill_foes(const View& view, const Scene& scene, const Level* level) {
    std::vector<pad::Candidate> foes;
    for (const auto& monster : view.monsters)
        if (monster.targetable() && monster.align != 2 && !monster.ally_not_interact(scene, level ? level->id : 0))
            foes.push_back({ monster.id, monster.unit.x, monster.unit.y });
    return foes;
}

} // namespace

// Where Teleport to (x, y) comes down, by the rules its cast is held to; none when it wouldn't go.
auto ClientSession::teleport_spot(const UnitState& unit, float x, float y) const -> std::optional<std::pair<float, float>> {
    if (d2d::rules::level_ids::is_town(level->id) || level->teleport == 0) return std::nullopt;
    const int spot_x = int(std::floor(x * 5)), spot_y = int(std::floor(y * 5));
    const int sub_x = spot_x + level->world_x * 5, sub_y = spot_y + level->world_y * 5;
    const auto rooms = missile_rooms(*scene, *level, unit.x, unit.y, &world.fight.spawning);
    if (!std::ranges::any_of(rooms, [&](const auto& room) { return sub_x >= room[0] && sub_y >= room[1] && sub_x < room[0] + room[2] && sub_y < room[1] + room[3]; })) return std::nullopt;
    if (level->teleport == 2 && !pad_sees(unit, x, y)) return std::nullopt;
    const auto spot = room_warp_spot(*scene, *level, spot_x, spot_y, &world.fight.spawning);
    if (!spot) return std::nullopt;
    if (*spot == std::pair{ spot_x, spot_y }) return std::pair{ x, y };
    return std::pair{ (float(spot->first) + .5f) / 5, (float(spot->second) + .5f) / 5 };
}

touch::Target ClientSession::resolve_skill(PadPlayer& player_pad, int skill, float dx, float dy, bool manual, const UnitState* owner, std::string_view owner_name, int sticky) const {
    touch::Target target;
    target.skill = skill;
    if (skillpad::binds_action(skill)) { target.valid = true; return target; }
    if (!scene) return target;
    if (!skill_known(owner_name.empty() ? std::string_view(character.name) : owner_name, skill)) return target;
    const auto* info = scene->skills.get(skill);
    if (!info || info->passive) return target;
    if (skillpad::portal_name(info->name)) {
        target.valid = portal_tome(owner_name.empty() ? std::string_view(character.name) : owner_name) >= 0 && level && !d2d::rules::level_ids::is_town(level->id);
        return target;
    }
    const auto& unit = owner ? *owner : view.player;
    target.valid = true;
    target.x = unit.x; target.y = unit.y;
    target.left = skillpad::swings({ info->leftskill, !info->srvmissile.empty(), info->range });
    if (info->aura || centered_skill(*info)) return touch::caster_target(skill, unit.x, unit.y);
    const bool teleport = info->srvdofunc == d2d::rules::ServerDoFunction::kTeleport;
    const auto facing = owner || player_pad.move.active
        ? pad::WorldStep{ player_pad.face_x, player_pad.face_y } : touch_facing(unit);
    const float reach = teleport ? 6.f : 3.f;
    const auto offset = manual && (teleport || dx != 0 || dy != 0) ? touch_skill_offset(dx, dy)
        : pad::WorldStep{ facing.x * reach, facing.y * reach };
    target.x += offset.x;
    target.y += offset.y;
    if (info->target_corpse || info->srvdofunc == d2d::rules::ServerDoFunction::kCorpseExplosion) {
        if (owner) {                                 // a pad: the corpse that catches the most, or the nearest to raise
            const bool explodes = info->srvdofunc == d2d::rules::ServerDoFunction::kCorpseExplosion || info->srvdofunc == d2d::rules::ServerDoFunction::kPoisonExplosion;
            const auto corpses = pad_corpses(player_pad, explodes, unit);
            const auto aim = pad::Aim{ .reach = 12.f, .cone_cos = -2.f, .angle_weight = pad_steering(player_pad) ? pad::kSteerAngleWeight : 0.f };
            const int picked = pad::pick_target(unit.x, unit.y, facing.x, facing.y, corpses, -1, aim);
            target.valid = picked >= 0;
            if (target.valid) { target.x = corpses[std::size_t(picked)].x; target.y = corpses[std::size_t(picked)].y; target.unit = corpses[std::size_t(picked)].id; }
            return target;
        }
        const float wanted_x = manual ? target.x : unit.x, wanted_y = manual ? target.y : unit.y;
        float distance = manual ? 4.f : 12.f;
        target.valid = false;
        for (const auto& corpse : view.monsters)
            if (corpse.usable_corpse()) {
                const float apart = std::hypot(corpse.unit.x - wanted_x, corpse.unit.y - wanted_y);
                if (apart < distance) {
                    distance = apart; target.valid = true;
                    target.x = corpse.unit.x; target.y = corpse.unit.y; target.unit = corpse.id;
                }
            }
        return target;
    }
    if (teleport && level && owner) {                  // a pad: the furthest spot that way it can land on
        const float whole_x = target.x - unit.x, whole_y = target.y - unit.y;
        const float whole = std::max(std::hypot(whole_x, whole_y), .01f);
        constexpr int kSteps = 24;
        float furthest = .25f;                        // nearer than this it isn't worth the mana
        target.valid = false;
        for (int step = kSteps; step > 0; --step) {
            const float part = float(step) / kSteps;
            const auto spot = teleport_spot(unit, unit.x + whole_x * part, unit.y + whole_y * part);
            if (!spot) continue;
            const float east = spot->first - unit.x, south = spot->second - unit.y;
            const float along = (east * whole_x + south * whole_y) / whole, across = std::abs(east * whole_y - south * whole_x) / whole;
            const float gained = along + across / 4;       // sliding along a wall is still somewhere to go
            if (along < -.3f || gained <= furthest) continue;
            furthest = gained;
            target.valid = true;
            target.x = spot->first; target.y = spot->second;
            if (step == kSteps && across < .1f) break;     // where it was aimed
        }
    } else if (teleport && level) {
        // Preview the same room constraint and nearest free subtile the
        // existing do-27 path uses (FUN_005ca360 / FUN_0064e7b0).
        if (d2d::rules::level_ids::is_town(level->id) || level->teleport == 0) target.valid = false;
        const int spot_x = int(std::floor(target.x * 5)), spot_y = int(std::floor(target.y * 5));
        const auto rooms = missile_rooms(*scene, *level, unit.x, unit.y, &world.fight.spawning);
        if (!std::ranges::any_of(rooms, [&](const auto& room) {
            const int sub_x = spot_x + level->world_x * 5, sub_y = spot_y + level->world_y * 5;
            return sub_x >= room[0] && sub_y >= room[1] && sub_x < room[0] + room[2] && sub_y < room[1] + room[3];
        })) target.valid = false;
        const auto spot = room_warp_spot(*scene, *level, spot_x, spot_y, &world.fight.spawning);
        if (!spot) target.valid = false;
        else if (*spot != std::pair{ spot_x, spot_y }) {
            target.x = (float(spot->first) + .5f) / 5; target.y = (float(spot->second) + .5f) / 5;
        }
        if (level->teleport == 2) {
            const auto wall = [&](int at_x, int at_y) { return level->blocked((float(at_x) + .5f) / 5, (float(at_y) + .5f) / 5, 0x804); };
            if (d2d::rules::sight_blocked(int(std::floor(unit.x * 5)), int(std::floor(unit.y * 5)), 2, spot_x, spot_y, 2, wall)) target.valid = false;
        }
    }
    if (!teleport) {
        if (const auto* locked = owner ? pad_locked(player_pad, unit) : nullptr) {
            target.x = locked->unit.x; target.y = locked->unit.y; target.unit = locked->id;
            return target;
        }
        const std::vector<pad::Candidate> foes = owner ? pad_foes(skill, unit) : touch_skill_foes(view, *scene, level);
        auto aim = touch_skill_aim(*info, world.fight, manual || pad_steering(player_pad), manual && !owner);
        if (owner && pad_steering(player_pad)) {     // a pad's stick (touch passes no owner): away from the target lets it go
            aim.steering = true;
            aim.angle_weight = pad::kSteerAngleWeight;
            aim = pad::assisted(aim, pad_config.aim_assist);
        }
        if (const int picked = pad::pick_target(unit.x, unit.y, offset.x, offset.y, foes, sticky >= 0 ? sticky : player_pad.target, aim); picked >= 0) {
            const auto& foe = foes[std::size_t(picked)];
            target.x = foe.x; target.y = foe.y; target.unit = foe.id;
        }
    }
    return target;
}

// The skills that take the hero to the point: Leap, Leap Attack, Whirlwind, Charge.
bool lands_there(const d2d::rules::Skill& skill) {
    using d2d::rules::ServerDoFunction;
    return skill.srvdofunc == ServerDoFunction::kLeap || skill.srvdofunc == ServerDoFunction::kLeapAttack
        || skill.srvdofunc == ServerDoFunction::kWhirlwind || skill.srvdofunc == ServerDoFunction::kCharge;
}

// The spells a pad's hold places: the ones that act at the point they are cast at, not from the caster, and the ones that land there.
// Not Shock Web, thrown over and over, nor the ones that need a corpse.
bool placed_skill(const d2d::rules::Skill& skill) {
    using d2d::rules::ServerDoFunction;
    if (skill.passive || skill.aura || skill.target_corpse) return false;
    if (lands_there(skill)) return true;
    switch (skill.srvdofunc) {
        case ServerDoFunction::kMissileWall: case ServerDoFunction::kMissileAtTarget: case ServerDoFunction::kCurse:
        case ServerDoFunction::kConfuse: case ServerDoFunction::kBladeSentinel: case ServerDoFunction::kTrap:
        case ServerDoFunction::kDecoy: case ServerDoFunction::kBoneWall: case ServerDoFunction::kBonePrison:
        case ServerDoFunction::kVolcano: case ServerDoFunction::kHydra:
            return true;
        default: return false;
    }
}

// ponytail: the marker doesn't tell a spot the World will refuse (behind a wall, a curse's sight line).
touch::Target ClientSession::placed_target(PadPlayer& player_pad, const UnitState& unit, std::string_view name) const {
    const auto& aim = player_pad.teleport;
    auto target = resolve_skill(player_pad, aim.preview.skill, 0, 0, false, &unit, name);
    if (!aim.manual) return target;
    const auto offset = touch_skill_offset(aim.dx, aim.dy);
    target.x = unit.x + offset.x;
    target.y = unit.y + offset.y;
    target.unit = -1;
    float nearest = pad::place_pull(pad_config.aim_assist);
    for (const auto& foe : touch_skill_foes(view, *scene, level))
        if (const float apart = std::hypot(foe.x - target.x, foe.y - target.y); apart < nearest) {
            nearest = apart;
            target.unit = foe.id;
        }
    if (target.unit >= 0) {
        for (const auto& monster : view.monsters)
            if (monster.id == target.unit) { target.x = monster.unit.x; target.y = monster.unit.y; }
    } else if (const auto* info = scene ? scene->skills.get(target.skill) : nullptr; info && lands_there(*info) && level) {
        const int spot_x = int(std::floor(target.x * 5)), spot_y = int(std::floor(target.y * 5));
        if (const auto spot = level->warp_spot(spot_x, spot_y); spot && *spot != std::pair{ spot_x, spot_y }) {
            target.x = (float(spot->first) + .5f) / 5;
            target.y = (float(spot->second) + .5f) / 5;
        }
    }
    return target;
}

void ClientSession::touch_cancel_skill_chase() {
    if (touch_skill_hold.sent_to < 0 || !touch_skill_hold.chases) return;
    touch_skill_hold.sent_to = -1;
    touch_skill_hold.sent = false;
    touch_stop_chase = true;
}

void ClientSession::touch_stop_skill_chase(bool keep_walk) {
    if (!std::exchange(touch_stop_chase, false)) return;
    // A fresh stick destination clears the queued approach and keeps walking.
    if (keep_walk) touch_player.walking = false;
    else if (view.pmode < 0 && (!net_game || view.player.walking))
        send(cmd::Move{ view.player.x, view.player.y, true });
}

void ClientSession::touch_walk(const Send& out) {
    // A fresh order mid-swing would drop the swing's target, and its blow with it.
    if (view.pmode >= 0 && !net_game) {
        if (touch_player.move.active) touch_player.walking = true;
        else if (std::exchange(touch_player.walking, false)) {
            out(cmd::Move{ view.player.x, view.player.y, false });
            return;
        }
    }
    pad_walk(touch_player, view.player, view.running, false, true, out, true);
}

void ClientSession::touch_strike(const touch::Target& target) {
    constexpr std::uint32_t kStepUpMs = 400;
    cast_resolved(touch_player, target);
    const auto* info = scene ? scene->skills.get(target.skill) : nullptr;
    touch_blow_until = info && target.valid && target.unit >= 0 && touch_chases(*info)
        && std::hypot(target.x - view.player.x, target.y - view.player.y) <= kStepUpTiles ? wall_ms + kStepUpMs : 0;
    touch_blow = target;
}

void ClientSession::touch_follow_through() {
    if (touch_blow_until == 0) return;
    if (view.pmode >= 0 || net_game || touch_hold_strikes() || wall_ms >= touch_blow_until) { touch_blow_until = 0; return; }
    if (touch_player.move.active) cast_resolved(touch_player, touch_blow);
}

/** A held button has the hero at its blows or casts: not while the stick is over, nor aimed past every enemy. */
bool ClientSession::touch_hold_strikes() const {
    return touch_skill_hold.activated && !touch_input.pushed() && !(touch_input.dragged && touch_skill_hold.chases && touch_skill_hold.target < 0);
}

void ClientSession::touch_refresh_skill_aim() {
    const float dx = touch_input.aim_x - touch_input.origin_x, dy = touch_input.aim_y - touch_input.origin_y;
    const auto& preview = touch_input.preview;
    touch_input.preview = resolve_skill(touch_player, preview.skill, dx, dy, touch_input.dragged,
        nullptr, {}, preview.unit);
    if (touch_input.owns_skill(touch_skill_hold.finger)) touch_skill_hold.target = touch_input.preview.unit;
}

void ClientSession::drive_touch_skill_hold() {
    if (!scene || !level) return;
    auto& target = touch_input.preview;
    const auto* skill = scene->skills.get(target.skill);
    // Aimed or flicked, a skill waits for the lift: a thumb at rest is choosing its spot. Only a plain hold repeats,
    // and a blow aimed at an enemy, which has no spot to choose.
    if (touch_input.dragged || touch_input.second_in_hand()) touch_skill_hold.restart(wall_ms);
    if (touch_input.dragged && touch_skill_hold.chases && skill && !lands_there(*skill)) touch_skill_hold.engage(wall_ms, target.valid && !touch_input.cancelling() ? target.unit : -1);
    if (!touch_skill_hold.active(wall_ms)) return;
    if (!skill || (!skill->in_town && d2d::rules::level_ids::is_town(level->id))) return;
    const bool pushed = touch_input.pushed();
    if (pushed && touch_skill_hold.struck) touch_skill_hold.walk(touch_player.face_x * 3.f, touch_player.face_y * 3.f, touch_input.dragged);
    else if (pushed && !touch_input.dragged) touch_skill_hold.steer(touch_player.face_x * 3.f, touch_player.face_y * 3.f);
    if (touch_input.dragged) {
        const auto offset = touch_skill_offset(touch_input.aim_x - touch_input.origin_x, touch_input.aim_y - touch_input.origin_y);
        // Returning to the button center keeps the drag's last direction.
        if (offset.x != 0 || offset.y != 0) touch_skill_hold.steer(offset.x, offset.y);
    }
    const auto foes = touch_skill_hold.at_caster ? std::vector<pad::Candidate>{} : touch_skill_foes(view, *scene, level);
    auto aim = touch_skill_aim(*skill, world.fight, true, touch_input.dragged);
    if (touch_skill_hold.walked && !touch_input.dragged) {   // stepped away: who's nearest all round, one behind counting three times as far
        const float reach = touch_skill_hold.chases ? kStepBackReach : 12.f;
        aim = { .reach = reach, .sticky_reach = reach + 2.f, .cone_cos = -2.f, .steering = pushed, .sticky_cos = -2.f, .angle_weight = 1.f };
    }
    touch_skill_hold.resolve(target, view.player.x, view.player.y, foes, aim);
    if (touch_input.dragged && touch_skill_hold.chases) {
        if (target.unit != touch_skill_hold.felt && target.unit >= 0) touch_feel(touch::Feel::Tick);
        touch_skill_hold.felt = target.unit;
        if (target.unit < 0) { touch_cancel_skill_chase(); return; }   // aimed past them all: let go, and no blow at the air
    }
    // The stick has the hero. A press made on the run still gets its one blow or cast, a blow once there's someone beside them.
    if (pushed && touch_skill_hold.struck) return;
    if (pushed && touch_skill_hold.chases) {                 // and no blow at all in passing a group: a swing stops the hero
        const auto away = [&](float x, float y) { return std::hypot(x - view.player.x, y - view.player.y); };
        if (target.unit < 0 || away(target.x, target.y) > kBesideTiles
            || std::ranges::count_if(foes, [&](const pad::Candidate& foe) { return away(foe.x, foe.y) <= kCloseTiles; }) > 1) return;
    }
    constexpr std::uint32_t tick = d2d::game::kTickMs;
    bool ready = view.pmode < 0 && skill_known(character.name, skill->id);
    std::uint32_t interval = tick;
    if (lan_client || net_game) {
        // No remote cooldown timestamp is exposed. Use the row's delay
        // and space retries while waiting for an animation or chase update.
        if (ready) {
            const int lvl = std::max(1, skill_level(*scene, character, skill->id, {}));
            const int frames = d2d::rules::eval_calc(scene->skills, skill->delay, {}, skill->id, lvl);
            interval = std::max(4 * tick, std::uint32_t(std::max(0, frames)) * tick);
        }
    } else {
        const auto& actor = focused();
        const auto next_tick = world_ms + tick;
        const int index = touch_skill_hold.chases ? world.fight.monster_index(target.unit) : -1;
        const bool approaching = actor.pmode < 0 && touch_skill_hold.chases && index >= 0
            && actor.attack_mon == index && actor.attack_skill == skill->id;
        ready = !approaching && (actor.pmode < 0 || next_tick >= actor.pmode_until)
            && (skill->delay.empty() || next_tick >= actor.skill_delay) && skill_known(character.name, skill->id);
    }
    if (!touch_skill_hold.dispatch(wall_ms, ready, interval)) return;
    if (pushed) touch_strike(target);
    else cast_resolved(touch_player, target);
}

bool ClientSession::touch_stationary(int skill) const {
    const auto* info = scene ? scene->skills.get(skill) : nullptr;
    return skillpad::panel_index(skill) >= 0 || (info && (info->aura || centered_skill(*info) || skillpad::portal_name(info->name)));
}

bool ClientSession::touch_chases(const d2d::rules::Skill& skill) const {
    return !touch_stationary(skill.id) && !world.fight.missile_skill(skill) && !Fight::spot_skill(skill);
}

void ClientSession::touch_begin_skill_hold(std::int64_t finger) {
    if (!touch_input.owns_skill(finger) || !touch_input.preview.valid || !scene) return;
    const auto* info = scene->skills.get(touch_input.preview.skill);
    if (!info || !repeatable_skill(*info, world.fight)) return;
    const auto facing = touch_player.move.active
        ? pad::WorldStep{ touch_player.face_x, touch_player.face_y } : touch_facing(view.player);
    touch_skill_hold.begin(finger, wall_ms, touch_input.preview.unit, facing.x * 3.f, facing.y * 3.f, centered_skill(*info));
    touch_skill_hold.chases = touch_chases(*info);
}

void ClientSession::draw_combat_previews(const Canvas& framebuffer) {
    if (!scene || !have_world || !pad_field() || view.dead) return;
    const int marker_width = fb_width(framebuffer);
    const auto teleport_marker = [&](TeleportAim& aim) {
        aim.display();
        const auto& target = aim.preview;
        const auto [centre_x, centre_y, size] = Perspective(marker_width).unit(marker_width / 2 + int((target.x - cam_x - target.y + cam_y) * kIsoW / 2),
                                                                               camera_screen_y() + int((target.x - cam_x + target.y - cam_y) * kIsoH / 2));
        Pen pen(framebuffer, target.valid ? d2d::palette::Rgba{ 220, 205, 120, 0xFF } : d2d::palette::Rgba{ 235, 80, 80, 0xFF });
        // A ground spell's is a wider ring, flattened as the ground is.
        const int half = aim.ground ? 26 : 9;
        for (int y = -half; y <= half; ++y) for (int x = -half; x <= half; ++x) {
            const float distance = std::hypot(float(x), aim.ground ? float(y) * 2 : float(y));
            const bool mark = target.valid ? std::abs(distance - (aim.ground ? 24.f : 7.f)) < (aim.ground ? 1.8f : 1.2f) || (aim.ground && distance < 3.f)
                                           : (std::abs(x - y) <= 1 || std::abs(x + y) <= 1) && std::abs(x) <= 6 && std::abs(y) <= 6;
            if (mark) pen.dot(centre_x + x, centre_y + y);
        }
    };
    if (pad.teleport.placing(now_ms) && (!touch_enabled || last_device == touch::LastDevice::Gamepad)) teleport_marker(pad.teleport);
    if (touch::touch_interface_visible(touch_enabled, last_device) && touch_input.aiming) {
        const auto* info = scene->skills.get(touch_input.preview.skill);
        if (info && info->srvdofunc == d2d::rules::ServerDoFunction::kTeleport) {
            touch_teleport.preview = touch_input.preview;
            if (touch_skill_hold.cancelled) touch_teleport.preview.valid = false;
            teleport_marker(touch_teleport);
        }
    }
}

} // namespace d2d::client
