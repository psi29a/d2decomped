# d2d hosting d2d over a LAN

A stopgap route to d2d hosting d2d clients, ahead of net-host.md's
game.exe-compatible host. It is net-host.md option (a): the in-process wire
forms (`Command`, protocol.hpp; `View`, replication.hpp) carried over TCP.
d2d clients only; game.exe can't join it. When the D2GS host (option (b))
lands, this can go.

## Why

The N-player World is done (PLAN.md "The N-player World": up to four
`World::Player`s, tagged commands, `join` / `leave`, scaling, party exp,
gold and quest credit). Local co-op already drives it in one process. What
a LAN of d2d machines lacks is only the transport.

## Stages

1. **Transport** (components/net/lan.hpp, tests/test_lan.cpp). Frames of
   u32 length, u8 kind, payload over `TcpConnection`, polled from the game
   loop. Kinds: Hello (version, name, the joiner's .d2s), Welcome (player
   id), Refuse, Command, View, Ping / Pong (liveness), Bye. Port 6113.
   The host takes three joiners (four players), times out a silent one after
   5 s, refuses another protocol version.
2. **`d2d --host`**: the host's World takes each joiner as a
   `World::Player` from its save, applies its commands tagged with its
   player, and sends it its own View each tick.
3. **`d2d --connect <ip>`**: the client renders from the host's View and
   sends its commands; the save comes back from the host on leave.
   The View's timestamps (modes' starts, states' ends, missiles' times)
   are on the host's World clock; the joiner moves them onto its own
   frame clock as it reads them (`rules::HostClock`). When the two drift
   apart and the map moves, it asks for a whole View, so the times it had
   already move too.
4. Disconnects, rejoins, saves, latency under impairment (`tc netem`), a
   30 minute four-player soak with devctl-driven clients.
5. Host cost with players on different levels: profile, then thread.
6. The TCP/IP menu's Host / Join for d2d hosts.
7. Parties and hostility: the Party screen (the wide mini-panel's button, P)
   in a LAN game, its clicks as `cmd::PartyScreen` (C->S 0x5d / 0x5e) to
   the host's `World::party_action`, the roster back in the View (protocol
   17); rewards follow the party (party.md "The party buttons on the
   host"). The party's portraits top left, each with 0x7f's life %
   (`FUN_00621f20`) in the roster. Joiners start in the host's party
   (deviations.md 7). No player strikes another yet (PvP).

## Open questions

- Which side owns the joiner's save while it plays, and when does the host
  send it back (on leave only, or periodically)?
- View size with four players on four levels: today's deltas are about
  0.4 KB a tick for one player (PLAN.md "Views as deltas").

## Who can't join

The host makes game.exe's checks of a joiner's save, in its order: the first
to fail decides the text (FUN_00569d80, d2s-header.md "Status check on read";
`d2gs::join_refusal`, components/net/d2gs/refusal.hpp).

1. An expansion character in a classic game (0x2776), a classic one in an
   expansion game (0x2775).
2. A dead hardcore character (0x14ef), a hardcore one in a softcore game
   (0x14f1), a softcore one in a hardcore game (0x14f2).
3. A Nightmare game without Normal done (0x14f4; 0x5522 for an expansion
   character), a Hell game without Nightmare done (0x14f3; 0x5521).

The joiner goes back to character select with the text; no save is written.

## Hardcore

A joiner who dies in hardcore gets its dead save back and is dropped with
"Your deeds of valor will be remembered" (0x13e8); a dead host keeps the
game up behind the game menu, and its Save and Exit ends it.
