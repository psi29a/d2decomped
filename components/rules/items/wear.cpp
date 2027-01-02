// SPDX-License-Identifier: GPL-3.0-or-later
#include "wear.hpp"

#include <d2s_items.hpp>

#include <algorithm>
#include <vector>

namespace d2d::rules {

int unidentified(const std::vector<d2d::d2s::Item>& items) { return int(std::ranges::count_if(items, cain_identifies)); }

}  // namespace d2d::rules
