// SPDX-License-Identifier: GPL-3.0-or-later
#include "items/item_compare.hpp"

#include <colour_text.hpp>
#include <item_text.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdlib>
#include <format>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {

struct Property {
    std::string text, shape;                                 // the shape: each number, its sign with it, as '#'
    std::vector<int> numbers;
};

bool digit(char letter) { return letter >= '0' && letter <= '9'; }

Property property_of(std::string text) {
    Property out;
    for (std::size_t at = 0; at < text.size();) {
        const bool sign = (text[at] == '+' || text[at] == '-') && at + 1 < text.size() && digit(text[at + 1]) && (at == 0 || !digit(text[at - 1]));
        if (!sign && !digit(text[at])) { out.shape += text[at++]; continue; }
        const std::size_t start = at++;
        while (at < text.size() && digit(text[at])) ++at;
        out.shape += '#';
        out.numbers.push_back(std::atoi(text.substr(start, at - start).c_str()));
    }
    out.text = std::move(text);
    return out;
}

// The line's own value: the middle of what stands after its label.
std::optional<double> value_of(std::span<const d2d::game::TextLine> lines, std::string_view label) {
    for (const auto& line : lines) {
        const auto text = d2d::tbl::plain_text(line.text);
        if (label.empty() || !text.starts_with(label)) continue;
        const Property value = property_of(text.substr(label.size()));
        const std::vector<int>& numbers = value.numbers;
        if (numbers.empty()) return std::nullopt;
        return (double(std::abs(numbers.front())) + double(std::abs(numbers.back()))) / 2;
    }
    return std::nullopt;
}

// The whole line that starts with `label`, the label alone without one.
std::string line_of(std::span<const d2d::game::TextLine> lines, std::string_view label) {
    for (const auto& line : lines)
        if (auto text = d2d::tbl::plain_text(line.text); text.starts_with(label)) return text;
    return std::string(label);
}

std::vector<Property> properties_of(std::span<const d2d::game::TextLine> lines, std::span<const std::string> labels) {
    std::vector<Property> out;
    for (const auto& line : lines.subspan(std::min<std::size_t>(1, lines.size()))) {   // the name is first, a magic item's in blue too
        auto text = d2d::tbl::plain_text(line.text);
        if (line.colour != d2d::game::kTextBlue || text.empty()) continue;
        if (std::ranges::any_of(labels, [&](const auto& label) { return !label.empty() && text.starts_with(label); })) continue;
        out.push_back(property_of(std::move(text)));
    }
    return out;
}

// `shape` with its one number as `change`.
std::string changed(const std::string& shape, int change) {
    const auto spot = shape.find('#');
    return shape.substr(0, spot) + std::format("{:+}", change) + shape.substr(spot + 1);
}

}  // namespace

std::vector<ItemDifference> item_differences(std::span<const d2d::game::TextLine> now, std::span<const d2d::game::TextLine> worn, std::span<const std::string> labels,
                                             std::span<const std::string> less_is_better) {
    const auto helps = [&](const Property& property, int change) {
        return (change > 0) != std::ranges::any_of(less_is_better, [&](const auto& words) { return !words.empty() && property.shape.contains(words); });
    };
    const auto good = [&](const Property& property) { return property.numbers.size() != 1 || helps(property, property.numbers.front()); };
    std::vector<ItemDifference> out;
    for (const auto& label : labels) {
        const auto new_value = value_of(now, label), old_value = value_of(worn, label);
        if (!new_value && !old_value) continue;
        const double change = new_value.value_or(0) - old_value.value_or(0);
        if (std::abs(change) < .5) continue;
        const auto gain = std::format("{:+}", std::round(change * 2) / 2);
        out.push_back({ label + " " + gain, change > 0, line_of(worn, label), gain });
    }
    const auto gained = properties_of(now, labels);
    auto lost = properties_of(worn, labels);
    for (const auto& property : gained) {
        const auto same = std::ranges::find(lost, property.shape, &Property::shape);
        if (same == lost.end()) { out.push_back({ property.text, good(property), property.text, "new" }); continue; }
        if (property.numbers.size() == 1) {
            const int change = property.numbers.front() - same->numbers.front();
            if (change != 0) out.push_back({ changed(property.shape, change), helps(property, change), same->text, std::format("{:+}", change) });
        } else if (property.numbers != same->numbers) {
            out.push_back({ property.text, true, property.text, "new" });
            continue;                                        // the worn one's stays, as lost
        }
        lost.erase(same);
    }
    for (const auto& property : lost) out.push_back({ "Lose: " + property.text, !good(property), property.text, "lost" });
    return out;
}

}  // namespace d2d::client
