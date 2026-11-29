// SPDX-License-Identifier: GPL-3.0-or-later
// d2proxy's command line.
#pragma once

#include <optional>
#include <string>

namespace d2d::proxy {

// One field per option, same name, each at its default.
struct Options {
    std::string host;                     // --host, required
    int port = 4000;
    int listen_port = 4000;               // --listen
    std::string level_name = "info";      // --level
    std::string bind_address = "0.0.0.0"; // --bind
    std::string allow_list = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,127.0.0.0/8";   // --allow
    int idle_seconds = 600;               // --idle
    std::string game_exe;
    std::string log_dir;
    std::string log_path;                 // --log
};

// Reads argv into `options`. An exit code when d2proxy should stop there
// (--help, a bad or missing option: CLI11 has printed why), else nullopt.
[[nodiscard]] std::optional<int> parse_options(int argc, char** argv, Options& options);

}  // namespace d2d::proxy
