// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The chat box's last lines against game.exe's (chat_history_cases.inc: tools/emu/chat_history.py inc).
#include <chat_history.hpp>

#include <cstdio>
#include <exception>
#include <iterator>
#include <string>

namespace {

struct Step { int game, move, shown; };
constexpr Step kSteps[] = {
#include "chat_history_cases.inc"
};

}  // namespace

int main() try {
    d2d::rules::ChatHistory history;
    int game = -1, wrong = 0;
    std::string box;
    for (const auto& step : kSteps) {
        if (step.game != game) {
            game = step.game;
            history = {};
            box.clear();
        }
        if (step.move > 0) history.sent(std::to_string(step.move));
        else box = step.move == -1 ? history.up() : history.down();
        const std::string theirs = step.shown == 0 ? std::string{} : std::to_string(step.shown);
        if (box == theirs) continue;
        std::printf("game %d, move %d: \"%s\", theirs \"%s\"\n", step.game, step.move, box.c_str(), theirs.c_str());
        ++wrong;
    }
    std::printf("test_chat_history: %zu steps, %d differ\n", std::size(kSteps), wrong);
    return wrong == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_chat_history: %s\n", error.what());
    return 1;
}
