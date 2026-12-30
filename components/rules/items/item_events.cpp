// SPDX-License-Identifier: GPL-3.0-or-later
#include "item_events.hpp"

#include "points.hpp"
#include "rules.hpp"

#include <d2s_items.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <utility>
#include <vector>

namespace d2d::rules {

namespace {

// 32-bit wrapping arithmetic, as the handlers' registers.
int wrap(std::int64_t value) { return static_cast<int>(static_cast<std::uint32_t>(value)); }

// FUN_0065f470 (Properties func 11) packs the layer as skill * 64 + (level & 63); the handlers undo it with
// the data tables' shift (+0xc6c) and mask (+0xc70), set at run time and not traced: d2d uses the packing's.
constexpr int kLevelBits = 6, kLevelMask = 63;

}  // namespace

// FUN_00625500(unit, stat, key) reads the unit's stat at the key's layer: what every item with that layer gave.
std::vector<EventSkill> event_skills(std::span<const d2d::d2s::ItemProp> props, int stat) {
    std::vector<EventSkill> out;
    std::vector<int> layers;
    for (const auto& prop : props) {
        if (prop.stat != stat) continue;
        const auto found = std::ranges::find(layers, prop.param);
        if (found != layers.end()) {
            auto& had = out[std::size_t(found - layers.begin())];
            had.chance = wrap(std::int64_t(had.chance) + prop.value);
            continue;
        }
        layers.push_back(prop.param);
        out.push_back({ (prop.param & 0xffff) >> kLevelBits, prop.param & kLevelMask, prop.value });
    }
    return out;
}

namespace {

std::uint32_t hook_key(const d2d::d2s::ItemProp& prop) { return std::uint32_t(prop.stat) << 16 | (std::uint32_t(prop.param) & 0xffffu); }

// Each key's total over `props` (32-bit wrapping, as the stat list's add), with the first item that gives it.
struct KeyTotal { std::uint32_t key; int total; std::uint64_t hung; };
std::vector<KeyTotal> key_totals(std::span<const HungProp> props) {
    std::vector<KeyTotal> totals;
    for (const auto& given : props) {
        const auto key = hook_key(given.prop);
        const auto found = std::ranges::find(totals, key, &KeyTotal::key);
        if (found == totals.end()) totals.push_back({ key, given.prop.value, given.hung });
        else { found->total = wrap(std::int64_t(found->total) + given.prop.value); found->hung = std::min(found->hung, given.hung); }
    }
    return totals;
}

}  // namespace

// A key's hook goes on as its total turns nonzero (FUN_0055b800 -> FUN_0056e740 -> FUN_005c0ad0, at the head of
// unit +0x90) and comes off at 0 (FUN_005c0b50); FUN_005c0c30 walks from the head. An item's list pushes its sorted
// entries up as it's hung (FUN_00626e10), smallest key first. FUN_00625500 reads the key's total: one hook a key.
void file_hooks(std::span<const HungProp> props, HookFiling& filed) {
    const auto totals = key_totals(props);
    const auto live = [&](std::uint32_t key) {
        const auto found = std::ranges::find(totals, key, &KeyTotal::key);
        return found != totals.end() && found->total != 0;
    };
    std::erase_if(filed, [&](std::uint32_t key) { return !live(key); });
    std::vector<KeyTotal> fresh;
    for (const auto& each : totals)
        if (each.total != 0 && !std::ranges::contains(filed, each.key)) fresh.push_back(each);
    std::ranges::sort(fresh, [](const KeyTotal& left, const KeyTotal& right) { return left.hung != right.hung ? left.hung < right.hung : left.key < right.key; });
    for (const auto& each : fresh) filed.push_back(each.key);
}

// FUN_0055f500 walks the owner's inventory (+0x60, FUN_0063b2c0 / FUN_0063dfa0: the order items joined it, which is
// `props`' own, gear_hung_props following the items) and relinks only type 4 units with a stat list (FUN_00625820):
// FUN_006277f0 pushes the item's entries back negated, then FUN_00627910 pushes them up again. The entries are its
// full list's, gems and all, merged by key, so one item's keys file as one, whenever its gems were hung. A full
// set's bonus list (item -1) is the owner's, no item's, so it is never relinked: its keys stay where they were, and
// still count in a key's total, so one an item shares with it doesn't drop.
void relink_hooks(std::span<const HungProp> props, HookFiling& filed) {
    file_hooks(props, filed);
    auto totals = key_totals(props);
    std::vector<int> items;
    for (const auto& given : props) if (given.item >= 0 && !std::ranges::contains(items, given.item)) items.push_back(given.item);
    for (const int item : items) {
        std::vector<std::pair<std::uint32_t, int>> own;              // its keys, smallest first, with its share
        for (const auto& given : props) {
            if (given.item != item) continue;
            const auto key = hook_key(given.prop);
            const auto found = std::ranges::find(own, key, &std::pair<std::uint32_t, int>::first);
            if (found == own.end()) own.emplace_back(key, given.prop.value);
            else found->second = wrap(std::int64_t(found->second) + given.prop.value);
        }
        std::ranges::sort(own);
        std::vector<std::uint32_t> dropped;
        for (const auto& [key, share] : own) {
            auto& total = std::ranges::find(totals, key, &KeyTotal::key)->total;
            const bool was = total != 0;
            total = wrap(std::int64_t(total) - share);
            if (was && total == 0) { std::erase(filed, key); dropped.push_back(key); }
        }
        for (const auto& [key, share] : own) {
            auto& total = std::ranges::find(totals, key, &KeyTotal::key)->total;
            const bool was = total != 0;
            total = wrap(std::int64_t(total) + share);
            if (!was && total != 0 && !std::ranges::contains(filed, key)) filed.push_back(key);
        }
    }
}

std::vector<ItemHook> item_hooks(std::span<const HungProp> props, std::span<const int> stats, const HookFiling& filed) {
    std::vector<ItemHook> out;
    for (auto at = filed.rbegin(); at != filed.rend(); ++at) {
        const int stat = int(*at >> 16), layer = int(*at & 0xffffu);
        if (!std::ranges::contains(stats, stat)) continue;
        int total = 0;
        for (const auto& given : props)
            if (hook_key(given.prop) == *at) total = wrap(std::int64_t(total) + given.prop.value);
        out.push_back({ stat, layer, total });
    }
    return out;
}

std::vector<ItemHook> item_hooks(std::span<const HungProp> props, std::span<const int> stats) {
    HookFiling filed;
    file_hooks(props, filed);
    return item_hooks(props, stats, filed);
}

EventSkill event_skill(const ItemHook& hook) {
    return { (hook.layer & 0xffff) >> kLevelBits, hook.layer & kLevelMask, hook.value };
}

int event_value(std::span<const d2d::d2s::ItemProp> props, int stat) {
    std::int64_t sum = 0;
    for (const auto& prop : props)
        if (prop.stat == stat) sum += prop.value;
    return wrap(sum);
}

// FUN_0055b800 (ItemMode.cpp), the unit's stat callback, case 0x97: the key's layer (low 16 bits) is the
// skill, the new value the level; FUN_0056fe40 reads FUN_00625480(unit, 0x97, skill), the layer's sum.
std::vector<ItemAura> item_auras(std::span<const d2d::d2s::ItemProp> props) {
    std::vector<ItemAura> out;
    for (const auto& prop : props) {
        if (prop.stat != kStatItemAura) continue;
        const int skill = prop.param & 0xffff;
        const auto found = std::ranges::find(out, skill, &ItemAura::skill);
        if (found != out.end()) found->level = wrap(std::int64_t(found->level) + prop.value);
        else out.push_back({ skill, prop.value });
    }
    std::erase_if(out, [](const ItemAura& aura) { return aura.level <= 0; });
    return out;
}

// FUN_005c0470: a value under 1 does nothing (0x5c049d); with a record whose hit flags lack 0x20 nothing is
// rolled (0x5c04cc); else one step of the wearer's seed (+0x20) % 100 under the value, and a row
// (FUN_0045c4b0), fire. An ItemTgtDo row (Skills.txt bit 29, +7 & 0x20 at 0x5c0524) goes only with an other,
// cast by it on itself, flag 0 (0x5c0529..0x5c0536); any other row by the wearer, flag 1: on the other
// (0x5c0558), or at its own spot (0x5c0584).
EventCast event_cast(int chance, bool record, bool record_flag_20, bool other, bool row, bool item_tgt_do, Rng& seed) {
    if (chance < 1) return {};
    if (record && !record_flag_20) return {};
    return event_cast_rolled(chance, int(seed.next() % 100u), other, row, item_tgt_do);
}

// FUN_005c0470 after its draw (0x5c0509 on): the roll under the chance and a row fire; the rest as event_cast.
EventCast event_cast_rolled(int chance, int roll, bool other, bool row, bool item_tgt_do) {
    if (roll >= chance || !row) return {};
    if (item_tgt_do) return { .fired = true, .cast = other, .by_other = other };
    return { .fired = true, .cast = true, .at_spot = !other, .item_flag = true };
}

// FUN_005c05a0: a value under 1 does nothing; a record with result flag 4 (0x5c05f5), then FUN_0045c3e0(seed,
// 100) under the value and a row; the wearer casts on the other (0x5c065a) or at its own spot (0x5c0643), flag 0.
EventCast get_hit_cast(int chance, bool record_gets_hit, bool other, bool row, Rng& seed) {
    if (chance < 1 || !record_gets_hit) return {};
    if (seed(100) >= chance || !row) return {};
    return { .fired = true, .cast = true, .at_spot = !other };
}

// FUN_005c0670: a value under 1 does nothing; one LCG step of the wearer's seed (+0x20) % 100 under the value,
// before the skill's bounds test against the Skills table's count (+0xba0) and base (+0xb98); no record or row-bit
// test. The wearer casts on the other (FUN_005fdca0) or at its own spot (FUN_005fdd60), the last argument 0.
EventCast death_level_cast(int chance, bool other, bool row, Rng& seed) {
    if (chance < 1) return {};
    if (int(seed.next() % 100u) >= chance || !row) return {};
    return { .fired = true, .cast = true, .at_spot = !other };
}

// FUN_005bfc60 (0x5bfc9b..0x5bfd75): chance = 5 x (4 x max(value - 1, 0) - other's level + 10 + wearer's
// level), the wearer's level 6 less and the whole / 3 for event 6; held to 0..100. One step of the wearer's
// seed % 100 under it freezes for 25 + 2 x (chance - roll), held to 25..250.
int item_freeze_length(int value, int wearer_level, int other_level, bool missile, Rng& seed) {
    if (value < 1) return 0;
    const int steps = std::max(value - 1, 0);
    const int wearer = missile ? wrap(std::int64_t(wearer_level) - 6) : wearer_level;
    int chance = wrap((std::int64_t(steps) * 4 - other_level + 10 + wearer) * 5);
    if (missile) chance /= 3;
    chance = std::clamp(chance, 0, 100);
    const int roll = int(seed.next() % 100u);
    if (roll >= chance) return 0;
    return std::clamp((chance - roll) * 2 + 25, 25, 250);
}

// FUN_005bfaa0 (0x5bfacb..0x5bfb88): any value but 0 (FUN_00625500); chance = 5 x (wearer's level + 4 x value
// - other's level + 6), / 3 for event 6 when above 0, held to 1..99. One step of the wearer's seed % 100
// (FUN_0045c390) under it gives Dim Vision (FUN_005c39c0) at (chance - roll) / 5 + 1, held to 1..20.
// The caller checks the wearer and that the other is a monster (type 1) first.
int stupidity_level(int value, int wearer_level, int other_level, bool missile, Rng& seed) {
    if (value == 0) return 0;
    int chance = wrap((std::int64_t(wearer_level) + std::int64_t(value) * 4 - other_level + 6) * 5);
    if (missile && chance > 0) chance /= 3;
    chance = std::clamp(chance, 1, 99);
    const int roll = int(seed.next() % 100u);
    if (roll >= chance) return 0;
    return std::clamp((chance - roll) / 5 + 1, 1, 20);
}

// FUN_005bfa10: FUN_00472210(seed, 0x80) is the step's low bits & 127, under the value.
bool howl_roll(int value, Rng& seed) {
    if (value < 1) return false;
    return int(seed.next() & 127u) < value;
}

// FUN_005c0c30 walks the striker's hooks from the head, so the key filed last runs first (item_hooks), each handler
// on the wearer's seed (+0x20): FUN_005bffc0 and FUN_005bfe60 (value over 0, then one step % 100 under it),
// FUN_005bfc60 (item_freeze_length), FUN_005bfa10 (a monster no special, value over 0: howl_roll) and FUN_005c0470
// (a chance of 1 or more: one step % 100, event_cast_rolled). Only the draws are made here; their effects are the
// caller's. FUN_005c0470 casts before it returns (0x5c0536, 0x5c0558, 0x5c0584), so `skill_hook` runs there and the
// cast's own draws come before the next handler's.
std::vector<HookOutcome> roll_hit_hooks(std::span<const ItemHook> order, const HitHookIn& hit, Rng& seed, const SkillHook& skill_hook) {
    std::vector<HookOutcome> out;
    for (const auto& hook : order) {
        HookOutcome outcome{ .stat = hook.stat, .layer = hook.layer };
        switch (hook.stat) {
        case kStatCrushingBlow:
        case kStatOpenWounds:
            if (hook.value > 0) outcome.result = int(seed.next() % 100u) < hook.value ? 1 : 0;
            break;
        case kStatFreeze:
            if (hook.value > 0) outcome.result = item_freeze_length(hook.value, hit.wearer_level, hit.other_level, hit.missile, seed);
            break;
        case kStatHowl:
            if (hit.monster && !hit.special && hook.value > 0) outcome.result = howl_roll(hook.value, seed) ? 1 : 0;
            break;
        case kStatSkillOnHit:
            if (hook.value > 0) {
                outcome.result = int(seed.next() % 100u);
                if (skill_hook) { skill_hook(hook, outcome.result); outcome.cast = true; }
            }
            break;
        default:
            continue;
        }
        out.push_back(outcome);
    }
    return out;
}

// The outcome roll_hit_hooks gave `stat` (skill on hit: that layer), null when it made none.
const HookOutcome* rolled_hook(std::span<const HookOutcome> rolled, int stat, int layer) {
    for (const auto& outcome : rolled)
        if (outcome.stat == stat && (stat != kStatSkillOnHit || outcome.layer == layer)) return &outcome;
    return nullptr;
}

// FUN_005c0130 / FUN_005c0260: any value but 0 (0x5c0176); nothing at or over the most; pool + value x 256,
// under 1 to 0, at most the most.
std::optional<int> pool_after_kill(int pool, int most, int value) {
    if (value == 0 || most <= pool) return std::nullopt;
    int sum = wrap(std::int64_t(pool) + std::int64_t(static_cast<std::uint32_t>(value) << 8));
    if (sum < 1) sum = 0;
    return std::min(sum, most);
}

// FUN_005bfbb0: a total and a value above 0, mana under the most; mana + MulDiv(total, value, 100), under 1 to
// 0, at most the most (0x5bfc0c..0x5bfc2e).
std::optional<int> mana_from_damage(int mana, int most, int total, int value) {
    if (total <= 0 || value < 1 || most <= mana) return std::nullopt;
    int sum = wrap(std::int64_t(mul_div(total, value, 100)) + mana);
    if (sum < 1) sum = 0;
    return std::min(sum, most);
}

}  // namespace d2d::rules
