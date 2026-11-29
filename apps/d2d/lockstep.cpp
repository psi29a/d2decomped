// SPDX-License-Identifier: GPL-3.0-or-later
#include "lockstep.hpp"
#include <devctl.hpp>
#include <gamedata.hpp>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <stdexcept>
#include <string>
#include <vector>

namespace d2d::lockstep {

namespace {
constexpr std::uint32_t kTickMs = 40;       // the world's fixed step (25 Hz)
constexpr std::uint32_t kDrawEveryMs = 100; // real-time draw cadence while time-scaled (10 fps)
}

Clock& clock() {
    static Clock instance;
    return instance;
}

std::uint32_t advance(std::uint32_t real_ms) {
    Clock& clk = clock();
    ++clk.frames;
    clk.stepping_frame = false;
    clk.draw_frame = true;
    const std::uint32_t real_dt = real_ms - clk.last_real;
    clk.last_real = real_ms;
    if (clk.lockstep) {
        if (clk.pending > 0) {
            clk.virt_ms += kTickMs;
            --clk.pending;
            ++clk.stepped;
            clk.stepping_frame = true;
            // Lockstep never draws on its own: the frame only advances the simulation. `step n render` draws every
            // step frame; a screenshot request (shot_fn) draws the next frame and answers from it.
            clk.draw_frame = clk.render_steps || bool(clk.shot_fn);
        } else {
            clk.draw_frame = bool(clk.shot_fn);
        }
    } else {
        clk.carry += double(real_dt) * clk.scale;
        const auto whole = std::uint32_t(clk.carry);
        clk.carry -= whole;
        clk.virt_ms += whole;
        if (clk.scale > 1.0) {
            clk.draw_frame = real_ms - clk.last_draw_real >= kDrawEveryMs;
            if (clk.draw_frame) clk.last_draw_real = real_ms;
        }
    }
    return clk.virt_ms;
}

bool pace() {
    const Clock& clk = clock();
    if (clk.lockstep) return !clk.stepping_frame;
    return clk.scale <= 1.0;
}

void after_frame(d2d::devctl::Channel& channel) {
    Clock& clk = clock();
    if (!clk.reply_due || clk.pending > 0) return;
    clk.reply_due = false;
    channel.reply("frame=" + std::to_string(clk.frames) + " game_ms=" + std::to_string(clk.virt_ms) +
                  " tick=" + std::to_string(clk.virt_ms / kTickMs) + "\nok\n");
}

static std::string state_line(const Clock& clk) {
    char scale[32];
    std::snprintf(scale, sizeof scale, "%g", clk.scale);
    return std::string("lockstep=") + (clk.lockstep ? "1" : "0") + " scale=" + scale + " frame=" + std::to_string(clk.frames) +
           " stepped=" + std::to_string(clk.stepped) + " game_ms=" + std::to_string(clk.virt_ms) + " tick=" + std::to_string(clk.virt_ms / kTickMs) +
           " pending=" + std::to_string(clk.pending) + " render_steps=" + (clk.render_steps ? "1" : "0") + "\nok\n";
}

void register_verbs(d2d::devctl::Channel& channel) {
    channel.on("clock", [](const std::vector<std::string>&) { return state_line(clock()); });
    channel.on("lockstep", [](const std::vector<std::string>& args) -> std::string {
        Clock& clk = clock();
        if (args.size() < 2 || (args[1] != "on" && args[1] != "off")) throw std::runtime_error("usage: lockstep on|off");
        clk.lockstep = args[1] == "on";
        d2d::game::wait_for_level_builds = clk.lockstep;
        clk.pending = 0;
        return state_line(clk);
    });
    channel.on("timescale", [](const std::vector<std::string>& args) -> std::string {
        Clock& clk = clock();
        const double scale = args.size() > 1 ? std::atof(args[1].c_str()) : 0;
        if (!(scale > 0 && scale <= 1000)) throw std::runtime_error("usage: timescale <x>, 0 < x <= 1000");
        clk.scale = scale;
        return state_line(clk);
    });
    channel.on("step", [&channel](const std::vector<std::string>& args) -> std::string {
        Clock& clk = clock();
        if (!clk.lockstep) throw std::runtime_error("not in lockstep mode (lockstep on)");
        const long count = args.size() > 1 ? std::atol(args[1].c_str()) : 1;
        if (count < 1 || count > 100000000) throw std::runtime_error("usage: step <n> [render]");
        clk.render_steps = args.size() > 2 && args[2] == "render";
        clk.pending = std::uint64_t(count);
        clk.reply_due = true;
        channel.defer();
        return {};
    });
}

}  // namespace d2d::lockstep
