// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The pets a cap cuts (FUN_00575850 for each capped type, from FUN_00575900):
// past a type's cap its oldest go first (the list's head, FUN_005747b0), the
// other types' pets stay, and a type with no cap given is left. Made-up
// lists: the rule, not the game's petmax values (test_pet_caps has those).

#include <skills.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <string_view>
#include <utility>
#include <vector>

int main() try {
    using d2d::rules::pets_over_caps;
    using namespace std::string_view_literals;
    // Oldest first: skeleton, mage, skeleton, golem, skeleton, mage.
    constexpr std::array kTypes{ "skeleton"sv, "skeletonmage"sv, "skeleton"sv, "golem"sv, "skeleton"sv, "skeletonmage"sv };
    // Skeletons cut to 1: the two oldest go; the mages and the golem stay.
    assert((pets_over_caps(kTypes, std::array{ std::pair{ "skeleton"sv, 1 } }) == std::vector<std::size_t>{ 0, 2 }));
    // At or under its cap: nothing goes.
    assert(pets_over_caps(kTypes, std::array{ std::pair{ "skeleton"sv, 3 }, std::pair{ "skeletonmage"sv, 2 } }).empty());
    // Two types at once, in list order: the oldest mage and the oldest skeleton.
    assert((pets_over_caps(kTypes, std::array{ std::pair{ "skeletonmage"sv, 1 }, std::pair{ "skeleton"sv, 2 } }) == std::vector<std::size_t>{ 0, 1 }));
    // A cap of 0 takes the type's every pet; a type not listed is left.
    assert((pets_over_caps(kTypes, std::array{ std::pair{ "golem"sv, 0 } }) == std::vector<std::size_t>{ 3 }));
    assert(pets_over_caps(kTypes, std::array<std::pair<std::string_view, int>, 0>{}).empty());
    std::puts("OK: a cap cuts its type's oldest pets first, and only its type's");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_over_caps: %s\n", error.what());
    return 1;
}
