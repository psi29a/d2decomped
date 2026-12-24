// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/loot_chooser.hpp"
#include "input/touch/input.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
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
    if (!open || radial.gesture_active()) return;
    if (std::erase_if(choices, [&](const LootChoice& choice) { return !here(choice.id); }) == 0) return;
    if (choices.empty()) clear();
    else radial.refresh(choice_ids(choices));
}

int LootChooser::list_rows() {
    const float room = touch::viewport_height - touch::safe_inset.top - touch::safe_inset.bottom - 150.f;
    return std::clamp(int(room / 48.f), 1, 6);
}

touch::Box LootChooser::list_box() {
    const float width = std::min(360.f, touch::band_width - touch::safe_inset.left - touch::safe_inset.right - 24.f);
    return { std::clamp(touch::band_width - touch::safe_inset.right - width - 18.f, touch::safe_inset.left + 6.f,
                        touch::band_width - touch::safe_inset.right - width - 6.f),
             touch::safe_inset.top + 150.f, width, float(list_rows()) * 48.f };
}

int LootChooser::touch_event(std::int64_t id, touch::Phase phase, float x, float y) {
    const auto box = list_box();
    if (phase == touch::Phase::Down && finger == -1 && box.contains(x, y)) {
        finger = id; start_x = x; start_y = y; moved = false;
        row = box.contains(x, y) ? int((y - box.y) / 48.f) : -1;
    }
    if (id != finger) return -1;
    if (phase == touch::Phase::Move && (!box.contains(x, y) || std::abs(y - start_y) > 12.f || std::abs(x - start_x) > 12.f)) moved = true;
    if (phase == touch::Phase::Cancel) { finger = -1; return -1; }
    if (phase != touch::Phase::Up) return -1;
    const int hit = box.contains(x, y) ? int((y - box.y) / 48.f) : -1;
    int result = -1;
    if (moved || std::abs(y - start_y) > 12.f || std::abs(x - start_x) > 12.f) {
        const int max_scroll = std::max(0, int(choices.size()) - list_rows());
        const int delta = int(std::round((start_y - y) / 48.f));
        scroll = std::size_t(std::clamp(int(scroll) + delta, 0, max_scroll));
    } else if (row >= 0 && hit == row && scroll + std::size_t(row) < choices.size()) result = choices[scroll + std::size_t(row)].id;
    finger = -1;
    return result;
}

} // namespace d2d::client
