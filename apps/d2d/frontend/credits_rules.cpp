// SPDX-License-Identifier: GPL-3.0-or-later
#include "frontend/credits_rules.hpp"

#include <algorithm>
#include <cstddef>
#include <functional>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

namespace {

using Measure = std::function<int(std::u16string_view)>;

// One of the boxes as it's filled: its rows wrapped at its width (FUN_004fc9b0, FUN_004fcda0), and the row that would be at its top.
struct Column {
    std::vector<CreditsRow>& rows;
    const Measure& measure;
    int visible = 1;

    void add(std::u16string_view text, int colour = 4) {
        const auto first = text.find_first_not_of(u" \t\n\r\v\f");
        text = first == std::u16string_view::npos ? std::u16string_view{} : text.substr(first);
        while (!text.empty() && measure(text) >= kCreditsWidth) {
            std::size_t space = std::u16string_view::npos, cut = text.size();
            for (std::size_t at = 0; at < text.size(); ++at) {
                if (text[at] == u' ') space = at;
                if (measure(text.substr(0, at + 1)) < kCreditsWidth) continue;
                cut = space == std::u16string_view::npos ? at : space;
                break;
            }
            if (cut == 0 || cut >= text.size()) break;
            rows.push_back({ std::u16string(text.substr(0, cut)), colour });
            text = text.substr(cut);
            text = text.substr(std::min(text.find_first_not_of(u" \t\n\r\v\f"), text.size()));
        }
        rows.push_back({ std::u16string(text), colour });
    }
    [[nodiscard]] int top() const { return std::max(int(rows.size()) - visible, 0); }
};

bool letter(char16_t unit) { return (unit >= u'A' && unit <= u'Z') || (unit >= u'a' && unit <= u'z'); }

}  // namespace

// Each string ends at a CR or an LF and the one after it goes with it. A '*' line heads a run of names, two to a row (left,
// right) or one in the centre; anything that starts with no letter ends the credits. After a heading and after its names the
// boxes are levelled (FUN_00430ef0). A heading's '*' isn't counted off the length, so the reader takes one more step past the
// text's end: an empty row more and a levelling.
CreditsColumns credits_columns(std::u16string_view text, const std::function<int(std::u16string_view)>& measure, int font_height) {
    CreditsColumns columns;
    const int pitch = font_height + kCreditsSpace, visible = pitch > 0 ? (kCreditsHeight - pitch) / pitch + 1 : 1;
    Column left{ columns[kCreditsLeft], measure, visible }, right{ columns[kCreditsRight], measure, visible }, centre{ columns[kCreditsCentre], measure, visible };
    std::size_t cursor = 0;
    long count = long(text.size());
    const auto unit = [&](std::size_t which) { return which < text.size() ? text[which] : char16_t(0); };
    const auto take = [&] {
        const std::size_t from = std::min(cursor, text.size()), end = std::min(text.find_first_of(u"\r\n", from), text.size());
        cursor = end + 2;
        count -= long(end - from) + 2;
        return text.substr(from, end - from);
    };
    const auto level = [&] {
        while (left.top() > right.top()) right.add({});
        while (left.top() < right.top()) left.add({});
        while (centre.top() > left.top()) { left.add({}); right.add({}); }
        while (centre.top() < left.top()) centre.add({});
        for (auto* column : { &centre, &left, &right }) column->add({});
    };
    for (int row = 0; row < 50; ++row) for (auto* column : { &centre, &left, &right }) column->add({});
    while (count > 0) {
        if (unit(cursor) == u'*') {
            left.add({}); right.add({});
            ++cursor;
            centre.add(take(), 1);
        } else
            while (count > 0) {
                std::u16string_view first, second;
                if (letter(unit(cursor))) {
                    first = take();
                    if (count > 0 && unit(cursor) != u'*') second = take();
                } else count = 0;
                if (!first.empty() && !second.empty()) {
                    left.add(first);
                    right.add(second);
                } else centre.add(first);
                centre.add({});
                if (unit(cursor) == u'*') break;
            }
        level();
    }
    for (int row = 0; row < 50; ++row) centre.add({});          // FUN_00430c80
    centre.add(u"The End");
    return columns;
}

}  // namespace d2d::client
