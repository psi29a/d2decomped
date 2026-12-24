// SPDX-License-Identifier: GPL-3.0-or-later
// The menus' one-line edit box (Src/D2WinEditBox.cpp): its text, caret, selection and the part of it that shows. No drawing
// and no input device: the caller measures text, asks its filter, and hands it keys, letters and the mouse in the menu's
// 800 x 600. tools/emu/editbox_session.py runs game.exe's over whole sessions.
#pragma once

#include <algorithm>
#include <cstdint>
#include <functional>
#include <string>
#include <string_view>
#include <utility>

namespace d2d::rules {

// A record of the menus' table (0x708d10): x, the bottom, the size, and where the text starts in it.
struct EditBoxPlace { int left = 0, bottom = 0, width = 0, height = 0, pad_x = 0, pad_y = 0; };
inline constexpr EditBoxPlace kNameEdit{ 318, 510, 157, 16, 8, 4 }, kAddressEdit{ 300, 268, 213, 20, 0, 0 };   // 0xcc, 0x10d

enum class EditKey { back, del, home, end, left, right, up, down, other };
enum class EditCommand { all, copy, cut, paste };

struct EditBoxView {
    std::u16string text;                                  // what shows
    int caret = 0;                                        // units into it
    int selected_from = 0, selected_to = 0;               // the selected units of it, none when equal
};

class EditBox {
public:
    using Width = std::function<int(std::u16string_view)>;
    using Allows = std::function<bool(std::u16string_view text, char16_t unit, int index)>;    // empty: no filter

    // `limit` counts the end: 16 holds 15 units.
    EditBox(const EditBoxPlace& place, int limit, Allows allows);

    void set_text(std::u16string_view text, const Width& width);
    // A typed letter: false, refused (not printable, by the filter, or no room), though a selection it would have replaced is gone.
    bool character(char16_t unit, const Width& width);
    bool command(EditCommand what, std::u16string& clipboard, const Width& width);
    void key(EditKey key, bool shift, const Width& width);
    // A press, and each frame while it's held.
    void mouse(int x, int y, std::uint32_t now_ms, bool shift, const Width& width);
    void release() { held_ = false; }
    void select_all();
    void clear_selection();

    [[nodiscard]] const std::u16string& text() const { return text_; }
    [[nodiscard]] const EditBoxPlace& place() const { return place_; }
    [[nodiscard]] bool held() const { return held_; }
    [[nodiscard]] int caret() const { return caret_; }
    [[nodiscard]] int anchor() const { return anchor_; }
    [[nodiscard]] int selection_end() const { return end_; }
    [[nodiscard]] int first() const { return first_; }
    [[nodiscard]] int last() const { return last_; }
    [[nodiscard]] EditBoxView view() const;

private:
    [[nodiscard]] int length() const { return int(text_.size()); }
    [[nodiscard]] bool selected() const { return anchor_ != -1 && anchor_ != end_; }
    [[nodiscard]] std::pair<int, int> selection() const { return { std::min(anchor_, end_), std::max(anchor_, end_) }; }
    void erase_selection();
    void show_caret(const Width& width);
    void clamp();

    EditBoxPlace place_;
    int limit_ = 0;
    Allows allows_;
    std::u16string text_;
    int caret_ = 0, anchor_ = -1, end_ = 0;               // the selection from anchor_ (-1 none) to end_
    int first_ = 0, last_ = 0;                            // the units that show
    bool held_ = false, touched_ = false;
    std::uint32_t touched_ms_ = 0;
};

// The letters a menu's box takes (FUN_00502550: the code page's printable ones).
[[nodiscard]] constexpr bool edit_printable(char16_t unit) {
    return (unit >= 0x20 && unit < 0x7f) || unit == 0x91 || unit == 0x92 || (unit >= 0xa0 && unit < 0xff) || unit > 0xff;
}

// A character's name (FUN_00430590): letters, and one - or _ in all, not first.
[[nodiscard]] bool name_edit_allows(std::u16string_view text, char16_t unit, int index);

}  // namespace d2d::rules
