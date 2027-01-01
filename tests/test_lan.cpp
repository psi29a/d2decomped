// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net game
// The LAN transport (components/net/lan.hpp): frames survive any cut of the
// byte stream, a host and clients on loopback greet, carry commands in
// order and views back, refuse a wrong version, and notice who leaves.
#include <lan.hpp>
#include <protocol.hpp>
#include <tcp.hpp>

#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <expected>
#include <optional>
#include <random>
#include <string>
#include <thread>
#include <utility>
#include <variant>
#include <vector>

using namespace d2d;
using net::lan::Bytes;

namespace {

auto random_port() -> std::uint16_t { return std::uint16_t(46000 + std::random_device{}() % 2000); }

// Polls the host and every client until `done` says so, or about 3 s pass.
template <class Done>
auto pump(net::lan::Host& host, const std::vector<net::lan::Client*>& clients, std::vector<net::lan::Host::Event>& host_events,
          std::vector<std::vector<net::lan::Client::Event>>& client_events, Done done) -> bool {
    client_events.resize(clients.size());
    for (int round = 0; round < 600; ++round) {
        for (auto& event : host.poll()) host_events.push_back(std::move(event));
        for (std::size_t index = 0; index < clients.size(); ++index)
            for (auto& event : clients[index]->poll()) client_events[index].push_back(std::move(event));
        if (done()) return true;
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    return false;
}

auto count(const std::vector<net::lan::Host::Event>& events, net::lan::Host::Event::Type type) -> int {
    int found = 0;
    for (const auto& event : events) found += event.type == type;
    return found;
}

}  // namespace

// The LAN transport over loopback: join, commands, Views, the movie, saves, drops.
int main() try {
    // 1. Frames: one byte at a time, all at once, and two frames glued together all read back the same.
    {
        const Bytes payload{ 1, 2, 3, 250, 0, 7 };
        const auto first = net::lan::encode_frame(net::lan::Kind::Command, payload);
        const auto second = net::lan::encode_frame(net::lan::Kind::View, Bytes{});
        Bytes stream = first;
        stream.insert(stream.end(), second.begin(), second.end());
        net::lan::FrameReader trickle;
        for (const auto byte : stream) assert(trickle.feed(std::span(&byte, 1)));
        auto frame = trickle.next();
        assert(frame && frame->kind == net::lan::Kind::Command && frame->payload == payload);
        frame = trickle.next();
        assert(frame && frame->kind == net::lan::Kind::View && frame->payload.empty());
        assert(!trickle.next());
        net::lan::FrameReader whole;
        assert(whole.feed(stream));
        assert(whole.next() && whole.next() && !whole.next());
    }
    // 2. A bad stream is refused, not waited on.
    {
        net::lan::FrameReader oversized;
        const Bytes huge{ 0xff, 0xff, 0xff, 0x7f, 4 };
        assert(!oversized.feed(huge));
        net::lan::FrameReader unknown;
        const Bytes odd{ 0, 0, 0, 0, 99 };
        assert(!unknown.feed(odd));
    }
    // 3. The hello survives its wire form, and a short one is refused.
    {
        const net::lan::Hello hello{ 1, "Rogue", Bytes{ 0x55, 0xaa, 0x55, 0xaa } };
        const auto bytes = net::lan::encode_hello(hello);
        const auto back = net::lan::decode_hello(bytes);
        assert(back && back->version == 1 && back->name == "Rogue" && back->save == hello.save);
        assert(!net::lan::decode_hello(std::span(bytes).first(bytes.size() - 1)));
    }
    // 4. Loopback: three clients join, commands arrive in order, each gets its own view; a fourth is turned away.
    auto port = random_port();
    auto host = net::lan::Host::listen(port, "127.0.0.1");
    for (int tries = 1; !host && tries < 20; ++tries) {   // in use, or reserved by Windows
        std::fprintf(stderr, "%s\n", host.error().c_str());
        port = random_port();
        host = net::lan::Host::listen(port, "127.0.0.1");
    }
    assert(host);
    std::vector<net::lan::Client> clients;
    for (const char* name : { "Red", "Blue", "Green" }) {
        auto client = net::lan::Client::join("127.0.0.1", { .name = name, .save = Bytes(900, 0x2a) }, port);
        assert(client);
        clients.push_back(std::move(*client));
    }
    std::vector<net::lan::Host::Event> host_events;
    std::vector<std::vector<net::lan::Client::Event>> client_events;
    std::vector<net::lan::Client*> all{ &clients[0], &clients[1], &clients[2] };
    const bool three_joined = pump(*host, all, host_events, client_events, [&] { return count(host_events, net::lan::Host::Event::Type::Joined) == 3; });
    assert(three_joined);
    assert(host->clients().size() == 3);
    for (const auto& event : host_events)
        if (event.type == net::lan::Host::Event::Type::Joined) assert(event.hello.save.size() == 900 && !event.hello.name.empty());

    constexpr int kCommands = 1000;
    for (int step = 0; step < kCommands; ++step) {
        const bool sent = clients[1].send_command(game::encode(game::cmd::Move{ float(step), float(step) * 0.5f, step % 2 == 0 }));
        assert(sent);
    }
    const bool commands_arrived = pump(*host, all, host_events, client_events, [&] { return count(host_events, net::lan::Host::Event::Type::Command) == kCommands; });
    assert(commands_arrived);
    int expected = 0;
    for (const auto& event : host_events) {
        if (event.type != net::lan::Host::Event::Type::Command) continue;
        const auto command = game::decode(event.command);
        assert(command && std::holds_alternative<game::cmd::Move>(*command));
        assert(std::get<game::cmd::Move>(*command).x == float(expected));   // in order, none lost
        ++expected;
    }
    for (const int client : host->clients()) {
        const bool sent = host->send_view(client, Bytes(1500, std::uint8_t(client)));
        assert(sent);
    }
    const bool views_arrived = pump(*host, all, host_events, client_events, [&] {
        int views = 0;
        for (const auto& events : client_events) for (const auto& event : events) views += event.type == net::lan::Client::Event::Type::View;
        return views == 3;
    });
    assert(views_arrived);
    // S->C 0x61 (FUN_0053d940) to one client alone; an index outside 1..7 is not sent.
    const int ending_to = host->clients().front();
    const bool below_sent = host->send_movie(ending_to, 0), above_sent = host->send_movie(ending_to, 8);
    assert(!below_sent && !above_sent);
    const bool movie_sent = host->send_movie(ending_to, 7);
    assert(movie_sent);
    const auto movies = [&] {                       // each with the player whose client got it
        std::vector<std::pair<int, int>> seen;
        for (const auto& events : client_events) {
            int player = -1;
            for (const auto& event : events) {
                if (event.type == net::lan::Client::Event::Type::Welcome) player = event.player;
                if (event.type == net::lan::Client::Event::Type::Movie) seen.emplace_back(player, event.movie);
            }
        }
        return seen;
    };
    const bool movie_arrived = pump(*host, all, host_events, client_events, [&] { return !movies().empty(); });
    const std::vector<std::pair<int, int>> ending_alone{ { ending_to, 7 } };
    assert(movie_arrived && movies() == ending_alone);
    for (const auto& events : client_events) {
        int player = -1;
        for (const auto& event : events) {
            if (event.type == net::lan::Client::Event::Type::Welcome) player = event.player;
            if (event.type == net::lan::Client::Event::Type::View) assert(event.view.size() == 1500 && event.view[0] == std::uint8_t(player));
        }
        assert(player > 0);   // 0 is the host's own player
    }
    {
        auto fourth = net::lan::Client::join("127.0.0.1", { .name = "Yellow" }, port);
        assert(fourth);
        std::vector<net::lan::Client*> just{ &*fourth };
        std::vector<std::vector<net::lan::Client::Event>> fourth_events;
        const bool fourth_refused = pump(*host, just, host_events, fourth_events, [&] {
            return !fourth_events[0].empty() && fourth_events[0].back().type == net::lan::Client::Event::Type::Refused;
        });
        assert(fourth_refused);
    }
    // 5. A wrong version is refused with a reason (a raw socket: Client::join always sends the right one).
    {
        clients[2].leave();   // make room, so the refusal is about the version
        const bool one_left = pump(*host, all, host_events, client_events, [&] { return host->clients().size() == 2; });
        assert(one_left);
        auto raw = net::TcpConnection::connect("127.0.0.1", port, 2000);
        assert(raw);
        const auto hello = net::lan::encode_hello({ .version = 99, .name = "Old" });
        const bool hello_sent = raw->send(net::lan::encode_frame(net::lan::Kind::Hello, hello)).has_value();
        assert(hello_sent);
        net::lan::FrameReader reader;
        std::optional<net::lan::Frame> answer;
        for (int round = 0; round < 600 && !answer; ++round) {
            (void)host->poll();
            if (auto received = raw->receive(5); received && !received->empty()) { assert(reader.feed(*received)); answer = reader.next(); }
        }
        assert(answer && answer->kind == net::lan::Kind::Refuse);
        const std::string reason(answer->payload.begin(), answer->payload.end());
        assert(reason.find("protocol") != std::string::npos);
        assert(host->clients().size() == 2);
    }
    // 6. A goodbye waits for the host's last Save, then the host closes.
    {
        auto leaver = net::lan::Client::join("127.0.0.1", { .name = "Purple", .save = Bytes(10, 1) }, port);
        assert(leaver);
        std::vector<net::lan::Client*> just{ &*leaver };
        std::vector<std::vector<net::lan::Client::Event>> leaver_events;
        int purple = -1;
        const bool purple_joined = pump(*host, just, host_events, leaver_events, [&] {
            for (const auto& event : host_events) if (event.type == net::lan::Host::Event::Type::Joined && event.hello.name == "Purple") purple = event.client;
            return purple > 0;
        });
        assert(purple_joined);
        leaver->leave();
        bool goodbye = false;
        const bool save_sent = pump(*host, just, host_events, leaver_events, [&] {
            for (const auto& event : host_events)
                if (event.type == net::lan::Host::Event::Type::Left && event.client == purple && event.goodbye && !goodbye) {
                    goodbye = true;
                    const bool sent = host->send_save(purple, Bytes(2048, 0x5a));   // still connected for this
                    assert(sent);
                    host->close(purple);
                }
            for (const auto& event : leaver_events[0]) if (event.type == net::lan::Client::Event::Type::Save) return true;
            return false;
        });
        assert(save_sent);
        bool saved = false;
        for (const auto& event : leaver_events[0]) if (event.type == net::lan::Client::Event::Type::Save) saved = event.view.size() == 2048;
        assert(saved);
    }
    // 7. A client that lost track asks for a whole View.
    host_events.clear();
    const bool resync_sent = clients[0].send_resync();
    assert(resync_sent);
    std::vector<net::lan::Client*> first{ &clients[0] };
    const bool resynced = pump(*host, first, host_events, client_events, [&] { return count(host_events, net::lan::Host::Event::Type::Resync) == 1; });
    assert(resynced);
    // 8. Leaving on purpose and dropping both show on the host.
    host_events.clear();
    clients[0].leave();
    { auto gone = std::move(clients[1]); }   // the socket closes without a goodbye
    std::vector<net::lan::Client*> none;
    const bool two_left = pump(*host, none, host_events, client_events, [&] { return count(host_events, net::lan::Host::Event::Type::Left) >= 2; });
    assert(two_left);
    // 9. A joiner that stops reading never holds the host up: its Views queue, then it's dropped.
    {
        auto stuck = net::TcpConnection::connect("127.0.0.1", port, 2000);
        assert(stuck);
        assert(stuck->send(net::lan::encode_frame(net::lan::Kind::Hello, net::lan::encode_hello({ .name = "Stuck" }))));
        host_events.clear();
        int number = -1;
        const bool stuck_joined = pump(*host, none, host_events, client_events, [&] {
            for (const auto& event : host_events) if (event.type == net::lan::Host::Event::Type::Joined && event.hello.name == "Stuck") number = event.client;
            return number > 0;
        });
        assert(stuck_joined);
        const Bytes view(64 * 1024, 0x11);
        std::chrono::milliseconds longest{ 0 };
        bool dropped = false;
        const auto started = std::chrono::steady_clock::now();
        while (!dropped && std::chrono::steady_clock::now() - started < std::chrono::seconds(8)) {
            const auto before = std::chrono::steady_clock::now();
            (void)host->send_view(number, view);
            for (auto& event : host->poll()) if (event.type == net::lan::Host::Event::Type::Left && event.client == number) dropped = true;
            longest = std::max(longest, std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - before));
        }
        assert(dropped);                     // "isn't reading" once kMaxPending is waiting, or timed out without a Pong
        assert(longest < std::chrono::milliseconds(500));
        assert(!host->send_view(number, view));
    }
    // 10. The host going away says Bye: a joiner learns the host left, not just that the socket closed.
    {
        auto last = net::lan::Client::join("127.0.0.1", { .name = "Last" }, port);
        assert(last);
        std::vector<net::lan::Client*> just{ &*last };
        std::vector<std::vector<net::lan::Client::Event>> last_events;
        host_events.clear();
        const bool last_joined = pump(*host, just, host_events, last_events, [&] { return count(host_events, net::lan::Host::Event::Type::Joined) == 1; });
        assert(last_joined);
        host = std::unexpected(std::string("gone"));
        std::string lost;
        for (int round = 0; round < 200 && lost.empty(); ++round) {
            for (const auto& event : last->poll()) if (event.type == net::lan::Client::Event::Type::Lost) lost = event.reason;
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
        assert(lost == "the host left");
    }
    std::puts("lan transport: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_lan: %s\n", error.what());
    return 1;
}
