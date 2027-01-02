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
    const auto skill = [&](bool add, int index) { return add ? plan.add_skill(hero, index) : plan.take_skill(hero, index); };
    const auto stat = [&](bool add, int id) { return add ? plan.add_stat(hero, id) : plan.take_stat(hero, id); };
    bool done = skill(true, 0);
    assert(!done);
    done = skill(true, 1);
    assert(done);
    done = skill(true, 0);
    assert(done);
    done = skill(false, 1);
    assert(!done && plan.skill(1) == 1);
    assert((plan.order(hero) == std::vector<int>{ 1, 0 }));
    done = skill(true, 2);
    assert(!done);
    for (const bool left : { true, true, false }) {
        done = stat(true, left ? 0 : 3);
        assert(done == left);
    }
    done = skill(true, 2);
    assert(done);
    done = skill(true, 1);
    assert(!done && plan.skills_left(hero) == 0 && plan.total() == 5);
    done = stat(false, 0);
    assert(!done);
    done = skill(false, 2);
    assert(done);
    done = stat(false, 0);
    assert(done && plan.stat(0) == 1);
    // Points gone elsewhere meanwhile: the plan doesn't hold.
    stats.values[d2d::d2s::kSkillPts] = 1;
    assert(!plan.holds(hero));
    plan.clear();
    assert(plan.empty());
    // And it goes down one by one, still in the order the skills lean on each other.
    stats.values[d2d::d2s::kSkillPts] = 5;
    stats.values[d2d::d2s::kStatPts] = 4;
    for (const int index : { 1, 0, 1, 0, 0 }) { done = skill(true, index); assert(done); }
    for (int point = 0; point < 4; ++point) { done = stat(true, 3); assert(done); }
    stats.values[d2d::d2s::kSkillPts] = 1;
    stats.values[d2d::d2s::kStatPts] = 1;
    done = skill(false, 1);
    assert(done);
    done = skill(false, 1);
    assert(!done && plan.skill(1) == 1);
    for (int point = 0; point < 3; ++point) { done = skill(false, 0); assert(done); }
    for (int point = 0; point < 3; ++point) { done = stat(false, 3); assert(done); }
    assert(plan.holds(hero) && plan.skill(1) == 1 && plan.stat(3) == 1);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_point_plan: %s\n", error.what());
    return 1;
}
