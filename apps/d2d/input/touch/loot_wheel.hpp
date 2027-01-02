// SPDX-License-Identifier: GPL-3.0-or-later
// The thumb's loot wheel: the drops round the Get button. Slide to one and let go, or let go first and tap. No SDL or game rules.
#pragma once

#include "input/touch/input.hpp"
#include "input/touch/layout.hpp"

#include <cstddef>
#include <cstdint>
#include <functional>

namespace d2d::client::touch {

struct LootPick {
    enum class Kind : std::uint8_t { None, Take, Next, All };
    Kind kind = Kind::None;
    std::size_t index = 0;                                   // Take's: which of the drops
};

class LootWheel {
public:
    static constexpr int kPlaces = 8;                        // with more drops than that, the last place turns the page

    /** Opens round `button` for `count` drops, in the hand of the finger that held it. */
    void open(const Box& button, std::size_t count, std::int64_t finger);
    /** `there`: whether a drop is still to be had. A place without one takes no thumb. */
    [[nodiscard]] LootPick event(std::int64_t finger, Phase phase, float x, float y, const std::function<bool(std::size_t)>& there);

    [[nodiscard]] int places() const;                        // on this page, the turn among them
    [[nodiscard]] Box place(int order) const;
    [[nodiscard]] Box centre() const;                        // Take all; after take_one_by_one, the best one left (Next)
    void take_one_by_one() { one_by_one_ = true; }
    [[nodiscard]] bool one_by_one() const { return one_by_one_; }
    [[nodiscard]] Box whole() const;                         // all of it, round
    [[nodiscard]] bool turns(int order) const { return count_ > std::size_t(kPlaces) && order == places() - 1; }
    [[nodiscard]] std::size_t index(int order) const { return page_ * std::size_t(kPlaces - 1) + std::size_t(order); }
    [[nodiscard]] int lit() const { return lit_; }           // the place under the thumb, or -1
    [[nodiscard]] bool on_centre() const { return on_centre_; }
    [[nodiscard]] bool sliding() const { return opening_; }  // the thumb that opened it is still down
    [[nodiscard]] std::size_t more() const;                  // drops on the other pages

private:
    [[nodiscard]] float unit() const { return layout_scale(); }

    std::size_t count_ = 0, page_ = 0;
    float centre_x_ = 0, centre_y_ = 0;
    std::int64_t finger_ = -1;
    bool opening_ = false, on_centre_ = false;               // still the press that opened it: the middle takes nothing
    bool one_by_one_ = false;                                // a second tap where Get was means one more, never all
    int lit_ = -1;
};

}  // namespace d2d::client::touch
