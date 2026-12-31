// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// d2d's item gates against game.exe's own answers for every item
// (tools/emu/item_gates.py --emit): item types (FUN_00629a90), most sockets
// (FUN_0062bc20), sockets set (FUN_0062bcb0), Larzuk (FUN_0062c770), Anya
// (FUN_0062c6a0), belt columns (FUN_00628a40) and throwables (FUN_0062ba80). Needs the MPQs (D2_MPQ_DIR;
// the 1.14d ones with D2_PATCH_INSTALLER).

#include "item_gates_cases.inc"

#include <cube.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_gen.hpp>
#include <rules.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

int failures = 0;

// Counts a difference from game.exe, printing the first few.
void expect(bool same, const std::string& what) {
    if (same) return;
    if (++failures <= 40) std::printf("differs: %s\n", what.c_str());
}

// The words of a space-separated list.
std::vector<std::string> words(const char* list) {
    std::istringstream stream(list);
    std::vector<std::string> out;
    for (std::string word; stream >> word;) out.push_back(std::move(word));
    return out;
}

// The numbers of a list separated by `split`.
std::vector<int> numbers(const std::string& list, char split) {
    std::istringstream stream(list);
    std::vector<int> out;
    for (std::string word; std::getline(stream, word, split);) out.push_back(std::stoi(word));
    return out;
}

// A case's item with flag word `flags`, its named flags set from it.
d2d::d2s::Item made(const char* code, std::uint32_t flags, int quality = 2, int ilvl = 50) {
    d2d::d2s::Item item{ .code = code };
    item.quality = quality;
    item.ilvl = ilvl;
    item.flags = flags;
    item.identified = (flags & 0x10) != 0;
    item.socketed = (flags & 0x800) != 0;
    item.ethereal = (flags & 0x400000) != 0;
    item.personalized = (flags & 0x1000000) != 0;
    item.runeword = (flags & 0x4000000) != 0;
    return item;
}

// FUN_00629a90 and FUN_0062bc20: a row's types and most sockets per item level.
void check_types_and_sockets(const d2d::rules::Tables& tables, const GateRow& row) {
    const std::string code = row.code;
    const auto listed = words(row.types);
    for (const auto& type : words(kTypeCodes))
        expect(d2d::rules::item_of_type(tables, code, type) == (std::ranges::find(listed, type) != listed.end()), code + " of type " + type);
    static constexpr std::array kLevels{ 1, 25, 26, 40, 41, 99 };
    const auto most = numbers(row.most, ',');
    for (std::size_t i = 0; i < kLevels.size(); ++i) {
        const auto item = made(row.code, 0x10, 2, kLevels[i]);
        const std::string where = code + " ilvl " + std::to_string(kLevels[i]);
        expect(d2d::rules::most_sockets(tables, item) == most.at(i), where + " Larzuk's most sockets " + std::to_string(d2d::rules::most_sockets(tables, item)) + " vs " + std::to_string(most.at(i)));
        expect(d2d::rules::max_sockets(tables, item) == most.at(i), where + " the cube's most sockets");
    }
}

// FUN_0062c770, FUN_0062c6a0: the flag scenarios of item_gates.py.
void check_services(const d2d::rules::Tables& tables, const GateRow& row) {
    struct Scenario { std::uint32_t flags; bool holds, numsockets; };
    static constexpr std::array kLarzuk{ Scenario{ 0, false, false }, Scenario{ 0x1000, false, false }, Scenario{ 0x100, false, false },
                                         Scenario{ 0x800, false, false }, Scenario{ 0, true, false }, Scenario{ 0, false, true },
                                         Scenario{ 0x4400010, false, false } };
    static constexpr std::array kAnya{ Scenario{ 0, false, false }, Scenario{ 0x1000, false, false }, Scenario{ 0x100, false, false },
                                       Scenario{ 0x1000000, false, false }, Scenario{ 0x4400810, true, true } };
    auto item_for = [&](const Scenario& scenario) {
        auto item = made(row.code, scenario.flags);
        item.simple = row.compact != 0;
        if (scenario.holds) item.socketed_items.push_back(d2d::d2s::Item{ .code = "r01" });
        if (scenario.numsockets) item.props.push_back({ 194, 0, 1 });
        return item;
    };
    for (std::size_t i = 0; i < kLarzuk.size(); ++i)
        expect(d2d::rules::socketable(tables, item_for(kLarzuk[i])) == ((row.larzuk >> i & 1) != 0),
               std::string(row.code) + " Larzuk scenario " + std::to_string(i));
    for (std::size_t i = 0; i < kAnya.size(); ++i)
        expect(d2d::rules::nameable(tables, item_for(kAnya[i])) == ((row.anya >> i & 1) != 0),
               std::string(row.code) + " Anya scenario " + std::to_string(i));
}

// FUN_0062bcb0: what Larzuk's sockets come to is what it sets for the asked
// count: the most for normal and superior, 1 for set .. tempered, 1 or 2 for magic.
void check_clamp(const d2d::rules::Tables& tables, const GateRow& row) {
    static constexpr std::array kAsked{ 0, 1, 2, 3, 4, 5, 6, 9 };
    std::istringstream groups(row.clamp);
    for (int quality = 2; quality <= 9; ++quality) {
        std::string group;
        std::getline(groups, group, ',');
        std::vector<int> set;
        std::istringstream stream(group);
        for (int value = 0; stream >> value;) set.push_back(value);
        auto item = made(row.code, 0x10, quality, 99);
        item.uid = 0x1234567;
        if (!d2d::rules::socketable(tables, item)) continue;
        auto for_asked = [&](int asked) {
            const auto found = std::ranges::find(kAsked, asked);
            return found == kAsked.end() ? -2 : set.at(std::size_t(found - kAsked.begin()));
        };
        const int sockets = d2d::rules::socket_item(tables, item).sockets;
        const std::string what = std::string(row.code) + " Larzuk quality " + std::to_string(quality) + " sockets " + std::to_string(sockets);
        if (quality == 4) expect(sockets == for_asked(1) || sockets == for_asked(2), what);
        else expect(sockets == for_asked(quality < 4 ? d2d::rules::most_sockets(tables, item) : 1), what);
    }
}

// FUN_00628a40 through d2d's belt: `incoming` lands on top of `bottom`'s
// column (box 4) only when the two share it.
void check_belt(const d2d::rules::Tables& tables) {
    const auto beltable = words(kBeltable);
    const auto pairs = words(kSameColumn);
    const std::set<std::string> shared(pairs.begin(), pairs.end());
    for (const auto& row : kGates) {
        const bool listed = std::ranges::find(beltable, row.code) != beltable.end();
        expect(d2d::rules::beltable(tables, made(row.code, 0x10)) == listed, std::string(row.code) + " beltable");
    }
    for (const auto& bottom : beltable)
        for (const auto& incoming : beltable) {
            auto below = made(bottom.c_str(), 0x10);
            below.location = d2d::d2s::item_location::kBelt;
            below.column = 0;
            const bool same = d2d::rules::belt_box(tables, { below }, made(incoming.c_str(), 0x10), 16) == 4;
            expect(same == shared.contains(bottom + ">" + incoming), "belt column " + bottom + " under " + incoming);
        }
}

}

// Replays the cases against d2d; skips without the 1.14d MPQs.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    const auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto& tables = data->rules;
    for (const auto& row : kGates) {
        check_types_and_sockets(tables, row);
        check_services(tables, row);
        check_clamp(tables, row);
        expect(throwable(*data, row.code) == (row.throwable != 0), std::string(row.code) + " throwable");   // FUN_0062ba80
    }
    check_belt(tables);
    std::printf("%zu items, %d differences\n", std::size(kGates), failures);
    return failures == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::printf("error: %s\n", error.what());
    return 1;
}
