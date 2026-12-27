#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00528890: the SRP answer check — 1 when the server's M2 equals SHA-1(A, M1, K).

# gaps-runs: 00528890

    cd tools/emu && .venv/bin/python srp_answer_check.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x528890 0x528960`, 2026-12-24; srp-sha.md "The
client"): ECX is a context pointer whose first word is dead-loaded (`MOV
ECX,[ECX]` at 0x5288a3, the result overwritten by `LEA ECX,[EBP-0x18]`), and
the record plus the server's M2 buffer arrive on the stack (`RET 8`). It
computes M2 through FUN_00528480 with record+0x60 (A), record+0xA8 (M1) and
record+0x80 (K) as inputs and its own local at EBP-0x18 as out, then compares
exactly 20 bytes — a dword loop of five steps, `EDX = 0x14` at 0x5288c4 —
between that digest and the given M2; any difference leaves EAX non-zero,
full equality clears it, and `SETZ CL; MOV EAX,ECX` (0x528947..0x528950)
returns 1 for equality and 0 otherwise. The record is srp-sha.md's client
record: user +0, password +0x20, a +0x40, A +0x60, K +0x80, M1 +0xa8. Its
sole caller is FUN_005224C0 at 0x5224cb, the 0x54 check (srp-sha.md:131);
FUN_00528480 is "(A, M1, K, out): M2 = SHA-1(A, M1, K)" (srp-sha.md:115).
Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x528890 0x528960 /tmp/d.txt

FUN_00528480 is a recorded stand-in that writes the case's planted answer into
out; the real callee fills only the 20 digest bytes, and the rig also fills
the four bytes above them — out's own EBP-4 canary slot — so the length upper
bound stays observable (no read past them can change a result).
__security_check_cookie (0x681a48) is hooked to record and hand back the
incoming EAX, which the real check leaves alone. Every callee hook fires
deterministically, so the events are the claim.

Checks game.exe only: no d2d counterpart can be claimed yet.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "equal_returns_zero",
    "difference_returns_one",
    "compare_truncated_to_16",
    "compare_extended_to_24",
    "sha_arg_a_offset_wrong",
    "sha_args_swapped",
    "compared_against_record_slot",
    "cookie_check_missing",
    "esp_not_adjusted",
    "esi_clobbered",
    "edi_clobbered",
    "entry_ecx_dereferenced",
)

FUNC = 0x528890
NAME = "srp_answer_check"
SHA_M2 = 0x528480               # FUN_00528480 (A, M1, K, out; RET 0x10): the M2 stand-in
COOKIE_CHECK = 0x681A48         # __security_check_cookie: keeps EAX
A_OFF = 0x60                    # the record's A slot (srp-sha.md's client record)
K_OFF = 0x80                    # the K slot
M1_OFF = 0xA8                   # the M1 slot
M2_SLOT_OFF = 0xFC              # untouched record bytes a wrong reading could compare against
RECORD_SIZE = 0x110             # covers every slot above, and the +0xC8 end of M1
DIGEST_LEN = 20                 # EDX = 0x14 at 0x5288c4: exactly twenty bytes compared
OUT_FRAME_OFF = 0x18            # the digest lands in the EBP-0x18 local (SUB ESP,0x18)
SLOT_FILL = 0xA5A5A5A5          # the record's untouched fill
SENTINEL_ESI = 0xE51E51E5       # ESI and EDI are pushed at entry and restored on every path
SENTINEL_EDI = 0xC0DE0C0D


def label_for(address, names):
    """The planted buffers become names; anything else stays an address."""
    if address in names:
        return names[address]
    return f"{address & 0xFFFFFFFF:#x}"


class CaseFailure(Exception):
    pass


def base():
    """The stack top machine.call starts at; the two arguments sit above it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def out_address():
    """The EBP-0x18 local: entry ESP is base() - 12 (RET slot plus two args), then
    PUSH EBP puts EBP at base() - 16."""
    return base() - 12 - 4 - OUT_FRAME_OFF


class Rig:
    """FUN_00528480 and __security_check_cookie recorded; the planted buffers named."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.names = {}            # address -> label of the planted buffers
        self.answer = b""          # what on_sha writes into out, set per case
        machine.hook(SHA_M2, self.on_sha, 4)
        machine.hook(COOKIE_CHECK, self.on_cookie, 0)

    def on_sha(self, machine):
        out = machine.arg(3)
        machine.mu.mem_write(out, self.answer)   # 24 bytes: the digest and its canary slot
        self.events.append(("sha", label_for(machine.arg(0), self.names),
                            label_for(machine.arg(1), self.names),
                            label_for(machine.arg(2), self.names), out))
        return 0

    def on_cookie(self, machine):
        self.events.append(("cookie",))
        return machine.mu.reg_read(UC_X86_REG_EAX)   # the real check leaves EAX alone


class Case:
    """One run: where the planted M2 differs from the computed digest, or a null ECX."""

    def __init__(self, diff_byte=None, ecx_bad=False):
        self.diff_byte = diff_byte      # None, or 0..23: m2[diff_byte] ^= 0x11
        self.ecx_bad = ecx_bad          # a null entry ECX faults the dead load at 0x5288a3

    @property
    def answer(self):
        """The digest stand-in the rig writes to out; never equals the record's fill."""
        return bytes(((0x5A ^ index) & 0xFF) for index in range(DIGEST_LEN + 4))

    @property
    def m2(self):
        """The server's buffer: the answer pattern, bent at diff_byte when planted."""
        data = bytearray((0x5A ^ index) & 0xFF for index in range(DIGEST_LEN + 12))
        if self.diff_byte is not None:
            data[self.diff_byte] ^= 0x11
        return bytes(data)

    def arm(self, machine, rig):
        """Plant the record, its slots, a context and the M2 buffer; return them."""
        record = machine.alloc(RECORD_SIZE)
        for offset in range(0, RECORD_SIZE, 4):
            machine.w32(record + offset, SLOT_FILL)
        for slot_off, label_text in ((A_OFF, "A"), (K_OFF, "K"), (M1_OFF, "M1")):
            slot = record + slot_off
            rig.names[slot] = label_text
            filler = bytes(((0x30 + slot_off + index) & 0xFF) for index in range(32))
            machine.mu.mem_write(slot, filler)     # unread; planted so a dump reads plausibly
        rig.names[record] = "record"
        context = machine.alloc(16)
        machine.w32(context, record)               # the real context's first word is a pointer
        m2 = machine.alloc(DIGEST_LEN + 12)
        machine.mu.mem_write(m2, self.m2)
        rig.names[m2] = "m2"
        return record, context, m2


def plan(case, record, names, mutation=None):
    """The events, EAX and ESP a real run must produce.

    One expectation bends per claim; every bend is observable on some fixed case.
    """
    out = out_address()
    a_label = label_for(record + A_OFF, names)
    k_label = label_for(record + K_OFF, names)
    m1_label = label_for(record + M1_OFF, names)
    if mutation == "sha_arg_a_offset_wrong":       # the model reads the wrong record slot
        a_label = label_for(record + M2_SLOT_OFF, names)
    sha = ("sha", a_label, m1_label, k_label, out)   # FUN_00528480's (A, M1, K, out) order
    if mutation == "sha_args_swapped":               # the model swaps M1 and K
        sha = ("sha", a_label, k_label, m1_label, out)
    events = [sha]

    if case.ecx_bad:                               # the dead load faults before anything runs
        if mutation == "entry_ecx_dereferenced":   # the model skips the load; the check runs
            pass
        else:
            return [], 0, 0, True
    if mutation != "cookie_check_missing":
        events.append(("cookie",))

    length = DIGEST_LEN
    if mutation == "compare_truncated_to_16":      # the model stops four bytes early
        length = 16
    if mutation == "compare_extended_to_24":       # and reads the canary-slot bytes too
        length = DIGEST_LEN + 4
    if mutation == "compared_against_record_slot":
        equal = case.answer[:length] == bytes((SLOT_FILL & 0xFF,) * length)
    else:
        equal = case.answer[:length] == case.m2[:length]

    eax = 1 if equal else 0
    if mutation == "equal_returns_zero":
        eax = 0                                    # equality reads as a failed check
    if mutation == "difference_returns_one":
        eax = 1                                    # a difference reads as a match
    esp = base() - 8 if mutation == "esp_not_adjusted" else base()   # a plain RET leaves the args
    return events, eax, esp, False


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, (str, bool))
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.names = {}
    rig.answer = case.answer
    record, context, m2 = case.arm(machine, rig)
    want = plan(case, record, rig.names, claim)
    faulted = False
    try:
        machine.call(FUNC, record, m2, ecx=(0 if case.ecx_bad else context),
                     regs={"esi": SENTINEL_ESI, "edi": SENTINEL_EDI}, limit=100000)
    except RuntimeError:
        faulted = True
    mu = machine.mu
    diffs = []
    if want[3]:
        if not faulted:
            diffs.append("the run returned but the model wants a fault at 0x5288a3")
        elif rig.events:
            diffs.append(f"events ran before the fault: {show(rig.events)}")
    else:
        if faulted:
            diffs.append("the model wanted a return but the run faulted")
        else:
            if rig.events != want[0]:
                diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want[0])}")
            if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
            eax = mu.reg_read(UC_X86_REG_EAX)
            if eax != want[1]:
                diffs.append(f"EAX left at {eax:#x}, the model wants {want[1] & 0xFFFFFFFF:#x}")
            esp = mu.reg_read(UC_X86_REG_ESP)
            if esp != want[2]:
                diffs.append(f"ESP left at {esp:#x}, the model wants {want[2]:#x}")
            esi_expect = 0 if claim == "esi_clobbered" else SENTINEL_ESI
            edi_expect = 0 if claim == "edi_clobbered" else SENTINEL_EDI
            for name, register, expect in (("ESI", UC_X86_REG_ESI, esi_expect),
                                           ("EDI", UC_X86_REG_EDI, edi_expect)):
                got = mu.reg_read(register)
                if got != expect:
                    diffs.append(f"{name} left at {got:#x}, the model wants {expect:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(),                             # equal digests: 1, one sha call, the cookie last
        Case(diff_byte=0),                  # a difference at byte 0: 0
        Case(diff_byte=17),                 # the first sixteen equal; only the tail differs
        Case(diff_byte=22),                 # the twenty compared bytes are equal; canary slot is not
        Case(diff_byte=19),                 # the last compared byte differs: 0
        Case(ecx_bad=True),                 # the dead load at 0x5288a3 faults on a null ECX
    ]


def random_cases(rng, count):
    """Difference positions and bad contexts of their own."""
    cases = []
    for _ in range(count):
        if rng.randrange(10) == 0:
            cases.append(Case(ecx_bad=True))
            continue
        diff = None if rng.randrange(4) == 0 else rng.randrange(DIGEST_LEN + 4)
        cases.append(Case(diff_byte=diff))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    context = "null" if case.ecx_bad else "valid"
    return f"M2 differs at byte {case.diff_byte}, {context} ECX"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()