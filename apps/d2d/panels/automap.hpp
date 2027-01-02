// SPDX-License-Identifier: GPL-3.0-or-later
// The automap: its cells and options, what goes on it, its draw and its .ma file. Apart from panels.hpp so
// that its tests build without SDL or OpenAL.
#pragma once

#include "render/canvas.hpp"
#include "scene.hpp"

#include <automap_cells.hpp>
#include <automap_fade.hpp>

#include <array>
#include <cstdint>
#include <filesystem>
#include <span>
#include <string>
#include <vector>

namespace d2d::client {

// The automap (UI\automap.cpp). Each revealed tile adds one cell
// (FUN_00457cf0): its cel from AutoMap.txt (FUN_0061fff0) at the tile's
// world pixel position ((x - y) * 80, (x + y) * 40) / 10, lower walls
// (orientation > 15) 24 further down. Drawn (FUN_00459700/FUN_00459440)
// at cell - scroll, scroll = player's world pixels / 10 - screen / 2 +
// (40, 15), with DC6's bottom-left anchoring.
// What comes in, when, and its cel: automap_reveal.hpp.
// The towns of acts 2, 4 and 5 add their miniature (list 3, in the
// layer's cel_file; automap_town).
// One automap per Levels.txt Layer: the town and the act 1 wilderness
// share layer 0, so the map shows them together; cells sit in act
// coordinates.
// A cell goes in its list's tree (FUN_00457b00; rules/automap_cells.hpp)
// unless the one it meets at its (x, y) has its cel group (0x711258 ->
// 0x7a3150), or it has none.
// Saved next to the character (d2s_automap.hpp): load_automap reads the
// layer's cells in, save_automap appends the ones added since.
struct Automap {
    struct Cell { int cel, x, y; int list = 0; bool saved = false; };   // list: 0 floors, 1 walls, 2 units, 3 miniatures
    std::vector<Cell> cells;
    std::array<d2d::rules::AutomapTree, 4> trees;                  // each list's cell tree (FUN_00457b00), which admits a cell
    int cel_file = 0;                                              // list 3's: 0 none, 1..3 a town's miniature (layer +4)
    bool open = false;
    bool add(const Cell& cell);
    // The options (Options -> Automap and the key config's functions;
    // automap.md "Options"): size 0 full / 1 mini (0x7a5150, div 10 / 20),
    // fade 0 no / 1 centre / 2 everything / 3 auto (0x7a51a8), party
    // marks and names (0x7113e4 / 0x7113e8), the mini map on the left
    // ("AutoMap Left", 0x7a51e0).
    int mini = 0, fade = 0;
    static inline d2d::rules::AutomapFade fade_option{};   // held for the whole run, as game.exe's globals are
    bool center = true, party = true, names = true, left = false;
    // Set each frame by the game: the side a panel is open on (0x7a5210:
    // 1 right, 2 left, 0 none or both), in town, portraits shown, the
    // units' marks (FUN_00459bc0's colour as (R, G, B), a name over it in
    // name_rgb) and the top right's lines (FUN_0045ad60). `covered`: both
    // sides or a store / stash / cube (0x7a5210 3), when it isn't drawn.
    int panel_side = 0;
    int act = 0;                  // the player's act, 0..4 (their unit's +0x18), which Auto fades by
    bool portraits = false, covered = false;
    struct Mark { float x = 0, y = 0; std::array<int, 3> rgb{}; std::string name; std::array<std::uint8_t, 3> name_rgb{}; };
    std::vector<Mark> marks;
    bool self_shown = true;       // your own mark: none while dying or dead (rules::automap_player_mark)
    std::vector<std::string> lines;
    int first_line = 0x18;        // the first one's baseline: lower, under a thumb's buttons
};

// Interchangeable cels (0x711258, cel then group): rules/automap_cells.hpp.
inline constexpr const auto& kCelGroups = d2d::rules::kAutomapCelGroups;
// The player mark's outline (0x6d6638), half-scale steps.
inline constexpr int kMark[13][2] = { {0,-1},{2,-2},{4,-1},{2,0},{4,1},{2,2},{0,1},{-2,2},{-4,1},{-2,0},{-4,-1},{-2,-2},{0,-1} };

// FUN_0061fff0: the first AutoMap.txt record of the level's type and the
// tile's orientation whose main index (0xff any) and sub range (0xff any)
// take it, and one of its cels (up to the first -1) by `seed`; -1 none
// (the seed not stepped).
int automap_cel(const Scene& scene, const Level& level, int orientation, int main, int sub, d2d::rules::Rng& seed);

// The objects the view draws with an Objects.txt AutoMap cel, and the
// level's monsters with a MonStats2 automapCel, into list 2 (FUN_00458dc0
// -> FUN_00457e80), the player at (player_x, player_y) cells.
void automap_icons(const GameData& game_data, const Level& level, Automap& automap, float player_x, float player_y,
                   const std::vector<UnitState>& states, std::span<const d2d::game::Monster> monsters = {}, const d2d::game::Spawning* spawning = nullptr);

void draw_automap(const Canvas& framebuffer, const Scene& scene, const Automap& automap, float player_x, float player_y);

// A game's seeds in the .ma file: its map's picks the file, its objects' (game +0x80) says whose list 2 is.
struct AutomapSeeds { std::uint32_t map = 0, object = 0; };
AutomapSeeds automap_seeds(const GameData& game_data);

// The layer's saved cells into `automap` (FUN_00458750), and its new ones
// out (FUN_004584c0); `dir` "" saves nothing.
// `cel_counts`: MaxiMap's, then the miniatures' (read_automap's cut); -1 unchecked.
void load_automap(Automap& automap, const std::filesystem::path& dir, const std::string& name, const AutomapSeeds& seeds, int layer,
                  const std::array<int, 4>& cel_counts);
// The cel counts load_automap checks, from the scene's cel files.
std::array<int, 4> automap_cel_counts(const Scene& scene);
// The town on `layer`, once built (game.exe: as its level comes up), adds
// its miniature: rules::automap_miniature's cells in list 3, and the
// layer's cel file (FUN_004591a0).
void automap_town(Automap& automap, const GameData& game_data, int layer);
void save_automap(Automap& automap, const std::filesystem::path& dir, const std::string& name, const AutomapSeeds& seeds, int layer);

}  // namespace d2d::client
