// SPDX-License-Identifier: GPL-3.0-or-later
#include "item_art.hpp"

#include "rules.hpp"

#include <string_view>

namespace d2d::rules {

namespace {
constexpr int kSet = 5, kUnique = 7;
}  // namespace

// FUN_004dabc0, a request of mode 4: only an identified one (flag 0x10) shows a set's or unique's picture, the
// row's own (+0x62, +0x5a), else its base's (+0x60 setinvfile, +0x40 uniqueinvfile). UniqueItems row 0 (The
// Gnasher) never shows its own: the row must be over 0. Else the type's variant (FUN_0062e8d0, FUN_0062e920),
// else the base's (+0x20).
std::string_view inventory_art(const ItemInfo& info, int quality, bool identified, int row, std::string_view own, std::string_view picture) {
    if (identified && quality == kSet) {
        if (!own.empty()) return own;
        if (!info.set_invfile.empty()) return info.set_invfile;
    }
    if (identified && quality == kUnique) {
        if (row > 0 && !own.empty()) return own;
        if (!info.unique_invfile.empty()) return info.unique_invfile;
    }
    return picture.empty() ? std::string_view(info.invfile) : picture;
}

// FUN_004dabc0, mode 3: a unique's +0x3a or set item's +0x42, else the base's (+0).
std::string_view ground_art(const ItemInfo& info, std::string_view own) {
    return own.empty() ? std::string_view(info.flippy) : own;
}

}  // namespace d2d::rules
