// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A socketed gem's mods by its parent's gemapplytype (Items +0x13e,
// FUN_00629a40 -> FUN_00629a00, picked in FUN_0065c6d0): 0 the weaponMod
// set, 1 helmMod, 2 shieldMod, whatever the parent's kind or type. A type
// past 2, or a parent with no Items row, adds none. Hand-made tables, no
// game data.
#include <d2s_items.hpp>
#include <item_price.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>
#include <vector>

namespace {

using d2d::d2s::Item;
using d2d::d2s::ItemProp;

Item item_of(const std::string& code) {
    Item item;
    item.code = code;
    return item;
}

int stat_of(const std::vector<ItemProp>& props, std::size_t index) { return index < props.size() ? props[index].stat : -1; }

}  // namespace

int main() try {
    d2d::rules::Tables tables;
    auto& sets = tables.gem_props["gem"];
    sets[0].push_back({ 101, 0, 1 });                  // weaponMod
    sets[1].push_back({ 102, 0, 2 });                  // helmMod
    sets[2].push_back({ 103, 0, 3 });                  // shieldMod
    auto add_base = [&](const std::string& code, int apply_type, const std::string& type, int kind) {
        tables.item_base[code].gem_apply_type = apply_type;
        auto& info = tables.item_info[code];
        info.type = type;
        info.kind = kind;
    };
    add_base("wpn", 0, "swor", 2);
    add_base("hlm", 1, "helm", 1);
    add_base("shd", 2, "shie", 1);
    add_base("odd", 2, "swor", 2);                     // a weapon whose row names the shield set
    add_base("bad", 3, "helm", 1);                     // past the three sets
    Item gem = item_of("gem");
    gem.props.push_back({ 7, 0, 9 });                  // its own stat stays first

    const auto props_in = [&](const char* parent) { return d2d::rules::socket_props(tables, item_of(parent), gem); };
    for (const auto& [parent, stat] : { std::pair{ "wpn", 101 }, std::pair{ "hlm", 102 }, std::pair{ "shd", 103 }, std::pair{ "odd", 103 } }) {
        const auto props = props_in(parent);
        assert(props.size() == 2 && stat_of(props, 0) == 7 && stat_of(props, 1) == stat);
    }
    assert(props_in("bad").size() == 1);
    assert(props_in("none").size() == 1);                    // no Items row: the gem's own stats only
    std::printf("OK: a socketed gem's mods by its parent's gemapplytype\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_gem_apply_type: %s\n", error.what());
    return 1;
}
