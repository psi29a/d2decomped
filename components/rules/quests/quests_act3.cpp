// SPDX-License-Identifier: GPL-3.0-or-later
// The traced bodies of quests_act3.hpp's functions.
#include "quests_act3.hpp"

#include "quests.hpp"

#include <optional>
#include <string_view>
#include <vector>

namespace d2d::rules {

const std::vector<GoldenBirdQuest::E> GoldenBirdQuest::kBlocks[8] = {
    { { 245, 527, true }, { 252, 528, false } },
    { { 264, 529, true } },
    { { 245, 531, false }, { 254, 534, true }, { 297, 530, false }, { 253, 532, false }, { 252, 533, false } },
    { { 245, 531, true }, { 253, 532, false }, { 252, 533, false } },
    { { 254, 534, false }, { 255, 535, false }, { 253, 536, false }, { 297, 537, false } },
    { { 254, 538, true }, { 264, 539, false }, { 245, 540, false }, { 255, 541, false } },
    { { 254, 538, false }, { 264, 539, false }, { 245, 540, false }, { 255, 541, false }, { 297, 542, false } },
    { { 245, 527, false }, { 252, 528, false } },
};

// LAB_005ba9a0 (-1 for each departing item) and FUN_005ba9e0 (one per code
// the joiner carries). A pickup or Meshif's exchange leaves the count alone.
bool GoldenBirdQuest::carrier_left(bool has_figurine, bool has_bird) {
    if (!has_figurine && !has_bird) return false;
    quest_items -= int(has_figurine) + int(has_bird);
    if (quest_items != 0 || !open || !figurine_dropped || state >= 4) return false;
    item_missing = true;
    log = 6;
    return true;
}

bool GoldenBirdQuest::join_more(bool has_figurine, bool has_bird) {
    if (!has_figurine && !has_bird) return false;
    quest_items += int(has_figurine) + int(has_bird);
    if (quest_items != 1 || !open || !item_missing) return false;
    item_missing = false;
    log = has_bird ? 3 : 1;
    return true;
}

// An item event's direct send (FUN_005b8210 -> FUN_005b81c0). The Will
// changes record +0xb to 7 when it was nonzero, then the repeated prerequisite
// test suppresses its otherwise apparent state-5 / state-6 sends
// (0x5b833a..0x5b8350).
auto KhalimQuest::pickup_log_state(QuestBits const& quest_bits, std::string_view code, const Parts& parts) -> std::optional<int> {
    if (!quest::bit(quest_bits, 0xf, 0) || quest::bit(quest_bits, kQuest, 0)) return std::nullopt;
    if (code == kWillCode) {
        if (log != 0) log = 7;
        return std::nullopt;
    }
    if (code == kFlailCode) {
        if (!parts.eye) return 1;
        if (!parts.brain) return 2;
        if (!parts.heart) return 4;
        return quest::bit(quest_bits, kQuest, 5) ? 7 : 5;
    }
    if (code == kEyeCode) {
        if (!parts.brain) return 2;
        if (!parts.flail) return 3;
        if (!parts.heart) return 4;
        return 7;
    }
    if (code == kHeartCode) {
        if (!parts.brain) return 2;
        if (!parts.flail) return 3;
        if (!parts.eye) return 1;
        return 7;
    }
    if (code == kBrainCode) {
        if (!parts.heart) return 4;
        if (!parts.flail) return 3;
        if (!parts.eye) return 1;
        return 7;
    }
    return std::nullopt;
}

const std::vector<LamEsenQuest::E> LamEsenQuest::kBlocks[5] = {
    { { 254, 549, true } },
    { { 254, 550, false }, { 255, 551, false }, { 264, 552, false }, { 252, 553, false }, { 253, 554, false }, { 245, 555, false }, { 297, 556, false } },
    { { 254, 557, false }, { 255, 558, false }, { 264, 559, false }, { 252, 560, false }, { 253, 561, false }, { 245, 562, false }, { 297, 563, false } },
    { { 254, 564, true }, { 255, 565, false }, { 264, 566, false }, { 252, 567, false }, { 253, 568, false }, { 245, 569, false }, { 297, 570, false } },
    { { 245, 569, false }, { 297, 570, false } },
};

const std::vector<BladeQuest::E> BladeQuest::kBlocks[7] = {
    { { 253, 571, true } },
    { { 254, 572, false }, { 255, 573, false }, { 264, 574, false }, { 252, 575, false }, { 253, 576, false }, { 245, 577, false }, { 297, 578, false } },
    { { 254, 579, false }, { 255, 580, false }, { 264, 581, false }, { 252, 582, false }, { 253, 583, false }, { 245, 584, false }, { 297, 585, false } },
    { { 254, 586, false }, { 255, 587, true }, { 264, 588, false }, { 253, 590, false }, { 245, 591, false }, { 297, 592, false } },
    { { 264, 588, false }, { 254, 586, false }, { 245, 591, false }, { 297, 592, false } },
    { { 264, 588, false }, { 252, 589, true }, { 254, 586, false }, { 245, 591, false }, { 297, 592, false } },
    { { 255, 593, true } },
};

const std::vector<BlackenedTempleQuest::E> BlackenedTempleQuest::kBlocks[7] = {
    { { 255, 594, true } },
    { { 254, 595, false }, { 255, 597, false }, { 264, 599, false }, { 252, 601, false }, { 253, 603, false }, { 245, 605, false }, { 297, 607, false } },
    { { 254, 596, false }, { 255, 598, false }, { 264, 600, false }, { 252, 602, false }, { 253, 604, false }, { 245, 606, false }, { 297, 608, false } },
    { { 254, 609, false }, { 255, 611, false }, { 264, 612, false }, { 252, 614, false }, { 253, 616, false }, { 245, 618, false }, { 297, 619, false } },
    { { 254, 610, false }, { 264, 613, false }, { 252, 615, false }, { 253, 617, false }, { 297, 620, false } },
    { { 254, 621, false }, { 255, 622, false }, { 264, 623, false }, { 252, 624, false }, { 253, 625, false }, { 245, 626, true }, { 297, 627, false } },
    { { 254, 621, false }, { 255, 622, false }, { 264, 623, false }, { 252, 624, false }, { 253, 625, false }, { 245, 626, false }, { 297, 627, false } },
};

const std::vector<GuardianQuest::E> GuardianQuest::kBlocks[7] = {
    { { 255, 628, true } },
    { { 254, 629, false }, { 255, 631, false }, { 264, 633, false }, { 252, 635, false }, { 253, 637, false }, { 245, 639, false }, { 297, 641, false } },
    { { 254, 630, false }, { 255, 632, false }, { 264, 634, false }, { 253, 638, false }, { 245, 640, false }, { 297, 642, false } },
    { { 254, 643, false }, { 255, 645, false }, { 264, 647, false }, { 252, 649, false }, { 253, 651, false }, { 245, 653, false }, { 297, 655, false } },
    { { 254, 644, false }, { 255, 646, false }, { 264, 648, false }, { 252, 650, false }, { 253, 652, false }, { 245, 654, false }, { 297, 656, false } },
    { { 254, 657, true }, { 255, 658, true }, { 264, 659, true }, { 252, 660, true }, { 253, 661, true }, { 245, 662, true }, { 297, 663, true } },
    { { 254, 657, false }, { 255, 658, false }, { 264, 659, false }, { 252, 660, false }, { 253, 661, false }, { 245, 662, false }, { 297, 663, false } },
};

}  // namespace d2d::rules
