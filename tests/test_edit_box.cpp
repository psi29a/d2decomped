// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The menus' edit box (rules::EditBox) step by step against game.exe's (edit_box_cases.inc: tools/emu/editbox_session.py inc,
// made-up letter widths): a character's name and the TCP/IP address, typed, keyed, clicked, dragged and pasted into. Then
// what d2d does where game.exe slips, and what shows.
#include <edit_box.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <optional>
#include <string>
#include <string_view>

using d2d::rules::EditBox;
using d2d::rules::EditCommand;
using d2d::rules::EditKey;

namespace {

enum class Step { text, letter, paste, key, mouse, release };

struct Case {
    int session, box;
    Step step;
    int value, x, y;
    std::uint32_t now;
    int shift;
    std::string_view pasted;
    int answer;
    std::string_view text;
    int caret, anchor, end, first, last, held;
};
constexpr Case kCases[] = {
#include "edit_box_cases.inc"
};

int width(std::u16string_view text) {
    int sum = 0;
    for (const char16_t unit : text) sum += 7 + int(unit & 0xff) * 5 % 11;
    return sum;
}

std::u16string wide(std::string_view text) {
    std::u16string units;
    for (const char letter : text) units += char16_t(static_cast<unsigned char>(letter));
    return units;
}

EditKey key_of(int code) {
    switch (code) {
        case 0x08: return EditKey::back;
        case 0x2e: return EditKey::del;
        case 0x24: return EditKey::home;
        case 0x23: return EditKey::end;
        case 0x25: return EditKey::left;
        case 0x26: return EditKey::up;
        case 0x27: return EditKey::right;
        case 0x28: return EditKey::down;
        default: return EditKey::other;
    }
}

EditBox box_of(int which) {
    return which == 0 ? EditBox(d2d::rules::kNameEdit, 0x10, d2d::rules::name_edit_allows) : EditBox(d2d::rules::kAddressEdit, 0x100, {});
}

}  // namespace

int main() try {
    std::optional<EditBox> box;
    int session = -1, checked = 0;
    std::u16string clipboard;
    for (const auto& row : kCases) {
        if (row.session != session) {
            box.emplace(box_of(row.box));
            session = row.session;
        }
        int answer = 1;
        switch (row.step) {
            case Step::text: box->set_text(wide(row.pasted), width); break;
            case Step::letter:
                if (row.value == 1) answer = box->command(EditCommand::all, clipboard, width);
                else if (row.value == 3) answer = box->command(EditCommand::copy, clipboard, width);
                else if (row.value == 0x18) answer = box->command(EditCommand::cut, clipboard, width);
                else answer = box->character(char16_t(row.value), width);
                break;
            case Step::paste:
                clipboard = wide(row.pasted);
                answer = box->command(EditCommand::paste, clipboard, width);
                break;
            case Step::key: box->key(key_of(row.value), row.shift != 0, width); break;
            case Step::mouse: box->mouse(row.x, row.y, row.now, row.shift != 0, width); break;
            case Step::release: box->release(); break;
        }
        if (answer != row.answer || box->text() != wide(row.text) || box->caret() != row.caret || box->anchor() != row.anchor || box->selection_end() != row.end
            || box->first() != row.first || box->last() != row.last || box->held() != (row.held != 0)) {
            std::printf("session %d step %d: d2d answers %d, %zu units, caret %d, selection %d..%d, shows %d..%d, held %d\n", row.session, checked, answer, box->text().size(), box->caret(),
                        box->anchor(), box->selection_end(), box->first(), box->last(), int(box->held()));
            return 1;
        }
        ++checked;
    }

    // An empty selection left behind goes with the text it was in: a paste then stays in the text (game.exe's goes past it).
    box.emplace(box_of(0));
    box->set_text(u"abc", width);
    box->key(EditKey::left, true, width);
    box->key(EditKey::right, true, width);
    for (int letter = 0; letter < 3; ++letter) box->key(EditKey::back, false, width);
    clipboard = u"xy";
    const bool pasted = box->command(EditCommand::paste, clipboard, width);
    assert(pasted && box->text() == u"xy" && box->caret() == 2);

    // What shows: the selection and the caret as places in it.
    box->select_all();
    const auto view = box->view();
    assert(view.text == u"xy" && view.selected_from == 0 && view.selected_to == 2 && view.caret == 2);
    clipboard.clear();
    const bool cut = box->command(EditCommand::cut, clipboard, width);
    assert(cut && clipboard == u"xy" && box->text().empty());
    std::printf("OK: %d steps as game.exe's edit box\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_edit_box: %s\n", error.what());
    return 1;
}
