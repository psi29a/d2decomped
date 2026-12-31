# SPDX-License-Identifier: GPL-3.0-or-later
"""When game.exe 1.14d saves a running game by itself, and whom.

    uv run python autosave_frames.py [--exe game.exe] [--mutation-check]
    uv run python autosave_frames.py [--exe game.exe] inc > ../../tests/autosave_frames_cases.inc

# gaps-runs: FUN_0052ca10

The server's frame 0x52d440 (EBX the game) tests the game's frame, +0xa8, before anything else
(0x52d453..0x52d477): `frame & 0x80001fff`, the signed remainder by 0x2000. On 0, unless the idle sweep
0x52d350 dropped a client this frame (it saves everyone itself then), it calls 0x52ca10, which hands
every client of the list at +0x88 that has a player unit to the save writer 0x532400.

Runs both for real, with the arena flag, the sweep, the unit and name getters and the writer hooked. The
clients are in state 0, for which the rest of 0x52d440 does nothing. Each case is a frame, whether the
sweep dropped someone and which clients have a unit; the answer is the clients saved, in order.
tests/test_autosave.cpp gives d2d's autosave_due the same frames.

`--mutation-check` changes one byte or word of game.exe's test at a time; the cases must notice each.
"""
import argparse
import random

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

FRAME, SAVE_EACH = 0x52D440, 0x52CA10
CLIENTS = 4
MUTATIONS = {
    "every 0x1000 frames": (0x52D45C, bytes.fromhex("25ff1f0080"), bytes.fromhex("25ff0f0080")),
    "every 0x4000 frames": (0x52D45C, bytes.fromhex("25ff1f0080"), bytes.fromhex("25ff3f0080")),
    "the sweep's drop ignored": (0x52D4B9, bytes.fromhex("7507"), bytes.fromhex("9090")),
    "every other frame": (0x52D470, bytes.fromhex("7505"), bytes.fromhex("7405")),
    "a client without a unit saved": (0x52CA45, bytes.fromhex("0f8488000000"), bytes.fromhex("909090909090")),
}


class Rig:
    """One emulated game with a list of clients."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.game = machine.alloc(0x2000)
        self.clients = [machine.alloc(0x518) for _ in range(CLIENTS)]
        machine.w32(self.game + 0x88, self.clients[0])
        for client, after in zip(self.clients, [*self.clients[1:], 0], strict=True):
            machine.w32(client + 0x4A8, after)
        self.dropped, self.units, self.saved = 0, 0, []
        machine.hook(0x53FCA0, lambda _: 1, 0)              # the arena flag: 0 is a fatal
        machine.hook(0x52D350, self.sweep, 2)
        machine.hook(0x537860, self.unit, 2)
        machine.hook(0x538830, lambda e: e.mu.reg_read(UC_X86_REG_ECX) + 0xD, 0)
        machine.hook(0x532400, self.save, 2)

    def sweep(self, machine):
        """0x52d350(game, dropped*): the idle sweep."""
        machine.w32(machine.arg(1), self.dropped)
        return 0

    def unit(self, machine):
        """0x537860(client, 0): its player unit, here its number + 1, or none."""
        number = self.clients.index(machine.arg(0))
        return number + 1 if self.units >> number & 1 else 0

    def save(self, machine):
        """0x532400(ECX game, EDX unit, name, 0): the save writer."""
        assert machine.mu.reg_read(UC_X86_REG_ECX) == self.game
        number = machine.mu.reg_read(UC_X86_REG_EDX) - 1
        if number >= 0:
            assert machine.arg(0) == self.clients[number] + 0xD and machine.arg(1) == 0
        self.saved.append(number)
        return 1

    def run(self, frame, dropped, units):
        """One server frame; the numbers of the clients saved."""
        self.dropped, self.units, self.saved = dropped, units, []
        self.machine.w32(self.game + 0xA8, frame)
        self.machine.call(FRAME, regs={"ebx": self.game}, limit=100_000)
        return tuple(self.saved)


def cases():
    """The frames around each boundary, then random ones."""
    rng = random.Random(1)
    out = []
    for turn in (0, 1, 2, 3, 7, 0x3FFFF, 0x40000, 0x7FFFF):
        for near in (-1, 0, 1, 0x1000):
            frame = turn * 0x2000 + near
            if frame > 0:
                out.append((frame, 0, 0b1111))
    out += [(0x2000, 1, 0b1111), (0x2000, 0, 0b1010), (0x4000, 0, 0b0001), (0x4000, 0, 0), (0x2001, 1, 0b1111)]
    for _ in range(200):
        frame = rng.randrange(1, 1 << 18) * 0x2000 if rng.random() < 0.5 else rng.randrange(1, 1 << 31)
        out.append((frame, int(rng.random() < 0.2), rng.randrange(16)))
    return out


def model(frame, dropped, units):
    """The rule read above."""
    return tuple(n for n in range(CLIENTS) if units >> n & 1) if frame % 0x2000 == 0 and not dropped else ()


def difference(rig):
    """The first case game.exe answers otherwise than the rule, or None."""
    for case in cases():
        try:
            got = rig.run(*case)
        except (AssertionError, IndexError, RuntimeError, SystemExit, ValueError) as error:                          # a mutant may run off
            return f"{case}: {error}"
        if got != model(*case):
            return f"frame {case[0]:#x} dropped {case[1]} units {case[2]:04b}: saved {got}, the rule {model(*case)}"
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
        print("// The frames game.exe saves a running game on (tools/emu/autosave_frames.py inc): the frame, whether it saved.")
        for frame, dropped, units in cases():
            if not dropped and units:
                print(f"    {{ {frame:#x}u, {'true' if rig.run(frame, dropped, units) else 'false'} }},")
        return
    print(f"ok: {len(cases())} frames")
    if args.mutation_check:
        for name, (address, stock, changed) in MUTATIONS.items():
            mutant = Rig(args.exe)
            assert mutant.machine.read(address, len(stock)) == stock, name
            mutant.machine.mu.mem_write(address, changed)
            caught = difference(mutant)
            if not caught:
                raise SystemExit(f"FAIL mutation '{name}' not caught")
            print(f"caught {name}: {caught}")


if __name__ == "__main__":
    main()
