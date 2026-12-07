// SPDX-License-Identifier: GPL-3.0-or-later
// The Mosquito's skill (Skills.txt Mosquito: srvstfunc 55, srvdofunc 107):
// a run of bites, each a sure hit of the skill's own record that heals the
// mosquito. docs/research/re/skill-functions.md has the addresses.
#pragma once

#include "combat.hpp"
#include "skills.hpp"

#include <cstdint>

namespace d2d::rules {

// The record a bite lands, in 256ths (the poison a frame, for its length).
struct MosquitoBite { int physical = 0, poison = 0, poison_length = 0, mana = 0, stamina = 0; };

// The bites a cast may make: calc1 + a draw below calc2 - calc1, at least 1,
// on a seed of the caster's and the target's unit ids summed. A bite with
// more than one left winds the sequence back a row short of its length, so
// the sequence's end can come first (three bites at rate 256).
int mosquito_loops(const SkillTables& skill_tables, const Skill& skill, int lvl, std::uint32_t caster_id, std::uint32_t target_id);
// One bite's record, its draws on the caster's seed.
MosquitoBite mosquito_bite(const SkillTables& skill_tables, const Skill& skill, int lvl, Rng& seed);
// The life (256ths) the bite gives back: calc3 % of its physical.
int mosquito_heal(const SkillTables& skill_tables, const Skill& skill, int lvl, const MosquitoBite& bite);
// The bite on the defender: reduced as any record, with no hit roll.
Taken mosquito_taken(const Fighter& defender, const MosquitoBite& bite);

}  // namespace d2d::rules
