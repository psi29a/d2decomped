// SPDX-License-Identifier: GPL-3.0-or-later
// d2d's command line: game.exe's one-dash switches and d2d's own options.
#pragma once

#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace d2d::client {

// One field per option, same name. main fills the defaults (d2d.cfg's,
// a random seed) before parse_options reads argv over them.
struct Options {
    std::uint32_t map_seed = 0;
    bool seed_given = false;              // --seed: a fixed map seed
    std::string devctl_path;
    std::string data_dir;
    int scale = 1;
    int view_width = 0;
    bool widescreen = false;
    bool touch_controls = false;
    bool touch_given = false;             // --touch-controls on the command line: d2d.cfg's 0 doesn't undo it
    bool headless = false;
    bool send_crash_reports = false;
    bool enable_crash_test = false;
    std::string start_screen;             // "title" | "credits" | "charcreate" | "ingame" | ...
    int start_class = -1;
    std::string start_name;
    bool start_hardcore = false;
    bool start_classic = false;
    bool no_save = false;
    bool perspective = false;             // --perspective (game.exe's -per)
    bool direct = false;                  // --direct (game.exe's -direct): loose files before the MPQs
    bool txt = false;                     // --txt (game.exe's -txt): the excel tables from their .txt, not their .bin
    std::string renderer;                 // --renderer: over d2d.cfg's `renderer` (gpu_screen.hpp)
    std::string toggles;                  // --toggle name=on|off,... (deviations.md)
    bool no_video = false;
    int fps_cap = 0;
    std::string frame_clock = "wall";     // --frame-clock wall|stepping: where the frame time comes from (stepping: headless only)
    std::string log_level = "info";
    std::string join_host;
    std::string lan_connect;
    int lan_host_port = 0;
    std::string game_exe;
    int start_cam_x = -1;
    int start_cam_y = -1;
    std::vector<std::string> ignored;     // a warning per game.exe switch d2d accepted and didn't translate
};

// Reads argv into `options`. An exit code when d2d should stop there
// (--help, a bad option: CLI11 has printed why), else nullopt.
[[nodiscard]] std::optional<int> parse_options(int argc, char** argv, Options& options);

}  // namespace d2d::client
