// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): what a pad's skills aim at (input/target_rules.hpp) and the target lock.
#include "session.hpp"

#include "input/gamepad_map.hpp"
#include "input/target_rules.hpp"
#include "scene.hpp"
#include "screen.hpp"

#include <ai/units.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <missiles.hpp>
#include <skills.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <string_view>
#include <vector>

namespace d2d::client {
namespace {

using d2d::rules::ServerDoFunction;

pad::SkillRule rule_of(const d2d::rules::Skill* skill) {
    if (!skill) return pad::SkillRule::kPlain;
    switch (skill->srvdofunc) {
        case ServerDoFunction::kCurse: case ServerDoFunction::kConfuse: return pad::SkillRule::kCurse;
        case ServerDoFunction::kMissileAtTarget: case ServerDoFunction::kMissileWall: case ServerDoFunction::kChainLightning:
        case ServerDoFunction::kTrap: return pad::SkillRule::kArea;
        default: return pad::SkillRule::kPlain;
    }
}

// The resistance (Target::res: damage, magic, fire, lightning, cold, poison) that stops all of `skill`, or -1:
// a weapon's skill still does its weapon's damage.
int stopped_by(const d2d::rules::Skill* skill) {
    if (!skill || skill->range != "none" || skill->etype < 0 || skill->etype > 4) return -1;
    static constexpr std::array<int, 5> kOfElement{ 2, 3, 4, 5, 1 };
    return kOfElement[std::size_t(skill->etype)];
}

int foes_beside(const std::vector<Monster>& monsters, const Scene& scene, int level_id, float x, float y, int but) {
    return int(std::ranges::count_if(monsters, [&](const Monster& other) {
        return other.id != but && other.targetable() && other.align != 2 && !other.ally_not_interact(scene, level_id)
            && std::hypot(other.unit.x - x, other.unit.y - y) <= pad::kBesideReach;
    }));
}

}  // namespace

// Nothing a missile stops at (the barrier 0x04, a closed door 0x800) between the hero and the spot.
auto ClientSession::pad_sees(const UnitState& unit, float x, float y) const -> bool {
    if (!level) return true;
    const auto sub = [](float at) { return int(std::floor(at * 5)); };
    const auto wall = [&](int at_x, int at_y) { return level->blocked((float(at_x) + .5f) / 5, (float(at_y) + .5f) / 5, 0x804); };
    return !d2d::rules::sight_blocked(sub(unit.x), sub(unit.y), 2, sub(x), sub(y), 2, wall);
}

auto ClientSession::pad_foes(int skill, const UnitState& unit) const -> std::vector<pad::Candidate> {
    std::vector<pad::Candidate> foes;
    if (!scene) return foes;
    const auto* info = scene->skills.get(skill);
    const auto rule = rule_of(info);
    const int stops = stopped_by(info), level_id = level ? level->id : 0;
    const bool ranks = pad_config.aim_assist != 2;               // Light: the stick's line alone
    for (const auto& monster : view.monsters) {
        if (!monster.targetable() || monster.align == 2 || monster.ally_not_interact(*scene, level_id)) continue;
        const float x = monster.unit.x, y = monster.unit.y;
        if (std::hypot(x - unit.x, y - unit.y) > pad::kAimReach || !pad_sees(unit, x, y)) continue;
        auto& foe = foes.emplace_back(monster.id, x, y);
        if (!ranks) continue;
        const auto target = monster.target(*scene);
        pad::FoeFacts facts;
        facts.champion = monster.boss == d2d::rules::Boss::champion;
        facts.boss = target.boss || (target.special && !facts.champion);
        facts.immune = stops >= 0 && target.res[std::size_t(stops)] + monster.res_cut[std::size_t(stops)] >= 100;
        if (rule != pad::SkillRule::kPlain) facts.beside = foes_beside(view.monsters, *scene, level_id, x, y, monster.id);
        facts.cursed = monster.curse.skill == skill && skill > 0;
        foe.bonus = pad::foe_bonus(rule, facts);
    }
    return foes;
}

// The corpses in reach; for an explosion each counts the living round it, and needs a clear line.
auto ClientSession::pad_corpses(const PadPlayer& player_pad, bool explodes, const UnitState& unit) const -> std::vector<pad::Candidate> {
    std::vector<pad::Candidate> corpses;
    if (!scene) return corpses;
    const auto* locked = pad_locked(player_pad, unit);
    for (const auto& corpse : view.monsters) {
        const float x = corpse.unit.x, y = corpse.unit.y;
        if (!corpse.usable_corpse() || std::hypot(x - unit.x, y - unit.y) > pad::kAimReach) continue;
        if (explodes && !pad_sees(unit, x, y)) continue;
        auto& spot = corpses.emplace_back(corpse.id, x, y);
        if (explodes) spot.bonus = pad::corpse_bonus(foes_beside(view.monsters, *scene, level ? level->id : 0, x, y, corpse.id),
                                                     locked && std::hypot(locked->unit.x - x, locked->unit.y - y) <= pad::kBesideReach);
    }
    return corpses;
}

// The monster the lock is on while it can still be hit and is about; a corner between doesn't let it go.
auto ClientSession::pad_locked(const PadPlayer& player_pad, const UnitState& unit) const -> const Monster* {
    if (player_pad.locked < 0 || !scene) return nullptr;
    constexpr float kLockReach = 20.f;                           // tiles: about a screen off
    const auto found = std::ranges::find(view.monsters, player_pad.locked, &Monster::id);
    if (found == view.monsters.end() || !found->targetable() || found->align == 2 || found->ally_not_interact(*scene, level ? level->id : 0)
        || std::hypot(found->unit.x - unit.x, found->unit.y - unit.y) > kLockReach) return nullptr;
    return &*found;
}

// Interact's button near a foe: held, it locks on or lets go; let go early, it is Interact (true). With no foe about the
// press is Interact at once. With a lock, a flick of the aiming stick passes it to the next foe that way.
auto ClientSession::drive_pad_lock(PadPlayer& player_pad, const UnitState& unit, const pad::Actions& actions) -> bool {
    if (player_pad.locked >= 0 && !pad_locked(player_pad, unit)) player_pad.locked = -1;
    const auto& move = player_pad.move;
    const int skill = std::max(player_pad.mark_skill, 0);
    if (player_pad.locked >= 0) {
        const float tilt = move.aim ? move.aim_magnitude : 0.f;
        if (tilt < .3f) player_pad.flick_ready = true;
        else if (tilt > .7f && player_pad.flick_ready && player_pad.teleport.button < 0) {
            player_pad.flick_ready = false;
            const auto* from = pad_locked(player_pad, unit);
            auto others = pad_foes(skill, unit);
            std::erase_if(others, [&](const auto& foe) { return foe.id == player_pad.locked || std::hypot(foe.x - from->unit.x, foe.y - from->unit.y) < .35f; });   // one on the same spot is no way off
            for (auto& foe : others) foe.bonus = 0;              // the way it was flicked decides
            const auto way = pad::world_step(move.aim_x, move.aim_y, kIsoW, kIsoH, 1.f);
            pad::Aim aim{ .reach = pad::kAimReach, .cone_cos = .35f, .angle_weight = 2.f };
            if (const int next = pad::pick_target(from->unit.x, from->unit.y, way.x, way.y, others, -1, aim); next >= 0) player_pad.locked = others[std::size_t(next)].id;
        }
    } else player_pad.flick_ready = false;
    if (actions.interact_press) {
        if (player_pad.locked < 0 && pad_foes(skill, unit).empty()) return true;
        player_pad.lock_ms = now_ms;
        player_pad.lock_held = true;
        return false;
    }
    if (!player_pad.lock_held) return false;
    if (!actions.interact_down) { player_pad.lock_held = false; return true; }
    if (float(now_ms - player_pad.lock_ms) < pad::kHoldMenuSeconds * 1000) return false;
    player_pad.lock_held = false;
    if (player_pad.locked >= 0) { player_pad.locked = -1; return false; }
    if (&player_pad == &pad)
        if (const PadPick lit = pad_attack_pick(); lit.kind == PadPick::kMonster) player_pad.locked = lit.id;   // the one the screen shows
    if (player_pad.locked >= 0) return false;
    const auto foes = pad_foes(skill, unit);
    const pad::Aim aim{ .reach = pad::kAimReach, .sticky_reach = pad::kAimReach, .cone_cos = -2.f, .angle_weight = pad_steering(player_pad) ? pad::kSteerAngleWeight : 0.f };
    if (const int pick = pad::pick_target(unit.x, unit.y, player_pad.face_x, player_pad.face_y, foes, player_pad.target, aim); pick >= 0) player_pad.locked = foes[std::size_t(pick)].id;
    player_pad.flick_ready = false;                              // a stick already tilted doesn't pass it on
    return false;
}

}  // namespace d2d::client
