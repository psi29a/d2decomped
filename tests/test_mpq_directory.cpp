// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: mpq
// A folder of loose files read as an archive (mpq::Archive::directory), the
// layer game.exe's -direct puts above every MPQ (switches.md "-direct and
// -txt"). Names match whatever their case or slashes; another thread's
// Stack (reopen) keeps the layer. Runs without game files.
#include <mpq.hpp>

#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace fs = std::filesystem;

namespace {

std::string text(const std::vector<std::byte>& bytes) {
    return { reinterpret_cast<const char*>(bytes.data()), bytes.size() };
}

}  // namespace

int main() try {
    const fs::path root = fs::temp_directory_path()
        / ("d2d_mpq_directory_" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    fs::create_directories(root / "Data" / "Global" / "Excel");
    std::ofstream(root / "Data" / "Global" / "Excel" / "Gems.TXT", std::ios::binary) << "code\tletter\r\nr07\tBbb\r\n";
    std::ofstream(root / "empty.txt", std::ios::binary).flush();

    const auto archive = d2d::mpq::Archive::directory(root);
    assert(archive.is_directory());
    assert(archive.loose_files() == 2);
    assert(archive.contains(R"(data\global\excel\gems.txt)"));
    assert(archive.contains("DATA/GLOBAL/EXCEL/GEMS.TXT"));
    assert(!archive.contains(R"(data\global\excel\armor.txt)"));
    assert(!archive.contains(""));   // the folder's own marker isn't a file
    const auto gems = archive.try_read(R"(data\global\excel\gems.txt)");
    assert(gems && text(*gems) == "code\tletter\r\nr07\tBbb\r\n");
    const auto empty = archive.try_read("EMPTY.TXT");
    assert(empty && empty->empty());
    assert(!archive.try_read(R"(data\global\excel\armor.txt)"));
    assert(!archive.open(R"(data\global\excel\gems.txt)"));   // no StormLib handle to stream

    d2d::mpq::Stack stack;
    stack.push_directory(root);
    assert(stack.size() == 1);
    assert(stack.contains(R"(data\global\excel\gems.txt)"));
    const auto again = stack.reopen().try_read(R"(data\global\excel\gems.txt)");
    assert(again && *again == *gems);

    bool refused = false;
    try { static_cast<void>(d2d::mpq::Archive::directory(root / "missing")); }
    catch (const std::runtime_error&) { refused = true; }
    assert(refused);

    fs::remove_all(root);
    std::printf("mpq directory: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_mpq_directory: %s\n", error.what());
    return 1;
}
