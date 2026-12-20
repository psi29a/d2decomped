// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The tab a store opens on (FUN_00491940, FUN_00487a10): the vendor's own
// page (Charsi 1, Akara 3, Gheed 0), else the next page with stock, past
// the last (3, a gamble window 1) back to 0; an empty store comes back to
// its own page.
#include <monster_ids.hpp>
#include <vendor.hpp>

#include <cassert>
#include <cstddef>
#include <exception>
#include <initializer_list>
#include <iostream>

namespace {

d2d::rules::Store stocked(int hc_idx, std::initializer_list<int> pages, bool gamble = false) {
    d2d::rules::Store store;
    store.hc_idx = hc_idx;
    store.gamble = gamble;
    for (const int page : pages) store.tabs[std::size_t(page)].emplace_back();
    store.first_tab();
    return store;
}

}  // namespace

int main() try {
    using namespace d2d::rules::monster_ids;
    assert(d2d::rules::store_opening_tab(kCharsi) == 1 && d2d::rules::store_opening_tab(kLarzuk) == 1);
    assert(d2d::rules::store_opening_tab(kAkara) == 3 && d2d::rules::store_opening_tab(kMalah) == 3);
    assert(d2d::rules::store_opening_tab(kGheed) == 0 && d2d::rules::store_opening_tab(kDrehya) == 0);
    assert(d2d::rules::store_opening_tab(kAlkor) == 0);
    assert(stocked(kCharsi, { 0, 1, 3 }).tab == 1);
    assert(stocked(kAkara, { 0, 3 }).tab == 3);
    assert(stocked(kAkara, { 1, 2 }).tab == 1);    // 3 empty: past the last to 0, then 1
    assert(stocked(kCharsi, { 0, 3 }).tab == 3);
    assert(stocked(kGheed, { 2 }).tab == 2);
    assert(stocked(kCharsi, {}).tab == 1);         // four steps round to its own page
    assert(stocked(kAkara, {}).tab == 3);
    assert(stocked(kGheed, { 1 }, true).tab == 1);
    assert(stocked(kGheed, { 3 }, true).tab == 0);  // a gamble window's pages are 0 and 1
    assert(stocked(kJamella, { 0, 3 }, true).tab == 3);   // hers is 3: her rings and amulets first
    assert(stocked(kJamella, { 1 }, true).tab == 1);      // 3 empty: past the gamble window's last (1) to 0, then 1
    return 0;
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
