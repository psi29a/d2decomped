# SPDX-License-Identifier: GPL-3.0-or-later
"""The client handlers of GAME/SCmd.cpp that only hand a packet on, run in stock game.exe 1.14d.

    export D2_MPQ_DIR=/path/to/data
    .venv/bin/python scmd_client_forwarders.py                     # check game.exe against the table
    .venv/bin/python scmd_client_forwarders.py --mutation-check    # the check catches each mutant

# gaps-runs: 0045dfc0 0045e070 0045e0a0 0045e270 0045e300 0045e490 0045e540 0045ea40 0045e050 0045e220 0045e3d0 0045e580 0045e7b0 0045e910 0045d160 0045d780 0045d4b0

Each handler runs with ECX the packet and every function it calls stubbed; what each call is
handed is compared with the table here. FUN_0045d160, FUN_0045d780, FUN_0045d4b0 and
FUN_0045e300 do a little more: the unit they act on, the value they set and their conditions.
d2d is not compared by this script (docs/research/re/scmd-client-verified.md says which were
read against it).
"""
import random
import struct
import sys

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

import emu

# Handler: the packet's size, its callee, how many bytes of a copy of the packet the callee gets in
# which register, and that call's other register (None: not checked).
COPIES = {
    0x45E050: (6, 0x49F8C0, 6, "ecx", None),        # 0x76
    0x45E070: (40, 0x49EB10, 40, "ecx", None),
    0x45E0A0: (40, 0x4A1600, 40, "ecx", None),
    0x45E220: (8, 0x4C4620, 8, "ecx", None),        # 0x3f
    0x45E270: (6, 0x4C2050, 6, "ecx", None),
    0x45E3D0: (7, 0x4B3240, 7, "ecx", None),        # 0x4e
    0x45E490: (7, 0x4C0550, 7, "ecx", None),
    0x45E540: (6, 0x4A2CB0, 6, "edx", 1),
    0x45E580: (26, 0x4B3510, 26, "ecx", None),      # 0x91
    0x45E7B0: (10, 0x462F60, 10, "ecx", None),      # 0x74
    0x45E910: (6, 0x4C51B0, 6, "ecx", None),        # 0x7c
    0x45EA40: (6, 0x4B3380, 6, "ecx", None),
}
MUTANTS = ("copy_a_byte_short", "chat_name_after_message", "gain_is_a_set", "stat_index_is_value",
           "revive_without_life", "other_act_drawn", "reassign_y_is_x")


class Fail(Exception):
    """A difference between game.exe and the table."""


def want(got, expected, what):
    """Raise when game.exe (got) differs from the table (expected)."""
    if got != expected:
        raise Fail(f"{what}: game.exe {got!r}, expected {expected!r}")


class Game:
    """game.exe with every callee of these handlers hooked to log its arguments."""

    def __init__(self):
        """Load it; no hooks yet."""
        self.e = emu.Emu()
        self.log = []
        self.packet = self.e.alloc(0x400)

    def reg(self, name):
        """A register by name."""
        return self.e.mu.reg_read({"eax": UC_X86_REG_EAX, "ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX,
                                   "esi": UC_X86_REG_ESI}[name])

    def hook(self, address, nstack, read, value=0):
        """Log `read()`'s tuple under `address` when game.exe calls it."""
        def run(_e):
            """The hooked function."""
            self.log.append((address,) + tuple(read()))
            return value() if callable(value) else value
        self.e.hook(address, run, nstack)

    def run(self, handler, data, **kwargs):
        """The hooked function."""
        """The handler on a packet; the calls it made."""
        self.e.mu.mem_write(self.packet, data + bytes(16))
        self.log.clear()
        self.e.call(handler, ecx=self.packet, limit=1_000_000, **kwargs)
        return list(self.log)


def copies(game, rng, mutant):
    """The handlers that copy the packet to their own stack and call one function."""
    for handler, (size, callee, taken, register, other) in COPIES.items():
        def read(register=register, taken=taken, other=other):
            """The callee's arguments."""
            copy = game.e.read(game.reg(register), taken)
            return (copy,) if other is None else (copy, game.reg("ecx"))
        game.hook(callee, 0, read)
        for _ in range(8):
            data = bytes(rng.randrange(256) for _ in range(size))
            copy = data[:-1] + bytes([data[-1] ^ 1]) if mutant == "copy_a_byte_short" else data
            want(game.run(handler, data), [(callee, copy) if other is None else (callee, copy, other)], f"{handler:#x}")


def chat(game, rng, mutant):
    """0x26: FUN_0045dfc0 rebuilds the packet as a record, the name at +10 and the message at +26."""
    def read():
        """The callee's arguments."""
        record = game.reg("ecx")
        return game.e.read(record, 10), game.e.cstr(record + 10), game.e.cstr(record + 26)
    game.hook(0x49F490, 0, read)
    for index in range(16):
        head = bytes([0x26]) + bytes(rng.randrange(256) for _ in range(9))
        name = "".join(rng.choice("abcXYZ_-") for _ in range(index))   # 15: the longest name a game takes
        message = "".join(rng.choice("hello !?") for _ in range(rng.randrange(200)))
        data = head + name.encode() + b"\0" + message.encode() + b"\0"
        first, second = (message, name) if mutant == "chat_name_after_message" else (name, message)
        want(game.run(0x45DFC0, data), [(0x49F490, head, first, second)], "0x26")


def stats(game, rng, mutant):
    """0x19..0x1f: FUN_0045d780 sets the player's stat, adding for gold and experience gains."""
    player = 0x4321
    game.e.w32(0x7A6A70, player)
    bases = {0xD: 0, 0xE: 0}
    game.hook(0x625480, 3, lambda: (game.e.arg(0), game.e.arg(1), game.e.arg(2)), lambda: bases[game.e.arg(1)])
    game.hook(0x627260, 4, lambda: tuple(game.e.arg(k) for k in range(4)))
    game.hook(0x45D4B0, 1, lambda: (game.reg("eax"), game.reg("esi"), game.e.arg(0)))
    for _ in range(12):
        bases[0xD], bases[0xE] = rng.getrandbits(30), rng.getrandbits(30)
        byte, word, long, stat = rng.randrange(256), rng.getrandbits(16), rng.getrandbits(32), rng.randrange(256)
        # packet: (the bytes after the id, the stat, the value, the stat read first)
        rows = {0x19: (bytes([byte]), 0xE, bases[0xE] + byte, 0xE), 0x1A: (bytes([byte]), 0xD, bases[0xD] + byte, 0xD),
                0x1B: (struct.pack("<H", word), 0xD, bases[0xD] + word, 0xD), 0x1C: (struct.pack("<I", long), 0xD, long, None),
                0x1D: (bytes([stat, byte]), stat, byte, None), 0x1E: (bytes([stat]) + struct.pack("<H", word), stat, word, None),
                0x1F: (bytes([stat]) + struct.pack("<I", long), stat, long, None)}
        for opcode, (body, which, value, base) in rows.items():
            value &= 0xFFFFFFFF
            if mutant == "gain_is_a_set" and base is not None:
                value -= bases[base]
            if mutant == "stat_index_is_value" and opcode >= 0x1D:
                which = body[1]
            expected = [] if base is None else [(0x625480, player, base, 0)]
            expected += [(0x627260, player, which, value, 0), (0x45D4B0, which, player, value)]
            want(game.run(0x45D780, bytes([opcode]) + body), expected, f"{opcode:#x}")


def stat_effects(game, _rng, mutant):
    """FUN_0045d4b0 (EAX the stat, ESI the unit, the value on the stack): what a set stat starts."""
    unit, own = game.e.alloc(0x100), {"is": True}
    game.hook(0x480E70, 0, lambda: (game.reg("ecx"), game.reg("edx")))
    game.hook(0x4647D0, 0, lambda: (game.reg("ecx"),))
    game.hook(0x463DD0, 0, lambda: (), lambda: unit if own["is"] else unit + 4)
    game.hook(0x45D3B0, 0, lambda: (game.reg("eax"),))
    game.hook(0x45D3E0, 0, lambda: (game.reg("ecx"),))
    game.hook(0x4C1C10, 0, lambda: (game.reg("ecx"),))
    for stat in range(16):
        for value in (0, 5):
            for mode in (1, 0x11):
                for is_own in (True, False):
                    own["is"] = is_own
                    game.e.w32(unit + 0x10, mode)
                    expected = []
                    if stat == 6 and mode == 0x11 and (value or mutant == "revive_without_life"):
                        expected = [(0x480E70, unit, 5), (0x4647D0, unit)]
                    elif stat == 0xC:
                        expected = [(0x463DD0,), (0x45D3B0, unit if is_own else unit + 4), (0x463DD0,)]
                        if is_own:
                            expected += [(0x45D3E0, unit), (0x4C1C10, unit)]
                    elif stat in (0, 2):
                        expected = [(0x4C1C10, unit)]
                    game.log.clear()
                    game.e.call(0x45D4B0, value, regs={"eax": stat, "esi": unit}, limit=100_000)
                    want(game.log, expected, f"stat {stat} value {value} mode {mode:#x} own {is_own}")


def act_time(game, rng, mutant):
    """0x53: FUN_0045e300 hands the act's time on only when the client's act is the player's (unit +0x1c)."""
    unit = game.e.alloc(0x100)
    game.hook(0x463DD0, 0, lambda: (), unit)
    game.hook(0x4646A0, 0, lambda: (), 0x55)
    game.hook(0x61C240, 5, lambda: tuple(game.e.arg(k) for k in range(5)))
    game.hook(0x4646C0, 0, lambda: ())
    game.hook(0x4C1BC0, 0, lambda: (game.e.read(game.reg("ecx"), 1),))
    for index in range(12):
        phase, when, eclipse = rng.getrandbits(32), rng.getrandbits(32), rng.randrange(2)
        here = index % 3 != 0
        game.e.w32(0x7A0634, 0x999)
        game.e.w32(unit + 0x1C, 0x999 if here else 0x998)
        data = bytes([0x53]) + struct.pack("<IIB", phase, when, eclipse)
        expected = [(0x463DD0,)]
        if here or mutant == "other_act_drawn":
            expected += [(0x4646A0,), (0x61C240, 0x999, 0x55, phase, when, eclipse), (0x4646C0,), (0x463DD0,),
                         (0x4C1BC0, b"\x47")]
        want(game.run(0x45E300, data), expected, "0x53")


def reassign(game, rng, mutant):
    """0x15: FUN_0045d160 puts the unit of type +1 and id +2 at +6, +8 (flag +10); one it hasn't got is left."""
    unit, own, there = game.e.alloc(0x100), game.e.alloc(0x100), {"is": True}
    game.hook(0x463990, 0, lambda: (game.reg("ecx"), game.reg("edx")), lambda: unit if there["is"] else 0)
    game.hook(0x4654C0, 2, lambda: (game.reg("ecx"), game.reg("edx"), game.e.arg(0), game.e.arg(1)))
    game.hook(0x620BB0, 1, lambda: (game.e.arg(0),), 0x70)
    game.hook(0x61A1B0, 1, lambda: (game.e.arg(0),), 0x71)
    game.hook(0x6427F0, 1, lambda: (game.e.arg(0),), 2)
    game.hook(0x463DD0, 0, lambda: (), own)
    for index in range(12):
        kind, ident, x, y, flag = rng.randrange(2), rng.getrandbits(32), rng.getrandbits(16), rng.getrandbits(16), rng.randrange(256)
        there["is"] = index % 4 != 0
        data = bytes([0x15, kind]) + struct.pack("<IHHB", ident, x, y, flag)
        expected = [(0x463990, ident, kind)]
        if there["is"]:
            expected += [(0x4654C0, unit, x, x if mutant == "reassign_y_is_x" else y, flag), (0x620BB0, unit),
                         (0x61A1B0, 0x70), (0x6427F0, 0x71), (0x463DD0,)]
        want(game.run(0x45D160, data), expected, "0x15")


def run(mutant=None):
    """The hooked function."""
    """Every handler on its own emulator (their callees' hooks overlap); raises Fail on a difference."""
    for handler in (copies, chat, stats, stat_effects, act_time, reassign):
        game = Game()
        handler(game, random.Random(29), mutant)


def main():
    """Check or mutation-check."""
    if sys.argv[1:] not in ([], ["--mutation-check"]):
        print("usage: scmd_client_forwarders.py [--mutation-check]", file=sys.stderr)
        return 2
    try:
        run()
    except Fail as failure:
        print(f"FAIL {failure}")
        return 1
    print("ok: each handler handed on what the table says")
    if sys.argv[1:]:
        missed = []
        for mutant in MUTANTS:
            try:
                run(mutant)
                missed.append(mutant)
            except Fail:
                pass
        if missed:
            print(f"FAIL mutants not caught: {', '.join(missed)}")
            return 1
        print(f"ok: {len(MUTANTS)} mutants caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())
