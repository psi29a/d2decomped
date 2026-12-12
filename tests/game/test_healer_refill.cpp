// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// A healer's talk (FUN_00578e70 -> FUN_00578d30 for Akara, Malah, Atma, Fara, Jamella and Ormus)
// sets life, mana and stamina to their maxima when one is below (0x578d6c, 0x578d9c, 0x578dce).
// healer_refill_cases.inc is game.exe's own code run by tools/emu/healer_refill.py. `--heal-stats CASES`:
// one line per case `id life maxlife mana maxmana stamina maxstamina` (256ths), the answer
// `id life mana stamina maxlife maxmana maxstamina` as `healer_refill.py game CASES` prints game.exe's.

#include <d2s_items.hpp>
#include <points.hpp>

#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <sstream>
#include <string>
#include <string_view>

namespace {

using Row = std::array<std::int64_t, 6>;   // life, maxlife, mana, maxmana, stamina, maxstamina

Row healed(const Row& given) {
    using namespace d2d::d2s;
    Stats stats;
    const std::array<int, 6> ids{ kLife, kMaxLife, kMana, kMaxMana, kStamina, kMaxStamina };
    for (std::size_t i = 0; i < ids.size(); ++i) stats.values[std::size_t(ids[i])] = given[i];
    d2d::rules::heal(stats);
    return { stats.values[kLife], stats.values[kMaxLife], stats.values[kMana], stats.values[kMaxMana], stats.values[kStamina], stats.values[kMaxStamina] };
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1) {
        if (std::string_view(argv[1]) != "--heal-stats" || argc < 3) {
            std::printf("SKIP: modes are none and `--heal-stats CASES` (see tools/emu/healer_refill.py)\n");
            return D2D_TEST_SKIPPED;
        }
        std::ifstream cases(argv[2]);
        if (!cases) { std::printf("test_healer_refill: cannot read %s\n", argv[2]); return 1; }
        std::string line;
        while (std::getline(cases, line)) {
            std::istringstream record(line);
            std::string id, extra;
            Row given{};
            if (!(record >> id)) continue;
            if (!(record >> given[0] >> given[1] >> given[2] >> given[3] >> given[4] >> given[5]) || (record >> extra)) {
                std::printf("test_healer_refill: bad case line: %s\n", line.c_str());
                return 1;
            }
            const Row got = healed(given);
            std::printf("%s %lld %lld %lld %lld %lld %lld\n", id.c_str(), static_cast<long long>(got[0]), static_cast<long long>(got[2]),
                        static_cast<long long>(got[4]), static_cast<long long>(got[1]), static_cast<long long>(got[3]), static_cast<long long>(got[5]));
        }
        return 0;
    }
    struct Case { std::int64_t life, max_life, mana, max_mana, stamina, max_stamina, want_life, want_mana, want_stamina; };
    constexpr Case cases[] = {
#include "healer_refill_cases.inc"
    };
    for (const auto& row : cases) {
        const Row got = healed({ row.life, row.max_life, row.mana, row.max_mana, row.stamina, row.max_stamina });
        assert(got[0] == row.want_life && got[2] == row.want_mana && got[4] == row.want_stamina);
        assert(got[1] == row.max_life && got[3] == row.max_mana && got[5] == row.max_stamina);   // the maxima do not move
    }
    std::printf("OK: %zu healer talks leave life, mana and stamina as FUN_00578d30\n", sizeof(cases) / sizeof(cases[0]));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_healer_refill: %s\n", error.what());
    return 1;
}
