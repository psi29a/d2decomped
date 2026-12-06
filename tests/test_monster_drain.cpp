// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A monster's drains on a player (FUN_0057c6c0 -> FUN_0057c420, FUN_0057aa60, FUN_0057aaa0), as
// tools/emu/monster_drain.py ran game.exe on made-up records (tests/monster_drain_cases.inc), against
// rules::drain_hit: the striker's heal and the target's mana and stamina. The target's life checks the
// record's total, which takes the life drain with the physical (FUN_0057c1e0 for a monster striker).

#include <combat.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <iterator>

namespace {
// `physical life mana stamina target_life target_mana target_stamina striker_life striker_max`, then the
// target's life, mana, stamina and the striker's life after; 256ths.
constexpr const char* kCases[] = {
#include "monster_drain_cases.inc"
};
}   // namespace

int main() try {
    static_assert(std::size(kCases) == 4000);
    int healed = 0;
    for (const char* line : kCases) {
        long long physical = 0, life = 0, mana = 0, stamina = 0, target_life = 0, target_mana = 0, target_stamina = 0, striker_life = 0,
                  striker_max = 0, life_after = 0, mana_after = 0, stamina_after = 0, striker_after = 0;
        const int read = std::sscanf(line, "%lld %lld %lld %lld %lld %lld %lld %lld %lld %lld %lld %lld %lld", &physical, &life, &mana, &stamina,
                                     &target_life, &target_mana, &target_stamina, &striker_life, &striker_max, &life_after, &mana_after,
                                     &stamina_after, &striker_after);
        assert(read == 13);
        d2d::rules::StruckBlow blow;
        blow.life_drain_fine = int(life); blow.mana_drain_fine = int(mana); blow.stamina_drain_fine = int(stamina);
        const auto hit = d2d::rules::drain_hit(std::min(physical, target_life), blow, target_mana, target_stamina);
        const std::int64_t striker = std::min<std::int64_t>(striker_life + hit.heal, striker_max);
        std::int64_t left = target_life;
        if (physical + life > 0 && (left -= physical + life) < 0x100) left = 0;   // a total of 0 takes nothing (0x57c855)
        if (left != life_after || hit.mana != mana_after || hit.stamina != stamina_after || striker != striker_after) {
            std::fprintf(stderr, "monster_drain: %s: d2d %lld %lld %lld %lld\n", line, static_cast<long long>(left), static_cast<long long>(hit.mana),
                         static_cast<long long>(hit.stamina), static_cast<long long>(striker));
            return 1;
        }
        if (striker_after > striker_life) ++healed;
    }
    assert(healed > 100);
    std::puts("monster drain: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_monster_drain: %s\n", error.what());
    return 1;
}
