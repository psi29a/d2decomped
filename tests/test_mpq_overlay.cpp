// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: mpq
// A Stack's overlay (mpq::Stack::overlay): files served before every archive, a name matched as an
// archive's are (case, slashes), kept by reopen for another thread; what it doesn't name still comes from
// the archives. d2d serves each compiled table read back from its .bin as its .txt this way
// (gamedata_load.cpp serve_bin_tables). Runs without game files.
#include <mpq.hpp>

#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace fs = std::filesystem;

namespace {

std::vector<std::byte> bytes(std::string_view text) {
    std::vector<std::byte> out(text.size());
    for (std::size_t index = 0; index < text.size(); ++index) out[index] = std::byte(text[index]);
    return out;
}

}  // namespace

int main() try {
    const fs::path root = fs::temp_directory_path()
        / ("d2d_mpq_overlay_" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    fs::create_directories(root / "data" / "global" / "excel");
    std::ofstream(root / "data" / "global" / "excel" / "gems.txt", std::ios::binary) << "from the folder";
    std::ofstream(root / "data" / "global" / "excel" / "runes.txt", std::ios::binary) << "runes";

    d2d::mpq::Stack stack;
    stack.push_directory(root);
    assert(stack.try_read(R"(data\global\excel\gems.txt)") == bytes("from the folder"));
    stack.overlay({ { R"(data\global\excel\gems.txt)", bytes("served") }, { R"(data\global\excel\new.txt)", bytes("only here") } });
    assert(stack.try_read("DATA/GLOBAL/EXCEL/GEMS.TXT") == bytes("served"));
    assert(stack.contains(R"(data\global\excel\new.txt)") && stack.try_read(R"(data\global\excel\new.txt)") == bytes("only here"));
    assert(stack.try_read(R"(data\global\excel\runes.txt)") == bytes("runes"));   // not overlaid: the folder's
    const auto copy = stack.reopen();
    assert(copy.try_read(R"(data\global\excel\gems.txt)") == bytes("served"));
    fs::remove_all(root);
    std::puts("OK: an overlay's files come first, in another thread's stack too");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_mpq_overlay: %s\n", error.what());
    return 1;
}
