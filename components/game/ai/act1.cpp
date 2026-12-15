// SPDX-License-Identifier: GPL-3.0-or-later
// Act 1's think inputs (rules/thinks/act1.hpp reads them).
#include "ai.hpp"

#include "gamedata.hpp"
#include "internal.hpp"

#include <monsters.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdlib>
#include <span>
#include <vector>

namespace d2d::game {

namespace {

using d2d::rules::Boss;

struct Act1Ai : ThinkCtx {
    // Search type 0 (MonAI +0: GoodNpcRanged's): FUN_005b1650 looks for no target.
    void no_search() { target = nullptr; monster.aware = false; }
    // The Fallen run while a unit dies near (ThinkIn::dying), crying once as they start.
    void fallen() {
        if (!input.dying) monster.fleeing = false;
        else if (!monster.fleeing) { monster.fleeing = true; monster.flee_sound = true; }
    }
    // A Shaman's corpse (FUN_005dd0b0, the last found): a unique's
    // (FUN_005a0180 mask 8, not 4; FUN_005f1380) any Fallen's or Shaman's
    // (FUN_00463860 BaseId 0x13 / 0x3a) with align == 0 (FUN_006259b0), not
    // unique/champion, within squared distance <= aip4 * aip4; else its own
    // group's (FUN_005dcda0) comparing linear FUN_005dc380 (near_distance(...,
    // type_info.size)) against aip4 * aip4 without inspecting align or BaseId.
    // Either way non-self, !gone, in DD mode (mode 0xc), not corpse_used, not
    // shattered (selectable bit +0xc4 bit 1 cleared by FUN_005a6520 on hide
    // deaths). A unique's (FUN_005f1440) walks the near rooms (FUN_005dd0b0
    // mode 1: near_order), the rest its group (mode 9: FUN_005dd050 ->
    // FUN_0058f380 on FUN_005dcda0).
    // The group list runs newest first (FUN_0058f100 adds at its head, as
    // each member is made), so its last match is the first in pack order.
    void fallen_shaman() {
        auto unique = [](const Monster& other) { return other.boss == Boss::unique || other.boss == Boss::superunique; };
        const auto bin_base = [&](std::size_t bin_id) -> int {
            if (bin_id < game_data.mon_bin.size()) return int(game_data.mon_bin[bin_id]);
            return game_data.mon_bin.empty() ? int(bin_id) : -1;
        };
        const int fallen_base = bin_base(0x13);
        const int shaman_base = bin_base(0x3a);
        const bool is_unique = unique(monster);
        const auto corpse_for = [&](const Monster& other) {
            if (&other == &monster || other.gone || other.mode != "DD" || other.corpse_used || other.shatter) return false;
            const int off_x = subtile(other.unit.x) - x, off_y = subtile(other.unit.y) - y;
            if (!is_unique) {
                return other.leader == int(self)
                    && d2d::rules::near_distance(off_x, off_y, type_info.size) <= input.aip[3] * input.aip[3];
            }
            if (other.align != 0 || other.type < 0 || std::size_t(other.type) >= game_data.monsters.types.size()) return false;
            const int raw_base = game_data.monsters.types[std::size_t(other.type)].base;
            const int mapped_base = raw_base >= 0 && raw_base == fallen_base ? 19
                                  : raw_base >= 0 && raw_base == shaman_base ? 58
                                                                             : -1;
            return d2d::rules::shaman_corpse_reach(mapped_base, other.boss == Boss::champion, unique(other), off_x, off_y, input.aip[3]);
        };
        if (is_unique) {
            if (const auto order = near_order(corpse_for); !order.empty()) corpse = order.back();
        } else
            for (std::size_t i = 0; i < pack.size() && corpse < 0; ++i)
                if (corpse_for(pack[i])) corpse = int(i);
        input.corpse = corpse >= 0;
        corpse_place();
    }
    void blood_raven() {      // her think's two distances to home are FUN_005dc480's: each axis less half the unit's size + 1
        input.home_dist = d2d::rules::point_apart(subtile(monster.home_x) - x, subtile(monster.home_y) - y, (type_info.size >> 1) + 1);
        input.target_home_dist = d2d::rules::point_apart(subtile(monster.home_x) - target_x, subtile(monster.home_y) - target_y, (target->size >> 1) + 1);
    }
    // A fetish's 0xe: the corpse its shaman raises, while that unit is
    // still about (FUN_005f53e0: FUN_00552f60 finds it by id; dead or raised).
    void fetish() {
        if (*input.command == 14)
            if (const auto raised = std::ranges::find_if(pack, [&](const Monster& other) { return other.id == monster.command_corpse && !other.gone; }); raised != pack.end()) {
                input.command_unit = true;
                kin = int(raised - pack.begin());
            }
    }
    // Square on (FUN_005f9490): along the axis it's nearer the target's.
    void gargoyle_aim() {
        const bool down = std::abs(target_x - x) < std::abs(target_y - y);
        monster.skill_x = down ? x : target_x; monster.skill_y = down ? target_y : y;
        if (monster.skill_x != x || monster.skill_y != y) turn_to(unit, monster.skill_x, monster.skill_y);   // FUN_00621c00 only off its own subtile
    }
    // Andariel's spray and bolt (her rules think gives the slot, Skill1 or
    // Skill2): the slot's Skills.txt id, the spray in SC (SQ:
    // seq_andarielspray plays SC), anything else in A1.
    bool andariel_skill() {
        if (act.act != d2d::rules::MonAct::skill) return false;
        const auto slot = std::size_t(std::max(act.n, 0));
        if (slot >= type_info.skill.size() || type_info.skill[slot].empty()) return false;
        const int skill = skill_id(game_data, type_info.skill[slot]);
        use(skill == d2d::rules::kAndrialSpray ? "SC" : "A1", skill);
        return true;
    }
};

constexpr auto kRows = std::to_array<AiRow>({
    { .ai_name = "Fallen", .prep = &part_as<Act1Ai, &Act1Ai::fallen> },
    { .ai_name = "FallenShaman", .prep = &part_as<Act1Ai, &Act1Ai::fallen_shaman> },
    { .ai_name = "FoulCrowNest", .prep = &part_as<ThinkCtx, &ThinkCtx::nest> },
    { .ai_name = "BloodRaven", .prep = &part_as<Act1Ai, &Act1Ai::blood_raven> },
    { .ai_name = "GargoyleTrap", .prep = &part_as<ThinkCtx, &ThinkCtx::nest>, .aim = &part_as<Act1Ai, &Act1Ai::gargoyle_aim> },
    { .ai_name = "Fetish", .prep = &part_as<Act1Ai, &Act1Ai::fetish> },
    { .ai_name = "Andariel", .skill = &part_as<Act1Ai, &Act1Ai::andariel_skill> },
    { .ai_name = "GoodNpcRanged", .thinks_alone = true, .search = &part_as<Act1Ai, &Act1Ai::no_search> },
});

}  // namespace

const std::span<const AiRow> kAct1Ais{ kRows };

}  // namespace d2d::game
