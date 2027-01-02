// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Weather cycle, wind, drops, splashes, bubbles, RGB and trig against
// game.exe's own code (tools/emu/weather_cycle.py). No game data.
//   test_weather_cycle CASES   d2d's answers, to diff with the oracle's
#include <case_input.hpp>
#include <rules.hpp>
#include <weather.hpp>

#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <initializer_list>
#include <istream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>

using namespace d2d::rules;

namespace {

struct Case {
    std::string_view input;
    std::string_view want;
};

constexpr Case kCases[] = {
#include "weather_cycle_cases.inc"
};

Rng make_rng(std::uint32_t low, std::uint32_t high) {
    Rng rng;
    rng.low = low;
    rng.high = high;
    return rng;
}

std::string join_ints(std::initializer_list<std::uint64_t> vals) {
    std::string out;
    bool first = true;
    for (const auto val : vals) {
        if (!first) out.push_back(' ');
        first = false;
        out += std::to_string(val);
    }
    return out;
}

std::string join_signed(std::initializer_list<std::int64_t> vals) {
    std::string out;
    bool first = true;
    for (const auto val : vals) {
        if (!first) out.push_back(' ');
        first = false;
        out += std::to_string(val);
    }
    return out;
}

std::string answer(std::string_view line) {
    std::istringstream row{ std::string(line) };
    std::string kind;
    if (!(row >> kind)) throw std::invalid_argument("empty weather_cycle case");

    auto read_u32 = [&](std::uint32_t& out) {
        std::int64_t raw = 0;
        if (!d2d::test::read_in(row, raw, std::int64_t{ 0 }, std::int64_t{ 0xFFFFFFFFLL })) {
            throw std::invalid_argument("invalid u32 in weather_cycle case");
        }
        out = std::uint32_t(raw);
    };

    std::string out;
    if (kind == "trig") {
        int angle = 0;
        if (!d2d::test::read_in(row, angle, -10000, 10000)) throw std::invalid_argument("trig angle");
        out = join_ints({
            std::bit_cast<std::uint32_t>(sin512(angle)),
            std::bit_cast<std::uint32_t>(cos512(angle)),
        });
    } else if (kind == "rgb") {
        int day_kind = 0;
        int size = 0;
        if (!d2d::test::read_in(row, day_kind, 0, 3) || !d2d::test::read_in(row, size, 0, 7)) {
            throw std::invalid_argument("rgb bounds");
        }
        const int tone = flake_tone(day_kind, size);
        const auto rain = rain_rgb(day_kind, tone);
        const auto snow = snow_rgb(tone);
        out = join_ints({
            std::uint64_t(tone), rain[0], rain[1], rain[2], snow[0], snow[1], snow[2],
        });
    } else if (kind == "join") {
        std::uint32_t seed_lo = 0;
        std::uint32_t seed_hi = 0;
        int level = 0;
        int act = 0;
        read_u32(seed_lo);
        read_u32(seed_hi);
        if (!d2d::test::read_in(row, level, 0, 200) || !d2d::test::read_in(row, act, 0, 4)) {
            throw std::invalid_argument("join bounds");
        }
        Rain rain;
        auto rng = make_rng(seed_lo, seed_hi);
        rain.join(rng, level, act);
        out = join_ints({
            std::uint64_t(rain.full_base), std::uint64_t(rain.snow ? 1 : 0),
            std::uint64_t(rain.big ? 1 : 0), std::uint64_t(rain.held ? 1 : 0),
            std::uint64_t(rain.state), std::uint64_t(rain.density),
            std::uint64_t(rain.target), std::uint64_t(rain.wind),
            std::uint64_t(rain.wind_to), std::uint64_t(rain.wind_left),
            std::uint64_t(rain.strike_left), std::uint64_t(rain.wind_low),
            std::uint64_t(rain.wind_span), rng.low, rng.high,
        });
    } else if (kind == "decide") {
        int is_snow = 0, big = 0, held = 0, ltng = 0, drops = 0, level = 0, act = 0, forced = 0;
        std::uint32_t seed_lo = 0, seed_hi = 0;
        if (!d2d::test::read_in(row, is_snow, 0, 1) || !d2d::test::read_in(row, big, 0, 1)
            || !d2d::test::read_in(row, held, 0, 1) || !d2d::test::read_in(row, ltng, 0, 1)
            || !d2d::test::read_in(row, drops, 0, 64) || !d2d::test::read_in(row, level, 0, 200)
            || !d2d::test::read_in(row, act, 0, 4) || !d2d::test::read_in(row, forced, 0, 1)) {
            throw std::invalid_argument("decide bounds");
        }
        read_u32(seed_lo);
        read_u32(seed_hi);
        Rain rain;
        rain.snow = is_snow != 0;
        rain.big = big != 0;
        rain.held = held != 0;
        rain.lightning = ltng != 0;
        rain.drops.resize(std::size_t(drops));
        auto rng = make_rng(seed_lo, seed_hi);
        rain.decide(rng, level, act, forced != 0);
        out = join_ints({
            std::uint64_t(rain.snow ? 1 : 0), std::uint64_t(rain.big ? 1 : 0),
            std::uint64_t(rain.held ? 1 : 0), std::uint64_t(rain.state),
            std::uint64_t(rain.density), std::uint64_t(rain.target),
            std::uint64_t(rain.wind), std::uint64_t(rain.wind_to),
            std::uint64_t(rain.wind_left), std::uint64_t(rain.strike_left),
            std::uint64_t(rain.wind_low), std::uint64_t(rain.wind_span),
            std::uint64_t(rain.lightning ? 1 : 0), rain.drops.size(),
            rng.low, rng.high,
        });
    } else if (kind == "reassign") {
        int is_snow = 0, drops = 0, splashes = 0, bubbles = 0, level = 0, act = 0;
        std::uint32_t seed_lo = 0, seed_hi = 0;
        if (!d2d::test::read_in(row, is_snow, 0, 1) || !d2d::test::read_in(row, drops, 0, 64)
            || !d2d::test::read_in(row, splashes, 0, 64) || !d2d::test::read_in(row, bubbles, 0, 64)
            || !d2d::test::read_in(row, level, 0, 200) || !d2d::test::read_in(row, act, 0, 4)) {
            throw std::invalid_argument("reassign bounds");
        }
        read_u32(seed_lo);
        read_u32(seed_hi);
        Rain rain;
        rain.snow = is_snow != 0;
        rain.drops.resize(std::size_t(drops));
        rain.splashes.resize(std::size_t(splashes));
        rain.bubbles.resize(std::size_t(bubbles));
        auto rng = make_rng(seed_lo, seed_hi);
        rain.reassign(rng, level, act);
        out = join_ints({
            std::uint64_t(rain.snow ? 1 : 0), std::uint64_t(rain.big ? 1 : 0),
            std::uint64_t(rain.held ? 1 : 0), std::uint64_t(rain.state),
            std::uint64_t(rain.density), std::uint64_t(rain.target),
            std::uint64_t(rain.wind), std::uint64_t(rain.wind_to),
            rain.drops.size(), rain.splashes.size(), rain.bubbles.size(), rng.low, rng.high,
        });
    } else if (kind == "set_off") {
        int ltng = 0, flash = 0, second = 0, heard = 0;
        if (!d2d::test::read_in(row, ltng, 0, 1) || !d2d::test::read_in(row, flash, 0, 10)
            || !d2d::test::read_in(row, second, 0, 1) || !d2d::test::read_in(row, heard, 0, 1)) {
            throw std::invalid_argument("set_off bounds");
        }
        Rain rain;
        rain.lightning = ltng != 0;
        rain.flash = flash;
        rain.second = second != 0;
        rain.heard = heard != 0;
        rain.set_off();
        out = join_ints({
            std::uint64_t(rain.lightning ? 1 : 0), std::uint64_t(rain.flash),
            std::uint64_t(rain.second ? 1 : 0), std::uint64_t(rain.heard ? 1 : 0),
        });
    } else if (kind == "enter") {
        int held = 0, init_state = 0, init_density = 0, init_target = 0, ltng = 0, is_snow = 0;
        int next_state = 0, level = 0, act = 0;
        std::uint32_t seed_lo = 0, seed_hi = 0;
        if (!d2d::test::read_in(row, held, 0, 1) || !d2d::test::read_in(row, init_state, 0, 3)
            || !d2d::test::read_in(row, init_density, 0, 256) || !d2d::test::read_in(row, init_target, 0, 256)
            || !d2d::test::read_in(row, ltng, 0, 1) || !d2d::test::read_in(row, is_snow, 0, 1)
            || !d2d::test::read_in(row, next_state, 0, 3) || !d2d::test::read_in(row, level, 0, 200)
            || !d2d::test::read_in(row, act, 0, 4)) {
            throw std::invalid_argument("enter bounds");
        }
        read_u32(seed_lo);
        read_u32(seed_hi);
        Rain rain;
        rain.held = held != 0;
        rain.state = init_state;
        rain.density = init_density;
        rain.target = init_target;
        rain.lightning = ltng != 0;
        rain.snow = is_snow != 0;
        auto rng = make_rng(seed_lo, seed_hi);
        rain.enter(rng, next_state, level, act);
        out = join_ints({
            std::uint64_t(rain.state), std::uint64_t(rain.density),
            std::uint64_t(rain.target), std::uint64_t(rain.snow ? 1 : 0),
            std::uint64_t(rain.held ? 1 : 0), std::uint64_t(rain.wind),
            std::uint64_t(rain.wind_to), std::uint64_t(rain.wind_low),
            std::uint64_t(rain.wind_span), std::uint64_t(rain.lightning ? 1 : 0),
            rng.low, rng.high,
        });
    } else if (kind == "full") {
        int is_snow = 0, init_target = 0, ltng = 0, level = 0;
        std::uint32_t seed_lo = 0, seed_hi = 0;
        if (!d2d::test::read_in(row, is_snow, 0, 1) || !d2d::test::read_in(row, init_target, 0, 256)
            || !d2d::test::read_in(row, ltng, 0, 1) || !d2d::test::read_in(row, level, 0, 200)) {
            throw std::invalid_argument("full bounds");
        }
        read_u32(seed_lo);
        read_u32(seed_hi);
        Rain rain;
        rain.snow = is_snow != 0;
        rain.target = init_target;
        rain.lightning = ltng != 0;
        auto rng = make_rng(seed_lo, seed_hi);
        rain.full(rng, level);
        out = join_ints({
            std::uint64_t(rain.density), std::uint64_t(rain.target),
            std::uint64_t(rain.wind), std::uint64_t(rain.wind_to),
            std::uint64_t(rain.wind_low), std::uint64_t(rain.wind_span),
            std::uint64_t(rain.lightning ? 1 : 0), rng.low, rng.high,
        });
    } else if (kind == "drop") {
        int is_snow = 0, big = 0, width = 0, height = 0, day_type = 0;
        std::uint32_t seed_lo = 0, seed_hi = 0;
        if (!d2d::test::read_in(row, is_snow, 0, 1) || !d2d::test::read_in(row, big, 0, 1)
            || !d2d::test::read_in(row, width, 100, 4096) || !d2d::test::read_in(row, height, 100, 4096)
            || !d2d::test::read_in(row, day_type, 0, 3)) {
            throw std::invalid_argument("drop bounds");
        }
        read_u32(seed_lo);
        read_u32(seed_hi);
        Rain rain;
        rain.snow = is_snow != 0;
        rain.big = big != 0;
        auto rng = make_rng(seed_lo, seed_hi);
        const auto created = rain.drop(rng, width, height, day_type);
        out = join_signed({
            created.x, created.y, created.bottom, rain.snow ? created.size : created.len, created.speed, created.phase, created.wait,
            rain.snow ? flake_tone(day_type, created.size) : created.tone,
            std::int64_t(rng.low), std::int64_t(rng.high),
        });
    } else if (kind == "splash") {
        int is_bubble = 0, shift_x = 0, shift_y = 0, steps = 0;
        std::uint32_t seed_lo = 0, seed_hi = 0;
        if (!d2d::test::read_in(row, is_bubble, 0, 1) || !d2d::test::read_in(row, shift_x, -100, 100)
            || !d2d::test::read_in(row, shift_y, -100, 100) || !d2d::test::read_in(row, steps, 0, 50)) {
            throw std::invalid_argument("splash bounds");
        }
        read_u32(seed_lo);
        read_u32(seed_hi);
        Rain rain;
        rain.centre = true;
        rain.splash_frames = { 1, 1, 6, 6 };
        rain.bubble_frames = { 1, 1, 8, 1 };
        rain.splash_pass = is_bubble == 0;
        rain.bubble_pass = is_bubble != 0;
        rain.threshold = 1000;
        auto rng = make_rng(seed_lo, seed_hi);
        rain.floor(rng, 100, 200);
        for (int step = 0; step < steps; ++step) {
            if (is_bubble != 0) {
                rain.tick_bubbles(shift_x, shift_y);
            } else {
                rain.state = 0;
                rain.left = 100;
                rain.density = 0;
                rain.wind_left = 100;
                rain.tick(rng, 800, 600, shift_x, shift_y, 0, 1, 0);
            }
        }
        const auto& list = is_bubble != 0 ? rain.bubbles : rain.splashes;
        if (list.empty()) {
            out = join_signed({ 0, 0, 0, 0, 0, 0, std::int64_t(rng.low), std::int64_t(rng.high) });
        } else {
            const auto& item = list.front();
            out = join_signed({
                std::int64_t(list.size()), item.x, item.y, item.kind, item.frame, item.wait,
                std::int64_t(rng.low), std::int64_t(rng.high),
            });
        }
    } else if (kind == "tick") {
        int n_ticks = 0, level = 0, act = 0, mud = 0, day_type = 0;
        int width = 0, height = 0, shift_x = 0, shift_y = 0;
        std::uint32_t seed_lo = 0, seed_hi = 0;
        if (!d2d::test::read_in(row, n_ticks, 1, 500) || !d2d::test::read_in(row, level, 0, 200)
            || !d2d::test::read_in(row, act, 0, 4) || !d2d::test::read_in(row, mud, 0, 1)
            || !d2d::test::read_in(row, day_type, 0, 3) || !d2d::test::read_in(row, width, 100, 4096)
            || !d2d::test::read_in(row, height, 100, 4096) || !d2d::test::read_in(row, shift_x, -100, 100)
            || !d2d::test::read_in(row, shift_y, -100, 100)) {
            throw std::invalid_argument("tick bounds");
        }
        read_u32(seed_lo);
        read_u32(seed_hi);
        Rain rain;
        rain.splash_frames = { 1, 1, 6, 6 };
        rain.bubble_frames = { 1, 1, 8, 1 };
        auto rng = make_rng(seed_lo, seed_hi);
        rain.join(rng, level, act);
        for (int step = 0; step < n_ticks; ++step) {
            rain.tick(rng, width, height, shift_x, shift_y, day_type, level, act);
            if (mud != 0) rain.tick_bubbles(shift_x, shift_y);
        }
        out = join_ints({
            std::uint64_t(rain.state), std::uint64_t(rain.left),
            std::uint64_t(rain.length), std::uint64_t(rain.target),
            std::uint64_t(rain.density), std::bit_cast<std::uint32_t>(rain.volume()),
            std::uint64_t(rain.wind), std::uint64_t(rain.wind_to),
            std::uint64_t(rain.wind_left), std::uint64_t(rain.strike_left),
            std::uint64_t(rain.flash), std::uint64_t(rain.sway),
            rain.drops.size(), rain.splashes.size(), rain.bubbles.size(),
            rng.low, rng.high,
        });
    } else {
        throw std::invalid_argument("unknown weather_cycle case kind: " + kind);
    }
    if (!(row >> std::ws).eof()) throw std::invalid_argument("trailing fields in weather_cycle case");
    return out;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc == 2) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error(std::string("cannot open ") + argv[1]);
        std::string line;
        while (std::getline(input, line)) {
            if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
            std::puts(answer(line).c_str());
        }
        if (input.bad()) throw std::runtime_error(std::string("failed reading ") + argv[1]);
        return 0;
    }
    if (argc != 1) throw std::invalid_argument("usage: test_weather_cycle [CASES]");
    int differ = 0;
    for (const auto& entry : kCases) {
        const auto got = answer(entry.input);
        if (got != entry.want) {
            std::fprintf(stderr, "FAIL: %.*s\n  got : %s\n  want: %.*s\n",
                         int(entry.input.size()), entry.input.data(), got.c_str(),
                         int(entry.want.size()), entry.want.data());
            ++differ;
        }
    }
    std::printf("%zu cases, %d differ\n", std::size(kCases), differ);
    return differ == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_weather_cycle: %s\n", error.what());
    return 1;
}
