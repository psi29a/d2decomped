// SPDX-License-Identifier: GPL-3.0-or-later
// The chat box's last eight lines (FUN_0047b9c0, FUN_0047ba00, FUN_0047ba80; tools/emu/chat_history.py).
#pragma once

#include <array>
#include <cstddef>
#include <string>
#include <utility>

namespace d2d::rules {

class ChatHistory {
public:
    void sent(std::string line) {
        if (count_ == kSlots) {
            newest_ = spare_;
            spare_ = spare_ == 0 ? kSlots - 1 : spare_ - 1;
        } else {
            if (count_ != 0) newest_ = newest_ == 0 ? kSlots - 1 : newest_ - 1;
            ++count_;
        }
        slots_[std::size_t(newest_)] = std::move(line);
        at_ = newest_;
    }
    // The line shown now, then one older for the next time.
    const std::string& up() {
        const auto& line = slots_[std::size_t(at_)];
        step(1);
        return line;
    }
    // One newer, then the line shown.
    const std::string& down() {
        step(-1);
        return slots_[std::size_t(at_)];
    }

private:
    static constexpr int kSlots = 8;
    // Round, but with fewer than seven lines never onto a slot with none.
    void step(int change) {
        const int next = (at_ + change + kSlots) % kSlots;
        if (count_ < kSlots - 1 && count_ < kSlots - next) return;
        at_ = next;
    }
    std::array<std::string, std::size_t(kSlots)> slots_;
    int newest_ = kSlots - 1, spare_ = kSlots - 1, at_ = 0, count_ = 0;
};

}  // namespace d2d::rules
