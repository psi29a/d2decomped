// SPDX-License-Identifier: GPL-3.0-or-later
// The sprites and sounds of the area the player is in, then of those they're close to walking into,
// loaded ahead (load_ahead.hpp). An area's monsters are known before it's built: its region holds its types and
// each one's looks (rules::Region, made at the game's start).
#include "audio/audio.hpp"
#include "load.hpp"
#include "load_ahead.hpp"
#include "scene.hpp"
#include "session.hpp"

#include <cof_anim.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <monsters.hpp>
#include <spawning.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {

constexpr float kCloseCells = 40;            // about three screens
constexpr std::uint32_t kLookEachMs = 500;

std::vector<std::string> modes_of(const Npc& npc) {
    std::vector<std::string> modes{ npc.mode };
    const auto add = [&](std::string_view mode) { if (!std::ranges::contains(modes, mode)) modes.emplace_back(mode); };
    if (npc.root == "objects") for (const auto mode : { "NU", "OP", "ON" }) add(mode);
    else
        for (std::size_t mode = 0; mode < d2d::game::kMonsterModes.size(); ++mode)
            if ((npc.modes >> mode & 1) && d2d::game::kMonsterModes[mode] != "SQ") add(d2d::game::kMonsterModes[mode]);   // SQ plays others' files
    return modes;
}

float cells_outside(const d2d::game::Level& level, float x, float y) {
    const float over_x = std::max({ -x, x - float(level.ds1.width()), 0.f }), over_y = std::max({ -y, y - float(level.ds1.height()), 0.f });
    return std::max(over_x, over_y);
}

}  // namespace

void ClientSession::preload_near(Audio& audio, std::uint32_t frame_ms) {
    if (!scene->sprite_store || !level || (preload_level == level && frame_ms - preload_ms < kLookEachMs)) return;
    preload_level = level;
    preload_ms = frame_ms;

    std::vector<std::pair<float, int>> close{ { 0.f, level->id } };
    for (const auto& neighbour : level->nearby)
        close.emplace_back(cells_outside(*neighbour.level, view.player.x - float(neighbour.dx), view.player.y - float(neighbour.dy)), neighbour.level->id);
    for (const auto& warp : level->warps) close.emplace_back(std::hypot(warp.x - view.player.x, warp.y - view.player.y), warp.destination);
    std::erase_if(close, [](const auto& area) { return area.first > kCloseCells; });
    std::ranges::sort(close.begin() + 1, close.end());
    std::vector<int> areas;
    for (const auto& [distance, area] : close) if (!std::ranges::contains(areas, area)) areas.push_back(area);
    const auto built_level = [&](int area) -> const d2d::game::Level* {
        if (area == level->id) return level;
        const auto found = world.game_data->levels.find(area);
        return found != world.game_data->levels.end() ? found->second.get() : nullptr;
    };
    std::vector<std::pair<int, bool>> asking;    // built: its objects and NPCs are known too
    for (const int area : areas) asking.emplace_back(area, built_level(area) != nullptr);
    if (asking == preload_asked) return;
    preload_asked = std::move(asking);

    std::vector<SpriteStore::Files> files;
    const auto add = [&](const std::shared_ptr<const Npc>& npc) {
        if (npc->code.empty()) return;
        files.emplace_back([archives = scene->sprite_archives, npc] {
            std::vector<std::string> paths;
            for (const auto& mode : modes_of(*npc))
                for (auto& file : npc_layer_files(*npc, mode, npc_cof(*archives, *npc, mode).cof)) paths.push_back(std::move(file.path));
            return paths;
        });
    };
    std::vector<std::string> sounds;
    const auto add_sounds = [&](const std::string& monster_sounds) {
        const auto found = scene->mon_sounds.find(monster_sounds);
        if (found == scene->mon_sounds.end()) return;
        const auto& row = found->second;
        for (const int index : { row.init, row.neutral, row.attack[0], row.attack[1], row.weapon[0], row.weapon[1], row.hit, row.death,
                                 row.skill[0], row.skill[1], row.skill[2], row.skill[3], row.footstep, row.footstep_layer, row.taunt, row.flee })
            for (int variant = 0; index > 0 && std::size_t(index) < scene->sounds.size() && variant < std::max(scene->sounds[std::size_t(index)].group, 1); ++variant)
                if (std::size_t(index + variant) < scene->sounds.size()) sounds.push_back(scene->sounds[std::size_t(index + variant)].file);
    };
    for (const int area : areas) {
        if (const auto* region = world.fight.spawning.region(area))
            for (std::size_t at = 0; at < std::min(region->types.size(), region->components.size()); ++at) {
                const auto row = std::size_t(region->types[at].first);
                if (row >= scene->mon_npc.size() || row >= scene->monsters.types.size()) continue;
                add_sounds(scene->monsters.types[row].sound);
                const auto& parts = scene->monsters.types[row].parts;
                for (const auto& look : region->components[at]) {
                    const auto npc = std::make_shared<Npc>(scene->mon_npc[row]);
                    for (std::size_t layer = 0; layer < look.size(); ++layer)
                        if (look[layer] < parts[layer].size()) npc->comp[layer] = parts[layer][look[layer]];
                    add(npc);
                }
            }
        if (const auto* built = built_level(area)) for (const auto& npc : built->npcs) add(std::make_shared<const Npc>(npc));
    }
    scene->sprite_store->want(std::move(files));
    audio.load_ahead(*scene, std::move(sounds));
}

}  // namespace d2d::client
