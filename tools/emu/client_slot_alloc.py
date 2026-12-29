# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0052c170 (client_slot_alloc) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python client_slot_alloc.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052c170

`FUN_0052c170` (`0x52c170..0x52c20c`, a plain `RET`; the gap map lists it as 157
bytes) hands out a client slot under the section at `0x882d18`. From
`Disasm.java 0x52c170..0x52c220` on 2026-12-22:

    0052c176  EnterCriticalSection (the import slot 0x6cc218) on 0x882d18
    0052c17c  the counter word at DAT_00731000 goes into AX, and with it into ECX
              and ESI: that value is where the walk starts and what it stops against
    0052c188  one more (`ADD AX,1`) over `CMP AX,0x400`, stored whatever the test
              says; above it the word goes back as 1
    0052c1a5  slot `[index * 4 + 0x882d34]` reads zero and that index is taken
    0052c1b0  otherwise the next index is tried — `MOVZX ESI,AX` over the same
              increment and the same wrap at 0x400 — until a slot reads zero or the
              candidate comes back to the value in ECX, which is the full cache
    0052c1d9  the taken index gets -1 (`MOV dword ptr [EAX*4 + 0x882d34],-1`) and
              is the answer; the counter word keeps the index after it
    0052c1f7  a full cache stores that wrapped candidate, leaves the section and
              answers 0

The slots are `[index * 4 + 0x882d34]`, so index 0x400 reads one dword past the
game-id array net-join.md:509 places at `0x882d38` with 0x400 dwords, and index 0
reads the dword just before it. `client_slot_get` (`FUN_0052c060`, names.tsv:2233)
takes the same expression to read a slot, and `XrefsTo 0x52c170` lists two call
sites, `0x53094a` in `FUN_00530930` and `0x530ce2` in `FUN_00530bf0`. unnamed-
frontier.md:280 has it as "a free slot of 0x882d34 up to DAT_00731000". What the
walk does at the ends of that range — and the counter value it stops against when
that word reads zero — is what this reads.

## The oracle

The two import slots are taken over, so each call records the section it was handed;
the region `0x882d34..+0x1004` and the counter word are seeded from the case and
read back afterwards, so the whole walk shows as the answer, the words it changed
and the calls it made. Nine fixed cases cover the only free slot being where the walk
starts, at the far end of the array or before it, the start busy with the next one
free, a first call taking index 0, nothing free with the counter at zero — which never
comes back to it and so never answers — nothing free from a counter of its own, and a
counter past the last index, once with that slot free and once without. Random cases draw counters anywhere in
range and free sets of any size. `--mutation-check` plants twelve model defects and
requires a run to catch one: `the_first_probe_takes_the_new_counter`,
`the_wrap_threshold_is_one_short`, `the_wrap_lands_on_zero`,
`the_taken_slot_keeps_its_value`, `the_taken_slot_is_marked_with_the_free_value`,
`the_counter_takes_the_index_it_gave`, `the_full_path_leaves_the_counter_alone`,
`the_full_path_answers_one`, `the_taken_answer_is_the_counter_word`,
`the_probe_reads_the_next_slot`, `the_taken_path_never_leaves_the_lock` and
`the_section_argument_is_another_word`.

d2d's host has one thread and no client table (unnamed-frontier.md), so nothing here
is ported; run it with `cd tools/emu && ./.venv/bin/python client_slot_alloc.py --exe
/path/to/game.exe`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x52C170            # client_slot_alloc: no argument, a plain RET
ENTER_IMPORT = 0x6CC218    # the EnterCriticalSection slot
LEAVE_IMPORT = 0x6CC214    # and the LeaveCriticalSection one
SECTION = 0x882D18         # the section both calls are handed
COUNTER = 0x731000         # DAT_00731000: a word, where the walk starts from
SLOT_BASE = 0x882D34       # slot [index * 4 + SLOT_BASE]
LAST_INDEX = 0x400         # the wrap test's bound, and the highest index reached
REGION = (LAST_INDEX + 1) * 4
TAKEN = 0xFFFF_FFFF        # what a taken slot is marked with
BUSY_MARK = 0x8800         # a busy slot's stand-in value, never zero
CALL_LIMIT = 60000          # a walk can run the length of the array before it answers
STALL_LIMIT = 2000         # and a case that never comes back is shown not to within this


class CaseFailure(RuntimeError):
    """A run could not produce its words."""


def _u16(value):
    return value & 0xFFFF


def w16(machine, address, value):
    machine.mu.mem_write(address, struct.pack("<H", _u16(value)))


class Rig:
    """Runs FUN_0052c170 on game.exe with both section calls recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        stands = (emu.STUB + 16 * (len(machine.slots) + 1), emu.STUB + 16 * (len(machine.slots) + 2))
        machine.slots[stands[0]] = ("EnterCriticalSection", lambda e: (self.record("enter", e), 1))
        machine.slots[stands[1]] = ("LeaveCriticalSection", lambda e: (self.record("leave", e), 1))
        machine.w32(ENTER_IMPORT, stands[0])
        machine.w32(LEAVE_IMPORT, stands[1])

    def record(self, kind, machine):
        self.events.append((kind, machine.arg(0)))
        return 0


def seed(machine, case):
    """Fill the slot region and the counter word from the case; hand back those bytes."""
    region = bytearray(REGION)
    for index in range(LAST_INDEX + 1):
        value = 0 if index in case["free"] else _u16(BUSY_MARK + index)
        struct.pack_into("<H", region, index * 4, value)
    machine.mu.mem_write(SLOT_BASE, bytes(region))
    w16(machine, COUNTER, case["counter"])
    return region


def walk(counter, free, claim=None):
    """The faithful transcription of 0x52c170..0x52c20c.

    ``free`` lists the indices whose slot reads zero. Returns what the run answers —
    none when the walk never comes back to where it started — the section words it is
    handed, and the counter word with the slot it marks.
    """
    threshold = LAST_INDEX - 1 if claim == "the_wrap_threshold_is_one_short" else LAST_INDEX
    wrap_to = 0 if claim == "the_wrap_lands_on_zero" else 1
    section = COUNTER if claim == "the_section_argument_is_another_word" else SECTION

    def advance(index):
        """The `ADD AX,1` / `CMP AX,threshold` / reset the walk repeats."""
        stepped = _u16(index + 1)
        return stepped if stepped <= threshold else wrap_to

    def reads(index):
        """The slot a probe looks at: one along where a defect says otherwise."""
        if claim == "the_probe_reads_the_next_slot" and index < LAST_INDEX:
            return _u16(index + 1)
        return index

    start = _u16(counter)
    events = [("enter", section)]
    result = {"answer": None, "events": events, "counter": advance(start), "slot": None, "mark": TAKEN}

    def take(index):
        result["counter"] = (index if claim == "the_counter_takes_the_index_it_gave" else advance(index))
        result["slot"] = index
        if claim == "the_taken_slot_keeps_its_value":
            result["slot"] = None
        elif claim == "the_taken_slot_is_marked_with_the_free_value":
            result["mark"] = 0
        result["answer"] = _u16(result["counter"]) if claim == "the_taken_answer_is_the_counter_word" else index

    candidate = advance(start) if claim == "the_first_probe_takes_the_new_counter" else start
    rounds = 2 * LAST_INDEX + 4                    # a walk that never comes back around
    for _ in range(rounds):
        if reads(candidate) in free:
            take(candidate)
            break
        candidate = advance(candidate)
        if candidate == start:                      # the cache is full
            result["answer"] = 1 if claim == "the_full_path_answers_one" else 0
            result["counter"] = start if claim == "the_full_path_leaves_the_counter_alone" \
                else result["counter"]
            break
    leaves = result["answer"] is not None          # a walk that never answers never leaves either
    if leaves and not (claim == "the_taken_path_never_leaves_the_lock" and result["slot"] is not None):
        events.append(("leave", section))
    return result


def expected_region(region, slot, mark):
    after = bytearray(region)
    if slot is not None:
        struct.pack_into("<I", after, slot * 4, mark & 0xFFFF_FFFF)
    return bytes(after)


def make_case(rng):
    length = rng.choice((0, 1, 1, 2, 3, 8))
    free = tuple(sorted({rng.randrange(LAST_INDEX + 1) for _ in range(length)}))
    counter = rng.choice((0, LAST_INDEX, rng.randrange(LAST_INDEX + 1)))
    return {"counter": counter, "free": free}


def fixed_cases():
    """Cases whose arguments make one model defect show."""

    def case(counter, free):
        return {"counter": counter, "free": tuple(free)}

    return [
        case(1, (1,)),                                    # the only free slot is where it starts
        case(1, (LAST_INDEX,)),                           # and the far end of the array holds it
        case(1, (0,)),                                    # a walk that ends full never reaches index 0
        case(1, (2,)),                                    # its start busy, the next one free
        case(0, (0,)),                                    # a first call takes index 0 itself
        case(0, ()),                                      # nothing free and no way back to zero
        case(LAST_INDEX, ()),                             # a counter past the last index wraps at once
        case(LAST_INDEX, (LAST_INDEX,)),                  # that same counter with its own slot free
        case(200, (7, 201, 388)),                    # free slots elsewhere in the array
    ]


def check(rig, machine, case, claim):
    """Runs one case and diffs its answer, its calls and its words against the model."""
    region = seed(machine, case)
    rig.events.clear()
    want = walk(case["counter"], set(case["free"]), claim)
    machine.call(FUNC, limit=CALL_LIMIT if want["answer"] is not None else STALL_LIMIT)
    finished = machine.mu.reg_read(emu.UC_X86_REG_EIP) == emu.RET_MAGIC
    got_region = bytes(machine.read(SLOT_BASE, REGION))
    counter_after = machine.r16(COUNTER)

    if finished != (want["answer"] is not None):
        return (f"counter={case['counter']} free={list(case['free'])}: "
                f"the run {'returned' if finished else 'never came back'} where the model says "
                f"{want['answer'] if want['answer'] is not None else 'no answer at all'}")
    difference = None
    if finished and _u16(machine.mu.reg_read(emu.UC_X86_REG_EAX)) != want["answer"]:
        difference = (f"answered {_u16(machine.mu.reg_read(emu.UC_X86_REG_EAX)):#06x} "
                      f"where the model says {want['answer']:#06x}")
    elif rig.events != want["events"]:
        difference = f"handed the section {rig.events} where the model says {want['events']}"
    else:
        want_region = expected_region(region, want["slot"], want["mark"] if want["slot"] is not None else 0)
        moved = sorted(f"{SLOT_BASE + index * 4:08x}: {got_region[index * 4:index * 4 + 4].hex()} for "
                       f"{want_region[index * 4:index * 4 + 4].hex()}"
                       for index in range(LAST_INDEX + 1)
                       if got_region[index * 4:index * 4 + 4] != want_region[index * 4:index * 4 + 4])
        if moved:
            difference = "left a slot wrong: " + "; ".join(moved[:3])
        elif counter_after != _u16(want["counter"]):
            difference = (f"left the counter at {counter_after:#06x} "
                          f"instead of {_u16(want['counter']):#06x}")
    if difference:
        return f"counter={case['counter']} free={list(case['free'])}: {difference}"
    return None


MUTATIONS = ("the_first_probe_takes_the_new_counter", "the_wrap_threshold_is_one_short",
             "the_wrap_lands_on_zero", "the_taken_slot_keeps_its_value",
             "the_taken_slot_is_marked_with_the_free_value", "the_counter_takes_the_index_it_gave",
             "the_full_path_leaves_the_counter_alone", "the_full_path_answers_one",
             "the_taken_answer_is_the_counter_word", "the_probe_reads_the_next_slot",
             "the_taken_path_never_leaves_the_lock", "the_section_argument_is_another_word")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                difference = check(rig, machine, case, claim)
            except CaseFailure as err:
                return f"case {index}: {err}"
            if difference:
                return f"case {index}: {difference}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} (client_slot_alloc, {len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()