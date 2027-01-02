// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: extras userdir
// d2d's options (components/extras): the list the game menu and the
// launcher share, its defaults, and what d2d.cfg's values mean.
#include <extras.hpp>
#include <userdir.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <set>
#include <string>
#include <string_view>

using namespace d2d::extras;

// The list's shape, the defaults and the config's values; 0 when all hold.
int main() try {
    // A page of the game menu holds eight rows: its title, these and Previous.
    constexpr std::size_t kPageRows = 6;
    std::set<std::string_view> names, labels;
    std::size_t in_group[std::size(kGroupNames)]{};
    for (const auto& extra : kExtras) {
        const bool new_name = names.insert(extra.name).second, new_label = labels.insert(extra.label).second;
        assert(new_name && new_label);
        assert(!extra.label.empty() && extra.label.size() <= kMaxLabel && !extra.tip.empty());
        ++in_group[std::size_t(extra.group)];
        assert(kExtras[index_of(extra.name)].name == extra.name);
    }
    // The options with a value each: the same names and rows, values a player can tell apart, a default among them.
    for (const auto& choice : kChoices) {
        const bool new_name = names.insert(choice.name).second, new_label = labels.insert(choice.label).second;
        assert(new_name && new_label);
        assert(!choice.label.empty() && choice.label.size() <= kMaxLabel && !choice.tip.empty());
        assert(kChoices[choice_index(choice.name)].name == choice.name);
        assert(choice.values.size() > 1 && choice.values.size() < 32 && choice.fallback < choice.values.size());
        std::set<std::string_view> saved, shown;
        for (const auto& each : choice.values) {
            const bool new_saved = saved.insert(each.saved).second, new_shown = shown.insert(each.label).second;
            assert(new_saved && new_shown);
            assert(!each.saved.empty() && !each.label.empty());
        }
        ++in_group[std::size_t(choice.group)];
    }
    assert(choice_index("no_such_option") == kChoiceCount);
    for (const std::size_t count : in_group) assert(count > 0 && count <= kPageRows);
    assert(index_of("no_such_option") == kCount);

    // Off until a player asks; every other one is on.
    const std::set<std::string_view> off{ "direct_casts", "dismiss_effects", "coloured_light", "hit_flash", "lit_waypoints", "look_3d", "smooth_floors", "wasd_move", "touch_classic_hud" };
    const d2d::userdir::Config empty;
    for (const auto& extra : kExtras) assert(value(empty, extra) == !off.contains(extra.name));

    // 1 and 0 count; anything else is the default.
    for (const auto& extra : kExtras) {
        d2d::userdir::Config cfg;
        const std::string key(extra.name);
        cfg[key] = "1";
        assert(value(cfg, extra));
        cfg[key] = "0";
        assert(!value(cfg, extra));
        for (const char* const odd : { "banana", "", "on", "2" }) {
            cfg[key] = odd;
            assert(value(cfg, extra) == extra.fallback);
        }
    }
    // look_3d turns its parts on with it, but not one d2d.cfg names itself; no other option follows it.
    const d2d::userdir::Config look{ { "look_3d", "1" }, { "hit_flash", "0" } };
    for (const auto& extra : kExtras) {
        const bool follows = extra.name == kLook || extra.name == "coloured_light" || extra.name == "smooth_floors";
        assert(value(look, extra) == (follows || value(empty, extra)));
    }
    // A choice: its default with nothing (or an empty value) in d2d.cfg, else d2d.cfg's own, listed or not.
    const auto& cap = kChoices[choice_index("fps_cap")];
    assert(value(empty, cap) == "0" && value(d2d::userdir::Config{ { "fps_cap", "" } }, cap) == "0");
    assert(value(d2d::userdir::Config{ { "fps_cap", "75" } }, cap) == "75" && value_index(cap, "75") == cap.values.size());
    assert(value(empty, kChoices[choice_index("video")]) == "1" && value(empty, kChoices[choice_index("scale")]) == "1");
    // Stepping goes round, past what this machine hasn't got, and from an unlisted value to an end.
    const auto& renderer = kChoices[choice_index("renderer")];
    constexpr unsigned kAll = 0b1111, kSoftwareAndMetal = 0b1001;
    assert(step(renderer, "software", 1, kAll) == "vulkan" && step(renderer, "software", -1, kAll) == "metal");
    assert(step(renderer, "software", 1, kSoftwareAndMetal) == "metal" && step(renderer, "metal", 1, kSoftwareAndMetal) == "software");
    assert(step(renderer, "software", 1, 0b0001) == "software" && step(renderer, "software", 1, 0) == "software");
    assert(step(cap, "75", 1, 0xFF) == "0" && step(cap, "75", -1, 0xFF) == "240");
    assert(known_names().starts_with("autoloot, autoparty, ") && known_names().ends_with(", touch_classic_hud"));
    std::puts("OK: d2d's on/off options");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_extras: %s\n", error.what());
    return 1;
}
