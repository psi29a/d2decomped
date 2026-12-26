# SPDX-License-Identifier: GPL-3.0-or-later
r"""storm_live_block against game.exe (FUN_00411910).

    cd tools/emu && .venv/bin/python storm_live_block.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00411910

FUN_00411910 (132 bytes, `0x411910..0x411994`, fastcall EAX the candidate block
pointer, ECX forwarded, EDX the report switch, plain RET) is the live-block check
of chat-ignorelist.md ("FUN_00411910: is this a live Storm block?"): a null
pointer or a wrong `0x6f6d` tag at `[p-2]` or bit 1 of `[p-5]` report (with the
error code in ESI to FUN_004117a0, `ret 8`, carrying the ECX input and the
caller's EDI) and return 0; bit 0 set with a wrong trailing word at
`p + u16[p-8] - byte[p-6] - 10` only reports and returns 1. The four codes are
immediates loaded into ESI (measured: 0x85100081/7c/7a/7b for the four report
sites); they exceed the mapped image, so they are message codes passed by value,
not pointers.

## Oracle

The one callee is a hook (`ret 8`): it records which site fired from the ESI code
plus the two forwarded stack words and answers a random value read nowhere. The
model computes the report events (codes and forwarded words) and the final EAX
from the planted block before the call runs; fixed cases cover each exit path —
null with and without a report, bad tag reported and silent, bit 2 beating bit 0,
matching trailing word with a deterministic nonzero delta, wrong trailing word
reported and silent (including a fixed zero-delta case), no flag bits — plus
random ones. Twelve planted defects (`tag_offset_wrong`, `tag_word_swapped`,
`bit2_bit0_swapped`, `reject_bit_missing`, `tail_ignore_byte`,
`tail_keep_minus10_lost`, `tail_compare_inverted`, `codes_swapped`,
`report_always`, `eax_from_report`, `tail_fail_returns_0`, `args_not_forwarded`)
diverge on a fixed case, so each is caught at the default count and at
`--count 1`. The harness also checks EBX/ESI/EDI return as sentinels and ESP ends
balanced.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x411910            # storm_live_block: fastcall EAX ptr, ECX forwarded, EDX report switch
REPORT = 0x4117A0          # the Storm memory error report (chat-ignorelist.md), ret 8 at 0x4117c7
CODE_NULL = 0x85100081     # null pointer report site
CODE_TAG = 0x8510007C      # wrong tag report site
CODE_BIT2 = 0x8510007A     # bit 1 of [p-5] report site
CODE_TAIL = 0x8510007B     # wrong trailing word report site
TAG_OK = 0x6F6D            # the 'mo' tag word at [p-2] (block header dword 3, chat-ignorelist.md)
TAG_BAD = 0x1235           # a wrong tag planted for the bad-tag cases
TAIL_OK = 0x12B1           # the trailing word written when bit 0 is set (chat-ignorelist.md)
DECOY = 0xBEEF             # planted at user+4 (tag_offset_wrong target) and, when tail_ok
                           # is false, at the real tail; other reads return 0
D_EBX = 0xB3E8C0DE         # what the caller's registers hold; only EAX changes through the calls
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0
USER_OFF = 0x40            # the block pointer sits this far into a zeroed 0x100 allocation
TAIL_MAX_U16 = 0x60        # keeps every tail read (real and mutant) inside the allocation
CALL_LIMIT = 100


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00411910 on game.exe with the error report hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answer = 0

    def install(self):
        m = self.machine

        def report_hook(e):
            self.events.append(("report", e.mu.reg_read(UC_X86_REG_ESI), e.arg(0), e.arg(1)))
            return self.answer

        m.hook(REPORT, report_hook, 2)      # ret 8: two pushed words (the EDI value, the ECX input)

    def plan(self, case, rng):
        """Plant the block below the pointer and this case's facts."""
        m = self.machine
        user = m.alloc(0x100) + USER_OFF
        case["user"] = user
        if case["ptr"]:
            m.mu.mem_write(user - 2, struct.pack("<H", TAG_OK if case["tag_ok"] else TAG_BAD))
            m.mu.mem_write(user - 5, struct.pack("<B", case["flags"]))
            m.mu.mem_write(user + 4, struct.pack("<H", DECOY))   # nothing reads it: the tag_offset_wrong target
        if case["ptr"]:
            delta = case.get("delta")
            if delta is None:
                delta = rng.randrange(0, 8)
            u16 = case.get("u16")
            if u16 is None:
                u16 = rng.randrange(delta + 10, TAIL_MAX_U16)
            tail = TAIL_OK if case["tail_ok"] else DECOY
            m.mu.mem_write(user - 8, struct.pack("<H", u16))
            m.mu.mem_write(user - 6, struct.pack("<B", delta))
            addr = _u32(user + u16 - delta - 10)
            if case["flags"] & 1:
                m.mu.mem_write(addr, struct.pack("<H", tail))
        self.answer = rng.randrange(0x1000, 0x7FFFFFFF)   # never 0 or 1, so EAX leaks are visible
        case.update({"_m": m, "_ecx": rng.randrange(0x10000), "_answer": self.answer})


def tail_addr(case, mutation):
    """The address the trailing-word compare reads, per the function or per a mutant."""
    user = case["user"]
    u16 = case["_m"].r16(user - 8)
    delta = case["_m"].read(user - 6, 1)[0]
    if mutation == "tail_ignore_byte":
        return _u32(user + u16 - 10)
    if mutation == "tail_keep_minus10_lost":
        return _u32(user + u16 - delta)
    return _u32(user + u16 - delta - 10)


def model(case, mutation=None):
    """What the real function must do on this case's planted inputs (or on a mutant's wrong logic)."""
    events = []
    report = bool(case["report"])

    def fire(code):
        if report or mutation == "report_always":
            if mutation == "args_not_forwarded":
                events.append(("report", code, 0, 0))
            else:
                events.append(("report", code, D_EDI, case["_ecx"]))

    eax = _flow(case, mutation, fire)
    if mutation == "eax_from_report" and events:
        return {"events": events, "eax": _u32(case["_answer"])}
    return {"events": events, "eax": eax}


def _flow(case, mutation, fire):
    if not case["ptr"]:
        fire(CODE_NULL)
        return 0

    tag = case["_m"].r16(case["user"] + 4) if mutation == "tag_offset_wrong" \
        else case["_m"].r16(case["user"] - 2)
    want_tag = 0x6D6F if mutation == "tag_word_swapped" else TAG_OK
    if tag != want_tag:
        fire(CODE_BIT2 if mutation == "codes_swapped" else CODE_TAG)
        return 0

    flags = case["_m"].read(case["user"] - 5, 1)[0]
    reject_mask, tail_mask = (0x1, 0x2) if mutation == "bit2_bit0_swapped" else (0x2, 0x1)
    if flags & reject_mask and mutation != "reject_bit_missing":
        fire(CODE_TAG if mutation == "codes_swapped" else CODE_BIT2)
        return 0

    if flags & tail_mask:
        word = case["_m"].r16(tail_addr(case, mutation))
        bad_tail = (word == TAIL_OK) if mutation == "tail_compare_inverted" else word != TAIL_OK
        if bad_tail:
            fire(CODE_TAIL)
            return 0 if mutation == "tail_fail_returns_0" else 1
    return 1


def fixed_cases():
    cases = [
        dict(name="null_reported", ptr=0, report=1, tag_ok=False, flags=0, tail_ok=True),
        dict(name="null_silent", ptr=0, report=0, tag_ok=False, flags=0, tail_ok=True),
        dict(name="bad_tag_reported", ptr=1, report=1, tag_ok=False, flags=0, tail_ok=True),
        dict(name="bad_tag_silent", ptr=1, report=0, tag_ok=False, flags=0, tail_ok=True),
        dict(name="bit2_beats_bit0", ptr=1, report=1, tag_ok=True, flags=0x3, tail_ok=True),
        dict(name="tail_match_silent", ptr=1, report=1, tag_ok=True, flags=0x1, tail_ok=True,
             delta=3, u16=21),   # nonzero delta separates the ignored-byte tail mutants
        dict(name="tail_bad_reported", ptr=1, report=1, tag_ok=True, flags=0x1, tail_ok=False,
             delta=0, u16=12),   # zero-delta coverage
        dict(name="tail_bad_silent", ptr=1, report=0, tag_ok=True, flags=0x1, tail_ok=False,
             delta=6, u16=17),
        dict(name="no_flag_bits", ptr=1, report=1, tag_ok=True, flags=0x0, tail_ok=False),
    ]
    for case in cases:
        case["id"] = "fixed"
    return cases


def random_case(rng):
    return {
        "id": "random",
        "ptr": rng.random() < 0.8,
        "report": rng.random() < 0.5,
        "tag_ok": rng.random() < 0.7,
        "flags": rng.choice((0x0, 0x1, 0x2, 0x3)),
        "tail_ok": rng.random() < 0.5,
    }


MUTATIONS = [
    "tag_offset_wrong",         # the tag compare reads the word above the pointer instead of below it
    "tag_word_swapped",         # the tag constant has its two bytes swapped
    "bit2_bit0_swapped",        # bit 0 rejects and bit 1 triggers the trailing check
    "reject_bit_missing",       # bit 1 no longer rejects; a flagged block reaches the tail path
    "tail_ignore_byte",         # the trailing address forgets to subtract byte [p-6]
    "tail_keep_minus10_lost",   # the trailing address forgets the -10
    "tail_compare_inverted",    # a matching trailing word is the one that reports
    "codes_swapped",            # the tag and bit-2 sites report each other's codes
    "report_always",            # a silent block still reports every refusal
    "eax_from_report",          # the report's answer leaks into the return value
    "tail_fail_returns_0",      # a reported bad trailing word returns 0 instead of 1
    "args_not_forwarded",       # the two forwarded words go as zeros instead of EDI and ECX
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    frame = emu.STACK + emu.STACK_SIZE - 0x1000
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        rig.plan(case, rng)                  # plant first: the model reads only planted inputs and constants
        want = model(case, mutation)
        result = run(rig, case)
        events = result["events"]
        if len(events) != len(want["events"]):
            return (f"case {number}: {len(events)} events, expected {len(want['events'])}: "
                    f"{events!r} vs {want['events']!r}")
        for index, (got, expected) in enumerate(zip(events, want["events"], strict=True)):
            if got != expected:
                return f"case {number}: event {index}: got {got!r}, expected {expected!r}"
        for name, sentinel in (("ebx", D_EBX), ("esi", D_ESI), ("edi", D_EDI)):
            if result[name] != sentinel:
                return f"case {number}: {name.upper()} came back {result[name]:#x}, expected {sentinel:#x}"
        if result["eax"] != want["eax"]:
            return f"case {number}: EAX {result['eax']:#x}, expected {want['eax']:#x}"
        if result["esp"] != frame:
            return f"case {number}: ESP {result['esp']:#x}, expected {frame:#x}"
    return None


FIXED = fixed_cases()


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    m.call(FUNC, ecx=case["_ecx"], edx=1 if case["report"] else 0, limit=CALL_LIMIT,
           regs={"eax": case["user"] if case["ptr"] else 0, "ebx": D_EBX, "esi": D_ESI, "edi": D_EDI})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "eax": _u32(m.mu.reg_read(UC_X86_REG_EAX)),
        "ebx": _u32(m.mu.reg_read(UC_X86_REG_EBX)),
        "esi": _u32(m.mu.reg_read(UC_X86_REG_ESI)),
        "edi": _u32(m.mu.reg_read(UC_X86_REG_EDI)),
        "esp": _u32(m.mu.reg_read(UC_X86_REG_ESP)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()