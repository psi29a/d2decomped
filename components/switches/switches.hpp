// SPDX-License-Identifier: GPL-3.0-or-later
// Turn game.exe's one-dash switches into the argv CLI11 should see.
#pragma once

#include <algorithm>
#include <functional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::switches {

// `argv` is what CLI11 parses. A wired switch is renamed, and its value
// is left for CLI11. `ignored` is one warning line per known switch or
// game.exe mode word (-expand) that d2d accepted and did not translate.
struct Translated {
    std::vector<std::string> argv;
    std::vector<std::string> ignored;
};

// How many words `--name` takes as its value: 0 for a flag or an option
// the parser doesn't know. The parser's own arity, not a second list.
using ValuesTaken = std::function<int(std::string_view long_option)>;

// A CLI11 app's ValuesTaken. A template, so this header doesn't include
// CLI11: Coverity's front end crashes on it, and a file that includes it
// isn't analyzed (switches.cpp, the translation, is).
template <class App>
ValuesTaken values_taken_by(const App& app) {
    return [&app](std::string_view long_option) {
        const auto* option = app.get_option_no_throw(std::string(long_option));
        return option ? std::min(option->get_type_size_min(), option->get_items_expected_min()) : 0;
    };
}

// Call after registering the app's options. Required values of d2d's
// scalar options are copied verbatim, even when they start with a dash.
// CLI11 still handles conversion, validation and missing-value errors.
Translated translate(std::span<const std::string_view> arguments, const ValuesTaken& values_taken);

// What D2.ini beside game.exe asks for (FUN_00405450: read before the command line, the same table): d2d's options for the rows
// it has, a warning line for any other row that isn't at its default.
std::vector<std::string> ini_switches(std::string_view ini_text, std::vector<std::string>& ignored);

}  // namespace d2d::switches
