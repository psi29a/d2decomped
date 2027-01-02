// SPDX-License-Identifier: GPL-3.0-or-later
// Skill and attribute points put down but not spent yet, for touch: spent together, or taken back. d2d's own.
#pragma once

#include <d2s_items.hpp>
#include <rules.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace d2d::client {

/** What a plan is measured against: the hero as they are now. */
struct PlanHero {
    const d2d::rules::Tables& tables;
    int cls = 0;
    const d2d::d2s::Stats& stats;
    std::array<int, 4> attributes{};              // strength, energy, dexterity, vitality, gear in
};

class PointPlan {
public:
    [[nodiscard]] bool empty() const { return total() == 0; }
    [[nodiscard]] int total() const { return stat_total() + skill_total(); }
    [[nodiscard]] int stat(int id) const { return stats_[std::size_t(id)]; }
    [[nodiscard]] int skill(int index) const { return skills_[std::size_t(index)]; }
    [[nodiscard]] int stats_left(const PlanHero& hero) const { return int(hero.stats.get(d2d::d2s::kStatPts)) - stat_total(); }
    [[nodiscard]] int skills_left(const PlanHero& hero) const { return int(hero.stats.get(d2d::d2s::kSkillPts)) - skill_total(); }

    bool add_stat(const PlanHero& hero, int id);
    bool add_skill(const PlanHero& hero, int index);
    /** Refused while another planned point leans on it. Points gone elsewhere don't stop it: a plan too large goes one by one. */
    bool take_stat(const PlanHero& hero, int id);
    bool take_skill(const PlanHero& hero, int index);
    /** The skills in an order the game takes them in, one entry a point; fewer than planned: the plan doesn't hold any more. */
    [[nodiscard]] std::vector<int> order(const PlanHero& hero) const;
    [[nodiscard]] bool holds(const PlanHero& hero) const;
    void clear() { *this = {}; }

private:
    /** How many of the planned skill points the game wouldn't take, whatever the points left. */
    [[nodiscard]] int refused(const PlanHero& hero) const;
    [[nodiscard]] int stat_total() const;
    [[nodiscard]] int skill_total() const;

    std::array<int, 4> stats_{};
    std::array<std::uint8_t, 30> skills_{};
};

}  // namespace d2d::client
