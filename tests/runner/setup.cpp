// SPDX-License-Identifier: GPL-3.0-or-later
// The setup operations: plain functions over a World and its GameData. The seal is the session's; nothing here knows
// about ticks.
#include "setup.hpp"

#include "scenario.hpp"

#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/cain.hpp>
#include <act1/den.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <ai.hpp>
#include <character.hpp>
#include <colour_text.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <item_text.hpp>
#include <level.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cctype>
#include <charconv>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <numbers>
#include <string>
#include <system_error>
#include <variant>

namespace d2d::runner {

namespace {

[[noreturn]] void bad(const std::string& what) { throw ScenarioError("setup: " + what); }

std::string lower(std::string text) {
    for (auto& letter : text) letter = char(std::tolower(static_cast<unsigned char>(letter)));
    return text;
}

void refresh_panel(game::World& world, game::GameData& data) {
    auto& hero = world.lead();
    hero.character.panel = game::panel_stats(data, hero.character.header, hero.character.items, hero.character.stats);
}

void spawn(game::World& world, game::GameData& data, const setup::Spawn& operation) {
    const auto& types = data.monsters.types;
    int row = -1;
    const bool numeric = !operation.monster.empty() && std::ranges::all_of(operation.monster, [](unsigned char letter) { return std::isdigit(letter); });
    if (numeric) {
        const auto [end, error] = std::from_chars(operation.monster.data(), operation.monster.data() + operation.monster.size(), row);
        if (error != std::errc{} || end != operation.monster.data() + operation.monster.size()) bad("spawn: monster row \"" + operation.monster + "\" is not a number that fits");
    }
    else
        for (std::size_t i = 0; i < types.size() && i < data.mon_npc.size(); ++i)
            if (lower(std::string(types[i].id)) == lower(operation.monster)) { row = int(i); break; }
    if (row < 0 || std::size_t(row) >= types.size() || std::size_t(row) >= data.mon_npc.size() || types[std::size_t(row)].id.empty())
        bad("spawn: no such monster \"" + operation.monster + "\" (a MonStats Id like zombie1, or its row)");
    if (operation.count < 1 || operation.count > 100) bad("spawn: count " + std::to_string(operation.count) + " is not 1..100");
    auto& fight = world.fight;
    const game::Level* level = world.level;
    if (!level || fight.mon_level != level) bad("spawn: no monster level here (the field only, not town)");
    auto& hero = world.lead();
    const int difficulty = hero.character.header.active_difficulty();
    for (int made = 0; made < operation.count; ++made) {
        const double angle = 2.0 * std::numbers::pi * double(made) / double(operation.count);
        const auto [spot_x, spot_y] = level->nearest_free(float(hero.player.x) + 3.f * float(std::cos(angle)), float(hero.player.y) + 3.f * float(std::sin(angle)));
        fight.add_monster(game::make_monster(data, row, spot_x, spot_y, fight.rng, difficulty, true, int(world.players.size())));
    }
}

void give(game::World& world, game::GameData& data, const setup::Give& operation) {
    if (operation.quality < 1 || operation.quality > 8) bad("give: quality " + std::to_string(operation.quality) + " is not 1..8 (low quality .. crafted)");
    // Loot::land shows nothing for a code without an item_info row and a flippy animation; refuse that before Loot::put
    // draws from the spawn rng, so a refused call leaves the stream where a run without it would have it
    if (const auto info = data.rules.item_info.find(operation.code); info == data.rules.item_info.end() || info->second.flippy.empty())
        bad("give: unknown item code \"" + operation.code + "\" or no ground animation");
    auto& loot = world.loot;
    const std::size_t before = loot.ground.size();
    const int next_before = loot.next_id;
    auto& hero = world.lead();
    // Loot::put may keep an item for a neighbouring level; refuse that before anything changes
    const auto landing = loot.find_landing(float(hero.player.x), float(hero.player.y));
    if (!landing || landing->level != world.level) bad("give: no room for the item on this level");
    loot.put({ .code = operation.code, .quality = operation.quality }, float(hero.player.x), float(hero.player.y), 30, world.fight.spawning.game, world.now);
    if (loot.ground.size() == before || loot.next_id == next_before) bad("give: nothing landed: unknown item code \"" + operation.code + "\" or no ground animation");
    auto& dropped = loot.ground.back();
    dropped.item.identified = operation.identified;
    // a gold pile keeps the "<amount> Gold" label Loot::put gave it: it has no identified state
    if (dropped.item.code == "gld") return;
    // the cached label and colour follow the identified state, as Loot::put built them for its own default
    const auto label = game::item_label(data, dropped.item, hero.character.header.active_difficulty());
    dropped.label = d2d::tbl::colour_code(label.colour) + label.text;
    dropped.rgb = game::text_rgb(label.colour);
}

}  // namespace

namespace detail {

void apply_setup_op(game::World& world, game::GameData& data, const SetupOp& operation) {
    auto& hero = world.lead();
    if (const auto* seed = std::get_if<setup::RngSeed>(&operation)) {
        world.rng = d2d::rules::Rng{ seed->seed };
    } else if (const auto* jump = std::get_if<setup::Goto>(&operation)) {
        const game::Level* destination = data.level(jump->level);
        if (!destination || destination->ds1.width() == 0) bad("goto: no such level " + std::to_string(jump->level));
        if ((jump->x < 0) != (jump->y < 0)) bad("goto: x and y go together (one of them is not set)");
        const bool cell = jump->x >= 0 && jump->y >= 0;
        if (cell && (jump->x >= destination->ds1.width() || jump->y >= destination->ds1.height()))
            bad("goto: cell " + std::to_string(jump->x) + "," + std::to_string(jump->y) + " is outside the map of level " + std::to_string(jump->level));
        const auto [spot_x, spot_y] = destination->nearest_free(cell ? float(jump->x) + 0.5f : float(destination->ds1.width()) / 2, cell ? float(jump->y) + 0.5f : float(destination->ds1.height()) / 2);
        world.arrive(destination, spot_x, spot_y, "runner goto");
    } else if (const auto* spawn_op = std::get_if<setup::Spawn>(&operation)) {
        spawn(world, data, *spawn_op);
    } else if (const auto* give_op = std::get_if<setup::Give>(&operation)) {
        give(world, data, *give_op);
    } else if (const auto* level = std::get_if<setup::SetLevel>(&operation)) {
        if (level->level < 1 || std::size_t(level->level) > data.exp_next.size()) bad("set_level: level " + std::to_string(level->level) + " is not 1.." + std::to_string(data.exp_next.size()));
        hero.character.stats.values[std::size_t(d2d::d2s::kLevel)] = level->level;
        // the experience of that level (Experience.txt: exp_next[level - 1] is the threshold of `level`)
        const auto& thresholds = data.exp_next;
        hero.character.stats.values[std::size_t(d2d::d2s::kExp)] = level->level > 1 ? thresholds[std::size_t(level->level - 1)] : 0;
        refresh_panel(world, data);
    } else if (const auto* stat = std::get_if<setup::SetStat>(&operation)) {
        if (stat->stat < 0 || stat->stat > 15) bad("set_stat: stat " + std::to_string(stat->stat) + " is not 0..15");
        hero.character.stats.values[std::size_t(stat->stat)] = stat->value;
        refresh_panel(world, data);
    } else if (const auto* points = std::get_if<setup::SetPoints>(&operation)) {
        if (points->stat_points < -1 || points->skill_points < -1) bad("set_points: a value is not -1 (leave unchanged) or a count");
        if (points->stat_points >= 0) hero.character.stats.values[std::size_t(d2d::d2s::kStatPts)] = points->stat_points;
        if (points->skill_points >= 0) hero.character.stats.values[std::size_t(d2d::d2s::kSkillPts)] = points->skill_points;
    } else if (const auto* quest = std::get_if<setup::Quest>(&operation)) {
        if (quest->flags < 0 || quest->flags > 0xffff) bad("quest: flags " + std::to_string(quest->flags) + " do not fit 16 bits");
        auto& bits = world.quests();
        if (quest->quest < 0 || std::size_t(quest->quest) * 2 + 1 >= bits.size()) bad("quest: no such quest word " + std::to_string(quest->quest));
        bits[std::size_t(quest->quest) * 2] = std::uint8_t(quest->flags & 0xff);
        bits[std::size_t(quest->quest) * 2 + 1] = std::uint8_t(quest->flags >> 8);
        switch (quest->quest) {   // as devctl's debug quest does after the same write: the quest's join, then the chain
        case 1: world.den.join(bits); break;
        case 2: world.burial.join(bits); break;
        case 3: world.tools.join(bits); break;
        case 4: world.cain.join(bits, false, false); break;
        case 5: world.tower.join(bits); break;
        case 6: world.andy.join(bits); break;
        default: break;
        }
        if (quest->quest >= 1 && quest->quest <= 6) world.chain(1);
    }
}

}  // namespace detail

}  // namespace d2d::runner
