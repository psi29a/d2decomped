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
    if (int(seed.next() % 100u) >= chance || !row) return {};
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

// FUN_005bfa10: FUN_00472210(seed, 0x80) is the step's low bits & 127, under the value.
bool howl_roll(int value, Rng& seed) {
    if (value < 1) return false;
    return int(seed.next() & 127u) < value;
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
