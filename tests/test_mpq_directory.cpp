// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: mpq
// A folder of loose files read as an archive (mpq::Archive::directory), the
// layer game.exe's -direct puts above every MPQ (switches.md "-direct and
// -txt"). Names match whatever their case or slashes; another thread's
// Stack (reopen) keeps the layer; a loose file streams (mpq::File), as -direct
// plays a loose video or music file over the MPQ's. Runs without game files.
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
#include <utility>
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
    {
        // Streamed: its size, a read, a seek back, past the end. Closed before
        // remove_all: Windows won't delete an open file.
        auto stream = archive.open(R"(DATA/GLOBAL/EXCEL/GEMS.TXT)");
        assert(stream && stream->size() == gems->size());
        char head[4]{};
        assert(stream->read(head, 4) == 4 && std::string_view(head, 4) == "code");
        assert(stream->seek(5) == 5 && stream->read(head, 4) == 4 && std::string_view(head, 4) == "lett");
        assert(stream->seek(1000) == gems->size() && stream->read(head, 4) == 0);
        auto moved = std::move(*stream);
        assert(moved.seek(0) == 0 && moved.read(head, 1) == 1 && head[0] == 'c');
    }
    assert(!archive.open(R"(data\global\excel\armor.txt)"));
    // Listed, then gone: no stream and no throw, so a Stack goes on to the next archive.
    std::ofstream(root / "gone.txt", std::ios::binary) << "x";
    const auto listed = d2d::mpq::Archive::directory(root);
    fs::remove(root / "gone.txt");
    assert(listed.contains("gone.txt") && !listed.open("gone.txt"));

    d2d::mpq::Stack stack;
    stack.push_directory(root);
    assert(stack.size() == 1);
    assert(stack.contains(R"(data\global\excel\gems.txt)"));
    const auto again = stack.reopen().try_read(R"(data\global\excel\gems.txt)");
    assert(again && *again == *gems);
    assert(stack.open(R"(data\global\excel\gems.txt)"));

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
