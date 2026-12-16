# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's ping_throttle, FUN_0044cd70.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u ping_throttle.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0044cd70

FUN_0044cd70 (`ping_throttle`) takes no arguments and a plain `RET` (54 bytes,
0x44cd70..0x44cda5; net-join.md:411): `GetTickCount` (the import slot at
[0x6cc260]) gives `now`; while DAT_0x7a049c (unsigned) is at or above `now`
nothing runs and EAX keeps `now`. Past that it calls the C->S ping sender
FUN_00477dd0 (d2d_c2s_ping, net-send-one-byte.md:54), stores `now` at
DAT_0x7a04a0, reads the record pointer at [0x7a0438] into EAX (its +0x1ef
flag byte is tested and nothing branches on it), and sets DAT_0x7a049c :=
now + 0x1388 (5000 ms, the next slot) — so EAX comes back the record pointer.
The only caller is the main loop FUN_004565e0 at 0x456600.

The oracle points the import slot at a hooked scratch stub answering `now`,
hooks the ping sender, presets the three globals and a record block, and
checks the ping call, the two stored dwords, the returned EAX on both paths
and the preserved ESI. The mutants bend the slot comparison, drop the ping or
one of the two stores, use the wrong interval, or answer EAX with `now` on
the ping path.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x44CD70
FN_POINTER = 0x6CC260                    # the GetTickCount import slot
PING = 0x477DD0                          # the C->S ping sender (d2d_c2s_ping)
NEXT = 0x7A049C                          # the next slot: ping runs when this is below now
LAST = 0x7A04A0                          # the time of the last ping
RECORD_PTR = 0x7A0438                    # the record whose +0x1ef byte is tested
INTERVAL = 0x1388                        # 5000 ms
RECORD_SIZE = 0x200
LAST_KEEP = 0xA5A5A5A5                    # the preset DAT_0x7a04a0, kept when no ping runs
ESI_KEEP = 0x5E5E5E5E
MASK = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


class Case:
    """One call: the preset slot, the clock's answer and the ping sender's reply."""

    def __init__(self, next_slot, now, record, ping_reply):
        self.next_slot = next_slot & MASK
        self.now = now & MASK
        self.record = record
        self.ping_reply = ping_reply & MASK


class World:
    """The hooked stub and ping sender; records the ping and answers `now`."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.now = 0
        self.ping_reply = 0
        stub = machine.alloc(16)
        machine.mu.mem_write(stub, b"\xC3\x90" * 8)
        machine.hook(stub, self._tick, 0)
        machine.w32(FN_POINTER, stub)
        machine.hook(PING, self._ping, 0)

    def _tick(self, e):
        return self.now

    def _ping(self, e):
        self.calls.append(("ping",))
        return self.ping_reply


def make_record(machine):
    block = machine.alloc(RECORD_SIZE)
    machine.mu.mem_write(block, bytes().join(
        (0xC0DE0000 + i).to_bytes(4, "little") for i in range(0, RECORD_SIZE, 4)))
    machine.mu.mem_write(block + 0x1EF, b"\x04")      # the tested flag byte
    return block


def model(case, claim=None):
    """What the call leaves behind: (ping calls, next slot, last time, EAX).

    Computed from the case alone, independent of what the run recorded.
    """
    skip = case.next_slot >= case.now
    if claim == "boundary_off":
        skip = case.next_slot > case.now              # the equal slot pings too
    if skip:
        return [], case.next_slot, LAST_KEEP, case.now
    if claim == "ping_skipped":
        return [], case.next_slot, case.now, case.record
    interval = INTERVAL + 1 if claim == "interval_wrong" else INTERVAL
    next_slot = case.next_slot if claim == "next_slot_not_stored" \
        else (case.now + interval) & MASK
    last = LAST_KEEP if claim == "last_not_stored" else case.now
    eax = case.now if claim == "eax_is_now" else case.record
    return [("ping",)], next_slot, last, eax


CLAIMS = (
    "boundary_off",
    "ping_skipped",
    "next_slot_not_stored",
    "last_not_stored",
    "interval_wrong",
    "eax_is_now",
)


def fixed_cases(machine):
    record = make_record(machine)
    return [
        Case(0x1000, 0x2000, record, 0x77),          # the slot is past: the ping runs
        Case(0x2000, 0x2000, record, 0x77),          # the equal slot: nothing runs
        Case(0x3000, 0x2000, record, 0x77),          # the slot is in the future
        Case(0xFFFFFFFF, 0x10, record, 0x77),        # unsigned edge: the slot is above
        Case(0, 0, record, 0x77),                    # both zero: nothing runs
    ]


def random_cases(rng, count, machine):
    cases = []
    for _ in range(count):
        now = rng.getrandbits(32)
        slot = rng.choice([now, (now + rng.getrandbits(8)) & MASK,
                           (now - rng.getrandbits(8)) & MASK, rng.getrandbits(32)])
        cases.append(Case(slot, now, make_record(machine), rng.getrandbits(32)))
    return cases


def describe(case):
    return f"slot={case.next_slot:#x} now={case.now:#x}"


def verify(machine, world, case, entry_sp, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.calls = []
    world.now = case.now
    world.ping_reply = case.ping_reply
    machine.w32(NEXT, case.next_slot)
    machine.w32(LAST, LAST_KEEP)
    machine.w32(RECORD_PTR, case.record)
    eax = machine.call(ADDR, regs={"esi": ESI_KEEP}, limit=300)
    want = model(case, claim)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    if world.calls != want[0]:
        raise CaseFailure(f"{describe(case)}: calls {world.calls}, model says {want[0]}")
    got_next = machine.r32(NEXT)
    if got_next != want[1]:
        raise CaseFailure(f"{describe(case)}: the next slot is {got_next:#x}, model says {want[1]:#x}")
    got_last = machine.r32(LAST)
    if got_last != want[2]:
        raise CaseFailure(f"{describe(case)}: the last time is {got_last:#x}, "
                          f"model says {want[2]:#x}")
    if eax != want[3]:
        raise CaseFailure(f"{describe(case)}: EAX {eax:#x}, model says {want[3]:#x}")
    esi = machine.mu.reg_read(UC_X86_REG_ESI) & MASK
    if esi != ESI_KEEP:
        raise CaseFailure(f"{describe(case)}: ESI {esi:#x}, the prologue keeps {ESI_KEEP:#x}")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != entry_sp + 4:
        raise CaseFailure(f"{describe(case)}: ESP {sp:#x}, the plain RET wants {entry_sp + 4:#x}")
    return eax


def main():
    parser = argparse.ArgumentParser(description="the ping throttle")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4       # the return word, no argument
    cases = fixed_cases(machine)
    cases += random_cases(rng, max(0, args.count - len(cases)), machine)

    for number, case in enumerate(cases):
        try:
            verify(machine, world, case, entry_sp)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} ping_throttle")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, world, case, entry_sp, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{ADDR:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
