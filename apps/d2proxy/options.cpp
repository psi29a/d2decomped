// SPDX-License-Identifier: GPL-3.0-or-later
// d2proxy's command line through CLI11, apart from main.cpp: Coverity's
// front end crashes on CLI11 (scan 10cc53438's build log: every file
// including it, SIGSEGV), so a file that includes it goes unanalyzed.
#include "options.hpp"

#include <CLI/CLI.hpp>

#include <optional>

namespace d2d::proxy {

std::optional<int> parse_options(int argc, char** argv, Options& options) {
    CLI::App app{ "d2proxy: a network debug proxy between a Diablo II client and a game.exe TCP/IP host" };
    app.add_option("--host", options.host, "The game.exe host to relay to (your own network only)")->required();
    app.add_option("--port", options.port, "Its port")->check(CLI::Range(1, 65535));
    app.add_option("--listen", options.listen_port, "Where the client connects")->check(CLI::Range(1, 65535));
    app.add_option("--level", options.level_name, "error, warning, info, debug or trace");
    app.add_option("--bind", options.bind_address, "The IPv4 address to listen on (0.0.0.0: every one)");
    app.add_option("--allow", options.allow_list, "Clients let in: addresses or ranges (a.b.c.d/bits), comma separated (default: private and loopback)");
    app.add_option("--idle", options.idle_seconds, "Drop a session after this many seconds without traffic")->check(CLI::Range(5, 86400));
    app.add_option("--game-exe", options.game_exe, "Your 1.14d game.exe, for its tables (else $D2_GAME_EXE)");
    auto* dir_option = app.add_option("--log-dir", options.log_dir, "Where the logs go: a net log a session and d2proxy.log (else here)");
    app.add_option("--log", options.log_path, "One net log file for every session, appended to")->excludes(dir_option);
    try {
        app.parse(argc, argv);
    } catch (const CLI::ParseError& error) {
        return app.exit(error);
    }
    return std::nullopt;
}

}  // namespace d2d::proxy
