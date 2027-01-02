// SPDX-License-Identifier: GPL-3.0-or-later
// The automap (panels/automap.hpp): FUN_00457e80's icons, the draw (FUN_00459700 / FUN_00459440 /
// FUN_0045a860) and the .ma file (FUN_00458750 / FUN_004584c0).
#include "panels/automap.hpp"

#include "render/canvas.hpp"
#include "render/draw_list.hpp"
#include "scene.hpp"
#include "screen.hpp"

#include <automap_cells.hpp>
#include <automap_miniature.hpp>
#include <automap_scroll.hpp>
#include <d2s_automap.hpp>
#include <dc6.hpp>
#include <drlg.hpp>
#include <font.hpp>
#include <level.hpp>
#include <level_builder.hpp>
#include <level_ids.hpp>
#include <object_ids.hpp>
#include <palette.hpp>
#include <rules.hpp>
#include <spawning.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::client {

// The level type is the LevelDefs row's +0x34 (FUN_00642750), as FUN_00457cf0 reads it.
int automap_cel(const Scene& scene, const Level& level, int orientation, int main, int sub, d2d::rules::Rng& seed) {
    const auto key = [](const Scene::AutomapRule& rule) { return std::pair(rule.level_type, rule.orientation); };
    for (const auto& rule : std::ranges::equal_range(scene.automap_rules, std::pair(level.type, orientation), {}, key)) {
        if (rule.main >= 0 && rule.main != main) continue;
        if (rule.sub0 >= 0 && (sub < rule.sub0 || sub > rule.sub1)) continue;
        return rule.cels[std::size_t(seed(int(rule.cels.size())))];   // FUN_0045c3e0 on the automap's seed
    }
    return -1;
}

// FUN_00457b00 on the cell's list: false when the tree drops it (same (x, y), no group or the group of the cell it meets).
// `cells` stays in the trees' order, (y, x, cel), which FUN_00459440 draws them in.
bool Automap::add(const Cell& cell) {
    if (cell.list < 0 || cell.list > 3) return false;
    if (!trees[std::size_t(cell.list)].insert(cell.cel, cell.x, cell.y, d2d::rules::automap_cel_group(cell.cel))) return false;
    cells.insert(std::ranges::upper_bound(cells, std::tuple{ cell.y, cell.x, cell.cel }, {},
                                          [](const Cell& other) { return std::tuple{ other.y, other.x, other.cel }; }),
                 cell);
    return true;
}

// Each cel file's frame count, MaxiMap's then the miniatures', for read_automap's cut.
std::array<int, 4> automap_cel_counts(const Scene& scene) {
    // A file not there: unchecked (else every record of its cells cut).
    const auto count = [](const d2d::dc6::Sprite& cels) { return cels.frames_per_direction() > 0 ? int(cels.frames_per_direction()) : -1; };
    return { count(scene.automap_cels), count(scene.automap_miniatures[1]), count(scene.automap_miniatures[2]), count(scene.automap_miniatures[3]) };
}

AutomapSeeds automap_seeds(const GameData& game_data) { return { game_data.map_seed, game::object_seed(game_data).low }; }

void load_automap(Automap& automap, const std::filesystem::path& dir, const std::string& name, const AutomapSeeds& seeds, int layer,
                  const std::array<int, 4>& cel_counts) {
    if (dir.empty() || name.empty()) return;
    const auto file = d2d::d2s::automap_file(dir, name, seeds.map);
    if (file.empty()) return;
    const auto loaded = d2d::d2s::read_automap(file, layer, seeds.object, cel_counts);
    if (loaded.cel_file != 0 && loaded.cel_file < 4) automap.cel_file = int(loaded.cel_file);
    for (std::size_t list = 0; list < loaded.lists.size(); ++list)
        for (const auto& cell : loaded.lists[list]) automap.add({ cell.cel, cell.x, cell.y, int(list), true });
}

// A built town on `layer` adds its miniature to list 3 (FUN_004591a0).
void automap_town(Automap& automap, const GameData& game_data, int layer) {
    for (const int town_id : { d2d::rules::level_ids::kLutGholein, d2d::rules::level_ids::kPandemoniumFortress, d2d::rules::level_ids::kHarrogath }) {
        const auto built = game_data.levels.find(town_id);
        if (built == game_data.levels.end() || !built->second || built->second->layer != layer) continue;
        const auto& layout = game_data.layouts.layout_of(town_id);
        const auto placed = std::ranges::find(layout, town_id, &d2d::drlg::Placed::level);
        if (placed == layout.end()) continue;
        // FUN_00668100: the level's middle, x + w / 2, y + h / 2; its preset's file (Lut Gholein's by the Rocky Waste).
        const int preset_file = town_id == d2d::rules::level_ids::kLutGholein ? d2d::drlg::lut_gholein_file(game_data.layouts.act2_layout) : 0;
        automap.cel_file = d2d::rules::miniature_cel_file(town_id);
        const auto& town = *built->second;                       // where d2d draws it: its act tiles
        for (const auto& cell : d2d::rules::automap_miniature(town_id, preset_file, town.world_x + placed->width / 2, town.world_y + placed->height / 2))
            automap.add({ cell.cel, cell.x, cell.y, 3 });
    }
}

// FUN_004584c0: the cells not yet saved, appended to the .ma file beside the save.
void save_automap(Automap& automap, const std::filesystem::path& dir, const std::string& name, const AutomapSeeds& seeds, int layer) {
    if (dir.empty() || name.empty()) return;
    d2d::d2s::AutomapLayer fresh;
    fresh.object_seed = seeds.object;
    fresh.cel_file = std::uint32_t(automap.cel_file);
    for (const auto& cell : automap.cells)
        if (!cell.saved) fresh.lists[std::size_t(cell.list)].push_back({ std::int16_t(cell.cel), std::int16_t(cell.x), std::int16_t(cell.y) });
    if (std::all_of(fresh.lists.begin(), fresh.lists.end(), [](const auto& list) { return list.empty(); })) return;
    const auto file = d2d::d2s::automap_file(dir, name, seeds.map);
    if (file.empty() || !d2d::d2s::append_automap(file, layer, fresh)) return;
    for (auto& cell : automap.cells) cell.saved = true;
}

// FUN_00458dc0 over a room's units: an object the view draws (unit flag
// 0x10000000, FUN_004dc7b0) with an Objects.txt AutoMap cel adds it once
// (flag 0x20000000), at its world px / 10 + (1, -3) (FUN_00457e80): the
// bank (267) only in Acts 3 and 4, the sewer stairs (366) when ON, the
// waypoint 402 only in the Arcane Sanctuary. The view draws the units of
// the player's room and its near rooms whose box meets the view's, those
// in its unit grid (rules::room_in_view, rules::in_unit_grid). A monster
// (unit type 1) with a MonStats2 automapCel (+0x118) the same way, with no
// other condition: in 1.14d only barricadetower (1258).
void automap_icons(const GameData& game_data, const Level& level, Automap& automap, float player_x, float player_y,
                   const std::vector<UnitState>& states, std::span<const d2d::game::Monster> monsters, const d2d::game::Spawning* spawning) {
    const int screen_w = ui_width(), view_h = ui_height() - 40;   // the view (FUN_00476000)
    const float player_act_x = player_x + float(level.world_x), player_act_y = player_y + float(level.world_y);
    const int view_x = int(std::lround((player_act_x - player_act_y) * 80)) - screen_w / 2;   // FUN_0044c990
    const int view_y = int(std::lround((player_act_x + player_act_y) * 40)) - view_h / 2;
    auto rooms = game::missile_rooms(game_data, level, player_x, player_y, spawning);   // act subtiles: the player's room, then its near list
    if (rooms.empty()) return;
    rooms.erase(rooms.begin());
    std::erase_if(rooms, [&](const auto& room) {
        return !d2d::rules::room_in_view(view_x, view_y, screen_w, view_h, room[0] / 5, room[1] / 5, room[2] / 5, room[3] / 5);
    });
    const auto add_icon = [&](const Level& owner, int cel, float x, float y) {
        const float act_x = x + float(owner.world_x), act_y = y + float(owner.world_y);
        const int subtile_x = int(std::floor(act_x * 5)), subtile_y = int(std::floor(act_y * 5));
        if (std::ranges::none_of(rooms, [&](const auto& room) {
                return subtile_x >= room[0] && subtile_y >= room[1] && subtile_x < room[0] + room[2] && subtile_y < room[1] + room[3];
            })) return;
        const int pixel_x = int(std::lround((act_x - act_y) * 80)), pixel_y = int(std::lround((act_x + act_y) * 40));
        if (!d2d::rules::in_unit_grid(view_x, view_y, screen_w, view_h, pixel_x, pixel_y)) return;
        automap.add({ cel, pixel_x / 10 + 1, pixel_y / 10 - 3, 2 });
    };
    const auto add_icons = [&](const Level& owner, const std::vector<UnitState>& owner_states) {
        namespace ids = d2d::rules::object_ids;
        const int act = d2d::rules::level_ids::act_of(owner.id);
        for (std::size_t slot = 0; slot < owner.npcs.size(); ++slot) {
            const auto& npc = owner.npcs[slot];
            if (npc.root != "objects" || npc.automap <= 0) continue;
            const auto* state = slot < owner_states.size() ? &owner_states[slot] : nullptr;
            if (state && state->hidden) continue;
            const float x = state ? state->x : npc.x, y = state ? state->y : npc.y;
            const std::string_view mode = state && !state->mode.empty() ? state->mode : std::string_view(npc.mode);
            if (npc.object_id == ids::kBank && act != 2 && act != 3) continue;
            if (npc.object_id == ids::kSewerStairs && mode != "ON") continue;
            if (npc.object_id == ids::kSanctuaryWaypoint && owner.id != d2d::rules::level_ids::kArcaneSanctuary) continue;
            add_icon(owner, npc.automap, x, y);
        }
    };
    add_icons(level, states);
    for (const auto& monster : monsters)
        if (monster.npc.automap > 0 && !monster.gone) add_icon(level, monster.npc.automap, monster.unit.x, monster.unit.y);
    for (const auto& neighbour : level.nearby)   // a near room can be the next level's
        if (neighbour.level->layer == level.layer) add_icons(*neighbour.level, {});
}

// The automap (FUN_00459700 / FUN_00459440 / FUN_0045a860): its cels
// scrolled round the player, full screen or (mini) at half size in a
// third of the screen's corner, faded by the option, then the marks.
void draw_automap(const Canvas& framebuffer, const Scene& scene, const Automap& automap, float player_x, float player_y) {
    const bool mini = automap.mini == 1;
    const auto& cels = mini && scene.automap_cels_small.frames_per_direction() > 0 ? scene.automap_cels_small : scene.automap_cels;
    if (!automap.open || cels.frames_per_direction() == 0) return;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const int screen_w = ui_width(), screen_h = ui_height();
    const int divisor = mini ? 20 : 10;
    // A panel open on one side: the full map moves a quarter over, the mini
    // one goes to the other corner (FUN_00459700).
    const bool on_left = automap.panel_side == 1 ? true : automap.panel_side == 2 ? false : automap.left;
    const int shift = mini ? 0 : automap.panel_side == 1 ? -screen_w / 4 : automap.panel_side == 2 ? screen_w / 4 : 0;
    // The player's cell on their feet, full size (rules/automap_scroll.hpp).
    const auto [scroll_x, scroll_y] = d2d::rules::automap_scroll(int(std::lround((player_x - player_y) * 80)), int(std::lround((player_x + player_y) * 40)),
                                                                 screen_w, screen_h, mini, on_left, automap.portraits, automap.panel_side);
    // The cels' clip: the screen, or the mini map's box (FUN_00459440).
    const int clip_x0 = !mini ? 0 : on_left ? 0 : screen_w - 0x119;
    const int clip_y0 = !mini ? 0 : on_left ? (automap.portraits ? 0x60 : 0) - 0x15 : 0x39;
    const int clip_x1 = !mini ? screen_w - 1 : clip_x0 + 0x117, clip_y1 = !mini ? screen_h - 1 : clip_y0 + 0xe1;
    // Portraits off, the box pokes 0x15 above the screen; D2GFX clips its
    // draws to the screen, so only the pixel writes stop at row 0.
    const int draw_y0 = std::max(clip_y0, 0);
    // The fade (FUN_004576c0's mode; the session has put the mini map's Centre
    // away, rules::AutomapFade): draw modes 0 / 1 / 2 (a quarter, half, three
    // quarters seen), 5 whole.
    const int fade = automap.fade;
    const auto mode_of = [&](int x, int y) {
        if (fade == 2) return 1;
        if (fade == 3) return automap.act == 0 || automap.act == 2 ? (mini ? 1 : 2) : 5;   // acts 1 and 3 (FUN_004576c0's mode 3)
        if (fade != 1 || mini) return 5;
        const int centre_x = screen_w / 2 + shift, centre_y = (screen_h - 40) / 2;   // 0x7a5220 / 2, 0x7a521c / 2
        if (x < centre_x - 0x8c || x > centre_x + 0x8c || y < centre_y - 0x96 || y > centre_y + 0x82) return 5;
        const int across = std::abs(centre_x - x), down = std::abs(centre_y - 10 - y);
        const int distance = (down < across ? down + across * 2 : across + down * 2) / 2;
        return distance >= 0x96 ? 5 : distance < 50 ? 0 : distance < 100 ? 1 : 2;
    };
    // List 3, a town's miniature, takes the layer's cel file (FUN_00459700's
    // fourth pass); the centre fade is MaxiMap's alone (FUN_00459440:
    // *param_2 == 0x7a5168), the other fades every file's.
    const int town_file = automap.cel_file > 0 && automap.cel_file < 4 ? automap.cel_file : 0;
    const auto& miniature = mini && scene.automap_miniatures_small[std::size_t(town_file)].frames_per_direction() > 0
                                ? scene.automap_miniatures_small[std::size_t(town_file)] : scene.automap_miniatures[std::size_t(town_file)];
    for (int list = 0; list < 4; ++list)                            // a pass a list, as FUN_00459700
    for (const auto& cell : automap.cells) {
        const auto& list_cels = list == 3 ? miniature : cels;
        if (cell.list != list || cell.cel < 0 || std::uint32_t(cell.cel) >= list_cels.frames_per_direction()) continue;
        const auto& frame = list_cels.frame(0, std::uint32_t(cell.cel));
        const int x = cell.x * 10 / divisor - scroll_x, bottom = cell.y * 10 / divisor - scroll_y;
        const int top = bottom - int(frame.height) + 1;
        if (!d2d::rules::automap_cel_shown(x, bottom, list == 3 ? town_file : 0, screen_w, screen_h, mini, on_left, automap.portraits)) continue;
        // The centre fade measures to the cel's fade point, MaxiMap's 8 right and 16 down of its anchor (FUN_00459440).
        const int mode = list == 3 && fade == 1 ? 5 : mode_of(x + 8, bottom + 0x10);
        constexpr d2d::palette::Blend kShares[]{ d2d::palette::Blend::kAlpha25, d2d::palette::Blend::kAlpha50, d2d::palette::Blend::kAlpha75 };   // the cel's share over what's there (PL2 alpha tables, pl2.md)
        Draw draw{ .pixels = frame.pixels.data(), .picture = frame.picture.number, .width = int(frame.width), .height = int(frame.height), .left = x, .top = top,
                   .bottom = clip_y1 + 1, .clip_left = clip_x0, .clip_top = draw_y0, .clip_right = clip_x1 + 1, .palettes = &pal };
        if (mode < 3) { draw.mix = Mix::table; draw.blend = kShares[mode]; }
        framebuffer.add(draw);
    }
    // The marks (FUN_0045a860 -> FUN_0045a7f0): the 13-point shape at
    // 0x6d6638 doubled, at (unit px / div - scroll + 8, py / div - scroll
    // - 8), in the palette colour nearest FUN_004fb180(r, g, b) of each
    // mark's (ClientSession::automap_frame picks them as FUN_00459bc0 does). Names
    // in font6, centred, 10 above the mark (FUN_0045a760).
    const auto nearest = [&](int want_r, int want_g, int want_b) {
        const auto colour = pal[pal.nearest(want_r, want_g, want_b)];
        return std::array<std::uint8_t, 3>{ colour.r, colour.g, colour.b };
    };
    const auto mark = [&](float unit_x, float unit_y, const std::array<std::uint8_t, 3>& colour) {
        // The unit's client px over the divisor, toward zero (FUN_0045a860).
        int marker_x = int(std::lround((unit_x - unit_y) * 80)) / divisor - scroll_x + 8;
        int marker_y = int(std::lround((unit_x + unit_y) * 40)) / divisor - scroll_y - 8;
        if (!d2d::rules::automap_mark_shown(marker_x, marker_y, screen_w, screen_h, mini, on_left, automap.portraits)) return std::optional<std::pair<int, int>>{};
        // The mini map's shape goes 1 left and 5 down (FUN_0045a7f0); a name keeps the unmoved spot.
        const std::pair unmoved{ marker_x, marker_y };
        if (mini) { --marker_x; marker_y += 5; }
        Pen pen(framebuffer, { colour[0], colour[1], colour[2], 0xFF });
        for (int i = 0; i + 1 < 13; ++i) {                   // Bresenham, like a D2GFX line
            int left = marker_x + kMark[i][0] * 2, top = marker_y + kMark[i][1] * 2;
            const int right = marker_x + kMark[i + 1][0] * 2, bottom = marker_y + kMark[i + 1][1] * 2;
            const int dx = std::abs(right - left), dy = -std::abs(bottom - top), step_x = left < right ? 1 : -1, step_y = top < bottom ? 1 : -1;
            for (int err = dx + dy;;) {
                pen.dot(left, top);
                if (left == right && top == bottom) break;
                const int doubled_error = 2 * err;
                if (doubled_error >= dy) { err += dy; left += step_x; }
                if (doubled_error <= dx) { err += dx; top += step_y; }
            }
        }
        return std::optional{ unmoved };
    };
    const auto& name_font = scene.font_tiny.line_height() > 0 ? scene.font_tiny : scene.font;
    for (const auto& other : automap.marks) {
        const auto spot = mark(other.x, other.y, nearest(other.rgb[0], other.rgb[1], other.rgb[2]));
        if (!spot || other.name.empty()) continue;
        const auto [mark_x, mark_y] = *spot;
        name_font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, mark_x - name_font.measure(other.name) / 2, mark_y - 10 - name_font.line_height() + 1,
                              other.name, other.name_rgb[0], other.name_rgb[1], other.name_rgb[2]);
    }
    if (automap.self_shown) mark(player_x, player_y, nearest(0, 0, 0xff));   // you: blue
    // The top right's lines (FUN_0045ad60): font16 in gold, right-aligned
    // 16 in from the edge, baselines from 0x18 every 0x10.
    int baseline = automap.first_line;   // 0x18: 0x459ff0
    for (const auto& line : automap.lines) {
        scene.font.draw_tinted(framebuffer, std::uint32_t(ui_width()), std::uint32_t(ui_height()), pal, screen_w - scene.font.measure(line) - 0x10, baseline - scene.font.line_height() + 1,
                               line, 199, 179, 119);
        baseline += 0x10;
    }
}

}  // namespace d2d::client
