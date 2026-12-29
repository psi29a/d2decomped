// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Ladder-flagged rows in a single player game, with the game's 1.14d MPQs:
// game.exe refuses a ladder Cube recipe or ladder unique only when both its
// game type and ladder fields are 0 (a closed realm game); d2d's games are
// single player, so both are taken: the rune upgrades from Dol up and the
// exceptional to elite unique upgrades through World::transmute, and the
// ladder uniques in the unique pick. The Runes.txt ladder runewords are a
// different check (ladder field alone): made in d2d unless
// d2d.cfg's ladder_runewords is 0 (deviations.md improvement 38).

#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_gen.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <initializer_list>
#include <memory>
#include <set>
#include <string>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;
namespace loc = d2d::d2s::item_location;
namespace panel = d2d::d2s::item_panel;

namespace {
std::uint32_t g_now = 100 * kTickMs;

d2d::d2s::Item stored(int id, const std::string& code, int item_panel, int col, int row) {
    d2d::d2s::Item item;
    item.code = code; item.id = id; item.identified = true; item.quality = 2; item.location = loc::kStored;
    item.panel = item_panel; item.column = col; item.row = row;
    return item;
}

std::vector<std::string> cube_codes(const World& world) {
    std::vector<std::string> out;
    for (const auto& item : world.actor->character.items)
        if (item.location == loc::kStored && item.panel == panel::kCube) out.push_back(item.code);
    std::ranges::sort(out);
    return out;
}
}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto& tables = data->rules;

    d2d::rules::Rng rng(7);
    const auto made = new_character(*data, 1 /* Sorceress */, "Laddy", false, true, rng);
    Character character;
    character.character_class = 1;
    character.name = "Laddy";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    const auto fresh = [&] {
        auto world = std::make_unique<World>(&*data, -1, -1);
        world->enter(character);
        world->actor->character.expansion = true;
        world->actor->character.items.clear();
        return world;
    };

    // The data: what 1.14d flags ladder (counts pinned so a data change shows).
    const auto ladder_recipes = std::ranges::count_if(data->cube_recipes, [](const auto& row) { return row.enabled && row.ladder; });
    const auto ladder_uniques = std::ranges::count_if(tables.uniques, [](const auto& row) { return row.enabled && row.ladder; });
    const auto ladder_sets = std::ranges::count_if(tables.sets, [](const auto& row) { return row.ladder; });
    std::printf("data: %td ladder cube recipes, %td ladder uniques, %td ladder set items\n",
                ladder_recipes, ladder_uniques, ladder_sets);
    assert(ladder_recipes == 21 && ladder_uniques == 29 && ladder_sets == 0);

    // 1. The Cube. A ladder rune upgrade (3 Dol + a chipped emerald -> Hel, row
    // r14) and the exceptional unique weapon to elite (r17 + r21 + a perfect
    // emerald), through World::transmute.
    const auto transmute = [&](World& world, std::initializer_list<d2d::d2s::Item> items) {
        for (const auto& item : items) world.actor->character.items.push_back(item);
        world.apply(cmd::Transmute{}, g_now += kTickMs);
        return cube_codes(world);
    };
    const auto rune_upgrade = [&] {
        auto world = fresh();
        return transmute(*world, { stored(1, "r14", panel::kCube, 0, 0), stored(2, "r14", panel::kCube, 1, 0), stored(3, "r14", panel::kCube, 2, 0),
                                   stored(4, "gcg", panel::kCube, 0, 1) });
    };
    const auto plague_bearer = [&] {   // Plague Bearer, a Rune Sword (9ls) unique (an exceptional weapon)
        const auto row = std::ranges::find(tables.uniques, std::string("Plague Bearer"), &d2d::rules::Special::index);
        assert(row != tables.uniques.end() && row->code == "9ls" && !row->ladder);
        auto item = stored(5, "9ls", panel::kCube, 0, 0);
        item.quality = 7; item.unique_id = int(row - tables.uniques.begin()); item.ilvl = 60;
        return item;
    };
    const auto elite_upgrade = [&] {
        auto world = fresh();
        auto codes = transmute(*world, { plague_bearer(), stored(6, "r17", panel::kCube, 2, 0), stored(7, "r21", panel::kCube, 2, 1), stored(8, "gpg", panel::kCube, 2, 2) });
        const auto* made_item = codes.size() == 1 ? &*std::ranges::find_if(world->actor->character.items, [](const auto& item) { return item.panel == panel::kCube; }) : nullptr;
        return std::pair{ codes, made_item ? std::pair{ made_item->quality, made_item->unique_id } : std::pair{ -1, -1 } };
    };
    assert(rune_upgrade() == std::vector<std::string>{ "r15" });
    const auto [elite_codes, elite_item] = elite_upgrade();
    assert(elite_codes.size() == 1 && elite_item.first == 7 && elite_item.second == plague_bearer().unique_id);
    std::printf("OK: 3 Dol + chipped emerald -> Hel; an exceptional unique + Lum + Pul + perfect emerald upgrades (one item, still that unique)\n");

    // 2. The ladder uniques: the unique pick over many seeds on amulets and
    // rings at ilvl 99 picks ladder rows.
    const auto picks = [&](const std::string& code) {
        std::set<int> rows;
        for (std::uint32_t seed = 1; seed <= 3000; ++seed) {
            d2d::rules::Rng own(seed), unit(seed * 7 + 1);
            const auto item = d2d::rules::generate_item(tables, code, 99, 7, own, &unit, nullptr, false, 0, 0, false, d2d::rules::kNoSockets);
            if (item.quality == 7) rows.insert(item.unique_id);
        }
        return rows;
    };
    const auto ladder_row = [&](int row) { return row >= 0 && std::size_t(row) < tables.uniques.size() && tables.uniques[std::size_t(row)].ladder; };
    for (const char* code : { "amu", "rin" }) {
        const auto rows = picks(code);
        std::vector<std::string> names;
        for (const int row : rows) if (ladder_row(row)) names.push_back(tables.uniques[std::size_t(row)].index);
        assert(!names.empty());
        std::printf("OK: %s uniques include the ladder rows", code);
        for (const auto& name : names) std::printf(" '%s'", name.c_str());
        std::printf("\n");
    }

    // 3. The ladder runewords are the ladder field alone: Spirit is refused where they aren't allowed.
    {
        d2d::d2s::Item sword = stored(100, "lsd", panel::kInventory, 0, 0);
        sword.socketed = true; sword.sockets = 4;
        for (const char* rune : { "r07", "r10", "r09", "r11" }) sword.socketed_items.push_back(stored(0, rune, panel::kInventory, 0, 0));
        assert(!d2d::rules::runeword_row(tables, sword));
        std::printf("OK: Spirit (a ladder runeword) is refused unless allowed\n");
    }
    // The setting is the World's: Spirit's last rune through cmd::Socket, off and on, and on in a game.exe host's game,
    // which makes none (0x56280b): ours is only a copy of its item.
    for (const auto& [allowed, joined] : { std::pair{ false, false }, std::pair{ true, false }, std::pair{ true, true } }) {
        auto world = fresh();
        assert(world->ladder_runewords);   // on by default
        world->ladder_runewords = allowed;
        world->hosted_quests = joined;
        d2d::d2s::Item sword = stored(100, "lsd", panel::kInventory, 0, 0);
        sword.socketed = true; sword.sockets = 4;
        for (const char* rune : { "r07", "r10", "r09" }) {
            auto filler = stored(0, rune, panel::kInventory, 0, 0);
            filler.location = loc::kSocketed;
            sword.socketed_items.push_back(std::move(filler));
        }
        world->actor->character.items.push_back(std::move(sword));
        world->actor->held = stored(101, "r11", panel::kInventory, 0, 0);
        world->apply(cmd::Socket{ 100 }, g_now += kTickMs);
        const auto& items = world->actor->character.items;
        const auto filled = std::ranges::find(items, 100, &d2d::d2s::Item::id);
        assert(filled != items.end() && !world->actor->held && filled->socketed_items.size() == 4);
        assert(filled->runeword == (allowed && !joined) && filled->props.empty() == !filled->runeword);
    }
    std::printf("OK: with ladder_runewords on, the last rune makes Spirit, but not in a game.exe host's game\n");
    // 4. A mod's skill name is matched without case: Cerebus' Blessing (ladder, index `Cerebus`) writes `feral rage` for Skills.txt's `Feral Rage`.
    {
        const auto feral_rage = tables.skill_id.find("Feral Rage");
        assert(feral_rage != tables.skill_id.end());
        bool seen = false;
        for (std::uint32_t seed = 1; seed <= 200 && !seen; ++seed) {
            d2d::rules::Rng own(seed), unit(seed * 7 + 1);
            const auto item = d2d::rules::generate_item(tables, "drb", 99, 7, own, &unit, nullptr, false, 0, 0, false, d2d::rules::kNoSockets);
            if (item.quality != 7 || tables.uniques[std::size_t(item.unique_id)].index != "Cerebus") continue;
            seen = std::ranges::any_of(item.props, [&](const auto& prop) { return prop.stat == d2d::d2s::kSingleSkill && prop.param == feral_rage->second; });
            assert(seen);
        }
        assert(seen);
        std::printf("OK: Cerebus' Blessing carries +skill Feral Rage (id %d)\n", feral_rage->second);
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
