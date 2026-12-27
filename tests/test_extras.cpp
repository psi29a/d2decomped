// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: extras userdir
// d2d's on/off options (components/extras): the list the game menu and the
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
    for (const std::size_t count : in_group) assert(count > 0 && count <= kPageRows);
    assert(index_of("no_such_option") == kCount);

    // Off until a player asks; every other one is on.
    const std::set<std::string_view> off{ "direct_casts", "dismiss_effects", "coloured_light", "hit_flash", "look_3d", "smooth_floors", "wasd_move", "touch_classic_hud" };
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
    assert(known_names().starts_with("autoloot, autoparty, ") && known_names().ends_with(", touch_classic_hud"));
    std::puts("OK: d2d's on/off options");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_extras: %s\n", error.what());
    return 1;
}
