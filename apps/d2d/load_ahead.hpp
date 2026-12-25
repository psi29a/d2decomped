// SPDX-License-Identifier: GPL-3.0-or-later
// Files read and unpacked on a thread of their own before a frame needs them: an area's
// monsters, what they look and sound like, while the player is still walking to it (session/preload.cpp).
#pragma once

#include <log.hpp>

#include <condition_variable>
#include <cstddef>
#include <deque>
#include <exception>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace d2d::client {

template <class Value>
class LoadAhead {
public:
    struct Ready {
        std::shared_ptr<const Value> value;                // null: missing or broken
        std::size_t bytes = 0;
    };
    // Both run on the store's thread, so what they read with is the store's alone.
    using Load = std::function<Ready(const std::string& path)>;
    using Files = std::function<std::vector<std::string>()>;

    LoadAhead(Load load, std::size_t most_unused_bytes);
    ~LoadAhead();
    LoadAhead(const LoadAhead&) = delete;
    LoadAhead& operator=(const LoadAhead&) = delete;

    // The files to have ready, the soonest needed first, in place of the last call's. One
    // neither in use nor in the new list goes.
    void want(std::vector<Files> soonest_first);
    // Null: not ready, and the store leaves that file to the caller.
    [[nodiscard]] std::shared_ptr<const Value> take(const std::string& path);
    // Until the list is done or the unused ones are at their most.
    void wait();

private:
    void run();
    void replace_queue(std::unique_lock<std::mutex>& held);
    void load_next(std::unique_lock<std::mutex>& held);
    [[nodiscard]] std::size_t unused_bytes() const;
    [[nodiscard]] bool can_load() const { return !queue_.empty() && unused_bytes() < most_unused_bytes_; }

    Load load_;
    std::size_t most_unused_bytes_;
    std::mutex mutex_;
    std::condition_variable work_, done_;
    std::optional<std::vector<Files>> wanted_;             // not looked at yet
    std::deque<std::string> queue_;
    std::optional<std::string> loading_;
    std::map<std::string, Ready> ready_;
    std::set<std::string> left_to_caller_;
    bool idle_ = true, stopping_ = false;
    std::thread thread_;
};

template <class Value>
LoadAhead<Value>::LoadAhead(Load load, std::size_t most_unused_bytes)
    : load_(std::move(load)), most_unused_bytes_(most_unused_bytes), thread_([this] { run(); }) {}

template <class Value>
LoadAhead<Value>::~LoadAhead() {
    {
        const std::scoped_lock held(mutex_);
        stopping_ = true;
    }
    work_.notify_all();
    thread_.join();
}

template <class Value>
void LoadAhead<Value>::want(std::vector<Files> soonest_first) {
    {
        const std::scoped_lock held(mutex_);
        wanted_ = std::move(soonest_first);
        idle_ = false;
    }
    work_.notify_all();
}

template <class Value>
std::shared_ptr<const Value> LoadAhead<Value>::take(const std::string& path) {
    std::unique_lock held(mutex_);
    done_.wait(held, [&] { return loading_ != path; });   // half done already: sooner than from the start
    if (const auto found = ready_.find(path); found != ready_.end()) {
        auto value = found->second.value;
        work_.notify_all();                                // in use now: room for another
        return value;
    }
    left_to_caller_.insert(path);
    return nullptr;
}

template <class Value>
void LoadAhead<Value>::wait() {
    std::unique_lock held(mutex_);
    done_.wait(held, [&] { return idle_; });
}

template <class Value>
std::size_t LoadAhead<Value>::unused_bytes() const {
    std::size_t bytes = 0;
    for (const auto& [path, ready] : ready_) if (ready.value.use_count() == 1) bytes += ready.bytes;
    return bytes;
}

template <class Value>
void LoadAhead<Value>::replace_queue(std::unique_lock<std::mutex>& held) {
    const auto wanted = std::move(*wanted_);
    wanted_.reset();
    held.unlock();
    std::vector<std::string> paths;
    std::set<std::string> listed;
    for (const auto& files : wanted) {
        try {
            for (auto& path : files()) if (listed.insert(path).second) paths.push_back(std::move(path));
        } catch (const std::exception& error) { d2d::log::warn("loading ahead: {}", error.what()); }
    }
    held.lock();
    std::erase_if(ready_, [&](const auto& entry) { return entry.second.value.use_count() <= 1 && !listed.contains(entry.first); });
    queue_.clear();
    for (auto& path : paths) if (!ready_.contains(path) && !left_to_caller_.contains(path)) queue_.push_back(std::move(path));
}

template <class Value>
void LoadAhead<Value>::load_next(std::unique_lock<std::mutex>& held) {
    const std::string path = std::move(queue_.front());
    queue_.pop_front();
    if (left_to_caller_.contains(path)) return;
    loading_ = path;
    held.unlock();
    Ready ready;
    try { ready = load_(path); }
    catch (const std::exception& error) { d2d::log::warn("{}: {}", path, error.what()); }
    held.lock();
    ready_.insert_or_assign(path, std::move(ready));
    loading_.reset();
    done_.notify_all();
}

template <class Value>
void LoadAhead<Value>::run() {
    std::unique_lock held(mutex_);
    while (!stopping_) {
        idle_ = false;
        if (wanted_) replace_queue(held);
        else if (can_load()) load_next(held);
        else {
            idle_ = true;
            done_.notify_all();
            work_.wait(held, [&] { return stopping_ || wanted_ || can_load(); });
        }
    }
}

}  // namespace d2d::client
