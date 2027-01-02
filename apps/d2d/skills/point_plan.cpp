// SPDX-License-Identifier: GPL-3.0-or-later
#include "skills/point_plan.hpp"

#include <d2s_items.hpp>
#include <points.hpp>

#include <cstddef>
#include <numeric>
#include <utility>
#include <vector>

namespace d2d::client {

int PointPlan::stat_total() const { return std::accumulate(stats_.begin(), stats_.end(), 0); }
int PointPlan::skill_total() const { return std::accumulate(skills_.begin(), skills_.end(), 0); }

std::vector<int> PointPlan::order(const PlanHero& hero) const {
    auto levels = hero.stats.skills;
    auto attributes = hero.attributes;
    for (std::size_t id = 0; id < attributes.size(); ++id) attributes[id] += stats_[id];   // spent first
    auto left = skills_;
    std::vector<int> out;
    for (bool more = true; std::exchange(more, false);)
        for (std::size_t index = 0; index < left.size(); ++index)
            while (left[index] > 0 && d2d::rules::can_learn(hero.tables, hero.cls, int(index), levels, int(hero.stats.get(d2d::d2s::kLevel)), attributes)) {
                --left[index];
                ++levels[index];
                out.push_back(int(index));
                more = true;
            }
    return out;
}

bool PointPlan::holds(const PlanHero& hero) const {
    return stats_left(hero) >= 0 && skills_left(hero) >= 0 && refused(hero) == 0;
}

int PointPlan::refused(const PlanHero& hero) const { return skill_total() - int(order(hero).size()); }

bool PointPlan::add_stat(const PlanHero& hero, int id) {
    if (stats_left(hero) <= 0) return false;
    ++stats_[std::size_t(id)];
    return true;
}

bool PointPlan::add_skill(const PlanHero& hero, int index) {
    if (index < 0 || std::size_t(index) >= skills_.size() || skills_left(hero) <= 0) return false;
    ++skills_[std::size_t(index)];
    if (holds(hero)) return true;
    --skills_[std::size_t(index)];
    return false;
}

bool PointPlan::take_stat(const PlanHero& hero, int id) {
    auto& planned = stats_[std::size_t(id)];
    if (planned == 0) return false;
    const int before = refused(hero);
    --planned;
    if (refused(hero) <= before) return true;
    ++planned;
    return false;
}

bool PointPlan::take_skill(const PlanHero& hero, int index) {
    if (index < 0 || std::size_t(index) >= skills_.size() || skills_[std::size_t(index)] == 0) return false;
    const int before = refused(hero);
    --skills_[std::size_t(index)];
    if (refused(hero) <= before) return true;
    ++skills_[std::size_t(index)];
    return false;
}

}  // namespace d2d::client
