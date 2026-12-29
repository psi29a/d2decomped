# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's realm_known FUN_00437a20 against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python realm_known.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00437a20

    00437a20  PUSH ESI
    00437a21  XOR ESI,ESI                    ; the index starts at nothing
    00437a23  CALL 0x00430b40                ; the realm count (realm_count.py)
    00437a28  CMP ESI,EAX
    00437a2a  JGE 0x00437a4c                 ; past the last realm: nothing matched
    00437a2c  MOV ECX,ESI
    00437a2e  CALL 0x00430b50                ; that realm's own word
    00437a33  TEST EAX,EAX
    00437a35  JZ 0x00437a4c                  ; a clear word stops the walk with no answer
    00437a37  PUSH 0x7fffffff
    00437a3c  PUSH EAX                       ; and it, the name in EDI and that length
    00437a3d  PUSH EDI
    00437a3e  CALL 0x00413590
    00437a43  TEST EAX,EAX
    00437a45 JZ 0x00437a50                   ; no match: on to the next realm
    00437a47  ADD ESI,0x1                    ; this is the step after a compare that matched nothing
    00437a4a  JMP 0x00437a23
    00437a4c  XOR EAX,EAX
    00437a4e  POP ESI
    00437a4f  RET
    00437a50  MOV EAX,0x1
    00437a55  POP ESI
    00437a56  RET

(`Disasm 00437A20..00437AA0`, 128 bytes, read on 2026-12-21; the entry ends at the second bare `RET` of
0x437a56.) A search with EDI a name and no stack words of its own: it walks the realms from 0 while its
index is below the count `FUN_00430b40` answers, asks `FUN_00430b50` for that realm's word, stops with 0
when that word reads clear, and otherwise compares with `FUN_00413590` (three stack words — the name,
the realm's word and 0x7fffffff — behind a `RET 0xc`, so its callee cleans). That comparator hands back
a difference (`SUB` of its two arguments at 0x4135b2), so the `JZ` at 0x437a45 is the equal case: the
first realm whose compare answers 0 ends the search with 1, and any other answer walks on to the next
realm. ESI is saved and put back, and ECX ends holding the last index it asked about.

`XrefsTo 00437a20` lists four sites in two functions: `FUN_0043b080` at 0x43b332 and 0x43b381 and
`FUN_0043a2b0` at 0x43a38d and 0x43a3dc, so the caller list at src-frontier.md:46 (`FUN_0043a0d0`,
`FUN_0043b080`) is out of date. names.tsv:441 names this `realm_known`. `FUN_00430b40` has its own
oracle (realm_count.py), so the count getter runs for real here and only the other two callees are
hooked.

The oracle plants the count in `DAT_0077998c` between sentinel neighbours, hooks the realm accessor (its
index comes from ECX) and the compare, then calls with a name pointer in EDI. Observables: the log of
what was asked — each index the accessor took and each compare's three words — the answer, ECX (the
last index asked about), EDX/EBX/ESI/EDI/EBP/ESP/EIP and the bytes around the count global.
`--mutation-check` plants one defect at a time in the model: `index_starts_at_one`, `step_is_two`,
`loop_bound_wrong`, `count_read_from_the_wrong_global`, `entry_null_not_stopping`,
`compare_arguments_swapped`, `limit_is_one`, `name_argument_dropped`, `match_test_inverted`,
`answer_always_one`, `answer_always_zero`, `count_global_clobbered`, `ecx_left_as_it_came`,
`esi_not_restored`, `edx_clobbered`, `ebx_clobbered`, `edi_clobbered` and `stack_imbalanced`.

d2d has no counterpart of this search (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x437A20                     # realm_known: EDI the name, no stack words of its own
ENTRY_GETTER = 0x430B50             # fastcall ECX an index, answers that realm's word
COMPARE = 0x413590                  # three stack words behind a RET 0xc
COUNT_GLOBAL = 0x77998C             # the count FUN_00430b40 reads; that getter runs for real here
NEIGHBOURS = 6                      # dwords of the window read on either side of that global
WINDOW_SIZE = 4 * (NEIGHBOURS * 2 + 1)
COUNT_SLOT = NEIGHBOURS * 4         # where the count sits inside that window

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 10000
WALK_GUARD = 64                     # the model's own bound, so a stepped walk cannot run on forever
ENTRY_LIMIT = 0x7FFFFFFF            # the length the compare is handed
NO_MATCH = None
# Name pointers and realm words. These are words in a list; nothing here dereferences them.
NAME_POINTERS = (0x6D4BE4, 0x77A040, 0x6D4C04)
REALM_WORDS = (0x77A000, 0x77A010, 0x77A020, 0x77A030)
# The registers a caller leaves behind. ESI is saved and put back; the rest come out as they went in.
INCOMING_ECX = 0x1A6EC
INCOMING_EDX = 0xBEEFBAAD
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x5A5A00
INCOMING_EBP = 0x7FFE0000
CLOBBERED = 0xC1ABE7                # what a defect claims these registers hold at the end


def mask(value):
    return value & MASK32


class Case:
    """A name in EDI, the count the getter answers and the words the accessor hands back."""

    def __init__(self, count=0, entries=(), match_value=NO_MATCH, name=NAME_POINTERS[0]):
        self.count = mask(count)
        self.entries = tuple(mask(word) for word in entries)
        self.match_value = NO_MATCH if match_value is NO_MATCH else mask(match_value)
        self.name = mask(name)

    def __repr__(self):
        words = " ".join(f"{word:#x}" for word in self.entries)
        match = "none" if self.match_value is NO_MATCH else f"{self.match_value:#x}"
        return f"name={self.name:#x} count={self.count:#x} entries=[{words}] match={match}"


class Rig:
    """One emulator; the realm accessor and the compare are hooked, the count getter runs for real."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        self.entries = ()
        self.match_value = NO_MATCH
        machine = self.machine
        # The accessor cleans nothing and the compare pops its three words.
        machine.hook(ENTRY_GETTER, lambda current: self.on_entry(current), 0)
        machine.hook(COMPARE, lambda current: self.on_compare(current), 3)
        # The image's own bytes around the count global, read once before any case runs.
        self.window = bytes(machine.read(COUNT_GLOBAL - NEIGHBOURS * 4, WINDOW_SIZE))

    def on_entry(self, machine):
        index = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events += (("entry", index),)
        return self.entries[index] if 0 <= index < len(self.entries) else 0

    def on_compare(self, machine):
        # FUN_00413590 hands back a difference, so it answers 0 for the realm being looked for.
        self.events += (("compare", machine.arg(0), machine.arg(1), machine.arg(2)),)
        return 0 if self.match_value is not NO_MATCH and machine.arg(1) == self.match_value else 1

    def run(self, case):
        """Plant the count, then call with that name in EDI."""
        machine = self.machine
        self.entries = case.entries
        self.match_value = case.match_value
        machine.w32(COUNT_GLOBAL, case.count)

        self.events = ()
        eax = machine.call(FUNC, ecx=INCOMING_ECX, edx=INCOMING_EDX, limit=CALL_LIMIT,
                           regs={"esi": INCOMING_ESI, "edi": case.name, "ebx": INCOMING_EBX,
                                 "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "events": self.events,
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "globals": bytes(machine.read(COUNT_GLOBAL - NEIGHBOURS * 4, WINDOW_SIZE)),
        }


def window_with(rig, case, mutation=None):
    """The image's bytes around the count global with this case's count in its slot."""
    data = bytearray(rig.window)
    value = 0 if mutation == "count_global_clobbered" else case.count
    data[COUNT_SLOT: COUNT_SLOT + 4] = value.to_bytes(4, "little")
    return bytes(data)


# No stack words of its own and none it takes back: the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000
RET_MAGIC_EIP = emu.RET_MAGIC


def walk(case, mutation=None):
    """The log of what the search asks and its answer, with one defect bent."""
    count = mask(case.count - 1) if mutation == "count_read_from_the_wrong_global" else case.count
    bound = count + 1 if mutation == "loop_bound_wrong" else count
    index = 1 if mutation == "index_starts_at_one" else 0
    step = 2 if mutation == "step_is_two" else 1

    events, asked = (), None
    while index < bound and len(events) < WALK_GUARD:
        events += (("entry", index),)
        asked = index
        word = case.entries[index] if index < len(case.entries) else 0
        if word == 0 and mutation != "entry_null_not_stopping":
            return {"events": tuple(events), "answer": 0, "asked": asked}

        name, limit = case.name, ENTRY_LIMIT
        if mutation == "name_argument_dropped":
            name = 0
        if mutation == "limit_is_one":
            limit = 1
        compared = (name, word, limit) if mutation != "compare_arguments_swapped" \
            else (word, name, limit)
        events += (("compare",) + compared,)

        matched = case.match_value is not NO_MATCH and word == case.match_value
        if mutation == "match_test_inverted":          # and one that takes the first realm that differs
            matched = word != (case.match_value if case.match_value is not NO_MATCH else -1)
        if matched:
            return {"events": tuple(events), "answer": 1, "asked": asked}
        index += step

    answer = 0
    if mutation == "answer_always_one":
        answer = 1
    return {"events": tuple(events), "answer": answer, "asked": asked}


def outcome(rig, case, mutation=None):
    """What it does: the log above, an answer of 1 for a realm that matched, and the registers a
    caller left behind with ECX holding the last index asked about."""
    stepped = walk(case, mutation)
    asked = INCOMING_ECX if stepped["asked"] is None or mutation == "ecx_left_as_it_came" \
        else stepped["asked"]
    return {
        "events": stepped["events"],
        "eax": 0 if mutation == "answer_always_zero" else stepped["answer"],
        "ecx": CLOBBERED if mutation == "ecx_clobbered_constant" else asked,
        "edx": CLOBBERED if mutation == "edx_clobbered" else INCOMING_EDX,
        "ebx": CLOBBERED if mutation == "ebx_clobbered" else INCOMING_EBX,
        "esi": case.count if mutation == "esi_not_restored" else INCOMING_ESI,
        "edi": CLOBBERED if mutation == "edi_clobbered" else case.name,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": RET_MAGIC_EIP,
        "globals": window_with(rig, case, mutation),
    }


MUTATIONS = (
    "index_starts_at_one", "step_is_two", "loop_bound_wrong", "count_read_from_the_wrong_global",
    "entry_null_not_stopping", "compare_arguments_swapped", "limit_is_one", "name_argument_dropped",
    "match_test_inverted", "answer_always_one", "answer_always_zero", "count_global_clobbered",
    "ecx_left_as_it_came", "ecx_clobbered_constant", "esi_not_restored", "edx_clobbered",
    "ebx_clobbered", "edi_clobbered", "stack_imbalanced",
)

KEYS = ("events", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "globals")


def model(rig, case, mutation=None):
    """The expected observables for that name, count and list of words."""
    want = outcome(rig, case, mutation)
    return {key: want[key] for key in KEYS}


def differs(got, want):
    """A one-line report of the first observable that is not what the model expects."""
    for key, expected in want.items():
        found = got.get(key)
        if isinstance(expected, bytes):
            length = min(len(found or b""), len(expected))
            position = next((offset for offset in range(length) if found[offset] != expected[offset]), -1)
            if position < 0 and len(found or b"") != len(expected):
                position = length
            if position >= 0:
                return f"{key} differs at byte {position:#x}"
        elif found != expected:
            return f"{key}: got={found!r} want={expected!r}"
    return None


def fixed_cases():
    """A match on the last realm, one with none, an empty list, a clear word part way, words that
    read as negative, a match before the end and a list longer than its count."""
    first, second, third = REALM_WORDS[:3]
    return (
        Case(3, (first, second, third), third),              # the match on the last realm
        Case(3, (first, second, third)),                     # none of them match
        Case(2, (first, second), second),                    # and the first one does
        Case(0),                                             # no realms at all
        Case(2, (first, 0, second), 0x77A0FF),               # a clear word stops the walk
        Case(2, (0x80000000, MASK32), MASK32),               # words that read as negative
        Case(4, (first, second, third, 0x6D5000), third),    # a match before the end
        Case(1, (first, second), second),                    # and one realm whose list is longer
    )


def random_case(rng):
    """A count from nothing to five, a list of its own length or more, and nearly always no match."""
    entries = tuple(rng.choice(REALM_WORDS + (0, rng.getrandbits(32))) for _ in range(rng.randrange(7)))
    match_value = NO_MATCH if rng.random() < 0.4 else rng.choice(entries + (rng.getrandbits(32),))
    return Case(rng.randrange(6), entries, match_value, rng.choice(NAME_POINTERS))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        difference = differs(got, model(rig, case, mutation))
        if difference:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} {difference}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} realm_known")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()