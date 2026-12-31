// SPDX-License-Identifier: GPL-3.0-or-later
// The item stats that act through unit events (ItemStatCost itemevent1..2 /
// itemeventfunc1..2, the handler table 0x7325b0): what each handler does
// with its stat's value. Where they fire is the fight's (components/game).
// docs/research/re/skills.md "Item stats" has the trace; tests/test_item_events.cpp
// the cases from tools/emu/item_events.py.
#pragma once

#include "rules.hpp"

#include <d2s_items.hpp>

#include <cstdint>
#include <functional>
#include <optional>
#include <span>
#include <vector>

namespace d2d::rules {

// ItemStatCost rows that carry an item event.
inline constexpr int kStatHealAfterKill = 86, kStatRestInPeace = 108, kStatHowl = 112, kStatStupidity = 113, kStatDamageToMana = 114, kStatFreeze = 134, kStatOpenWounds = 135, kStatCrushingBlow = 136, kStatManaAfterKill = 138,
                     kStatHealAfterDemonKill = 139, kStatSkillOnAttack = 195, kStatSkillOnKill = 196,
                     kStatSkillOnDeath = 197, kStatSkillOnHit = 198, kStatSkillOnLevelUp = 199,
                     kStatSkillOnGetHit = 201;
// item_aura: not an item event, but the stat callback's (FUN_0055b800 case 0x97) unit event 9.
inline constexpr int kStatItemAura = 151;
// state: the callback's case 0x62, the layer a States.txt row (Fight::gear_states_worn).
inline constexpr int kStatState = 98;

// One skill an event stat casts: the layer's skill and level, its chance
// summed over every item with that same layer.
struct EventSkill {
    int skill = 0, level = 0, chance = 0;
    friend bool operator==(const EventSkill&, const EventSkill&) = default;
};

// Stat `stat`'s event skills in `props` (worn gear's), one per layer in
// the order first met, the chance its layer's sum.
[[nodiscard]] std::vector<EventSkill> event_skills(std::span<const d2d::d2s::ItemProp> props, int stat);

// The sum of `stat` over `props`.
[[nodiscard]] int event_value(std::span<const d2d::d2s::ItemProp> props, int stat);

// A worn prop and when its item's list went on the wearer (`hung`: later is newer).
struct HungProp {
    d2d::d2s::ItemProp prop;
    std::uint64_t hung = 0;
    int item = -1;                        // the item whose list it came on (its unit id); -1 a full set's bonus
};
// One of the wearer's hooks: a (stat, layer) key and its total over the gear.
struct ItemHook {
    int stat = 0, layer = 0, value = 0;
    friend bool operator==(const ItemHook&, const ItemHook&) = default;
};
// The wearer's hook keys (stat << 16 | layer) in the order they were filed, oldest first
// (docs/research/re/skills.md "Item stats").
using HookFiling = std::vector<std::uint32_t>;
// `filed` brought up to the gear: a key whose total went to 0 comes off, a new one goes on,
// those of items hung earlier first and of one item the smallest key first.
void file_hooks(std::span<const HungProp> props, HookFiling& filed);
// A level gained (FUN_0055f500): each item's list off and on again whole, its gems in it, in the order the items
// come in `props` (the inventory's, not `hung`'s): a key only it kept up is filed anew, one another item keeps stays
// where it was. A full set's bonus list
// (item -1) is no item's and is left alone.
void relink_hooks(std::span<const HungProp> props, HookFiling& filed);
// The hooks of `stats` in the order the wearer's event walk runs them: the key filed last first.
[[nodiscard]] std::vector<ItemHook> item_hooks(std::span<const HungProp> props, std::span<const int> stats, const HookFiling& filed);
// The same with every key filed now, from nothing.
[[nodiscard]] std::vector<ItemHook> item_hooks(std::span<const HungProp> props, std::span<const int> stats);
// An event skill stat's hook as the skill it casts.
[[nodiscard]] EventSkill event_skill(const ItemHook& hook);

// One aura the gear gives (item_aura, stat 151): the layer's skill and the
// unit's stat at that layer, every item's with it summed.
struct ItemAura {
    int skill = 0, level = 0;
    friend bool operator==(const ItemAura&, const ItemAura&) = default;
};

// The auras in `props` (worn gear's), one per skill in the order first met,
// those whose sum is above 0 (FUN_0056fe40 pulses only those).
[[nodiscard]] std::vector<ItemAura> item_auras(std::span<const d2d::d2s::ItemProp> props);

// What an event skill does: `fired` the handler's answer (the roll passed
// and the skill has a row), `cast` a cast goes out; `by_other` the other
// unit casts it on itself (an ItemTgtDo row), else the wearer on the other
// or, with none, at its own spot (`at_spot`); `item_flag` the cast helpers'
// last argument (FUN_0056f7f0's ItemEffect switch).
struct EventCast {
    bool fired = false, cast = false, by_other = false, at_spot = false, item_flag = false;
    friend bool operator==(const EventCast&, const EventCast&) = default;
};

// Skill on attack / kill / hit (FUN_005c0470). `record`: the event has a
// hit record; `record_flag_20`: its hit flags (+0) have 0x20. `row`: the
// skill has a Skills.txt row. Rolls the wearer's seed only when it may cast.
[[nodiscard]] EventCast event_cast(int chance, bool record, bool record_flag_20, bool other, bool row, bool item_tgt_do, Rng& seed);

// Skill when struck (FUN_005c05a0): the record must allow a get-hit
// (result flag 4); the wearer casts, the helpers' flag 0.
[[nodiscard]] EventCast get_hit_cast(int chance, bool record_gets_hit, bool other, bool row, Rng& seed);

// Skill on death / level-up (FUN_005c0670): the roll alone, no record or
// ItemTgtDo test; `row`: the skill is in the Skills table. The wearer casts
// on the other, or at its own spot with none, the helpers' flag 0.
[[nodiscard]] EventCast death_level_cast(int chance, bool other, bool row, Rng& seed);

// Freeze target (FUN_005bfc60): the freeze length (frames) its record
// carries, 0 none. `missile`: the event is domissiledamage (6).
[[nodiscard]] int item_freeze_length(int value, int wearer_level, int other_level, bool missile, Rng& seed);

// Stupidity (FUN_005bfaa0): the level of the Dim Vision it puts on the
// monster struck, 0 none. `missile`: the event is domissiledamage (6).
[[nodiscard]] int stupidity_level(int value, int wearer_level, int other_level, bool missile, Rng& seed);

// Hit causes the monster to flee (FUN_005bfa10): the roll out of 128.
[[nodiscard]] bool howl_roll(int value, Rng& seed);

// Skill on hit (FUN_005c0470) once its roll (the wearer's seed % 100) is made: the answer event_cast gives for
// `roll`. A caller that rolled ahead (roll_hit_hooks) passes it here.
[[nodiscard]] EventCast event_cast_rolled(int chance, int roll, bool other, bool row, bool item_tgt_do);

// What a landed blow's event 5 / 6 hooks need of the struck unit and the wearer.
struct HitHookIn {
    bool missile = false;                 // event 6 (domissiledamage), not 5
    bool monster = true;                  // the struck unit is a monster (Howl's handler tests its type)
    bool special = false;                 // a champion, unique or superunique (FUN_005a0180, mask 0xc): Howl skips it
    int wearer_level = 0, other_level = 0;
};
// One hook's roll: -1 when its handler draws nothing; else Crushing Blow / Open Wounds / Howl 1 landed 0 not, the
// freeze's length (0 none), skill on hit's roll (0..99).
struct HookOutcome {
    int stat = 0, layer = 0, result = -1;
    bool cast = false;                    // skill on hit: its cast was made (or refused) inside the walk
    friend bool operator==(const HookOutcome&, const HookOutcome&) = default;
};
// The wearer's hooks of Crushing Blow (136, FUN_005bffc0), Open Wounds (135, FUN_005bfe60), freeze (134,
// FUN_005bfc60), Howl (112, FUN_005bfa10) and skill on hit (198, FUN_005c0470) rolled on `seed` in `order`, the
// order FUN_005c0c30 walks them (item_hooks): one handler after the other, each its own draw. Other stats are left out.
// `skill_hook` casts a skill on hit as its roll is made, before the next handler draws; without it the caller casts.
using SkillHook = std::function<void(const ItemHook& hook, int roll)>;
[[nodiscard]] std::vector<HookOutcome> roll_hit_hooks(std::span<const ItemHook> order, const HitHookIn& hit, Rng& seed, const SkillHook& skill_hook = {});
// The outcome of `stat` (at `layer`, for skill on hit) in `rolled`, or null when its hook wasn't rolled.
[[nodiscard]] const HookOutcome* rolled_hook(std::span<const HookOutcome> rolled, int stat, int layer = 0);

// A stat that tops up a pool (256ths) up to `most` and what it came to:
// mana after a kill (FUN_005c0130), life after a demon's (FUN_005c0260),
// both + value points. None written when the pool is full or the value 0.
[[nodiscard]] std::optional<int> pool_after_kill(int pool, int most, int value);

// Damage taken goes to mana (FUN_005bfbb0): mana (256ths) after a hit
// whose record total (+0x4c, 256ths) was `total`; none written without one.
[[nodiscard]] std::optional<int> mana_from_damage(int mana, int most, int total, int value);

}  // namespace d2d::rules
