// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// The headless runner (tests/runner) has no socket, no thread, no clock and no SDL: this greps its files for includes that
// would bring one in. The game library the runner links may use what it uses; the check covers the runner's own sources.
// The repo root comes from this file's own path (an in-tree build).
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>
#include <regex>
#include <string>

namespace fs = std::filesystem;

int main() try {
    const fs::path root = fs::path(__FILE__).parent_path().parent_path().parent_path();
    if (!fs::exists(root / "tests/runner")) { std::printf("SKIP: no source tree at %s\n", root.string().c_str()); return D2D_TEST_SKIPPED; }
    // chrono, ctime, time.h: a clock; thread, mutex, condition_variable, future, atomic, stop_token: a thread;
    // sys/socket, netinet, arpa, winsock, netdb: a socket; SDL and the devctl channel; the net component.
    const std::regex banned(R"(^\s*#\s*include\s*[<"]((chrono|ctime|time\.h|sys/time\.h|thread|mutex|shared_mutex|condition_variable|future|atomic|stop_token|semaphore|latch|barrier|pthread\.h|sys/socket\.h|netinet/[a-z.]+|arpa/[a-z.]+|netdb\.h|winsock2?\.h|ws2tcpip\.h|SDL[^>"]*|devctl[^>"]*|channel\.hpp|net/[^>"]*))[>"])");
    int hits = 0, files = 0;
    for (const auto& entry : fs::recursive_directory_iterator(root / "tests/runner")) {
        const auto ext = entry.path().extension();
        if (!entry.is_regular_file() || (ext != ".cpp" && ext != ".hpp")) continue;
        ++files;
        std::ifstream source(entry.path());
        std::string line;
        for (int number = 1; std::getline(source, line); ++number) {
            std::smatch match;
            if (std::regex_search(line, match, banned)) { std::fprintf(stderr, "%s:%d: %s\n", entry.path().string().c_str(), number, line.c_str()); ++hits; }
        }
    }
    if (files < 8) { std::fprintf(stderr, "only %d files found: the check looks at the wrong place\n", files); return 1; }
    if (hits) return 1;
    std::printf("runner includes: ok, %d files, no clock, thread, socket or SDL include\n", files);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_runner_includes: %s\n", error.what());
    return 1;
}
