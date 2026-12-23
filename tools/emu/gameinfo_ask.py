# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's gameinfo_ask, FUN_00442e00.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u gameinfo_ask.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00442e00

FUN_00442e00 (`gameinfo_ask`) takes no arguments and a plain `RET` (44 bytes,
0x442e00..0x442e2b; chatdlg.md's FUN_00442e00 row): EDX := DAT_0070ebd8, the
request id FUN_00442dd0 parked there when a game was clicked on a realm; a
value of -1 means nothing is queued and the function returns at once. Past
that it calls the MCP 0x06 sender FUN_0044a610 with ECX = 0x798ab8, the name
buffer FUN_00442dd0 filled, and EDX = that id (the sender keeps the low word
as DAT_00798f8c, the request id the 0x05/0x06 replies compare against), then
stores the id's low word at DAT_0077bbe0 — the word the chat loop's state-3
block switches on to show a game's details (FUN_00442eb0) — and clears
DAT_0070ebd8 to -1, so the ask goes out once. The ask path leaves the sender's
answer in EAX with the id's low word over its own; the idle path leaves EAX alone.

The only caller is the chat loop FUN_00441500 at 0x4418e3: the timer at
DAT_0077bdb8 fires once its 0x3e8 ms are up, which sets the work flag and
calls this (bnet_poll.py hooks it as TIMER_C).

The oracle hooks the sender, presets the queued id and the two globals the
call writes, and checks the sender's two arguments, the two stored words, EAX
on both paths and the preserved ESP/EBX/ESI/EDI. EAX on the ask path is the
sender's answer with its low word replaced by the id's low word, because the
`MOV AX` at 0x442e15 writes AL and AH only; the idle path keeps the incoming
EAX. The mutants invert the idle test (twice), send the wrong name buffer,
take the wrong register for the id, drop either store, widen the word store to
a dword, keep the sender's high word in EAX, or skip the clear that keeps the
ask to once. Checks game.exe only: d2d has no realm client yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x442E00
MCP_SEND = 0x44A610                        # the MCP 0x06 sender (FUN_0044a610)
QUEUED_ID = 0x70EBD8                       # DAT_0070ebd8: the queued request id, -1 when none
DETAIL_ID = 0x77BBE0                       # DAT_0077bbe0: the id whose details the chat loop shows
NAME_BUFFER = 0x798AB8                     # the name buffer FUN_00442dd0 fills (0x100 bytes)
IDLE = 0xFFFFFFFF                          # -1: nothing queued
NAME_KEEP = 0xA5A5A5A5                     # the preset at 0x798ab8, which the call leaves alone
EBX_KEEP, ESI_KEEP, EDI_KEEP = 0x11223344, 0x55667788, 0x99AABBCC
PRESERVED = {"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI}
MASK = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


class Case:
    """One call: the queued id, what the sender answers and the incoming EAX."""

    def __init__(self, queued, reply, incoming=0):
        self.queued = queued & MASK
        self.reply = reply & MASK
        self.incoming = incoming & MASK


class World:
    """The hooked MCP sender; records its two arguments and answers `reply`."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []                    # (ECX, EDX) per call
        self.reply = 0
        machine.hook(MCP_SEND, self._send, 0)

    def _send(self, e):
        self.calls.append(("send", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        return self.reply


def model(case, claim=None):
    """What the call leaves behind: (sender calls, DAT_0077bbe0, DAT_0070ebd8, EAX).

    Computed from the case alone, independent of what the run recorded. EAX is the
    incoming one on the idle path; on the ask path the sender's answer, its low word
    replaced by the id's (the tail's MOV AX).
    """
    idle = case.queued == IDLE
    if claim == "idle_test_inverted":
        idle = not idle                    # the queued id sends and the idle one is skipped
    if claim == "idle_test_signed":
        idle = case.queued < 0x80000000    # a signed compare: only 0 is idle
    if idle:
        return [], DETAIL_KEEP, IDLE, case.incoming & MASK
    name = NAME_BUFFER
    if claim == "name_buffer_wrong":
        name = NAME_BUFFER + 0x100         # the next buffer instead of the queued name
    identifier = case.queued
    if claim == "id_from_edx_dropped":
        identifier = 0                     # EDX was never loaded: the sender gets zero
    if claim == "id_high_word":
        identifier = case.queued >> 16
    calls = [("send", name, identifier)]
    detail = (DETAIL_KEEP & 0xFFFF0000) | (case.queued & 0xFFFF)   # the store writes a word
    if claim == "detail_not_stored":
        detail = DETAIL_KEEP
    if claim == "detail_word_widened":
        detail = case.queued & MASK        # a dword store would carry the id's high half
    queued = IDLE
    if claim == "clear_dropped":
        queued = case.queued
    # EAX on the ask path is the sender's answer with its low word replaced by the id's
    # low word: the MOV AX at 0x442e15 writes AL and AH only. The idle path keeps the
    # incoming EAX, since nothing runs there.
    eax = (case.reply & MASK & 0xFFFF0000) | (case.queued & 0xFFFF)
    if claim == "eax_high_word_kept":
        eax = case.reply & MASK            # a dword store would leave the answer alone
    return calls, detail, queued, eax if not idle else case.incoming & MASK


# The word store at 0x442e1b writes two bytes and leaves the high half alone, so a
# preset with a nonzero high half shows up as a half-written dword.
DETAIL_KEEP = 0x5A5A0000                  # the preset DAT_0077bbe0, kept when nothing is queued
CLAIMS = (
    "idle_test_inverted",
    "idle_test_signed",
    "name_buffer_wrong",
    "id_from_edx_dropped",
    "id_high_word",
    "detail_not_stored",
    "detail_word_widened",
    "clear_dropped",
    "eax_high_word_kept",
)


def fixed_cases():
    return [
        Case(0, 0x77),                     # a queued id of zero still asks
        Case(1, 0x77),
        Case(0xFFFF, 0x77),                # the low word is already the whole id
        Case(0x10000, 0x77),               # a high word the detail store must drop
        Case(0x80000000, 0x77),            # the idle test reads this as negative
        Case(0xFFFFFFFE, 0x77),
        Case(IDLE, 0x77),                  # nothing queued: the sender stays out
        Case(0x1234, 0),                   # a zero answer still reaches EAX
        Case(IDLE, 0x77, 0x5A5A5A5A),      # the idle path leaves the incoming EAX
        Case(0x1234, 0x77, 0x5A5A5A5A),    # the ask path replaces it with the sender's answer
    ]


def random_case(rng):
    queued = rng.choice([0, 1, 0xFFFF, 0x10000, 0x7FFFFFFF, 0x80000000,
                         IDLE, IDLE - 1, rng.getrandbits(32)])
    return Case(queued, rng.choice([0, 1, 0x77, rng.getrandbits(32)]),
                rng.choice([0, 0x5A5A5A5A, rng.getrandbits(32)]))


def describe(case):
    return f"queued={case.queued:#x} reply={case.reply:#x} eax={case.incoming:#x}"


def verify(machine, world, case, entry_sp, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.calls = []
    world.reply = case.reply
    machine.w32(QUEUED_ID, case.queued)
    machine.w32(DETAIL_ID, DETAIL_KEEP)
    machine.w32(NAME_BUFFER, NAME_KEEP)
    eax = machine.call(ADDR, regs={"eax": case.incoming, "ebx": EBX_KEEP,
                                   "esi": ESI_KEEP, "edi": EDI_KEEP}, limit=200)
    want = model(case, claim)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    if world.calls != want[0]:
        raise CaseFailure(f"{describe(case)}: sender calls {world.calls}, model says {want[0]}")
    got_detail = machine.r32(DETAIL_ID)
    if got_detail != want[1]:
        raise CaseFailure(f"{describe(case)}: DAT_0077bbe0 is {got_detail:#x}, "
                          f"model says {want[1]:#x}")
    got_queued = machine.r32(QUEUED_ID)
    if got_queued != want[2]:
        raise CaseFailure(f"{describe(case)}: DAT_0070ebd8 is {got_queued:#x}, "
                          f"model says {want[2]:#x}")
    if eax != want[3]:
        raise CaseFailure(f"{describe(case)}: EAX {eax:#x}, model says {want[3]:#x}")
    for name, sent in (("ebx", EBX_KEEP), ("esi", ESI_KEEP), ("edi", EDI_KEEP)):
        got = machine.mu.reg_read(PRESERVED[name]) & MASK
        if got != sent:
            raise CaseFailure(f"{describe(case)}: {name.upper()} {got:#x}, the prologue keeps {sent:#x}")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != entry_sp + 4:
        raise CaseFailure(f"{describe(case)}: ESP {sp:#x}, the plain RET wants {entry_sp + 4:#x}")
    if machine.r32(NAME_BUFFER) != NAME_KEEP:
        raise CaseFailure(f"{describe(case)}: the name buffer changed under the call")
    return eax


def main():
    parser = argparse.ArgumentParser(description="the queued MCP 0x06 ask")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261219)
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
    cases = fixed_cases()
    cases += [random_case(rng) for _ in range(max(0, args.count - len(cases)))]

    for number, case in enumerate(cases):
        try:
            verify(machine, world, case, entry_sp)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} gameinfo_ask")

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