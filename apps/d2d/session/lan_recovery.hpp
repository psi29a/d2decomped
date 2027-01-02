// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <game_clock.hpp>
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

// Only these panel events have a persistent host interaction to recover.
inline bool lan_stash_event(const d2d::game::Event& event) {
    const auto* open = std::get_if<d2d::game::ev::OpenUI>(&event);
    return open && open->kind == d2d::game::ev::OpenUI::stash;
}

inline const d2d::game::ev::ServiceResult* lan_orifice_event(const d2d::game::Event& event) {
    const auto* reply = std::get_if<d2d::game::ev::ServiceResult>(&event);
    if (!reply || (reply->kind != 0 && reply->kind != 1 && reply->kind != 4 && reply->kind != 5)) return nullptr;
    return reply;
}

// Keep the latest panel event across discarded Views. Reservations and
// stash state come from the host player; stale opens cannot be replayed.
struct LanPanelHistory {
    d2d::game::LanPanelEvents latest{};
    std::uint64_t serial = 0;
    const d2d::game::Level* level = nullptr;

    void record(d2d::game::View& view, bool stash_open, int orifice) {
        if (std::exchange(level, view.level) != view.level) latest = {};
        for (const auto& event : view.events) {
            if (lan_stash_event(event)) latest.stash = ++serial;
            if (const auto* reply = lan_orifice_event(event)) {
                latest.orifice = ++serial;
                latest.orifice_npc = reply->npc;
                latest.orifice_kind = reply->kind;
            }
        }
        if (!stash_open) latest.stash = 0;
        if ((latest.orifice_kind == 0 || latest.orifice_kind == 4) && latest.orifice_npc != orifice) latest.orifice = 0;
        view.lan_panels = latest;
    }
};

// A delta View that moved our map of the host's clock (HostClock::follow's resync) left the times it didn't carry on
// the old one: only a whole View puts them on the new.
inline bool lan_times_stale(const d2d::rules::HostClock& before, const d2d::rules::HostClock& after, std::span<const std::uint8_t> bytes) {
    return before.set && before.to_ours != after.to_ours && !d2d::game::view_is_keyframe(bytes);
}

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
    d2d::game::LanPanelEvents seen_panels{};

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
    template <class Apply, class Request, class Act, class Notify, class RecoverPanel>
    LanViewResult receive(std::span<const std::uint8_t> bytes, const d2d::game::View& view, d2d::rules::QuestLogStates& displayed,
                          Apply&& apply, Request&& request, Act&& act, Notify&& notify, RecoverPanel&& recover_panel) {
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
            // Ordinary events from the replacement View still run once.
            const auto& panels = view.lan_panels;
            if (panels.stash > seen_panels.stash && std::ranges::none_of(view.events, lan_stash_event))
                recover_panel(d2d::game::ev::OpenUI{ d2d::game::ev::OpenUI::stash });
            if (panels.orifice > seen_panels.orifice && std::ranges::none_of(view.events, lan_orifice_event))
                recover_panel(d2d::game::ev::ServiceResult{ panels.orifice_npc, panels.orifice_kind });
        }
        seen = view.quest_notices;
        seen_panels = view.lan_panels;
        return LanViewResult::applied;
    }
};

}  // namespace d2d::client
