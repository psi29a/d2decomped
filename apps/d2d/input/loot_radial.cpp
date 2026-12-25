// SPDX-License-Identifier: GPL-3.0-or-later
#include "input/loot_radial.hpp"
#include "skills/pad.hpp"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <functional>
#include <span>
#include <vector>

namespace d2d::client::loot_radial {

void Model::reset(std::span<const int> ids) {
    slots_.clear();
    slots_.reserve(ids.size());
    for (const int id : ids) slots_.push_back({ id, State::Here });
    line_.clear();
    lit_ = 0;
    aimed_ = kNoSelection;
    centred_ = false;
}

bool Model::keep(const std::function<bool(int)>& here) {
    for (auto& slot : slots_)
        if (slot.state != State::Gone && !here(slot.id)) {
            slot.state = State::Gone;
            std::erase(line_, slot.id);
        }
    if (left() == 0) return false;
    if (state(lit_) == State::Gone) light_next();
    return true;
}

void Model::aim(float x, float y) {
    constexpr float kCentre = .30f;        // stable_wedge's own
    if (!std::isfinite(x) || !std::isfinite(y) || std::hypot(x, y) <= kCentre) {
        aimed_ = kNoSelection;
        centred_ = true;
        return;
    }
    if (!centred_) return;
    // The page may have changed under the stick: where it was pointing counts in this page's parts.
    const int count = int(page_size()), was = aimed_ < 0 ? kNoSelection : skillpad::stable_wedge(aim_x_, aim_y_, count, aimed_);
    aim_x_ = x;
    aim_y_ = y;
    aimed_ = skillpad::stable_wedge(x, y, count, was);
    if (aimed_ == was || aimed_ < 0) return;
    const int entered = aimed_;
    if (const auto index = page() * kSectorsPerPage + std::size_t(entered); state(index) != State::Gone) lit_ = index;
}

void Model::step(int direction) {
    const auto count = slots_.size();
    if (direction == 0 || count == 0) return;
    for (std::size_t tries = 1, index = lit_; tries < count; ++tries) {
        index = (index + (direction > 0 ? 1 : count - 1)) % count;
        if (state(index) != State::Gone) { lit_ = index; break; }
    }
}

void Model::change_page(int direction) {
    const auto pages = page_count();
    if (direction == 0 || pages <= 1) return;
    for (std::size_t tries = 1, to = page(); tries < pages; ++tries) {
        to = (to + (direction > 0 ? 1 : pages - 1)) % pages;
        for (std::size_t index = to * kSectorsPerPage; index < std::min((to + 1) * kSectorsPerPage, slots_.size()); ++index)
            if (state(index) != State::Gone) { lit_ = index; return; }
    }
}

void Model::take() {
    if (lit_ >= slots_.size()) return;
    auto& slot = slots_[lit_];
    if (slot.state != State::Here && slot.state != State::Refused) return;
    slot.state = State::Asked;
    line_.push_back(slot.id);
    light_next();
}

void Model::take_all(const std::function<bool(int)>& fits) {
    for (auto& slot : slots_) {
        if (slot.state != State::Here && slot.state != State::Refused) continue;
        if (!fits(slot.id)) { slot.state = State::Refused; continue; }
        slot.state = State::Asked;
        line_.push_back(slot.id);
    }
    if (state(lit_) != State::Here) light_next();
}

void Model::refuse(int id) {
    std::erase(line_, id);
    if (const auto found = std::ranges::find(slots_, id, &Slot::id); found != slots_.end() && found->state == State::Asked) found->state = State::Refused;
}

std::size_t Model::left() const {
    return std::size_t(std::ranges::count_if(slots_, [](const Slot& slot) { return slot.state != State::Gone; }));
}

std::size_t Model::page_size() const {
    const auto start = page() * kSectorsPerPage;
    return start >= slots_.size() ? 0 : std::min(kSectorsPerPage, slots_.size() - start);
}

void Model::light_next() {
    const auto light = [&](auto&& wanted) {
        for (std::size_t tries = 0; tries < slots_.size(); ++tries)
            if (const auto index = (lit_ + tries) % slots_.size(); wanted(slots_[index].state)) { lit_ = index; return true; }
        return false;
    };
    if (!light([](State state) { return state == State::Here; })) light([](State state) { return state != State::Gone; });
}

} // namespace d2d::client::loot_radial
