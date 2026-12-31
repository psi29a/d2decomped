# SPDX-License-Identifier: GPL-3.0-or-later
"""S->C 0x16, the near players' places, written and read by game.exe 1.14d itself.

    uv run python near_player_packet.py [--exe game.exe] [--mutation-check]
    uv run python near_player_packet.py [--exe game.exe] inc > ../../tests/near_player_packet_cases.inc

# gaps-runs: FUN_0052da00 FUN_00537fd0 FUN_00537d10 FUN_00537ee0

The host's side, all of it stock: 0x52da00 (EDI the client) with a queue node, a level of rooms and players in
them, through 0x537fd0, 0x537d10 and 0x537ee0 to the packet 0x53e130 appends. The client's side: that packet
into the handler 0x45d2e0 and the correction 0x4804e0, with the unit lookup 0x463990 answering from a list of
the players the client knows; the warp 0x463180 and our own player's C->S 0x5f (0x4785d0) are logged, the sight
line 0x4dbf20 is always clear and the room searches always find one.

A case is the players near (id, place on the host, place on the client, dying), the bytes already queued and
the frames the client has been in. Checked: which players the packet lists (the nearest that fit, less the last
of several), and which the client moves. tests/test_near_positions.cpp reads the same packets with d2d's
near_positions and moves the same players.

`--mutation-check` changes game.exe's code one place at a time; the cases must notice each.
"""
import argparse
import random

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

SEND, HANDLE = 0x52DA00, 0x45D2E0
OWN = 1
MUTATIONS = {
    "sent from the first frame": (0x52DA21, "7c5c", "9090"),
    "a drift of 16 allowed": (0x4805B5, "c745fc0f000000", "c745fc10000000"),
    "a drift of 14 allowed": (0x4805B5, "c745fc0f000000", "c745fc0e000000"),
    "the dead moved too": (0x48050A, "0f8546020000", "909090909090"),
    "x at +7": (0x45D326, "0fb77e05", "0fb77e07"),
    "every other entry": (0x45D354, "83c609", "83c612"),
    "the first room alone": (0x5380B4, "72ba", "9090"),
    "room for one fewer": (0x52DA47, "b9f3010000", "b9ea010000"),
    "the furthest first": (0x537DC9, "7610", "7310"),
}


class Rig:
    """A host's client record and a client's list of units in one emulated game."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.client, self.level, self.node = machine.alloc(0x518), machine.alloc(0x40), machine.alloc(0x400)
        self.rooms = [machine.alloc(0x100) for _ in range(3)]
        self.room_list = machine.alloc(16)
        for index, room in enumerate(self.rooms):
            machine.w32(self.room_list + 4 * index, room)
        machine.w32(self.level, self.room_list)
        machine.w32(self.level + 0x24, len(self.rooms))
        self.units = [machine.alloc(0x100) for _ in range(70)]
        self.paths = [machine.alloc(0x100) for _ in range(70)]
        for unit, path in zip(self.units, self.paths, strict=True):
            machine.w32(unit + 0x2C, path)
        self.known, self.moved = {}, []
        ecx = lambda e: e.mu.reg_read(UC_X86_REG_ECX)  # noqa: E731
        machine.hook(0x463990, lambda e: self.known.get((e.mu.reg_read(UC_X86_REG_EDX), ecx(e)), 0), 0)
        machine.hook(0x620BB0, lambda _: self.rooms[0], 1)
        machine.hook(0x463740, lambda _: self.rooms[0], 1)
        machine.hook(0x4DBF20, lambda _: 1, 1)
        machine.hook(0x620650, lambda _: 0, 1)
        machine.hook(0x6206B0, lambda _: 0, 1)
        machine.hook(0x463180, lambda e: self.moved.append((e.r32(ecx(e) + 0xC), e.arg(0), e.arg(1))) or 0, 2)
        machine.hook(0x4785D0, lambda _: 0, 1)

    def place(self, index, player, dead, x, y):
        """Unit `index` as this player at x, y."""
        unit, path = self.units[index], self.paths[index]
        self.machine.w32(unit, 0)
        self.machine.w32(unit + 0xC, player)
        self.machine.w32(unit + 0x10, 0 if dead else 1)
        self.machine.w32(unit + 0xC4, 0)
        self.machine.w32(unit + 0xE8, 0)
        self.machine.w32(path, x << 16)
        self.machine.w32(path + 4, y << 16)
        return unit

    def send(self, players, used, frames):
        """The host's packet for these players, the first the client's own; b"" when none was queued."""
        machine = self.machine
        for room in self.rooms:
            machine.w32(room + 0x74, 0)
        for index, player in enumerate(players):
            unit = self.place(index, player["id"], False, *player["host"])
            room = self.rooms[player["room"]]
            machine.w32(unit + 0xE8, machine.r32(room + 0x74))
            machine.w32(room + 0x74, unit)
        machine.w32(self.client + 0x174, self.units[0])
        machine.w32(self.client + 0x3D4, 1)
        machine.w32(self.client + 0x1B0, frames)
        machine.w32(self.client + 0x1B4, self.level)
        machine.w32(self.client + 0x1B8, self.node)
        machine.mu.mem_write(self.node, bytes(0x400))
        machine.w32(self.node, used)
        machine.call(SEND, regs={"edi": self.client}, limit=2_000_000)
        length = machine.r32(self.node) - used
        return machine.read(self.node + 4 + used, length) if length else b""

    def receive(self, packet, players):
        """The players the client's handler moves, as (id, x, y)."""
        machine = self.machine
        self.known, self.moved = {}, []
        for index, player in enumerate(players):
            if player["client"]:
                self.known[(0, player["id"])] = self.place(index, player["id"], player["dead"], *player["client"])
        machine.w32(0x7A6A70, self.units[0])
        machine.call(HANDLE, ecx=machine.put(packet), limit=2_000_000)
        return [move for move in self.moved if move[0] != OWN]


def player(number, host, client=None, dead=False, room=0):
    """One player of a case; `client` None is one the client doesn't know."""
    return {"id": number, "host": host, "client": client, "dead": dead, "room": room}


def cases():
    """(players, bytes queued, frames in): each drift boundary, the counts that fit, then random games."""
    own = player(OWN, (5000, 5000), (5000, 5000))
    far = player(99, (5300, 5300), (5300, 5300), room=2)      # the furthest, which a list of several leaves out
    out = [([own], 0, 10), ([own], 0, 9), ([own, far], 0, 10)]
    for off in ((15, 0), (16, 0), (-15, 0), (-16, 0), (0, 15), (0, 16), (0, -15), (0, -16), (15, 15), (16, -16), (9, 14)):
        out.append(([own, player(7, (5010, 5003), (5010 + off[0], 5003 + off[1]), room=1), far], 100, 10))
    out += [([own, player(7, (5010, 5003), (5100, 5003), dead=True), far], 0, 10),
            ([own, player(7, (5010, 5003)), far], 0, 11), ([own, player(7, (5010, 5003), (5100, 5003)), far], 0, 9)]
    rng = random.Random(1)
    for number in range(80):
        count = rng.choice((1, 2, 3, 4, 8))
        spots = rng.sample(range(1, 700), count)               # distinct distances from us
        players = [own]
        for index, distance in enumerate(spots[1:]):
            along = rng.randrange(distance + 1)
            host = (5000 + rng.choice((-1, 1)) * along, 5000 + rng.choice((-1, 1)) * (distance - along))
            drift = lambda: rng.choice((0, 3, 15, 16, 17, 60)) * rng.choice((-1, 1))  # noqa: E731
            players.append(player(100 + number * 8 + index, host, None if rng.random() < 0.1 else (host[0] + drift(), host[1] + drift()),
                                  rng.random() < 0.15, rng.randrange(3)))
        fits = rng.choice((55, 55, 6, 3, 2, 1, 0))
        out.append((players, 0x1F3 - fits * 9 - rng.randrange(9 if fits < 55 else 5), rng.choice((9, 10, 10, 400))))
    return out


def model(players, used, frames):
    """Who the packet lists: the nearest that fit, less the last of several."""
    limit = (0x1F3 - used) // 9
    if frames < 10 or limit < 1:
        return None
    near = sorted(players, key=lambda p: abs(p["host"][0] - 5000) + abs(p["host"][1] - 5000))[:limit]
    return near[:-1] if len(near) > 1 else near


def moves(listed):
    """Whom the client moves of those listed."""
    return [(p["id"], *p["host"]) for p in listed if p["id"] != OWN and p["client"] and not p["dead"]
            and max(abs(p["host"][0] - p["client"][0]), abs(p["host"][1] - p["client"][1])) > 15]


def difference(rig):
    """The first case game.exe answers otherwise than the rules, or None."""
    for number, (players, used, frames) in enumerate(cases()):
        want = model(players, used, frames)
        try:
            packet = rig.send(players, used, frames)
            if bool(packet) != (want is not None):
                return f"case {number}: {len(packet)} bytes sent"
            if want is None:
                continue
            entries = b"".join(bytes([0]) + p["id"].to_bytes(4, "little") + p["host"][0].to_bytes(2, "little")
                               + p["host"][1].to_bytes(2, "little") for p in want)
            head = bytes([0x16]) + (len(want) * 9 + 13).to_bytes(2, "little") + bytes([len(want)])
            if packet[:len(head) + len(entries)] != head + entries or len(packet) != len(want) * 9 + 13:
                return f"case {number}: {packet.hex()}, the rule {(head + entries).hex()}"
            got = rig.receive(packet, players)
        except (AssertionError, IndexError, RuntimeError, SystemExit, ValueError) as error:                          # a mutant may run off
            return f"case {number}: {error!r}"
        if got != moves(want):
            return f"case {number}: moved {got}, the rule {moves(want)}"
    return None


def main():
    """Check, or print the test's cases."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", nargs="?", choices=("check", "inc"), default="check")
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    rig = Rig(args.exe)
    wrong = difference(rig)
    if wrong:
        raise SystemExit(f"FAIL {wrong}")
    if args.mode == "inc":
        print("// S->C 0x16 (tools/emu/near_player_packet.py inc): game.exe's packet, the host's places it lists,")
        print("// the players its client knows (id, x, y, dying), and those its client moves.")
        for players, used, frames in cases():
            packet = rig.send(players, used, frames)
            if not packet:
                continue
            listed = " ".join(f"{p['id']} {p['host'][0]} {p['host'][1]}" for p in model(players, used, frames))
            known = " ".join(f"{p['id']} {p['client'][0]} {p['client'][1]} {int(p['dead'])}" for p in players if p["client"])
            moved = " ".join(f"{who} {x} {y}" for who, x, y in rig.receive(packet, players))
            print(f'    {{ "{packet.hex()}",\n      "{listed}", "{known}", "{moved}" }},')
        return
    print(f"ok: {len(cases())} cases")
    if args.mutation_check:
        for name, (address, stock, changed) in MUTATIONS.items():
            mutant = Rig(args.exe)
            assert mutant.machine.read(address, len(stock) // 2) == bytes.fromhex(stock), name
            mutant.machine.mu.mem_write(address, bytes.fromhex(changed))
            caught = difference(mutant)
            if not caught:
                raise SystemExit(f"FAIL mutation '{name}' not caught")
            print(f"caught {name}: {caught[:150]}")


if __name__ == "__main__":
    main()
