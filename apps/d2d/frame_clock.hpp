// SPDX-License-Identifier: GPL-3.0-or-later
// The frame clock main's loop draws by and the session ticks the World from (determinism.md,
// "The one game-visible clock"), behind one seam so a run can hand the loop another time source.
// No SDL here: main passes the wall clock in, so a test can pass a fake one.
//   WallClock      today's behaviour: milliseconds since the loop started, read from the wall.
//   SteppingClock  one World tick (40 ms) a frame, whatever the wall says: a headless run that
//                  doesn't depend on how fast the host is (--frame-clock stepping).
#pragma once

#include <cstdint>
#include <memory>
#include <optional>
#include <string>
#include <string_view>

namespace d2d::client {

constexpr std::uint32_t kFrameTickMs = 40;   // the World's fixed step (rules::GameClock::kTickMs)

class FrameClock {
public:
    FrameClock() = default;
    FrameClock(const FrameClock&) = delete;
    FrameClock& operator=(const FrameClock&) = delete;
    virtual ~FrameClock() = default;

    // The frame's time in ms; called once a frame, where the loop used to read the wall clock.
    virtual std::uint32_t now_ms() = 0;
    // When an event stamped `wall_ms` (SDL's ms) came, on this clock; 0 where only frames have a time.
    [[nodiscard]] virtual std::uint32_t at(std::uint64_t) const { return 0; }
};

class WallClock final : public FrameClock {
public:
    using Read = std::uint64_t (*)();   // SDL_GetTicks: ms since SDL started

    explicit WallClock(Read read) : read_(read), start_(read()) {}
    std::uint32_t now_ms() override { return std::uint32_t(read_() - start_); }
    [[nodiscard]] std::uint32_t at(std::uint64_t wall_ms) const override { return std::uint32_t(wall_ms - start_); }

private:
    Read read_;
    std::uint64_t start_;
};

class SteppingClock final : public FrameClock {
public:
    std::uint32_t now_ms() override { return ms_ += kFrameTickMs; }

private:
    std::uint32_t ms_ = 0;
};

// --frame-clock: "stepping" is headless only (a window's frames are paced by the display). The refusal's
// text, or nothing.
inline std::optional<std::string> frame_clock_refusal(std::string_view mode, bool headless) {
    if (mode == "stepping" && !headless) return "--frame-clock stepping needs --headless: a window's frames are paced by the display.";
    return std::nullopt;
}

// The clock for a --frame-clock value: "stepping", else the wall (read through `wall`, SDL_GetTicks in main).
inline std::unique_ptr<FrameClock> make_frame_clock(std::string_view mode, WallClock::Read wall) {
    if (mode == "stepping") return std::make_unique<SteppingClock>();
    return std::make_unique<WallClock>(wall);
}

}  // namespace d2d::client
