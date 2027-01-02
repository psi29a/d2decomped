// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/loot_chooser.hpp"

#include <functional>
#include <span>
#include <utility>
#include <vector>

namespace d2d::client {

void LootChooser::clear() {
    const bool closed = controller_closed || (open && !touch);
    *this = {};
    controller_closed = closed;
}

bool LootChooser::take_controller_close() {
    return std::exchange(controller_closed, false);
}

namespace {
std::vector<int> choice_ids(const std::vector<LootChoice>& choices) {
    std::vector<int> ids;
    ids.reserve(choices.size());
    for (const auto& choice : choices) ids.push_back(choice.id);
    return ids;
}
}  // namespace

void LootChooser::start(std::vector<LootChoice> items, bool use_touch) {
    clear(); choices = std::move(items); touch = use_touch; open = true;
    radial.reset(choice_ids(choices));
}

void LootChooser::keep(const std::function<bool(int)>& here) {
    if (open && !radial.keep(here)) clear();
}

} // namespace d2d::client
