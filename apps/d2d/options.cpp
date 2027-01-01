// SPDX-License-Identifier: GPL-3.0-or-later
// d2d's command line through CLI11. This is the one d2d file that includes
// it: Coverity's front end crashes on CLI11 (scan 10cc53438's build log:
// every file including it, SIGSEGV), so whatever else includes it goes
// unanalyzed. Keep the rest of startup in main.cpp.
#include "options.hpp"

#include "common.hpp"

#include <switches.hpp>

#include <CLI/CLI.hpp>

#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

// d2d's command line into `options` (CLI11): nullopt to go on, else the exit code (--help, a bad switch).
std::optional<int> parse_options(int argc, char** argv, Options& options) {
    CLI::App app{"d2d — Diablo II re-implementation"};
    app.add_option("--seed", options.map_seed, "Map seed (act 1 layout and the Blood Moor)");
    app.add_option("--devctl", options.devctl_path,
                   "Unix-socket dev-control channel path");
    app.add_option("--scale", options.scale, "Window scale (game renders at 800x600; also `scale =` in d2d.cfg)")
        ->check(CLI::Range(1, 8));
    app.add_option("--view-width", options.view_width,
                   "Widescreen game view's width, 800.." + std::to_string(kMaxViewWidth) + " (else it follows the window's aspect; also `widescreen = 1` and `view_width =` in d2d.cfg)")
        ->check(CLI::Range(int(kScreenWidth), kMaxViewWidth));
    app.add_flag  ("--widescreen", options.widescreen,
                   "Widen the in-game view to the window's aspect (menus stay 800x600)");
    app.add_option("--data", options.data_dir,
                   "D2 MPQ directory (else $D2_MPQ_DIR, d2data.mpq beside d2d or in ./, d2d.cfg data =)");
    const auto* touch_flag = app.add_flag("--touch-controls", options.touch_controls, "Show the touch control prototype");
    app.add_flag  ("--headless", options.headless,
                   "Run without opening a window");
    app.add_flag  ("--send-crash-reports", options.send_crash_reports,
                   "Enable crash reporting (launcher opt-in)");
    app.add_flag  ("--enable-crash-test", options.enable_crash_test,
                   "Enable the devctl crash-test command (requires crash reporting)");
    app.add_option("--start-screen", options.start_screen,
                   "Jump directly to a screen at startup")
        ->check(CLI::IsMember({"title", "credits", "charselect", "charcreate", "ingame", "video", "othermultiplayer", "tcpip", "endgame", "trademark"}));
    app.add_option("--start-class", options.start_class,
                   "Preselect a class index (0..6)")
        ->check(CLI::Range(0, 6));
    app.add_option("--start-name", options.start_name,
                   "Preload character name; on charselect, pick that save");
    app.add_flag  ("--start-hardcore", options.start_hardcore,
                   "Preload the Hardcore checkbox");
    app.add_flag  ("--start-classic", options.start_classic,
                   "Preload a classic (not Expansion) character");
    app.add_flag  ("--no-save", options.no_save,
                   "Never write character saves (scripted tests)");
    app.add_flag  ("--perspective", options.perspective,
                  "The world leaned back under a camera, as game.exe's -per; needs a GPU renderer");
    app.add_flag  ("--direct", options.direct,
                   "Read loose files under the game folder (data\\global\\excel\\...) before the MPQs, as game.exe's -direct, music and video too");
    app.add_flag  ("--txt", options.txt,
                   "Read the excel tables from their .txt, as game.exe's -txt; else from their .bin, as game.exe does");
    // d2d's own changes to game.exe (deviations.md), most on by default:
    // --toggle trans_roof=off,... Names in extras::kExtras.
    app.add_option("--toggle", options.toggles, "Turn d2d's deviations on/off: name=on|off[,...] (trans_roof, autoloot, autoparty, pad_controls, click_keys, ladder_runewords, wasd_move (off by default: W A S D walk and fire none of their keys' functions), coloured_light (off by default: lights in their own colours), coop_lobby, hit_flash (off by default: a struck monster flashes in its life's colour), item_glow, light_grid, lit_waypoints (off by default: waypoints you have look lit in a new game and open at the first click), look_3d (off by default: the 3D drivers' look: coloured_light, hit_flash, smooth_floors, Perspective and Glide's contrast), smooth_floors (off by default: floors blended between their pixels), splash_centre, unit_slide, hwcursor, direct_casts, dismiss_effects, touch_classic_hud); scalemode=pixelart|nearest|linear");
    app.add_option("--renderer", options.renderer, "What paints the game: software (the CPU, default), vulkan, direct3d12 or metal (also `renderer =` in d2d.cfg)")
        ->check(CLI::IsMember({"software", "vulkan", "direct3d12", "metal"}));
    app.add_flag  ("--list-renderers", "Print the renderers this computer can use, one a line, and exit");
    app.add_flag  ("--no-video", options.no_video, "Skip the startup cinematics");
    app.add_option("--frame-clock", options.frame_clock,
                   "Where the frame time comes from: wall (default), or stepping, one 40 ms World tick a frame whatever the wall says (needs --headless)")
        ->check(CLI::IsMember({"wall", "stepping"}));
    app.add_option("--fps-cap", options.fps_cap, "Frames a second at most, 0 = the display's refresh (also `fps_cap =` in d2d.cfg)")
        ->check(CLI::Range(0, 1000));
    app.add_option("--log-level", options.log_level, "error, warning, info, debug or trace");
    app.add_option("--join", options.join_host, "Join a game.exe TCP/IP game at this address (your own network only)");
    app.add_option("--connect", options.lan_connect, "Join a d2d game hosted with --host at this address (your LAN)");
    app.add_option("--host", options.lan_host_port, "Host this game for d2d players on your LAN, on this port (6113 is the usual)")->check(CLI::Range(1, 65535));
    app.add_option("--game-exe", options.game_exe, "Your 1.14d game.exe, for --join (else $D2_GAME_EXE, game.exe or bin/game.exe beside the MPQs)");
    app.add_option("--start-cam-x", options.start_cam_x,
                   "InGame camera x (grid cell)");
    app.add_option("--start-cam-y", options.start_cam_y,
                   "InGame camera y (grid cell)");
    // game.exe's one-dash switches, before CLI11. Two-dash options pass through.
    const std::vector<std::string_view> arguments(argv, argv + argc);
    d2d::switches::Translated switched = d2d::switches::translate(arguments, d2d::switches::values_taken_by(app));
    std::vector<char*> switched_argv;
    switched_argv.reserve(switched.argv.size());
    for (std::string& argument : switched.argv) switched_argv.push_back(argument.data());
    try {
        app.parse(static_cast<int>(switched_argv.size()), switched_argv.data());
    } catch (const CLI::ParseError& error) {
        return app.exit(error);
    }
    options.seed_given = app.count("--seed") > 0;
    options.touch_given = touch_flag->count() > 0;
    options.ignored = std::move(switched.ignored);
    return std::nullopt;
}

}  // namespace d2d::client
