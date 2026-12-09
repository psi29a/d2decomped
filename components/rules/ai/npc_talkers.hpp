// SPDX-License-Identifier: GPL-3.0-or-later
// The players talking to an NPC (its talker list, MonsterAI.cpp).
// docs/research/re/town-npcs.md "The talker list".
#pragma once

#include <vector>

namespace d2d::rules {

// What a talk's start reads before it lists the talker (FUN_00572c10).
struct TalkGate {
    bool interacting = false;  // the talker is with another unit already
    bool dying = false;        // the NPC is in mode DT or DD
    bool busy = false;         // the talker's in a trade, holds an item, ...
    bool talks = true;         // the NPC's class has MonStats' interact bit
    bool cain_done = false;    // Tristram's Cain, his talk over
};

// A talk start's answer: listed now, refused, or nothing to add (the
// talker's listed already, or the NPC doesn't talk).
enum class Join { added, refused, kept };

// One NPC's talkers, the newest first; each joined (0) or chatting (1).
struct NpcTalkers {
    struct Talker { int id = 0; int state = 0; };
    std::vector<Talker> talkers;

    // A talk's start: lists `id` joined unless the gate says no.
    Join add(int id, const TalkGate& gate);
    // C->S 0x2f: a joined talker starts chatting. True when it did.
    bool mark(int id);
    // C->S 0x30: the talker's talk ends. `reset`: it was listed;
    // `gambles_go`: it was chatting and no one's left, so the vendor's
    // gamble list goes.
    struct Ended { bool reset = false, gambles_go = false; };
    Ended end(int id);
    // Drops the talker's first entry, if any.
    void remove(int id);
    [[nodiscard]] int count() const;
    [[nodiscard]] bool any() const;
    [[nodiscard]] bool has(int id) const;
    // The NPC goes: every talker, newest first, then none.
    std::vector<int> clear();
};

}  // namespace d2d::rules
