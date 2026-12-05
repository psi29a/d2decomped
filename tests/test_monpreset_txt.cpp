// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: drlg mpq
// MonPreset.txt as game.exe's -txt compiles it (load_unit_ids, the linker
// 0x659990) gives the shipped monpreset.bin's records, act by act: d2d reads
// the .txt, so a txt-only mod's MonPreset reaches the DS1 units. Needs the
// game data.
#include <mpq.hpp>
#include <outdoor_data.hpp>
#include <txt.hpp>
#include <units.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::drlg;

int main() try {
    const char* env = std::getenv("D2_MPQ_DIR");
    const fs::path dir = env ? fs::path(env) : fs::path(std::getenv("HOME") ? std::getenv("HOME") : "") / "Workspace/private/diablo2";
    if (!fs::exists(dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", dir.string().c_str()); return D2D_TEST_SKIPPED; }
    d2d::mpq::Stack mpqs;
    if (const char* patch = std::getenv("D2_PATCH_INSTALLER")) mpqs.push_installer(patch);
    for (const char* name : { "d2exp.mpq", "d2data.mpq" }) if (fs::exists(dir / name)) mpqs.push(dir / name);
    const auto table = [&](const char* name) {
        const auto bytes = mpqs.try_read(std::string(R"(data\global\excel\)") + name);
        return bytes ? d2d::txt::Table(*bytes) : d2d::txt::Table{};
    };
    const auto bin = mpqs.try_read(R"(data\global\excel\monpreset.bin)");
    if (!bin || table("MonPreset.txt").size() == 0) { std::printf("SKIP: no MonPreset (the 1.14d patch: D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    UnitIds ids;
    load_unit_ids(ids, table("MonPreset.txt"), table("MonStats.txt"), table("SuperUniques.txt"), table("MonPlace.txt"));
    assert(ids.monstats == 734 && ids.superuniques == 66);

    // monpreset.bin: a row count, then {act, kind, u16 id} (FUN_00659a10).
    const auto byte_at = [&](std::size_t offset) { return int(std::to_integer<unsigned>((*bin)[offset])); };
    assert(bin->size() >= 4);
    const int count = byte_at(0) | byte_at(1) << 8 | byte_at(2) << 16 | byte_at(3) << 24;
    assert(count > 0 && bin->size() == 4 + 4 * std::size_t(count));
    std::array<std::vector<std::pair<int, int>>, 5> shipped;
    for (int record = 0; record < count; ++record) {
        const auto offset = 4 + 4 * std::size_t(record);
        const int act = byte_at(offset) - 1;
        assert(act >= 0 && act < 5);
        shipped[std::size_t(act)].emplace_back(byte_at(offset + 1), byte_at(offset + 2) | byte_at(offset + 3) << 8);
    }
    std::size_t rows = 0;
    for (std::size_t act = 0; act < 5; ++act) {
        assert(ids.monpreset[act] == shipped[act]);
        rows += shipped[act].size();
    }
    std::printf("monpreset from the .txt: %zu records, as monpreset.bin\n", rows);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monpreset_txt: %s\n", error.what());
    return 1;
}
