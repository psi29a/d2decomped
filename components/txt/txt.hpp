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

#include <algorithm>
#include <cctype>
#include <cstddef>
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
    static void note(std::string_view file, std::string_view column) {
        auto* audit = current();
        if (!audit) return;
        MissedColumn miss{ std::string(file), std::string(column) };
        if (std::ranges::find(audit->missed_, miss) == audit->missed_.end()) audit->missed_.push_back(std::move(miss));
    }

private:
    static ColumnAudit*& current() {
        thread_local ColumnAudit* audit = nullptr;
        return audit;
    }
    ColumnAudit* outer_;
    mutable std::vector<MissedColumn> missed_;   // a const audit still takes notes
};

class Table {
public:
    Table() = default;
    // file: the table's name, for a ColumnAudit's report.
    explicit Table(std::span<const std::byte> bytes, bool keep_all = false, std::string file = {}) : file_(std::move(file)) {
        std::string_view all(reinterpret_cast<const char*>(bytes.data()), bytes.size());
        bool header = true;
        while (!all.empty()) {
            const auto newline = all.find('\n');
            auto line = all.substr(0, newline);
            all = newline == all.npos ? std::string_view{} : all.substr(newline + 1);
            if (!line.empty() && line.back() == '\r') line.remove_suffix(1);
            if (line.empty()) continue;
            std::vector<std::string> cells;
            for (std::size_t at = 0;;) {
                const auto tab = line.find('\t', at);
                cells.emplace_back(line.substr(at, tab == line.npos ? line.npos : tab - at));
                if (tab == line.npos) break;
                at = tab + 1;
            }
            if (header) { cols_ = std::move(cells); header = false; continue; }
            if (!keep_all && (cells[0] == "Expansion" || cells[0].empty())) continue;
            rows_.push_back(std::move(cells));
        }
    }

    // A table built from its parts (a .bin read back, txtbin::read).
    Table(std::vector<std::string> columns, std::vector<std::vector<std::string>> rows, std::string file)
        : file_(std::move(file)), cols_(std::move(columns)), rows_(std::move(rows)) {}

    [[nodiscard]] std::size_t size() const noexcept { return rows_.size(); }
    [[nodiscard]] const std::vector<std::string>& columns() const noexcept { return cols_; }

    // Column index by name, case-insensitive (weapons.txt says
    // "alternateGfx", armor.txt "alternategfx").
    [[nodiscard]] std::optional<std::size_t> col(std::string_view name) const {
        for (std::size_t i = 0; i < cols_.size(); ++i) {
            if (cols_[i].size() != name.size()) continue;
            bool equal = true;
            for (std::size_t k = 0; k < name.size() && equal; ++k)
                equal = std::tolower((unsigned char)cols_[i][k]) == std::tolower((unsigned char)name[k]);
            if (equal) return i;
        }
        return std::nullopt;
    }

    // Cell text, "" for a missing column or short row.
    [[nodiscard]] std::string_view get(std::size_t row, std::optional<std::size_t> column) const {
        if (!column || row >= rows_.size() || *column >= rows_[row].size()) return {};
        return rows_[row][*column];
    }
    // A name the table lacks reads "" and is noted in this thread's ColumnAudit; col() probes without noting.
    [[nodiscard]] std::string_view get(std::size_t row, std::string_view name) const {
        const auto column = col(name);
        if (!column && !cols_.empty()) ColumnAudit::note(file_.empty() ? std::string_view(cols_[0]) : std::string_view(file_), name);
        return get(row, column);
    }

private:
    std::string                           file_;
    std::vector<std::string>              cols_;
    std::vector<std::vector<std::string>> rows_;
};

}  // namespace d2d::txt
