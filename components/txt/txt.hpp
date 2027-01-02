// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp reader for D2's excel .txt tables.
//
// Tab-separated, first row = column names, CRLF line ends, Latin-1. 1.14d
// ships the .txt next to the compiled .bin in the MPQs. Rows named
// "Expansion" are section separators the game drops when compiling most
// tables (they'd shift every index after them), so we drop them too, along
// with blank-first-cell rows. Magic affixes are the exception: their IDs
// count every data row, the blank "none" row 0 and the separators
// included — pass keep_all.
#pragma once

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::txt {

// A column read by name that its table doesn't have: it reads "", so a
// misspelt name in d2d, or a mod's table without the column, loads a
// plausible 0 everywhere.
struct MissedColumn {
    std::string file, column;
    friend bool operator==(const MissedColumn&, const MissedColumn&) = default;
};

// While one is alive, this thread's tables note each missed column in it.
class ColumnAudit {
public:
    ColumnAudit() : outer_(std::exchange(current(), this)) {}
    ColumnAudit(const ColumnAudit&) = delete;
    ColumnAudit& operator=(const ColumnAudit&) = delete;
    ~ColumnAudit() { current() = outer_; }

    [[nodiscard]] const std::vector<MissedColumn>& missed() const noexcept { return missed_; }
    static void note(std::string_view file, std::string_view column);

private:
    static ColumnAudit*& current();
    ColumnAudit* outer_;
    mutable std::vector<MissedColumn> missed_;   // a const audit still takes notes
};

class Table {
public:
    Table() = default;
    // file: the table's name, for a ColumnAudit's report.
    explicit Table(std::span<const std::byte> bytes, bool keep_all = false, std::string file = {});

    // A table built from its parts (a .bin read back, txtbin::read).
    Table(std::vector<std::string> columns, std::vector<std::vector<std::string>> rows, std::string file);

    [[nodiscard]] std::size_t size() const noexcept { return rows_.size(); }
    [[nodiscard]] const std::vector<std::string>& columns() const noexcept { return cols_; }

    // Column index by name, case-insensitive (weapons.txt says
    // "alternateGfx", armor.txt "alternategfx").
    [[nodiscard]] std::optional<std::size_t> col(std::string_view name) const;

    // Cell text, "" for a missing column or short row.
    [[nodiscard]] std::string_view get(std::size_t row, std::optional<std::size_t> column) const;
    // A name the table lacks reads "" and is noted in this thread's ColumnAudit; col() probes without noting.
    [[nodiscard]] std::string_view get(std::size_t row, std::string_view name) const;

private:
    void index_columns();

    struct ColumnKey { std::uint32_t folded_hash = 0, column = 0; };
    std::string                           file_;
    std::vector<std::string>              cols_;
    std::vector<ColumnKey>                by_name_;   // by hash, a name's first column first
    std::vector<std::vector<std::string>> rows_;
};

}  // namespace d2d::txt
