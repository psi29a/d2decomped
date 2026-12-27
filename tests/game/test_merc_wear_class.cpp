// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A hired merc takes no other class's item (FUN_0062eaf0, FUN_0062c0b0): only
// the barbarian mercs (MonStats 560, 561) a barbarian's. Made-up rows
// (test_data.hpp): no game data.
// --cases FILE: the answers to tools/emu/merc_wear.py's case file, on the game's
// tables (D2_MPQ_DIR).
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <merc.hpp>
#include <rules.hpp>

#include "../case_input.hpp"

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>

namespace fs = std::filesystem;

namespace {

// d2d's answer to a case line `seq code class str dex level flags`.
std::string answer(const d2d::rules::Tables& tables, const std::string& line) {
    std::istringstream fields(line);
    int seq = 0, merc_class = 0, strength = 0, dexterity = 0, level = 0;
    d2d::d2s::Item item;
    if (!(fields >> seq >> item.code) || !d2d::test::read_in(fields, merc_class, 0, 1000) || !d2d::test::read_in(fields, strength, 0, 100000)
        || !d2d::test::read_in(fields, dexterity, 0, 100000) || !d2d::test::read_in(fields, level, 0, 100000) || !(fields >> item.flags))
        throw std::invalid_argument("a malformed case line: " + line);
    item.identified = (item.flags & 0x10u) != 0;
    item.ethereal = (item.flags & 0x400000u) != 0;
    item.max_durability = 10;
    item.durability = (item.flags & 0x100u) != 0 ? 0 : 10;   // broken: FUN_0055f850 leaves no durability
    const bool wear = d2d::rules::merc_slot(tables, item, merc_class, strength, dexterity, level) != 0;
    return std::to_string(seq) + " wear=" + std::to_string(int(wear));
}

// Answers merc_wear.py's case file; SKIPs without the game's tables.
int run_cases(const char* path) {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (D2_MPQ_DIR)\n"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = d2d::game::load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->item_tables);
    std::ifstream input(path);
    if (!input) throw std::runtime_error(std::string("can't read ") + path);
    std::string line;
    while (std::getline(input, line))
        if (line.find_first_not_of(" \t\r") != std::string::npos) std::printf("%s\n", answer(data->rules, line).c_str());
    return 0;
}

// A plain helm, bow, spear and shield, and a class's own of each: a druid's, amazon's, paladin's and barbarian's.
d2d::rules::Tables made_up_tables() {
    d2d::rules::Tables tables;
    for (const char* type : { "helm", "bow", "spea", "shie" }) tables.types[type] = {};
    tables.types["pelt"] = { .equiv = { "helm" }, .cls = "dru" };
    tables.types["phlm"] = { .equiv = { "helm" }, .cls = "bar" };
    tables.types["abow"] = { .equiv = { "bow" }, .cls = "ama" };
    tables.types["aspe"] = { .equiv = { "spea" }, .cls = "ama" };
    tables.types["ashd"] = { .equiv = { "shie" }, .cls = "pal" };
    for (const auto& [code, type, kind] : { std::tuple{ "cap", "helm", 1 }, std::tuple{ "dr1", "pelt", 1 }, std::tuple{ "ba1", "phlm", 1 },
                                            std::tuple{ "pa1", "ashd", 1 }, std::tuple{ "buc", "shie", 1 }, std::tuple{ "sbw", "bow", 2 },
                                            std::tuple{ "am1", "abow", 2 }, std::tuple{ "am3", "aspe", 2 }, std::tuple{ "spr", "spea", 2 } })
        tables.item_info[code] = { .type = type, .kind = kind };
    return tables;
}

}  // namespace

// One item of each kind against each merc, or with --cases the oracle's file.
int main(int argc, char** argv) try {
    if (argc > 2 && std::string_view(argv[1]) == "--cases") return run_cases(argv[2]);
    const auto tables = made_up_tables();
    const auto slot = [&](std::string_view code, int merc_class) {
        d2d::d2s::Item item;
        item.code = code;
        item.identified = true;
        return d2d::rules::merc_slot(tables, item, merc_class, 1000, 1000, 99);
    };
    constexpr int kRogue = 271, kGuard = 338, kWolf = 359, kBarb = 560, kBarbTwo = 561;
    for (const int merc_class : { kRogue, kGuard, kWolf, kBarb, kBarbTwo }) assert(slot("cap", merc_class) == d2d::d2s::body_location::kHead);
    // A druid's pelt (dr1) and an amazon's bow (am1) and spear (am3), a paladin's shield (pa1): no merc's.
    for (const int merc_class : { kRogue, kGuard, kWolf, kBarb, kBarbTwo }) assert(slot("dr1", merc_class) == 0);
    assert(slot("sbw", kRogue) != 0);
    assert(slot("am1", kRogue) == 0);
    assert(slot("spr", kGuard) != 0);
    assert(slot("am3", kGuard) == 0);
    assert(slot("buc", kWolf) != 0);
    assert(slot("pa1", kWolf) == 0);
    // A barbarian's helm (ba1): the barbarian mercs' only.
    for (const int merc_class : { kRogue, kGuard, kWolf }) assert(slot("ba1", merc_class) == 0);
    for (const int merc_class : { kBarb, kBarbTwo }) assert(slot("ba1", merc_class) == d2d::d2s::body_location::kHead);
    std::puts("OK: a merc takes no other class's item (FUN_0062eaf0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_merc_wear_class: %s\n", error.what());
    return 1;
}
