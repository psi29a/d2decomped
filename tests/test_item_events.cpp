// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The item stats' event handlers (rules/items/item_events.hpp) against stock
// 1.14d's own, run by tools/emu/item_events.py: 500 cases each of
// FUN_005c0130 (mana after kill), FUN_005c0260 (heal after demon kill),
// FUN_005bfbb0 (damage to mana), FUN_005bfc60 (freeze), FUN_005bfa10
// (howl), FUN_005c0470 (skill on attack / kill / hit), FUN_005c05a0
// (skill when struck), FUN_005c01d0 (heal after kill), FUN_005c0670
// (skill on death / level-up) and FUN_005bfaa0 (stupidity), the seeds after
// each. Then the gear's sums, item_aura's too.
#include <item_events.hpp>
#include <rules.hpp>

#include <d2s_items.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <initializer_list>
#include <iterator>
#include <optional>
#include <vector>

namespace {

struct Row {
    int function;
    int inputs[8];
    int out[6];
};

const Row kRows[] = {
#include "item_events_cases.inc"
};

constexpr int kHigh = 666;
constexpr int kSkillRows = 357;   // the Skills table's count the oracle sets (+0xba0)

bool same(const Row& row, std::initializer_list<int> got) {
    std::size_t index = 0;
    for (const int value : got)
        if (row.out[index++] != value) return false;
    return true;
}

d2d::rules::Rng seed_of(int low) {
    d2d::rules::Rng seed(static_cast<std::uint32_t>(low));
    seed.high = kHigh;
    return seed;
}

int written(const std::optional<int>& value) { return value ? *value : -1; }

// The cast columns: helper (1 on a unit, 2 at a spot), caster (1 the other), skill, level, last argument.
bool same_cast(const Row& row, const d2d::rules::EventCast& cast, int layer) {
    if (!cast.cast) return same(row, { cast.fired ? 1 : 0, 0, 0, 0, 0, 0 });
    return same(row, { 1, cast.at_spot ? 2 : 1, cast.by_other ? 1 : 0, (layer & 0xffff) >> 6, layer & 63, cast.item_flag ? 1 : 0 });
}

// Checks rows[index] (and the seed row after a cast handler's); returns how many rows it took.
std::size_t check_row(std::size_t index) {
    const Row& row = kRows[index];
    const int* inputs = row.inputs;
    const auto fail = [&] {
        std::fprintf(stderr, "test_item_events: row %zu (function %d) differs from game.exe\n", index, row.function);
        assert(false);
    };
    switch (row.function) {
    case 0: {   // wearer type, other, value, mana, max
        const auto mana = inputs[0] == 0 && inputs[1] != 0 ? d2d::rules::pool_after_kill(inputs[3], inputs[4], inputs[2]) : std::nullopt;
        if (!same(row, { mana ? 1 : 0, written(mana), mana ? 1 : 0 })) fail();
        return 1;
    }
    case 1: {   // other, demon, value, life, max
        const auto life = inputs[0] != 0 && inputs[1] != 0 ? d2d::rules::pool_after_kill(inputs[3], inputs[4], inputs[2]) : std::nullopt;
        if (!same(row, { life ? 1 : 0, written(life), life ? 1 : 0 })) fail();
        return 1;
    }
    case 2: {   // wearer type, record, total, value, mana, max
        const auto mana = inputs[0] == 0 && inputs[1] != 0 ? d2d::rules::mana_from_damage(inputs[4], inputs[5], inputs[2], inputs[3]) : std::nullopt;
        if (!same(row, { mana ? 1 : 0, written(mana), mana ? 1 : 0 })) fail();
        return 1;
    }
    case 3: {   // event, value, wearer level, other level, seed
        auto seed = seed_of(inputs[4]);
        const int length = d2d::rules::item_freeze_length(inputs[1], inputs[2], inputs[3], inputs[0] == 6, seed);
        if (!same(row, { length > 0 ? 1 : 0, length > 0 ? length : -1, static_cast<int>(seed.low) })) fail();
        return 1;
    }
    case 4: {   // other type, boss, value, seed
        auto seed = seed_of(inputs[3]);
        const bool howl = inputs[0] == 1 && inputs[1] == 0 && d2d::rules::howl_roll(inputs[2], seed);
        if (!same(row, { howl ? 1 : 0, howl ? 1 : 0, howl ? 1 : 0, howl ? 0x82 : 0, howl ? 0x14 : 0, static_cast<int>(seed.low) })) fail();
        return 1;
    }
    case 5:     // other, record, hit flags, layer, value, row, ItemTgtDo, seed
    case 6: {   // other, record, result flags, layer, value, row, -, seed
        auto seed = seed_of(inputs[7]);
        const bool record = inputs[1] != 0;
        const auto cast = row.function == 5 ? d2d::rules::event_cast(inputs[4], record, (inputs[2] & 0x20) != 0, inputs[0] != 0, inputs[5] != 0, inputs[6] != 0, seed)
                                            : d2d::rules::get_hit_cast(inputs[4], record && (inputs[2] & 4) != 0, inputs[0] != 0, inputs[5] != 0, seed);
        if (!same_cast(row, cast, inputs[3])) fail();
        if (index + 1 >= std::size(kRows) || kRows[index + 1].function != 7 || kRows[index + 1].out[0] != static_cast<int>(seed.low)) {
            std::fprintf(stderr, "test_item_events: row %zu's seed differs from game.exe\n", index);
            assert(false);
        }
        return 2;
    }
    case 8: {   // other, value, life, max
        const auto life = inputs[0] != 0 ? d2d::rules::pool_after_kill(inputs[2], inputs[3], inputs[1]) : std::nullopt;
        if (!same(row, { life ? 1 : 0, written(life), life ? 1 : 0 })) fail();
        return 1;
    }
    case 9: {   // other, layer, value, seed
        auto seed = seed_of(inputs[3]);
        const auto cast = d2d::rules::death_level_cast(inputs[2], inputs[0] != 0, ((inputs[1] & 0xffff) >> 6) < kSkillRows, seed);
        if (!same_cast(row, cast, inputs[1])) fail();
        if (index + 1 >= std::size(kRows) || kRows[index + 1].function != 7 || kRows[index + 1].out[0] != static_cast<int>(seed.low)) {
            std::fprintf(stderr, "test_item_events: row %zu's seed differs from game.exe\n", index);
            assert(false);
        }
        return 2;
    }
    case 10: {   // event, wearer, other type, value, wearer level, other level, seed
        auto seed = seed_of(inputs[6]);
        const int level = inputs[1] != 0 && inputs[2] == 1 ? d2d::rules::stupidity_level(inputs[3], inputs[4], inputs[5], inputs[0] == 6, seed) : 0;
        if (!same(row, { level > 0 ? 1 : 0, level > 0 ? level : -1, level > 0 ? 1 : 0, static_cast<int>(seed.low) })) fail();
        return 1;
    }
    default: fail(); return 1;
    }
}

void check_oracle() {
    for (std::size_t index = 0; index < std::size(kRows);) index += check_row(index);
}

// FUN_00625500 reads one layer's value: the gear's items with that layer summed, a layer each.
void check_sums() {
    using d2d::d2s::ItemProp;
    const std::vector<ItemProp> props = {
        { .stat = 198, .param = (44 << 6) | 3, .value = 5 }, { .stat = 201, .param = (44 << 6) | 3, .value = 9 },
        { .stat = 198, .param = (53 << 6) | 12, .value = 10 }, { .stat = 198, .param = (44 << 6) | 3, .value = 6 },
        { .stat = 138, .value = 2 }, { .stat = 138, .value = 3 },
    };
    const auto skills = d2d::rules::event_skills(props, 198);
    assert(skills.size() == 2);
    assert((skills[0] == d2d::rules::EventSkill{ 44, 3, 11 }));
    assert((skills[1] == d2d::rules::EventSkill{ 53, 12, 10 }));
    assert(d2d::rules::event_skills(props, 201).size() == 1);
    assert(d2d::rules::event_value(props, 138) == 5);
    assert(d2d::rules::event_value(props, 114) == 0);
    // item_aura (151): the layer is the skill, its value the level (FUN_0055b800 case 0x97), summed over the
    // items (FUN_0056fe40's FUN_00625480); none at 0.
    const std::vector<ItemProp> auras = { { .stat = 151, .param = 98, .value = 9 }, { .stat = 151, .param = 122, .value = 12 },
                                          { .stat = 151, .param = 98, .value = 8 }, { .stat = 151, .param = 102, .value = 0 } };
    const auto worn = d2d::rules::item_auras(auras);
    assert(worn.size() == 2);
    assert((worn[0] == d2d::rules::ItemAura{ 98, 17 }));
    assert((worn[1] == d2d::rules::ItemAura{ 122, 12 }));
}

}  // namespace

int main() try {
    check_oracle();
    check_sums();
    std::printf("OK: %zu item event cases match game.exe\n", std::size(kRows));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_events: %s\n", error.what());
    return 1;
}
