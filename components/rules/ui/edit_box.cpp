// SPDX-License-Identifier: GPL-3.0-or-later
#include "edit_box.hpp"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>

namespace d2d::rules {

bool name_edit_allows(std::u16string_view text, char16_t unit, int index) {
    if ((unit >= u'A' && unit <= u'Z') || (unit >= u'a' && unit <= u'z')) return true;
    return (unit == u'-' || unit == u'_') && index != 0 && text.find_first_of(u"-_") == std::u16string_view::npos;
}

EditBox::EditBox(const EditBoxPlace& place, int limit, Allows allows) : place_(place), limit_(limit), allows_(std::move(allows)) {}

void EditBox::select_all() { anchor_ = 0; end_ = length(); }
void EditBox::clear_selection() { anchor_ = -1; end_ = 0; }

void EditBox::erase_selection() {
    const auto [low, high] = selection();
    text_.erase(std::size_t(low), std::size_t(high - low));
    caret_ = std::min(low, length());
    clear_selection();
}

// game.exe leaves an empty selection where it was as the text under it goes, and a later paste goes in there, past the end
// (bugs.md 167): never here.
void EditBox::clamp() {
    caret_ = std::clamp(caret_, 0, length());
    anchor_ = std::min(anchor_, length());
    end_ = std::min(end_, length());
}

// FUN_004fe7c0: the part of the text that shows, so that the caret is in it, with room for its bar at the end.
void EditBox::show_caret(const Width& width) {
    clamp();
    const std::u16string_view text = text_;
    const int bar = width(u"_"), count = length();
    const bool at_end = caret_ == count;
    int room = place_.width - 2 * place_.pad_x;
    const auto span = [&](int first, int last) { return width(text.substr(std::size_t(first), std::size_t(std::max(last + 1 - first, 0)))); };
    const auto tail = [&](int first) { return width(text.substr(std::size_t(first))); };
    if (width(text) + (at_end ? bar : 0) <= room) {
        first_ = 0; last_ = count - 1;
        return;
    }
    if (at_end) room -= bar;
    const auto grow = [&] {
        last_ = first_ + 1;
        while (last_ < count && span(first_, last_) < room) ++last_;
        --last_;
    };
    if (caret_ > last_) {
        last_ = caret_; first_ = caret_ - 1;
        while (first_ != 0 && span(first_, last_) < room) --first_;
        ++first_;
    } else if (caret_ <= first_ + 1) {
        first_ = std::max(caret_ - 1, 0);
        grow();
    } else if (tail(first_) < room) {
        last_ = count - 1; first_ = std::max(count - 2, 0);
        while (first_ != 0 && tail(first_) < room) --first_;
        ++first_;
    } else grow();
}

// FUN_004ffe10, FUN_004ff5a0: the caret to its end; the selection stays.
void EditBox::set_text(std::u16string_view text, const Width& width) {
    text_ = text.substr(0, std::size_t(std::max(limit_ - 1, 0)));
    caret_ = length();
    show_caret(width);
}

// FUN_004feae0.
bool EditBox::character(char16_t unit, const Width& width) {
    if (!edit_printable(unit) || (allows_ && !allows_(text_, unit, caret_))) return false;
    if (selected()) erase_selection();
    if (length() >= limit_ - 1) return false;
    text_.insert(std::size_t(caret_), 1, unit);
    ++caret_;
    clear_selection();
    show_caret(width);
    return true;
}

// FUN_004feae0's 1, 3, 0x16 and 0x18. A paste is all or nothing: too long, or, with a filter, a letter it refuses.
bool EditBox::command(EditCommand what, std::u16string& clipboard, const Width& width) {
    if (what == EditCommand::paste) {
        if (selected()) erase_selection();
        if (length() + int(clipboard.size()) > limit_ - 1) return false;
        for (std::size_t each = 0; allows_ && each < clipboard.size(); ++each)
            if (!edit_printable(clipboard[each]) || !allows_(text_, clipboard[each], caret_ + int(each))) return false;
        std::u16string pasted = clipboard;
        std::erase_if(pasted, [](char16_t unit) { return unit == u'\r' || unit == u'\n'; });
        const int index = anchor_ == -1 ? caret_ : anchor_;
        text_.insert(std::size_t(index), pasted);
        caret_ = index + int(pasted.size());
        clear_selection();
    } else if (what == EditCommand::all) select_all();
    else if (selected()) {
        const auto [low, high] = selection();
        clipboard = text_.substr(std::size_t(low), std::size_t(high - low));
        if (what == EditCommand::cut) erase_selection();
    }
    show_caret(width);
    return true;
}

// FUN_004ff050.
void EditBox::key(EditKey key, bool shift, const Width& width) {
    const bool erases = key == EditKey::back || key == EditKey::del, moves = !erases && key != EditKey::other;
    bool erased = false, extends = shift && moves;
    if (erases && selected()) {
        erase_selection();
        erased = true;
    } else if (moves && !shift) clear_selection();
    else if (moves && anchor_ == -1) anchor_ = end_ = caret_;
    switch (key) {
        case EditKey::back: if (!erased && caret_ > 0) text_.erase(std::size_t(--caret_), 1); break;
        case EditKey::del: if (!erased && caret_ < length()) text_.erase(std::size_t(caret_), 1); break;
        case EditKey::home: case EditKey::up: caret_ = 0; break;
        case EditKey::end: case EditKey::down: caret_ = length(); break;
        case EditKey::left: extends = extends && caret_ > 0; caret_ = std::max(caret_ - 1, 0); break;
        case EditKey::right: extends = extends && caret_ < length(); caret_ = std::min(caret_ + 1, length()); break;
        case EditKey::other: break;
    }
    if (extends) end_ = caret_;
    show_caret(width);
}

// FUN_004ffbf0. A press puts the caret after the letters left of it, one within 300 ms of the last touch selects all; Shift or a
// drag selects from the caret before; a drag past an end of the box moves the caret one on.
void EditBox::mouse(int x, int y, std::uint32_t now_ms, bool shift, const Width& width) {
    x -= place_.left + place_.pad_x;
    y -= place_.bottom - place_.height;
    const bool across = x >= -place_.pad_x && x < place_.width - place_.pad_x, inside = across && y > 0 && y < place_.height;
    const bool twice = touched_ && now_ms - touched_ms_ < 300;
    touched_ = true;
    touched_ms_ = now_ms;
    if (inside && !held_ && twice) {
        select_all();
        return;
    }
    if (held_ || inside) {
        if (held_ && !across) {
            caret_ = x < 0 ? std::max(caret_ - 1, 0) : std::max(std::min(caret_ + 1, length() - 1), 0);
            show_caret(width);
        }
        const auto shown = std::u16string_view(text_).substr(std::size_t(std::clamp(first_, 0, length())));
        int count = 1;
        while (width(shown.substr(0, std::size_t(count))) < x && count <= int(shown.size())) ++count;
        const int before = std::exchange(caret_, first_ + count - 1);
        if (!shift && !held_) clear_selection();
        else {
            if (anchor_ == -1) anchor_ = before;
            end_ = caret_;
        }
        clamp();
    }
    held_ = true;
}

EditBoxView EditBox::view() const {
    const int first = std::clamp(first_, 0, length()), last = std::clamp(last_ + 1, first, length());
    const auto [low, high] = selected() ? selection() : std::pair{ 0, 0 };
    const auto within = [&](int index) { return std::clamp(index, first, last) - first; };
    return { text_.substr(std::size_t(first), std::size_t(last - first)), std::clamp(caret_ - first, 0, last - first), within(low), within(high) };
}

}  // namespace d2d::rules
