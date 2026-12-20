// SPDX-License-Identifier: GPL-3.0-or-later
#include "vendor.hpp"

#include "monster_ids.hpp"

#include <cstddef>

namespace d2d::rules {

// The store's open (FUN_00491940, window case 0xc of FUN_00455720) picks the
// page byte 0x7bcc04 by the vendor's class: Gheed and Drehya 0, Charsi and
// Larzuk 1, Akara, Drognan, Fara, Lysander, Asheara, Hratli, Ormus, Halbu,
// Jamella and Malah 3; any other vendor keeps the 0 it was cleared to.
int store_opening_tab(int hc_idx) {
    using namespace monster_ids;
    switch (hc_idx) {
        case kCharsi: case kLarzuk: return 1;
        case kAkara: case kDrognan: case kFara: case kLysander: case kAsheara: case kHratli: case kOrmus: case kHalbu: case kJamella:
        case kMalah: return 3;
        case kGheed: case kDrehya: default: return 0;
    }
}

// inv_item_flags_scan (FUN_00487a10) with that page: when it is empty, up to
// four steps to the next page, past the last (0x7bcc05: 3, a gamble window 1,
// FUN_00487ed0) back to 0, stopping at one with items. game.exe runs it on the
// open and again once the stock is in (FUN_0048edf0, 0x7bcc0c); an empty
// store's four steps come back to the page it started on. A gamble window
// starts on its vendor's page too: Jamella's rings and amulets (page 3) first.
void Store::first_tab() {
    const int last = gamble ? 1 : 3;
    tab = store_opening_tab(hc_idx);
    for (int step = 0; step < 4 && tabs[std::size_t(tab)].empty(); ++step) tab = tab + 1 > last ? 0 : tab + 1;
}

}  // namespace d2d::rules
