// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// test-includes: apps/d2d
// test-sources: apps/d2d/skills/point_plan.cpp
// Points planned on a touch screen: no more than there are, one skill leaning on another, and the order they're spent in.
#include "skills/point_plan.hpp"

#include <d2s_items.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <vector>

int main() try {
    using d2d::client::PlanHero;
    using d2d::client::PointPlan;
    d2d::rules::Tables tables;
    auto& skills = tables.class_skills[0];
    skills.resize(3);
    for (auto& skill : skills) skill.req_level = 1;
    skills[0].req[0] = 1;                                    // the first of the list needs the second
    skills[2].req_stat[0] = 22;                              // and the third strength
    d2d::d2s::Stats stats;
    stats.values[d2d::d2s::kSkillPts] = 3;
    stats.values[d2d::d2s::kStatPts] = 2;
    stats.values[d2d::d2s::kLevel] = 10;
    const PlanHero hero{ tables, 0, stats, { 20, 20, 20, 20 } };
    PointPlan plan;
    assert(plan.empty() && plan.holds(hero));
    assert(!plan.add_skill(hero, 0) && plan.add_skill(hero, 1) && plan.add_skill(hero, 0));
    assert(!plan.take_skill(hero, 1) && plan.skill(1) == 1);
    assert((plan.order(hero) == std::vector<int>{ 1, 0 }));
    assert(!plan.add_skill(hero, 2) && plan.add_stat(hero, 0) && plan.add_stat(hero, 0) && !plan.add_stat(hero, 3));
    assert(plan.add_skill(hero, 2) && !plan.add_skill(hero, 1) && plan.skills_left(hero) == 0 && plan.total() == 5);
    assert(!plan.take_stat(hero, 0) && plan.take_skill(hero, 2) && plan.take_stat(hero, 0) && plan.stat(0) == 1);
    // Points gone elsewhere meanwhile: the plan doesn't hold.
    stats.values[d2d::d2s::kSkillPts] = 1;
    assert(!plan.holds(hero));
    plan.clear();
    assert(plan.empty());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_point_plan: %s\n", error.what());
    return 1;
}
