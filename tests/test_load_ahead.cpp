// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: log
// test-includes: apps/d2d
// Files loaded ahead (apps/d2d/load_ahead.hpp): each once, in the order asked, within the
// memory given, and dropped once no longer asked for.
#include "load_ahead.hpp"

#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <exception>
#include <memory>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace {

using Store = d2d::client::LoadAhead<std::string>;

std::vector<Store::Files> list(std::vector<std::string> paths) {
    return { [paths = std::move(paths)] { return paths; } };
}

}  // namespace

int main() try {
    std::atomic<int> loads = 0;
    const auto load = [&](const std::string& path) -> Store::Ready {
        ++loads;
        if (path == "broken") throw std::runtime_error("cut short");
        if (path == "missing") return {};
        return { std::make_shared<const std::string>("the " + path), 10 };
    };

    Store store(load, 100);
    const auto not_asked = store.take("never asked for"), no_name = store.take("");   // Sounds.txt has rows without a file
    assert(!not_asked && !no_name);
    store.want({ []() -> std::vector<std::string> { throw std::runtime_error("no such list"); },
                 [] { return std::vector<std::string>{ "fallen", "fallen", "missing", "broken" }; } });
    store.wait();
    assert(loads == 3);
    const auto missing = store.take("missing"), broken = store.take("broken");
    assert(!missing && !broken);
    const auto fallen = store.take("fallen"), again = store.take("fallen");
    assert(fallen && *fallen == "the fallen" && fallen == again);

    store.want(list({ "zombie" }));
    store.wait();
    store.want(list({}));
    store.wait();
    const auto kept = store.take("fallen"), dropped = store.take("zombie");
    assert(kept == fallen && !dropped);                        // one in use, the other not
    store.want(list({ "zombie" }));                            // the caller has loaded that itself
    store.wait();
    const auto left = store.take("zombie");
    assert(!left && loads == 4);

    Store small(load, 15);
    small.want(list({ "first", "second", "third" }));
    small.wait();
    assert(loads == 6);                                        // the third doesn't fit
    const auto first = small.take("first"), second = small.take("second");
    for (int tries = 0; loads < 7 && tries < 5000; ++tries) std::this_thread::sleep_for(std::chrono::milliseconds(1));
    const auto third = small.take("third");
    assert(first && second && third);                          // until the others are in use

    { Store stopped(load, 100); stopped.want(list({ "first", "second" })); }
    std::puts("OK");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_load_ahead: %s\n", error.what());
    return 1;
}
