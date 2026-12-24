# SPDX-License-Identifier: GPL-3.0-or-later
"""What QServer allows a TCP/IP host's callers, run from game.exe 1.14d (qserver.md "What a hosted game uses").

    cd tools/emu && uv run python qserver_limits.py check

`check` runs, and compares with models written from the disassembly:
  start      the game start (0x44bc30) for every game type: each start of the server forces the 98 path
             (FUN_0052b7a0's second word is 1), and a hosted game sets 8 connections per IP and the hacklist off
  path       FUN_006bf760 with that word 1: the 98 path (server +0 = 0) whatever Windows FUN_00410960 reports
  limit      FUN_006be9f0 over the counts FUN_006bf180 / FUN_006bf1f0 keep: refused at 8, never under a negative limit
  reconnect  FUN_006bffa0 (with FUN_006bf260): the 20th connect from an IP within 15 s is refused at limit 8
  hacklist   with it off, FUN_006bfea0, FUN_006c0530, FUN_006c0770 and FUN_006c0800 close and list nobody

Hooked: the allocator, Winsock, the client close (FUN_006c0420), the log, GetTickCount (scripted). Then it bends
each number of the reconnect and limit models and requires the runs to notice.
"""
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

START, SERVER_NEW = 0x44BC30, 0x6BF760
GAME_TYPE = 0x7A0610
WINDOW, LIMIT = 15000, 8
LOG = 0x410660              # d2d_log_printf_to, cdecl


class Rig:
    def __init__(self):
        self.now, self.calls = 0, []
        machine = self.machine = emu.Emu()
        self.imported("GetTickCount", lambda _: (self.now, 0))
        machine.hook(0x40B380, lambda e: e.alloc(e.mu.reg_read(UC_X86_REG_ECX)), 2)
        machine.hook(0x40B3C0, lambda e: 1, 2)

    def imported(self, name, answer):
        for stub, (slot, _) in list(self.machine.slots.items()):
            if slot == name:
                self.machine.slots[stub] = (slot, answer)

    def note(self, address, name, stack, answer=0, registers=()):
        def seen(machine):
            self.calls.append((name, *(machine.mu.reg_read(r) for r in registers), *(machine.arg(i) for i in range(stack))))
            return answer
        self.machine.hook(address, seen, stack)

    def server(self, limit=LIMIT, hacklist=0):
        machine = self.machine
        server = machine.alloc(0xC4C)
        for offset, buckets in ((0x40, 16), (0x14, 4), (0x20, 4), (0x8AC, 16)):
            machine.w32(server + offset, machine.alloc(4 * buckets))
        machine.w32(server + 0xC, 3)
        machine.w32(server + 0x1C, machine.alloc(4 * 0x18))
        machine.w32(server + 0x10, 16)
        machine.w32(server + 0x8B0, 16)
        machine.w32(server + 0x884, limit)
        machine.w32(server + 0xBD0, hacklist)
        return server


def check_start():
    rig = Rig()
    rig.note(0x52B7A0, "server", 2)
    rig.note(0x52B250, "limit", 1)
    rig.note(0x52B280, "hacklist", 1)
    rig.note(0x52A750, "client", 2)
    for address, stack in ((0x451BB0, 0), (0x52C0A0, 2), (0x530690, 0), (0x44B480, 0)):
        rig.machine.hook(address, lambda e: 0, stack)
    hosted = [("server", 0, 1), ("limit", 8), ("hacklist", 0), ("client", 0, 0x70EF20)]
    want = {0: [("server", 1, 1), ("client", 1, 0), ("hacklist", 0)], 1: [("server", 2, 1), ("client", 2, 0), ("hacklist", 0)],
            4: [("client", 0, 0x70F028)], 6: hosted, 8: hosted}
    for kind in range(12):
        rig.calls.clear()
        rig.machine.w32(GAME_TYPE, kind)
        rig.machine.call(START)
        assert rig.calls == want.get(kind, [("client", 0, 0x70EF20)]), (kind, rig.calls)
    print("start: every server start forces the 98 path and turns the hacklist off; types 6 and 8 set 8 per IP")


def check_path():
    for new_windows in (0, 1):
        for mode in (0, 1, 2):
            for force in (0, 1):
                rig = Rig()
                rig.machine.hook(0x410960, lambda e, answer=new_windows: answer, 0)
                rig.machine.hook(0x6B0132, lambda e: 0, 2)
                rig.note(0x6C3360, "NT", 0)
                rig.note(0x6C3B50, "98", 0, registers=(UC_X86_REG_EDX,))
                server = rig.machine.call(SERVER_NEW, mode, 3, 4000, force, 0x52B100, 0x52B720, 0x52B750, 0x52B0E0)
                nt = bool(new_windows and not force)
                want = [] if mode else [("NT",)] if nt else [("98", 4000)]
                assert rig.calls == want and rig.machine.r32(server) == nt, (new_windows, mode, force, rig.calls)
    print("path: forced, the NT path never starts, on either Windows")


def refused_reconnect(taken, address, now, limit, window=WINDOW, extra=3):
    """FUN_006bffa0: each earlier record of the address counts this connect, and one past 2 * limit + 3 refuses it
    there and then. One exactly 15 s old starts again at 1. A connect let in leaves its own record."""
    taken[:] = [record for record in taken if now - record[1] <= window]
    for record in taken:
        if record[0] != address:
            continue
        if now - record[1] < window:
            record[2] += 1
            if record[2] > limit * 2 + extra:
                return True
        else:
            record[1:] = [now, 1]
    taken.append([address, now, 1])
    return False


def run_reconnect(rng, rounds, **bent):
    rig, wrong = Rig(), 0
    where = rig.machine.alloc(4)
    for _ in range(rounds):
        limit, step = rng.choice((1, 2, 8, 8)), rng.choice((200, 700, 900, 5000, 7500))
        server, taken, now = rig.server(limit), [], rng.randrange(1, 1 << 20)
        for _ in range(60):
            now += rng.choice((0, rng.randrange(step), step))
            address = rng.choice((0x0100A8C0, 0x0100A8C0, 0x0100A8C0, 0x0200A8C0))
            rig.now = now
            rig.machine.w32(where, address)
            allowed = rig.machine.call(0x6BFFA0, ecx=server, edx=where)
            wrong += (allowed == 0) != refused_reconnect(taken, address, now, limit, **bent)
        rig.machine.brk = server
    return wrong


def check_reconnect():
    rig = Rig()
    where, server = rig.machine.put(b"\xC0\xA8\0\1"), rig.server()
    rig.now = 1000
    answers = [rig.machine.call(0x6BFFA0, ecx=server, edx=where) for _ in range(25)]
    first = answers.index(0) + 1
    assert first == 20 and not any(answers[19:]), answers
    rig.now += WINDOW - 1
    assert rig.machine.call(0x6BFFA0, ecx=server, edx=where) == 0
    rig.now += 2
    after = rig.machine.call(0x6BFFA0, ecx=server, edx=where)
    assert after == 1
    unlimited = rig.server(0)
    assert all(rig.machine.call(0x6BFFA0, ecx=unlimited, edx=where) for _ in range(40))
    assert run_reconnect(random.Random(3), 40) == 0
    for bent in ({"window": WINDOW - 100}, {"extra": 2}, {"extra": 4}):
        assert run_reconnect(random.Random(3), 40, **bent), f"not noticed: {bent}"
    print(f"reconnect: connect {first} from an IP within {WINDOW} ms is refused at limit {LIMIT}; 2400 random connects agree")


def check_limit():
    rig, rng = Rig(), random.Random(4)
    where = rig.machine.alloc(4)
    for limit in (8, 1, -1 & 0xFFFFFFFF):
        server, counts = rig.server(limit), {}
        for _ in range(400):
            address = rng.choice((0x0100A8C0, 0x0200A8C0, 0x1100A8C0, 0x0100A8D0))   # several in one bucket
            rig.machine.w32(where, address)
            full = rig.machine.call(0x6BE9F0, ecx=server, edx=where) & 0xFF
            assert full == (limit < 1 << 31 and counts.get(address, 0) >= limit), (limit, counts)
            if rng.random() < 0.6 and not full:
                rig.machine.call(0x6BF180, regs={"eax": where, "esi": server})
                counts[address] = counts.get(address, 0) + 1
            elif counts.get(address):
                rig.machine.call(0x6BF1F0, regs={"eax": where, "edi": server})
                counts[address] -= 1
    print("limit: an IP with 8 connections open gets no ninth")


def check_hacklist():
    for on in (0, 1):
        rig = Rig()
        machine = rig.machine
        rig.note(0x6C0420, "close", 2)
        server = rig.server(hacklist=on)
        client = machine.alloc(0x664)
        address, where = 0x0100A8C0, machine.put(b"\xC0\xA8\0\1")
        machine.w32(client, 1)
        machine.w32(client + 0x18, address)
        for heads, slot in ((0x14, 1 & 3), (0x20, address & 3)):
            machine.w32(machine.r32(server + heads) + 4 * slot, client)
        rig.imported("inet_ntoa", lambda _, text=where: (text, 1))
        machine.hook(LOG, lambda e: 0, 0)
        machine.call(0x6BFEA0, address, 1, ecx=server)
        listed = machine.r32(server + 0x890)
        machine.call(0x6C0530, server, 1, where, 1)
        machine.call(0x6C0770, 1, where, 1, regs={"edi": server})
        machine.w32(where, address)
        machine.call(0x6C0800, ecx=server, edx=where)
        assert (listed, bool(rig.calls)) == (on, bool(on)), (on, listed, rig.calls)
        assert machine.call(0x6BF660, address, ecx=server) == 0
        if not on:
            assert machine.call(0x6BE980, address, ecx=server) == 0
    print("hacklist: off, nobody is listed or closed (on, the same calls list and close)")


if __name__ == "__main__":
    if sys.argv[1:] != ["check"]:
        sys.exit(__doc__)
    check_start()
    check_path()
    check_limit()
    check_reconnect()
    check_hacklist()
