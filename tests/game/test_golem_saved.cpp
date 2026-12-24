// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An Iron Golem's item in the save (FUN_00569a00's "kf", FUN_005394a0): the golem that stands as the game is left stands as
// the next one starts, made of the very same item, which is never in two places nor lost: a dead golem's is gone, one that
// can't stand gives it back. Needs the game data.

#include <character.hpp>
#include <character_store.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_gen.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <iterator>
#include <optional>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

namespace {
int count_of(const World& world, std::string_view code) {
    const auto& items = world.actor->character.items;
    int found = int(std::ranges::count(items, code, &d2d::d2s::Item::code));
    for (const auto& lying : world.loot.ground) found += lying.item.code == code;
    for (const auto& pet : world.actor->pets) found += pet.golem_item && pet.golem_item->code == code && pet.monster.alive();
    return found;
}
}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->item_tables);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    constexpr int kIronGolem = 0x5a;
    d2d::rules::Rng rng{ 7 };
    auto made = new_character(*data, d2d::d2s::kNecromancer, "Smith", false, true, rng);
    Character character;
    character.character_class = d2d::d2s::kNecromancer;
    character.name = "Smith";
    character.expansion = true;
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.stats.values[d2d::d2s::kLevel] = 30;
    const auto& ids = data->skills.class_ids[d2d::d2s::kNecromancer];
    const auto slot = std::size_t(std::ranges::find(ids, kIronGolem) - ids.begin());
    assert(slot < character.stats.skills.size());
    character.stats.skills[slot] = 3;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    d2d::rules::Rng item_rng{ 5 }, unit_rng{ 6 };
    auto sword = d2d::rules::generate_item(data->rules, "lsd", 30, 4, item_rng, &unit_rng);
    sword.identified = true;
    character.golem_item = sword;

    // Up as the game starts; saved as it was; the same bytes from the next game's.
    std::vector<std::byte> bytes;
    for (int game = 0; game < 2; ++game) {
        World world(&*data, -1, -1);
        world.enter(character);
        assert(world.saved_golem());                      // saved before its first frame: still the save's
        std::uint32_t now = 40000;
        world.tick({}, now, now - 40);
        assert(world.actor->pets.size() == 1 && world.actor->pets[0].monster.alive() && !world.actor->kept_golem);
        assert(count_of(world, "lsd") == 1 && world.loot.ground.empty());
        auto written = world.save_bytes(bytes);
        assert(written);
        const auto kept = d2d::d2s::parse_golem(*written, *data->item_tables);
        assert(kept.has && kept.item && kept.item->code == "lsd" && kept.item->props.size() == sword.props.size() && kept.end == written->size());
        assert(std::ranges::count(d2d::d2s::parse_items(*written, *data->item_tables), std::string_view("lsd"), &d2d::d2s::Item::code) == 0);
        if (game == 1) {
            const auto before = d2d::d2s::parse_golem(bytes, *data->item_tables);
            assert(std::ranges::equal(std::span(bytes).subspan(before.begin), std::span(*written).subspan(kept.begin)));
            // It falls: its item with it.
            world.actor->pets[0].monster.hit_points = 0;
            const auto after = world.save_bytes(*written);
            assert(after && !d2d::d2s::parse_golem(*after, *data->item_tables).item && count_of(world, "lsd") == 0);
        }
        bytes = std::move(*written);
        character.golem_item = kept.item;
    }
    std::puts("OK: the golem comes back with its item, once");

    // With no Iron Golem skill left it can't stand: the item is in the bags, and in no golem.
    character.stats.skills[slot] = 0;
    World world(&*data, -1, -1);
    world.enter(character);
    world.tick({}, 40000, 39960);
    assert(world.actor->pets.empty() && world.loot.ground.empty() && !world.saved_golem() && count_of(world, "lsd") == 1);
    const auto written = world.save_bytes(bytes);
    assert(written && !d2d::d2s::parse_golem(*written, *data->item_tables).item);
    assert(std::ranges::count(d2d::d2s::parse_items(*written, *data->item_tables), std::string_view("lsd"), &d2d::d2s::Item::code) == 1);
    std::puts("OK: a golem that can't stand gives its item back");

    // A golem's item no one can read (another mod's, a damaged one) doesn't stop the rest from being saved: it stays as it
    // was, till a new golem takes its place.
    const fs::path dir = fs::temp_directory_path() / "d2d_test_golem_saved";
    fs::remove_all(dir);
    fs::create_directories(dir);
    const CharacterStore store{ dir, &*data->item_tables };
    const auto section = d2d::d2s::parse_golem(bytes, *data->item_tables);
    assert(section.item);
    bytes[section.begin + 3] = std::byte{ 'X' };
    const auto unread = std::vector(bytes.begin() + std::ptrdiff_t(section.begin), bytes.end());
    const auto on_disk = [&] {
        std::ifstream file(store.path("Smith"), std::ios::binary);
        const std::vector<char> raw{ std::istreambuf_iterator<char>(file), {} };
        const auto view = std::as_bytes(std::span(raw));
        return std::vector<std::byte>(view.begin(), view.end());
    };
    std::ofstream(store.path("Smith"), std::ios::binary).write(reinterpret_cast<const char*>(bytes.data()), std::streamsize(bytes.size()));
    const std::vector<d2d::d2s::Item> none;
    std::optional<d2d::d2s::Item> golem;
    character.stats.values[d2d::d2s::kLevel] = 31;
    const auto kept_error = store.save(character.header, character.stats, character.items, &none, &none, &golem);
    std::printf("saved over an unread golem: \"%s\"\n", kept_error.c_str());
    assert(kept_error.empty());
    const auto kept_bytes = on_disk();
    assert(d2d::d2s::parse_stats(kept_bytes, *data->item_tables).get(d2d::d2s::kLevel) == 31);
    assert(std::ranges::equal(std::span(kept_bytes).last(unread.size()), unread));
    golem = sword;
    const auto new_error = store.save(character.header, character.stats, character.items, &none, &none, &golem);
    assert(new_error.empty());
    const auto replaced = d2d::d2s::parse_golem(on_disk(), *data->item_tables);
    assert(replaced.item && replaced.item->code == "lsd");
    fs::remove_all(dir);
    std::puts("OK: an unread golem's item stops no save");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_golem_saved: %s\n", error.what());
    return 1;
}
