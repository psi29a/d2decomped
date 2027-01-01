# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0061a5a0 (room_client_set_sort) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python room_client_set_sort.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0061a5a0

FUN_0061a5a0 takes no stack words (a plain `ret`); the room rides in EAX, as
its callers FUN_0061a660 and FUN_0061a700 leave it (drlg.md:1910: "the sorted
pointer set (+0x48 / +0x78)"). It forwards the room in EDX to the null scan
FUN_0061a550 (which answers 1 or dies on a zero entry with line 0x453) and
takes a zero answer as fatal itself with line 0x45b — a branch no emulated
case reaches, since the real scan always answers 1. Then it bubble-sorts the
array at [room+0x48], [room+0x78] entries long, ascending and unsigned, in
passes bounded n-1 .. 1; a pass without a swap returns straight away with EAX
left at &arr[bound-1], and a bound that reaches zero runs the last check:
every one of the n entries must be nonzero or line 0x453 is fatal (message
FUN_00408090, internal error FUN_00408A60 with 0x6cc837, exit -1 through
FUN_00681E09). A clean finish leaves EAX = n.

The oracle plants a room struct and an entry buffer padded with zero words in
guest memory, hooks the scan and the three error calls as scripted black boxes
and logs every call. Each case diffs the ordered log, the final array, EAX and
ESP against an independent model; the fatal cases stop the run at the exit
hook. `--mutation-check` plants one defect at a time in the model; every
mutant must be caught by a fixed case. No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from dataclasses import dataclass
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x61A5A0
SCAN_F = 0x61A550               # the null scan: room in EDX, answers 1 or dies on a zero entry
STR_QUERY_F = 0x408090          # message text for an error id
FATAL_F = 0x408A60              # the internal error: never returns in game.exe
EXIT_F = 0x681E09               # exit(-1)

M32 = 0xFFFFFFFF
TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call places its words just below here
BAD_SCAN_LINE = 0x45B
ZERO_ENTRY_LINE = 0x453
ROOM_SIZE = 0xB0                # the array pointer at +0x48, the count at +0x78


class CaseFailure(Exception):
    pass


@dataclass
class Case:
    entries: tuple              # the words planted in the array, sorted by the model
    count: int                  # [room+0x78]; only the first `count` entries are read
    scan_answer: int            # what FUN_0061a550 answers; 0 is fatal with line 0x45b
    ecx_seed: int               # the inherited ECX, logged when it rides into the scan

    room: int = 0               # filled in by prepare()
    arr: int = 0


def sorted_ascending(words):
    return sorted(words)


def simulate(case, mutation=None):
    """Expected (ordered log, stops early, EAX or None, final words)."""
    log = []

    def fatal(line):
        log.append(("str_id", line))
        log.append(("fatal", 0x6CC837, 0xF00D))          # whatever STR_QUERY returns
        log.append(("exit", -1))

    log.append(("scan", case.ecx_seed & M32, case.room))
    if case.scan_answer == 0 and mutation != "the_zero_scan_answer_falls_through":
        fatal(BAD_SCAN_LINE)
        return tuple(log), True, None, ()

    def signed(word):
        return word - (1 << 32) if word >= 0x8000_0000 else word

    def swaps(left, right):
        if mutation == "the_signed_compare_is_used":
            return signed(left) > signed(right)
        if mutation == "the_sort_is_descending":
            return left < right
        return left > right                              # the guest's unsigned compare

    words = list(case.entries[:case.count])
    bound = case.count - 1
    swapped = False
    while bound > 0:                                     # the passes run n-1 .. 1
        if mutation != "the_swap_flag_persists_across_passes":
            swapped = False
        limit = bound + (1 if mutation == "the_pass_bound_is_one_more" else 0)
        for index in range(limit):
            left = words[index] if index < len(words) else 0
            right = words[index + 1] if index + 1 < len(words) else 0
            if swaps(left, right):
                swapped = True
                if mutation != "the_swapped_pair_is_not_written":
                    if index + 1 < len(words):
                        words[index], words[index + 1] = right, left
                    else:                                # the widened pass swaps with the zero pad
                        words.append(left)
        if not swapped:
            return tuple(log), False, case.arr + 4 * (bound - 1), tuple(words)   # a clean pass returns at once
        bound -= 1
    for index in range(case.count + (case.count if mutation == "the_verify_reads_one_entry_past_the_end" else 0)):
        word = words[index] if index < len(words) else 0
        if word == 0 and mutation != "the_final_verify_is_skipped":
            fatal(ZERO_ENTRY_LINE)
            return tuple(log), True, None, ()
    return tuple(log), False, case.count, tuple(words)


class Rig:
    """Hooks the scan and the three error calls and scripts what they answer."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.stopped = False
        self.scan_answer = 1
        machine.hook(SCAN_F, self.scan, 0)              # no words are pushed for it
        machine.hook(STR_QUERY_F, self.str_query, 0)
        machine.hook(FATAL_F, self.fatal, 0)
        machine.hook(EXIT_F, self.exit_process, 0)

    def scan(self, e):
        self.log.append(("scan", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return self.scan_answer & M32

    def str_query(self, e):
        self.log.append(("str_id", e.arg(0)))
        return 0xF00D                                   # the fatal hook logs this pointer back

    def fatal(self, e):
        self.log.append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def exit_process(self, e):
        self.stopped = True
        self.log.append(("exit", struct.unpack("<i", struct.pack("<I", e.arg(0)))[0]))
        e.mu.emu_stop()
        return 0


def prepare(machine, case):
    """Plant the entry buffer (padded with zero words) and the room struct."""
    arr = bytearray((len(case.entries) + 8) * 4)
    for index, word in enumerate(case.entries):
        struct.pack_into("<I", arr, 4 * index, word & M32)
    case.arr = machine.put(arr)
    room = bytearray(ROOM_SIZE)
    struct.pack_into("<I", room, 0x48, case.arr)
    struct.pack_into("<I", room, 0x78, case.count & M32)
    case.room = machine.put(room)
    return case


def run_case(machine, rig, case, mutation=None):
    want_log, stops_early, want_eax, want_words = simulate(case, mutation)

    rig.log.clear()
    rig.stopped = False
    rig.scan_answer = case.scan_answer & M32
    for index, word in enumerate(case.entries):         # the sort writes: every run starts unsorted
        machine.w32(case.arr + 4 * index, word & M32)

    machine.call(ADDR, ecx=case.ecx_seed, limit=100_000, regs={"eax": case.room})

    if rig.log != list(want_log):
        raise CaseFailure(f"log differs:\n  got  {rig.log}\n  want {want_log}")
    if stops_early:
        if not rig.stopped:
            raise CaseFailure("the run did not stop at the exit hook")
        return
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != TOP:                                      # no stack words: a plain ret leaves them all
        raise CaseFailure(f"stack after return: ESP = {esp:#x}, want {TOP:#x}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if eax != want_eax:
        raise CaseFailure(f"EAX differs: got {eax:#x}, want {want_eax:#x}")
    if want_words:
        got = struct.unpack(f"<{len(want_words)}I", machine.read(case.arr, 4 * len(want_words)))
        if list(got) != list(want_words):
            raise CaseFailure(f"array differs:\n  got  {got}\n  want {tuple(want_words)}")


MUTATIONS = [
    "the_signed_compare_is_used",
    "the_pass_bound_is_one_more",
    "the_swap_flag_persists_across_passes",
    "the_final_verify_is_skipped",
    "the_zero_scan_answer_falls_through",
    "the_swapped_pair_is_not_written",
    "the_sort_is_descending",
    "the_verify_reads_one_entry_past_the_end",
]


def fixed_cases():
    return [
        # The count is zero: no pass, the last check answers EAX 0 at once.
        Case((), 0, 1, 0x1234),
        # One entry, nonzero: the scan passes and the last check leaves EAX = 1.
        Case((7,), 1, 1, 0x2345),
        # Two entries out of order: the swap runs, then the zero bubbles into view
        # and the last check is fatal with line 0x453.
        Case((5, 0), 2, 1, 0x3456),
        # Two equal entries: the pass is clean at once and returns &arr[0].
        Case((4, 4), 2, 1, 0x4567),
        # The scan answers 0: line 0x45b is fatal before any pass runs.
        Case((1, 2), 2, 0, 0x5678),
        # A full descending pair sorts through the exhausted bound; EAX = n.
        Case((5, 3), 2, 1, 0x6789),
        # The high word beats every unsigned entry: a signed compare would swap.
        Case((5, M32), 2, 1, 0x7890),
        # Three entries sort in two passes; the third is clean and returns &arr[0].
        Case((3, 1, 2), 3, 1, 0x8901),
        # Unsorted with a zero pad behind: only the exact bound stops the reads.
        Case((2, 3, 9), 3, 1, 0x9012),
    ]


def random_case(rng):
    pool = [0, 1, 2, 3, rng.randrange(0, 16), rng.randrange(0x8000_0000, M32), rng.randrange(0, M32)]
    count = rng.randrange(0, 6)
    return Case(
        tuple(rng.choice(pool) for _ in range(count)),
        count,
        1 if rng.random() > 0.15 else 0,
        rng.randrange(0, M32),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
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

    specs = [prepare(machine, case) for case in fixed_cases()]
    rng = random.Random(args.seed)
    for _ in range(max(0, args.count - len(specs))):
        specs.append(prepare(machine, random_case(rng)))

    failures = 0
    for index, case in enumerate(specs):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as error:
            failures += 1
            print(f"case {index} count={case.count} scan={case.scan_answer}: FAIL: {error}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"ok: {len(specs)} cases for FUN_61A5A0 (room_client_set_sort)")

    if args.mutation_check:
        fixed_count = len(fixed_cases())
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(specs):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= fixed_count:
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"caught {mutation} at case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"ok: {len(MUTATIONS)} mutations caught")


if __name__ == "__main__":
    main()