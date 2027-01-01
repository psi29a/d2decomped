// SPDX-License-Identifier: GPL-3.0-or-later
// A tools/emu/price_oracle.py case line, as d2d's item: what test_game
// --price and test_price_wrap price.

#pragma once

#include <d2s.hpp>
#include <d2s_items.hpp>

#include <cstddef>
#include <cstdio>
#include <sstream>
#include <string>
#include <utility>

namespace d2d::test {

struct PriceCaseLine {
    std::string id, npc;
    d2d::d2s::Item item;
    d2d::d2s::Header header;
    bool ok = false;
};

// `id code quality p0 s0 p1 s1 p2 s2 uid identified ethereal dur maxdur qty ac npc diff mods [sockets]`:
// mods `stat:param:value,...` or `-`, sockets the codes of the fillers.
inline PriceCaseLine price_case(const std::string& line) {
    PriceCaseLine parsed;
    auto& item = parsed.item;
    std::istringstream fields(line);
    int ident = 0, eth = 0, uid = -1, diff = 0, defense = 0;
    fields >> parsed.id >> item.code >> item.quality;
    for (auto& affix : item.affixes) fields >> affix;
    fields >> uid >> ident >> eth >> item.durability >> item.max_durability >> item.quantity >> defense >> parsed.npc >> diff;
    if (!fields || diff < 0 || diff > 2) return parsed;
    if (std::string mods; fields >> mods && mods != "-")
        for (std::istringstream list(mods); std::getline(list, mods, ',');) {
            d2d::d2s::ItemProp prop;
            if (std::sscanf(mods.c_str(), "%d:%d:%d", &prop.stat, &prop.param, &prop.value) == 3) item.props.push_back(prop);
        }
    if (std::string sockets; fields >> sockets)
        for (std::istringstream list(sockets); std::getline(list, sockets, ',');) {
            d2d::d2s::Item filler;
            filler.code = sockets;
            item.socketed_items.push_back(std::move(filler));
        }
    item.prefix = item.affixes[0];
    item.suffix = item.affixes[1];
    if (item.quality == 5) item.set_id = uid;
    if (item.quality == 7) item.unique_id = uid;
    item.identified = ident != 0;
    item.ethereal = eth != 0;
    item.defense = defense;
    parsed.header.difficulty[std::size_t(diff)] |= 0x80;
    parsed.ok = true;
    return parsed;
}

}
