// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: txt
// txt::Table finds a column by name in any case, the first of two alike.
#include <txt.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <span>
#include <string>
#include <string_view>
#include <utility>

namespace {

void check(const d2d::txt::Table& table) {
    assert(table.col("alternateGfx") == 1u && table.col("ALTERNATEGFX") == 1u);
    assert(table.col("code") == 0u);                                            // not the second "Code"
    assert(table.col("") == 3u);
    assert(!table.col("cod") && !table.col("codes") && !table.col("missing"));
    assert(table.get(0, "altErnategfx") == "b" && table.get(0, "missing").empty());
}

}  // namespace

int main() try {
    constexpr std::string_view kText = "Code\talternategfx\tcode\t\nA\tb\tc\td\n";
    d2d::txt::Table parsed(std::as_bytes(std::span(kText)));
    check(parsed);
    check(d2d::txt::Table({ "Code", "alternategfx", "code", "" }, { { "A", "b", "c", "d" } }, "built.txt"));

    const d2d::txt::Table copied = parsed;
    const d2d::txt::Table moved = std::move(parsed);
    check(copied);
    check(moved);
    assert(!d2d::txt::Table{}.col("Code"));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
