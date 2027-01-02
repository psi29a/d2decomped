// SPDX-License-Identifier: GPL-3.0-or-later
#include "txt.hpp"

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

void ColumnAudit::note(std::string_view file, std::string_view column) {
    auto* audit = current();
    if (!audit) return;
    MissedColumn miss{ std::string(file), std::string(column) };
    if (std::ranges::find(audit->missed_, miss) == audit->missed_.end()) audit->missed_.push_back(std::move(miss));
}

auto ColumnAudit::current() -> ColumnAudit*& {
    thread_local ColumnAudit* audit = nullptr;
    return audit;
}

Table::Table(std::span<const std::byte> bytes, bool keep_all, std::string file)
: file_(std::move(file)) {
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

std::optional<std::size_t> Table::col(std::string_view name) const {
    for (std::size_t i = 0; i < cols_.size(); ++i) {
        if (cols_[i].size() != name.size()) continue;
        bool equal = true;
        for (std::size_t k = 0; k < name.size() && equal; ++k)
            equal = std::tolower((unsigned char)cols_[i][k]) == std::tolower((unsigned char)name[k]);
        if (equal) return i;
    }
    return std::nullopt;
}

std::string_view Table::get(std::size_t row, std::optional<std::size_t> column) const {
    if (!column || row >= rows_.size() || *column >= rows_[row].size()) return {};
    return rows_[row][*column];
}

std::string_view Table::get(std::size_t row, std::string_view name) const {
    const auto column = col(name);
    if (!column && !cols_.empty()) ColumnAudit::note(file_.empty() ? std::string_view(cols_[0]) : std::string_view(file_), name);
    return get(row, column);
}

}  // namespace d2d::txt
