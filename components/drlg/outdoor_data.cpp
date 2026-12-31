// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for outdoor_data.hpp.
#include "outdoor_data.hpp"

#include "drlg.hpp"
#include "outdoor.hpp"
#include "room_tiles.hpp"
#include "units.hpp"

#include <level_ids.hpp>
#include <rules.hpp>
#include <txt.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::drlg {

int to_int(std::string_view text, int fallback) {
    int value = fallback;
    std::from_chars(text.data(), text.data() + text.size(), value);
    return value;
}

namespace {

// A name link (excel.md "The name link"): a name cut to 31 characters and
// lower-cased, to its record (txt::Table's rows, the "Expansion" dividers
// dropped). A name twice keeps its first record.
std::string link_name(std::string_view name) {
    std::string cut(name.substr(0, 31));
    for (char& letter : cut) letter = char(std::tolower(static_cast<unsigned char>(letter)));
    return cut;
}

std::unordered_map<std::string, int> name_link(const d2d::txt::Table& table, std::string_view column) {
    std::unordered_map<std::string, int> link;
    const auto key_column = table.col(column);
    for (std::size_t row = 0; row < table.size(); ++row) link.emplace(link_name(table.get(row, key_column)), int(row));
    return link;
}

}  // namespace

// game.exe reads monpreset.bin (FUN_00659a10, 4-byte {act, kind, u16 id});
// -txt compiles it from MonPreset.txt (table-loaders.md), and d2d reads
// every table from its .txt (deviations.md approximation 23). Place goes
// through the linker 0x659990: the SuperUniques link 0x96c708 (kind 2),
// else MonStats' 0x96c6ac (kind 1), else MonPlace's 0x96c6d0 (kind 0);
// an empty or unknown Place stays kind 0, id 0 (the linker clears both
// first). The 1.14d .txt files rebuild the shipped monpreset.bin byte for
// byte (drlg.md "MonPreset from the .txt").
void load_unit_ids(UnitIds& ids, const d2d::txt::Table& preset, const d2d::txt::Table& monstats,
                   const d2d::txt::Table& superuniques, const d2d::txt::Table& monplace) {
    const auto by_superunique = name_link(superuniques, "Superunique");
    const auto by_monstats = name_link(monstats, "Id");
    const auto by_monplace = name_link(monplace, "code");
    ids.monstats = int(monstats.size());
    ids.superuniques = int(superuniques.size());
    const auto act_column = preset.col("Act");
    const auto place_column = preset.col("Place");
    for (std::size_t row = 0; row < preset.size(); ++row) {
        const int act = (to_int(preset.get(row, act_column)) & 0xff) - 1;   // a CHAR column, 1-based
        const auto place = link_name(preset.get(row, place_column));
        std::pair<int, int> unit{ 0, 0 };
        if (!place.empty()) {
            if (const auto found = by_superunique.find(place); found != by_superunique.end()) unit = { 2, found->second };
            else if (const auto stats = by_monstats.find(place); stats != by_monstats.end()) unit = { 1, stats->second };
            else if (const auto spot = by_monplace.find(place); spot != by_monplace.end()) unit = { 0, spot->second };
        }
        if (act >= 0 && act < 5) ids.monpreset[std::size_t(act)].push_back(unit);
    }
}

std::optional<std::size_t> level_row(const d2d::txt::Table& levels, int id) {
    for (std::size_t row = 0; row < levels.size(); ++row)
        if (to_int(levels.get(row, "Id"), -1) == id) return row;
    return std::nullopt;
}

std::array<WarpSlot, 8> warp_slots(const OutdoorAssets& assets, int id) {
    std::array<WarpSlot, 8> slots{};
    const auto row = level_row(assets.levels, id);
    if (!row) return slots;
    for (int i = 0; i < 8; ++i) {
        const int warp = to_int(assets.levels.get(*row, "Warp" + std::to_string(i)), -1);
        auto& slot = slots[std::size_t(i)];
        for (std::size_t warp_row = 0; warp >= 0 && warp_row < assets.lvl_warp.size(); ++warp_row) {
            if (to_int(assets.lvl_warp.get(warp_row, "Id"), -1) != warp) continue;
            const int off_x = to_int(assets.lvl_warp.get(warp_row, "OffsetX")), off_y = to_int(assets.lvl_warp.get(warp_row, "OffsetY"));
            if (slot.id < 0) slot = { warp, to_int(assets.lvl_warp.get(warp_row, "LitVersion")) != 0, off_x, off_y, to_int(assets.lvl_warp.get(warp_row, "Tiles")), off_x, off_y };
            if (assets.lvl_warp.get(warp_row, "Direction") == "r") { slot.right_x = off_x; slot.right_y = off_y; }
        }
    }
    return slots;
}

std::pair<int, int> level_origin(const d2d::txt::Table& levels, std::size_t row) {
    int x = to_int(levels.get(row, "OffsetX")), y = to_int(levels.get(row, "OffsetY"));
    if (const auto depend = level_row(levels, to_int(levels.get(row, "Depend"))); depend && to_int(levels.get(row, "Depend")) != 0) {
        const auto [depend_x, depend_y] = level_origin(levels, *depend);
        x += depend_x;
        y += depend_y;
    }
    return { x, y };
}

// The level def's three widths (+0xc) and heights (+0x18), by the act's difficulty byte (+0x450): FUN_00642d10, and the
// layouts' own reads (FUN_006772c0, FUN_00677880, FUN_00678910, FUN_006789b0, FUN_0067e910).
std::pair<int, int> level_size(const d2d::txt::Table& levels, std::size_t row, int difficulty) {
    static constexpr std::array<std::pair<const char*, const char*>, 3> kColumns{ { { "SizeX", "SizeY" }, { "SizeX(N)", "SizeY(N)" }, { "SizeX(H)", "SizeY(H)" } } };
    const auto& [width, height] = kColumns[std::size_t(std::clamp(difficulty, 0, 2))];
    return { to_int(levels.get(row, width)), to_int(levels.get(row, height)) };
}

LevelDefs level_defs(const d2d::txt::Table& levels, int difficulty) {
    LevelDefs defs;
    const auto offset = [&](std::size_t row, const char* column) { return std::clamp(to_int(levels.get(row, column)), -0x10000, 0x10000); };
    for (std::size_t row = 0; row < levels.size(); ++row) {
        const auto [width, height] = level_size(levels, row, difficulty);
        defs[to_int(levels.get(row, "Id"), -1)] = { std::clamp(width, 0, 0x1000), std::clamp(height, 0, 0x1000), offset(row, "OffsetX"), offset(row, "OffsetY"),
                                                    to_int(levels.get(row, "DrlgType")) == 3 };
    }
    return defs;
}

d2d::rules::Rng act_seed(std::uint32_t map_seed) {
    d2d::rules::Rng act{ map_seed };
    act.next();
    return act;
}

std::vector<Placed> act1_from_map_seed(const LevelDefs& defs, std::uint32_t map_seed) { return act1_layout(defs, act_seed(map_seed)); }

bool edge_shared(const Placed& first, const Placed& second) {
    const int dx = second.x < first.x ? first.x - second.width - second.x : second.x - first.width - first.x;
    const int dy = second.y < first.y ? first.y - second.height - second.y : second.y - first.height - first.y;
    return (dx == 0 && dy < 0) || (dy == 0 && dx < 0);
}

// The level's Vis / Warp as FUN_0066c040 gives them once the act is made (the
// chain links and act 3's and 5's edge shares added); `neighbours_pass`:
// FUN_00677680's read, before the Frigid Highlands' link to the Foothills.
std::pair<std::array<int, 8>, std::array<int, 8>> level_vis(const d2d::txt::Table& levels, const std::vector<Placed>& layout, int id, bool neighbours_pass) {
    auto placed = [&](int level_id) -> const Placed* {
        for (const auto& placement : layout) if (placement.level == level_id) return &placement;
        return nullptr;
    };
    std::array<int, 8> vis{}, warp{};
    warp.fill(-1);
    const auto row = level_row(levels, id);
    if (!row) return { vis, warp };
    for (int i = 0; i < 8; ++i) {                    // FUN_00642860: LevelDefs Vis (+0x48) and Warp (+0x68)
        vis[std::size_t(i)] = to_int(levels.get(*row, "Vis" + std::to_string(i)));
        warp[std::size_t(i)] = to_int(levels.get(*row, "Warp" + std::to_string(i)), -1);
    }
    auto add = [&](int other) {
        for (int i = 0; i < 8; ++i) if (vis[std::size_t(i)] == other) { warp[std::size_t(i)] = -1; return; }
        for (int i = 0; i < 8; ++i)
            if (vis[std::size_t(i)] == 0 && warp[std::size_t(i)] == -1) { vis[std::size_t(i)] = other; return; }
    };
    for (const auto* chain : { &kAct1Outdoors, &kAct1Highlands, &kAct2Outdoors, &kAct2Canyon, &kAct4Outdoors, &kAct4Chaos })   // act 5's add none
        for (const auto& record : *chain) {
            if (record.link < 0) continue;
            const int other = (*chain)[std::size_t(record.link)].level;
            if (record.level == id) add(other);
            else if (other == id) add(record.level);
        }
    // Act 3's (FUN_006775c0): each of 75..83 whose rect shares an edge with
    // this one's (FUN_0066b880, overlap -1), in id order.
    // Act 5's (FUN_00678a70): the same over 111..112, 110..111, 109..110 in turn.
    auto share_edges = [&](int first, int last) {
        if (const auto* self = placed(id); self && id >= first && id <= last)
            for (int other = first; other <= last; ++other)
                if (const auto* rect = placed(other); rect && other != id && edge_shared(*self, *rect)) add(other);
    };
    share_edges(level_ids::kKurastDocks, level_ids::kTravincal);
    // FUN_00677680 makes 111's and 112's neighbours right after the first
    // pass, so the Bloody Foothills is never the Frigid Highlands' neighbour
    // (its way through is FUN_0067dcf0's own opening); once the act is made
    // 111's list names 110 in slot 1 (FUN_0066c040, run on game.exe).
    share_edges(level_ids::kFrigidHighlands, level_ids::kArreatPlateau);
    if (!neighbours_pass || id != level_ids::kFrigidHighlands) share_edges(level_ids::kBloodyFoothills, level_ids::kFrigidHighlands);
    share_edges(level_ids::kHarrogath, level_ids::kBloodyFoothills);
    return { vis, warp };
}

// The generator's input for a placed outdoor level: its rect, the act's town,
// its LvlTypes / sub-theme columns and its walk-across neighbours as
// FUN_00677680 makes them (level_vis' neighbours pass).
OutdoorLevel outdoor_level(const d2d::txt::Table& levels, const std::vector<Placed>& layout, int id) {
    OutdoorLevel level;
    auto placed = [&](int level_id) -> const Placed* {
        for (const auto& placement : layout) if (placement.level == level_id) return &placement;
        return nullptr;
    };
    if (const auto* placement = placed(id)) level.rect = *placement;
    if (const auto* town = placed(level_ids::kActTowns[std::size_t(level_ids::act_of(id))])) level.town = *town;
    const auto row = level_row(levels, id);
    if (!row) return level;
    level.sub_type = to_int(levels.get(*row, "SubType"), -1);
    level.sub_theme = to_int(levels.get(*row, "SubTheme"), -1);
    level.sub_waypoint = to_int(levels.get(*row, "SubWaypoint"), -1);
    level.sub_shrine = to_int(levels.get(*row, "SubShrine"), -1);
    level.level_type = to_int(levels.get(*row, "LevelType"), 2);
    const auto [vis, warp] = level_vis(levels, layout, id, true);
    for (int i = 0; i < 8; ++i)
        if (vis[std::size_t(i)] && warp[std::size_t(i)] == -1)
            if (const auto* placement = placed(vis[std::size_t(i)])) {
                const auto other = level_row(levels, vis[std::size_t(i)]);
                level.neighbours.push_back({ *placement, i, other && to_int(levels.get(*other, "DrlgType")) == 2 });
            }
    return level;
}

OutdoorLevel act3_outdoor_level(const d2d::txt::Table& levels, const Act3Layout& layout, int id) {
    auto level = outdoor_level(levels, layout.levels, id);
    level.act_roll = layout.roll;
    if (id >= level_ids::kSpiderForest && id <= level_ids::kFlayerJungle) {
        const auto& cells = layout.jungle[std::size_t(id - level_ids::kSpiderForest)];
        level.jungle = cells.presets;
        level.jungle_specials = cells.specials;
    }
    return level;
}

}  // namespace d2d::drlg
