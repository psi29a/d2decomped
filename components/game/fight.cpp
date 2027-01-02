// SPDX-License-Identifier: GPL-3.0-or-later
#include "fight.hpp"
#include "fight/hero.hpp"

#include <skills.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <utility>

namespace d2d::game {

bool runs(const d2d::rules::Skill& skill, ServerStartFunction start, ServerDoFunction action) {
    return skill.srvstfunc == start && skill.srvdofunc == action;
}

void FightHero::stop_leap() {
    if (landing_held && !leap && seq_loop == 0) { smove = {}; seq = {}; pmode = -1; attack_mon = attack_player = -1; }
    landing_held = false;
}

void Fight::act_as(Hero& hero) {
    actor = &hero;
    loot.character = &hero.character; loot.player = &hero.player;
    loot.blessed_find = hero.wisp_blessing.find; loot.blessed_until = hero.wisp_blessing.until;
}

auto Fight::hero_of(int id) const -> Hero* {
    const auto found = std::ranges::find(heroes, id, &Hero::id);
    return found == heroes.end() ? nullptr : *found;
}

void Fight::footstep(int x, int y, std::uint32_t now_ms) {
    actor->footsteps[std::size_t(actor->footstep_cursor)] = { x, y };
    actor->footstep_cursor = actor->footstep_cursor >= 0x13 ? 0 : actor->footstep_cursor + 1;
    actor->footstep_ms = now_ms;
}

void Fight::prg(const d2d::rules::Skill& skill, ServerDoFunction func, int count, int lvl, float target_x, float target_y, std::uint32_t now_ms) {
    prg(skill, func, count, lvl, target_x, target_y, now_ms, actor->seed);
}

void Fight::fire(const d2d::rules::Skill& skill, std::uint32_t now_ms) {   // the player's: its ammo spent first
    if (needs_ammo(skill)) spend_ammo();
    auto caster = player_caster(skill.id);
    caster.target_player = actor->cast_player;
    fire(skill, now_ms, caster);
}

std::uint32_t Fight::aura_due(const d2d::rules::Skill& skill, int lvl, std::uint32_t now_ms) {
    return std::uint32_t(d2d::rules::aura_next_frame(int(now_ms / 40), calc(skill, skill.perdelay_calc, lvl))) * 40;
}

int Fight::pet_buff_stat(const Pet& pet, int stat) { const auto found = pet.buff_stats.find(stat); return found == pet.buff_stats.end() ? 0 : found->second; }

}  // namespace d2d::game
