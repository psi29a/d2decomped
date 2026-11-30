// SPDX-License-Identifier: GPL-3.0-or-later
// Bounded input for a test's oracle mode (tests/README.md "Moves, a caught
// main, bounded input"): a number from argv or a case line, checked against
// its range before it sizes a loop or indexes anything. Coverity's untrusted
// loop bound and untrusted value findings are these checks missing.
#pragma once

#include <charconv>
#include <istream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>

namespace d2d::test {

// The most cases an oracle mode runs in one go (its SEED N's N).
inline constexpr int kMaxCases = 1'000'000;

// argv's number in [low, high], decimal or 0x hex. Anything else throws
// std::invalid_argument, which the test's main catches and prints.
template <class Number>
Number arg_in(std::string_view text, Number low = std::numeric_limits<Number>::min(),
              Number high = std::numeric_limits<Number>::max()) {
    std::string_view digits = text;
    int base = 10;
    if (digits.starts_with("0x") || digits.starts_with("0X")) {
        digits.remove_prefix(2);
        base = 16;
    }
    Number value{};
    const auto [end, error] = std::from_chars(digits.data(), digits.data() + digits.size(), value, base);
    if (digits.empty() || error != std::errc{} || end != digits.data() + digits.size() || value < low || value > high)
        throw std::invalid_argument("'" + std::string(text) + "' isn't a number in " + std::to_string(low) + ".." +
                                    std::to_string(high));
    return value;
}

// One field of a case line into value: false, value untouched, when it's
// missing or outside [low, high].
template <class Number>
bool read_in(std::istream& fields, Number& value, Number low, Number high) {
    Number read{};
    if (!(fields >> read) || read < low || read > high) return false;
    value = read;
    return true;
}

// One case line into `fields`, blank lines skipped: false at the input's
// end; a line with a field missing or unreadable, or one too many, throws
// std::invalid_argument (a truncated oracle file is no pass).
template <class... Fields>
bool read_case(std::istream& input, Fields&... fields) {
    std::string line;
    while (std::getline(input, line)) {
        if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
        std::istringstream row(line);
        if (!(row >> ... >> fields) || !(row >> std::ws).eof()) throw std::invalid_argument("a malformed case line: " + line);
        return true;
    }
    if (input.bad()) throw std::runtime_error("the case file can't be read");
    return false;
}

}  // namespace d2d::test
