// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s
// An unidentified item from a game.exe host leaves its names out (FUN_0062cbe0 cases 4..9), so its defence,
// durability and sockets follow the quality at once.

#include <d2s_items.hpp>
#include <d2s_write.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>

namespace {

constexpr std::uint32_t kIdentified = 0x10, kSocketed = 0x800;

struct Sent { int quality; bool identified; };

// A cap on the ground as the host's writer lays it out (FUN_0062fff0, save 0): defence 7, durability 9 of 12, 2 sockets.
d2d::d2s::detail::BitWriter cap(const Sent& sent) {
    d2d::d2s::detail::BitWriter bits;
    bits.write(kSocketed | (sent.identified ? kIdentified : 0), 32);
    bits.write(101, 10);
    bits.write(3, 3);
    bits.write(4760, 16);
    bits.write(5686, 16);
    for (const char letter : { 'c', 'a', 'p', ' ' }) bits.write(std::uint32_t(letter), 8);
    bits.write(0, 3);
    bits.write(30, 7);
    bits.write(std::uint32_t(sent.quality), 4);
    bits.write(0, 1);
    bits.write(0, 1);
    if (sent.identified) {
        if (sent.quality == 4) { bits.write(5, 11); bits.write(6, 11); }
        else if (sent.quality == 5 || sent.quality == 7) bits.write(77, 12);
        else { bits.write(8, 8); bits.write(9, 8); }
    }
    if (sent.quality == 6 || sent.quality == 8)
        for (int slot = 0; slot < 6; ++slot) { bits.write(1, 1); bits.write(std::uint32_t(100 + slot), 11); }
    bits.write(7 + 10, 11);
    bits.write(12, 8);
    bits.write(9, 9);
    bits.write(2, 4);
    if (sent.identified) {
        if (sent.quality == 5) bits.write(0, 5);
        bits.write(0x1ff, 9);
    }
    return bits;
}

}  // namespace

int main() try {
    d2d::d2s::ItemTables tables;
    tables.armor.insert("cap");
    for (const int quality : { 4, 5, 6, 7, 8, 9 })
        for (const bool identified : { false, true }) {
            const auto sent = cap({ .quality = quality, .identified = identified });
            const auto net = d2d::d2s::parse_net_item(sent.out, tables);
            assert(net);
            const auto& item = net->item;
            assert(item.quality == quality && item.identified == identified && net->x == 4760 && net->y == 5686);
            assert(item.defense == 7 && item.max_durability == 12 && item.durability == 9 && item.sockets == 2);
            if (quality == 6 || quality == 8) assert(item.affixes[0] == 100 && item.affixes[5] == 105);
            if (quality == 4) assert(item.prefix == (identified ? 5 : 0) && item.suffix == (identified ? 6 : 0));
        }
    std::puts("OK");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
