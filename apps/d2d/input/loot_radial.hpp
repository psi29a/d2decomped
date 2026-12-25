// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <algorithm>
#include <cstddef>
#include <functional>
#include <span>
#include <vector>

namespace d2d::client::loot_radial {

inline constexpr int kNoSelection = -1;
inline constexpr std::size_t kSectorsPerPage = 8;

// Here, asked for and on its way, asked for and still lying there, or taken.
enum class State { Here, Asked, Refused, Gone };

/**
 * The loot wheel: items best first, eight to a page, one lit. A taken item's place stays empty, so
 * nothing moves under the thumb. Items asked for wait in line, as one walk fetches one item.
 */
class Model {
public:
    explicit Model(std::span<const int> ids) { reset(ids); }

    void reset(std::span<const int> ids);
    // Items `here` refuses are gone; the lit one's light goes on. False once none is left.
    bool keep(const std::function<bool(int)>& here);
    // The aiming stick: lights the part it enters, once; an empty one lights nothing.
    void aim(float x, float y);
    void step(int direction);          // the next item that way round, over the pages
    void change_page(int direction);   // the next page with an item on it
    void take();                       // asks for the lit item and lights the next one
    void take_all(const std::function<bool(int)>& fits);   // asks for all that fit, best first
    void refuse(int id);               // it's still there: out of the line

    [[nodiscard]] int next() const { return line_.empty() ? kNoSelection : line_.front(); }
    [[nodiscard]] int selected_id() const { return lit_ < slots_.size() ? slots_[lit_].id : kNoSelection; }
    [[nodiscard]] int selected_sector() const { return lit_ < slots_.size() ? int(lit_ % kSectorsPerPage) : kNoSelection; }
    [[nodiscard]] State state(std::size_t index) const { return index < slots_.size() ? slots_[index].state : State::Gone; }
    [[nodiscard]] std::size_t left() const;   // items not taken yet
    [[nodiscard]] std::size_t page() const { return lit_ / kSectorsPerPage; }
    [[nodiscard]] std::size_t page_count() const { return std::max<std::size_t>(1, (slots_.size() + kSectorsPerPage - 1) / kSectorsPerPage); }
    [[nodiscard]] std::size_t page_size() const;

private:
    struct Slot { int id = kNoSelection; State state = State::Here; };

    void light_next();   // the next one not asked for, else any not taken

    std::vector<Slot> slots_;
    std::vector<int> line_;
    std::size_t lit_ = 0;
    int aimed_ = kNoSelection;
    bool moved_on_ = false;  // the light went on without the stick: where it points now isn't a choice
    bool centred_ = false;   // the stick has been let go since the wheel opened
};

} // namespace d2d::client::loot_radial
