// SPDX-License-Identifier: GPL-3.0-or-later
// Act 2's think inputs (rules/thinks/act2.hpp reads them).
#include "ai.hpp"
#include "ai/units.hpp"
#include "level.hpp"

#include "gamedata.hpp"
#include "internal.hpp"

#include <monster_ids.hpp>
#include <monsters.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

struct Act2Ai : ThinkCtx {
    // The searches (FUN_005dd0b0 mode 1: near_order): the nearest living
    // kin sharing BaseId (FUN_005b0d00, the Panthers'), any other living
    // monster with align == 0 (FUN_005f06b0, the Sand Raider's), by squared
    // distance (FUN_005b0bd0).
    void kin_near(bool any_type) {
        int kin_dist = std::numeric_limits<int>::max();
        for (const int pack_index : near_order([&](const Monster& other) { return &other != &monster; })) {
            const auto& other = pack[std::size_t(pack_index)];
            if (other.gone || other.mode == "DT" || other.mode == "DD") continue;
            const bool match = any_type
                ? other.align == 0
                : (other.type >= 0 && std::size_t(other.type) < game_data.monsters.types.size()
                   && game_data.monsters.types[std::size_t(other.type)].base == type_info.base);
            if (!match) continue;
            const int off_x = subtile(other.unit.x) - x, off_y = subtile(other.unit.y) - y, squared = off_x * off_x + off_y * off_y;
            if (squared < kin_dist) { kin = pack_index; kin_dist = squared; }
        }
        input.kin = kin >= 0; input.kin_dist = kin_dist;
    }
    void panther() { kin_near(false); }
    void sand_raider() { kin_near(true); }
    // The Greater Mummy's (FUN_005f2a00) within aip5: the count, a corpse
    // (DD, not raised) and a hurt one (FUN_00625480 != FUN_00625d10, !DT), the
    // last found; friends (FUN_00650d70) with align != 2 (FUN_006259b0),
    // selectable and not udead before counting in_reach, an lUndead (MonStats
    // +0xd & 8) not special (FUN_005a0180, 8: champion/unique/superunique).
    // Radament's (FUN_005f2b10, class 0xe5): within aip5 + 10, any undead
    // (FUN_0063e990) in every difficulty, and specials too on Normal only: the
    // unique test is skipped only while the difficulty byte is 0 (the search
    // block's +0x18, set at 0x5f2c6e).
    void greater_mummy() {
        const std::size_t radament_bin_id = std::size_t(d2d::rules::monster_ids::kRadament);
        const int radament_row = radament_bin_id < game_data.mon_bin.size()
            ? int(game_data.mon_bin[radament_bin_id])
            : (game_data.mon_bin.empty() ? d2d::rules::monster_ids::kRadament : -1);
        const bool radament = monster.type >= 0 && monster.type == radament_row;
        const int reach = input.aip[4] + (radament ? 10 : 0);
        for (const int pack_index : near_order([&](const Monster& other) { return &other != &monster; })) {
            const auto& other = pack[std::size_t(pack_index)];
            if (other.gone) continue;
            if (!d2d::rules::friends(monster.align, other.align) || other.align == 2) continue;
            if (other.corpse_used || other.shatter) continue;
            if (other.type < 0 || std::size_t(other.type) >= game_data.monsters.types.size()) continue;
            const auto& other_type = game_data.monsters.types[std::size_t(other.type)];
            if (!(radament ? other_type.undead : other_type.low_undead)) continue;
            if (!(radament && monster.difficulty == 0) && other.boss != d2d::rules::Boss::none && other.boss != d2d::rules::Boss::minion) continue;
            const int off_x = subtile(other.unit.x) - x, off_y = subtile(other.unit.y) - y, squared = off_x * off_x + off_y * off_y;
            if (squared > reach * reach) continue;
            ++input.in_reach;
            if (other.mode == "DD") corpse = pack_index;
            else if (other.life_fine() != other.max_life_fine() && other.mode != "DT") aid = pack_index;
        }
        input.corpse = corpse >= 0; input.aid = aid >= 0;
        corpse_place();
    }
    // The Vulture's: the rooms, a weak unit within 11 (squared
    // 0x79) at most aip3 % life (FUN_005f30f0: a player or a monster, not
    // itself, alive, life <= max / 100 x aip3), its group, the free spot
    // nearest its circling point (FUN_005f3170: FUN_0064e7b0 at its size,
    // mask 0xffff, from the target's room then its own; none keeps the
    // point). d2d's grid is the level's, so the two searches are one
    // (deviations.md approximation 14).
    void vulture() {
        input.same_room = room_of(level, unit.x, unit.y) == room_of(level, target->x, target->y);
        input.can_land = monster.aloft;                            // FUN_005f2fc0 fails on a landed one (pattern 1)
        // In a group: an owner (FUN_0058f0d0: AI control +0x28 / +0x2c, set by
        // FUN_0058f030 on a boss's minions, FUN_005a0c00; never on the boss),
        // not a plain pack's. A MonStats SetBoss party (FUN_005b2830, +0xc &
        // 0x10) would group too, but no Vulture row has SetBoss or minion1. A
        // dead boss gives its minions up (leader_died).
        input.grouped = monster.boss == d2d::rules::Boss::minion && monster.party_owner >= 0;
        // Weak unit within 11 (squared 0x79) in near rooms (FUN_005f30f0 via
        // FUN_005dd0b0 mode 1): FUN_00625480 / FUN_00625d10 compare in 256ths
        // against (max_256 / 100) * aip3, avoiding whole-HP max_hp / 100 == 0 truncation.
        std::vector<int> rooms;
        for (const auto& [room_level, near_room] : near_rooms(game_data, level, unit.x, unit.y))
            if (room_level == &level) rooms.push_back(near_room);
        const auto weak_life = [&](int current_fine, int max_fine) {
            return std::int64_t(current_fine) <= (std::int64_t(max_fine) / 100) * input.aip[2];
        };
        for (const auto& foe : foes) {
            const int off_x = subtile(foe.x) - x, off_y = subtile(foe.y) - y;
            if (foe.monster != &monster && foe.alive && off_x * off_x + off_y * off_y <= 0x79
                && std::ranges::contains(rooms, room_of(level, foe.x, foe.y))
                && (foe.monster ? weak_life(foe.monster->life_fine(), foe.monster->max_life_fine()) : foe.life_pct <= input.aip[2]))
                input.victim = true;
        }
        for (const int pack_index : near_order([&](const Monster& other) { return &other != &monster && !other.gone && other.mode != "DT" && other.mode != "DD"; })) {
            const auto& other = pack[std::size_t(pack_index)];
            const int off_x = subtile(other.unit.x) - x, off_y = subtile(other.unit.y) - y;
            if (off_x * off_x + off_y * off_y <= 0x79 && weak_life(other.life_fine(), other.max_life_fine()))
                input.victim = true;
        }
        if (monster.ai_state2 != 0 && monster.ai_state3 != 0) {
            input.free_spot[0] = free_spot_near(level, crowd, &unit, monster.ai_state2, monster.ai_state3, unit.shape.size, 0xffff);
            if (!input.free_spot[0] && room_of(level, (float(monster.ai_state2) + 0.5f) / 5, (float(monster.ai_state3) + 0.5f) / 5) >= 0)
                input.free_spot[0] = std::pair{ monster.ai_state2, monster.ai_state3 };   // keep 1: the point, in a room
        }
    }
    // Leap (srvdofunc 77 / 78): FUN_005fd470 (0x5fd6e9..0x5fd7a9) checks the
    // exact unshifted landing 2*target - self (FUN_0064e7b0 non-town room,
    // FUN_0064d910 pattern under 0x3c01, FUN_00645910 line under 0xc01).
    void sand_leaper() {
        input.usable = spot_and_line_usable(2 * target_x - x, 2 * target_y - y);
    }
    // Search type 0 with a think (Coldworm's, MonAI 66): no target looked for,
    // the think runs anyway; it reads none, so any live foe stands in.
    void coldworm_search() {
        if (!target)
            for (auto& foe : foes) if (foe.alive) { target = &foe; break; }
    }
};

constexpr auto kRows = std::to_array<AiRow>({
    { .ai_name = "SandLeaper", .prep = &part_as<Act2Ai, &Act2Ai::sand_leaper> },
    { .ai_name = "ClawViper", .prep = &part_as<ThinkCtx, &ThinkCtx::charge_line> },
    { .ai_name = "PantherWoman", .prep = &part_as<Act2Ai, &Act2Ai::panther> },
    { .ai_name = "PantherJavelin", .prep = &part_as<Act2Ai, &Act2Ai::panther> },
    { .ai_name = "SandRaider", .prep = &part_as<Act2Ai, &Act2Ai::sand_raider> },
    { .ai_name = "GreaterMummy", .prep = &part_as<Act2Ai, &Act2Ai::greater_mummy> },
    { .ai_name = "Vulture", .prep = &part_as<Act2Ai, &Act2Ai::vulture> },
    { .ai_name = "SandMaggotQueen", .search = &part_as<Act2Ai, &Act2Ai::coldworm_search> },
});

}  // namespace

const std::span<const AiRow> kAct2Ais{ kRows };

}  // namespace d2d::game
