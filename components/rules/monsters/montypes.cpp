// SPDX-License-Identifier: GPL-3.0-or-later
#include "montypes.hpp"

#include <algorithm>
#include <cctype>
#include <string>
#include <utility>

namespace d2d::rules {

int Monsters::row(std::string id) const {
    if (const auto found = by_id.find(id); found != by_id.end()) return found->second;
    for (auto& letter : id) letter = char(std::tolower(static_cast<unsigned char>(letter)));
    for (const auto& [key, row_index] : by_id)
        if (key.size() == id.size() && std::ranges::equal(key, id, [](char left, char right) { return std::tolower(static_cast<unsigned char>(left)) == right; })) return row_index;
    return -1;
}

}  // namespace d2d::rules
