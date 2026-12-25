// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <lan.hpp>
#include <quest_log_send.hpp>
#include <quests.hpp>
#include <replication.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::client {

// The same act gate as ClientSession::handle's QuestNews path.
inline int lan_notice_quest(const d2d::game::Event& event, int act) {
    const auto* news = std::get_if<d2d::game::ev::QuestNews>(&event);
    if (!news || news->quest <= 0 || std::size_t(news->quest) >= d2d::rules::kQuestLogCount) return 0;
    if (!d2d::rules::quest_log_send_in_act(news->quest, act)) return 0;
    return news->quest;
}

// Per joiner, independent of the ViewEncoder. A keyframe can recover the
// notice for a quest even when its state byte hasn't changed.
struct LanQuestNotices {
    d2d::game::QuestNoticeSerials latest{};
    std::uint64_t serial = 0;

    void record(d2d::game::View& view, int act) {
        for (const auto& event : view.events)
            if (const int quest = lan_notice_quest(event, act); quest > 0) latest[std::size_t(quest)] = ++serial;
        view.quest_notices = latest;
    }
};

enum class LanViewResult { ignored, applied, disconnected };

inline constexpr char kLanHostNotAnswering[] = "the host stopped answering";

// Poll may have already read the final Save and Bye when a View fails.
template <class ReceiveView, class Save>
void drain_lan_events(std::span<d2d::net::lan::Client::Event> events, std::string& lost, ReceiveView&& receive_view, Save&& save) {
    using Type = d2d::net::lan::Client::Event::Type;
    for (auto& event : events) {
        if (event.type == Type::View) {
            if (lost.empty() && receive_view(event.view) == LanViewResult::disconnected) lost = kLanHostNotAnswering;
        } else if (event.type == Type::Save) {
            save(event.view);
        } else if (event.type == Type::Refused || event.type == Type::Lost) {
            lost = event.reason.empty() ? kLanHostNotAnswering : event.reason;
        }
    }
}

struct LanRecovery {
    bool waiting = false;
    d2d::game::QuestNoticeSerials seen{};

    // Views received with Welcome were discarded. Notice serials belong to
    // this connection, and recovery starts only if its request was sent.
    template <class Request>
    void begin_join(std::string& lost, Request&& request) {
        *this = {};
        waiting = request();
        lost = waiting ? "" : kLanHostNotAnswering;
    }

    // apply updates view and displayed as take_view does. notify uses the
    // normal quest UI path; events in this View are handled once by the caller.
    template <class Apply, class Request, class Act, class Notify>
    LanViewResult receive(std::span<const std::uint8_t> bytes, const d2d::game::View& view, d2d::rules::QuestLogStates& displayed,
                          Apply&& apply, Request&& request, Act&& act, Notify&& notify) {
        if (waiting && !d2d::game::view_is_keyframe(bytes)) return LanViewResult::ignored;
        if (!apply(bytes)) {
            waiting = request();
            return waiting ? LanViewResult::ignored : LanViewResult::disconnected;
        }
        if (waiting) {
            waiting = false;
            displayed = view.quest_log;
            const int player_act = act();
            auto pending = view.quest_notices;
            for (const auto& event : view.events)
                if (const int quest = lan_notice_quest(event, player_act); quest > 0) pending[std::size_t(quest)] = 0;
            std::vector<std::pair<std::uint64_t, int>> missed;
            for (std::size_t quest = 1; quest < pending.size(); ++quest)
                if (pending[quest] > seen[quest] && d2d::rules::quest_log_send_in_act(int(quest), player_act))
                    missed.emplace_back(pending[quest], int(quest));
            std::ranges::sort(missed);
            for (const auto& notice : missed) notify(notice.second);
        }
        seen = view.quest_notices;
        return LanViewResult::applied;
    }
};

}  // namespace d2d::client
