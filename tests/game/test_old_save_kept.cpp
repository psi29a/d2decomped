// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Nothing writes over a save from before 1.10 (CharacterStore, unsupported_save_header): neither a character by that
// name nor a whole save from a host. Made-up bytes and empty tables.

#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <iterator>
#include <vector>

namespace fs = std::filesystem;

int main() try {
    const auto dir = fs::temp_directory_path() / "d2d_test_old_save_kept";
    fs::remove_all(dir);
    fs::create_directories(dir);
    const d2d::d2s::ItemTables tables;
    const d2d::game::CharacterStore store{ dir, &tables };
    for (const std::uint32_t version : { 71u, 92u }) {
        std::vector<char> old_save(0x200);
        std::memcpy(old_save.data(), &d2d::d2s::kMagic, 4);
        std::memcpy(old_save.data() + 4, &version, 4);
        std::memcpy(old_save.data() + (version < d2d::d2s::kOldLayoutEnd ? 0x08 : 0x14), "Old", 4);
        const auto file = store.path("Old");
        std::ofstream(file, std::ios::binary).write(old_save.data(), std::streamsize(old_save.size()));
        d2d::d2s::Header header;
        header.name = "Old";
        const auto refused = store.save(header, {}, {});
        assert(refused == d2d::d2s::kTooOldReason);
        std::ifstream stream(file, std::ios::binary);
        const std::vector<char> after{ std::istreambuf_iterator<char>(stream), {} };
        assert(after == old_save);
    }
    fs::remove_all(dir);
    std::puts("OK: an old save is never written over");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_old_save_kept: %s\n", error.what());
    return 1;
}
