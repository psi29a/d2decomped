// SPDX-License-Identifier: GPL-3.0-or-later
// Pure, bounded potion summary for the touch HUD.
#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <utility>

namespace d2d::client::touch {

enum class PotionKind { None, Healing, Mana, Rejuvenation };
enum class PotionPlace { Belt, Inventory, Other };

struct PotionEntry {
    std::string_view code;
    PotionPlace place = PotionPlace::Other;
    int box = -1; // Native Item::column: belt boxes 0..15, four columns at 0..3.
    int id = -1;
};

struct PotionSummary {
    int healing = 0;
    int mana = 0;
    int rejuvenation = 0;
    std::optional<int> strongest_healing_slot;
    std::optional<int> strongest_mana_slot;
    std::optional<int> strongest_rejuvenation_slot;
};

[[nodiscard]] inline PotionKind touch_potion_kind(std::string_view code) {
    if (code == "hp1" || code == "hp2" || code == "hp3" || code == "hp4" || code == "hp5") return PotionKind::Healing;
    if (code == "mp1" || code == "mp2" || code == "mp3" || code == "mp4" || code == "mp5") return PotionKind::Mana;
    if (code == "rvs" || code == "rvl") return PotionKind::Rejuvenation;
    return PotionKind::None; // Includes antidote, thawing and stamina potions.
}

[[nodiscard]] inline int touch_potion_tier(std::string_view code) {
    if (code.size() == 3 && (code[0] == 'h' || code[0] == 'm') && code[1] == 'p' && code[2] >= '1' && code[2] <= '5') return code[2] - '0';
    if (code == "rvs") return 1;
    if (code == "rvl") return 2;
    return 0;
}

/**
 * Summarize potion stock from belt entries only. The consumable in each column
 * is the first item in input order whose native Item::column equals that
 * slot, matching rules::drink_belt's exact column comparison. Deeper rows
 * (boxes 4..15) count as stock but are not consumed until moved upward.
 * Ties within each potion kind resolve to the lowest slot (0..3).
 */
[[nodiscard]] inline PotionSummary summarize_touch_potions(std::span<const PotionEntry> entries) {
    PotionSummary result;
    std::array<std::string_view, 4> top_code{};
    std::array<bool, 4> has_top{};
    std::array<bool, 16> occupied{};
    for (const auto& entry : entries) {
        if (entry.place != PotionPlace::Belt || entry.box < 0 || entry.box >= 16) continue;
        if (occupied[std::size_t(entry.box)]) continue;
        occupied[std::size_t(entry.box)] = true;
        const auto kind = touch_potion_kind(entry.code);
        if (kind == PotionKind::Healing) ++result.healing;
        if (kind == PotionKind::Mana) ++result.mana;
        if (kind == PotionKind::Rejuvenation) ++result.rejuvenation;
        if (entry.box < 4 && !has_top[std::size_t(entry.box)]) {
            has_top[std::size_t(entry.box)] = true;
            top_code[std::size_t(entry.box)] = entry.code;
        }
    }
    int best_healing_tier = 0, best_mana_tier = 0, best_rejuvenation_tier = 0;
    const auto offer = [&](std::optional<int>& slot_of, int& best, int slot, int tier) {
        if (tier > best) { best = tier; slot_of = slot; }
    };
    for (int slot = 0; slot < 4; ++slot) {
        const auto code = top_code[std::size_t(slot)];
        const int tier = touch_potion_tier(code);
        switch (touch_potion_kind(code)) {
            case PotionKind::Healing: offer(result.strongest_healing_slot, best_healing_tier, slot, tier); break;
            case PotionKind::Mana: offer(result.strongest_mana_slot, best_mana_tier, slot, tier); break;
            case PotionKind::Rejuvenation: offer(result.strongest_rejuvenation_slot, best_rejuvenation_tier, slot, tier); break;
            case PotionKind::None: break;
        }
    }
    return result;
}

/** What to do about a belt drink: keep the belt full from the bag with the same kind, whatever its size. */
class BeltRefill {
public:
    static constexpr std::uint32_t kWaitMs = 2000;            // a joined game's drink shows after its trip

    /** `slot`'s potion is about to be drunk. */
    void drunk(std::span<const PotionEntry> entries, int slot, std::uint32_t now_ms) {
        for (const auto& entry : entries)
            if (entry.place == PotionPlace::Belt && entry.box == slot) { code_ = entry.code; id_ = entry.id; since_ = now_ms; return; }
    }
    /** The bag's potion to put in the belt now, by its id, or -1: once the drunk one has gone. */
    [[nodiscard]] int next(std::span<const PotionEntry> entries, std::uint32_t now_ms) {
        if (code_.empty()) return -1;
        if (now_ms - since_ > kWaitMs) { code_.clear(); return -1; }
        for (const auto& entry : entries) if (entry.id == id_) return -1;
        const std::string code = std::exchange(code_, {});
        const auto kind = touch_potion_kind(code);
        int best = -1, best_rank = 0;
        for (const auto& entry : entries) {
            if (entry.place != PotionPlace::Inventory) continue;
            const int rank = entry.code == code ? 100 : kind != PotionKind::None && touch_potion_kind(entry.code) == kind ? touch_potion_tier(entry.code) : 0;
            if (rank > best_rank) { best_rank = rank; best = entry.id; }
        }
        return best;
    }
    void clear() { code_.clear(); }

private:
    std::string code_;
    int id_ = -1;
    std::uint32_t since_ = 0;
};

/** Whether a potion would undo what ails the hero now: an antidote's poison, a thawing potion's cold. */
[[nodiscard]] inline bool cures(std::string_view code, bool poisoned, bool frozen) { return (poisoned && code == "yps") || (frozen && code == "wms"); }

} // namespace d2d::client::touch
