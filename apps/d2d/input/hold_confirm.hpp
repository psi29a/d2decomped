// SPDX-License-Identifier: GPL-3.0-or-later
// A controller hold that confirms one action. A short press of an eligible
// item clicks on release. Leaving the item or the context cancels, and that
// release does not click. A finished hold does not click either, and the
// button has to come up before another hold. A button that is already down
// when the item becomes eligible does not start one. With `twice` a second
// press on the same item, soon after the first, is the hold instead.
#pragma once

namespace d2d::client::hold_confirm {

enum class Step { Idle, Pending, Click, Act };

struct Hold {
    static constexpr float kTwiceSeconds = 0.35f;
    float delay = 0.35f;
    bool twice = false;
    [[nodiscard]] float fraction() const { return twice || !armed || cancelled || delay <= 0.f ? 0.f : time / delay < 1.f ? time / delay : 1.f; }

    Step step(bool edge, bool held, bool eligible, int item_id, int context_id, float seconds) {
        if (twice) return step_twice(edge, held, eligible, item_id, context_id, seconds);
        if (!held) {
            const bool click = armed && !fired && !cancelled && item_id == item && context_id == context;
            clear();
            return click ? Step::Click : Step::Idle;
        }
        if (edge) {
            clear();
            if (!eligible) return Step::Idle;
            armed = true;
            item = item_id;
            context = context_id;
            return Step::Pending;
        }
        if (!armed || cancelled || fired) return Step::Idle;
        if (!eligible || item_id != item || context_id != context) {
            cancelled = true;
            return Step::Idle;
        }
        if (seconds > 0.f) time += seconds;
        if (time >= delay) {
            fired = true;
            return Step::Act;
        }
        return Step::Pending;
    }

    void clear() {
        const float kept_delay = delay;
        const bool kept_twice = twice;
        *this = Hold{};
        delay = kept_delay;
        twice = kept_twice;
    }

    int item = -1;
    int context = 0;
    float time = 0.f;
    bool armed = false;
    bool fired = false;
    bool cancelled = false;

private:
    // The first press waits, up or down, for a second; none in time and it was a click.
    Step step_twice(bool edge, bool held, bool eligible, int item_id, int context_id, float seconds) {
        const bool same = armed && item_id == item && context_id == context;
        if (armed && !fired && !same) clear();
        if (edge && eligible) {
            if (same && !fired) { fired = true; return Step::Act; }
            clear();
            armed = true;
            item = item_id;
            context = context_id;
            return Step::Pending;
        }
        if (fired) { if (!held) clear(); return Step::Idle; }
        if (!armed) return Step::Idle;
        if (seconds > 0.f) time += seconds;
        if (time < kTwiceSeconds) return Step::Pending;
        clear();
        return Step::Click;
    }
};

}  // namespace d2d::client::hold_confirm
