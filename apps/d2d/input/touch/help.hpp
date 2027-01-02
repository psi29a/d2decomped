// SPDX-License-Identifier: GPL-3.0-or-later
// Help under thumbs: a name beside each of the fight's controls, and a line to it wherever the player has put it.
// docs/design/controller-touch.md "Help".
#pragma once

#include "input/touch/flick.hpp"
#include "input/touch/layout.hpp"

#include <span>
#include <string_view>
#include <vector>

namespace d2d::client::touch {

/** From a note's plate to a control's rim, or from one control's to another's. */
struct HelpLine { float from_x = 0, from_y = 0, to_x = 0, to_y = 0; };

/** What a control does: its name, one line, and the controls a line goes to. */
struct HelpNote {
    std::string_view name, line;
    std::vector<Box> about;
    std::vector<HelpLine> links;                             // on from there, to others of its kind that stand apart
    std::vector<Box> instead;                                // any of these does as well, where the line to the first would cross a button
    bool stick = false;                                      // the name goes over it, as the thumb is under it
};

/** The notes for what's on the screen now, by how the second skills are reached. */
[[nodiscard]] std::vector<HelpNote> help_notes(const Layout& layout, SecondSkills way);

/** No `box` where the screen has no room for it. `row`: the name and the line beside each other, where there's only room for that. `about`: what its lines go to. */
struct HelpPlate { Box box{}; bool row = false; std::vector<HelpLine> lines; std::vector<Box> about; };
struct HelpSize { float width = 0, height = 0, row_width = 0, row_height = 0; };
/** `tidy`: no line crosses anything, and none is long. */
struct HelpPlan { std::vector<HelpPlate> plates; bool tidy = false; };
/** Where each note's plate goes, clear of every control, of the others and of Close and the title. */
[[nodiscard]] HelpPlan help_plan(const Layout& layout, std::span<const HelpNote> notes, std::span<const HelpSize> sizes);
[[nodiscard]] Box help_close();
[[nodiscard]] Box help_title();

} // namespace d2d::client::touch
