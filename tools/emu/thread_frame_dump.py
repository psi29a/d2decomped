# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00403070 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python thread_frame_dump.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00403070

`thread_frame_dump` (the gap map's 142 bytes at 0x403070, last instruction
RET at 0x4030fb; thiscall ECX a thread id, EDX a context pointer, five stack
words):

    PUSH EBP ; MOV EBP,ESP ; CALL __alloca_probe(0x1200)   ; the CRT stack probe
    PUSH EBX/ESI/EDI ; EDI := ECX                          ; the thread id
    128 times: zero one entry of 0x24 bytes at EBP-0x1200  ; four word stores,
      (entry base B = EBP-0x1200 + i*0x24; [B], [B+4],          one byte at B+0x10,
       [B+8], [B+0xC], byte [B+0x10], [B+0x14], [B+0x18],        four more word stores;
       [B+0x1C], [B+0x20] = 0)                             ; B+0x11..0x13 stay planted
    EAX := stack word 5 ([EBP+0x18])
    ECX := EDX ; CALL FUN_00405060                        ; the frame walk: this,
                                                          ;   stack (the thread id,
                                                          ;   the entry array, that
                                                          ;   word); ret 0xc pops them
    signed result <= 0 -> answer it (EAX unchanged)      ; no dump at all
    result > 0x80 -> clamp to 0x80                       ; both comparisons signed
    ECX := EDI ; EDX := entry array ; CALL FUN_00403100  ; the dump: count, then the
                                                          ;   four remaining stack words
                                                          ;   (callback, its argument, two
                                                          ;   flags); ret 0x14 pops them
    POP EDI/ESI/EBX ; MOV ESP,EBP ; RET 0x14             ; EAX is the answer

crash-report.md:143 describes it exactly: "FUN_00403070 (thiscall, a thread;
stack: the callback, its argument, two flags and a last dword for
FUN_00405060): walks up to 0x80 frames (FUN_00405060) and passes them to
FUN_00403100". The callers per XrefsTo on 2026-12-24 are FUN_00403a20 at
0x403a8b, FUN_004082e0 at 0x40841e/0x408519 and FUN_00408660 at 0x40876b.

Hook rationale: the frame walk (FUN_00405060, `ret 0xc` at 0x40524a) and the
line dump (FUN_00403100, `ret 0x14` at 0x4032e1) are hooked - three and five
stack words popped, matching their epilogues - each logging its arguments and
answering a scripted value, so the count is steerable into every branch. The
walk also samples three entries of the zeroed array, whose address is the
deterministic EBP-0x1200 of this call shape; setup plants a pattern there
first, so the model knows exactly what the zeroing must leave behind (the
three high bytes of B+0x10 keep their planted value - only its low byte is
cleared). __alloca_probe runs as game.exe's own code. Observables: the ordered
event log and the answer. Fixed cases cover the full dump, a negative count,
zero, a clamped count and the 0x80 boundary; random cases vary every value.
Every mutant is caught by a fixed case, so `--count 1` proves the same as the
full run. The mutants: no_zeroing, one_entry_short, walk_compare_unsigned,
clamp_below_0x7f, clamp_skipped, walk_last_word_wrong, dump_flags_swapped,
dump_ecx_is_callback, skip_ret_zero, dump_result_dropped.

Re-check: Ghidra headless `Disasm 0x403070 0x4030FE`, `XrefsTo 0x403070`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x403070                  # thread_frame_dump
WALK = 0x405060                  # the frame walk, ret 0xc: three stack words
DUMP = 0x403100                  # the line dump, ret 0x14: five stack words
PROBE = 0x6831B0                 # __alloca_probe, game.exe's own code
ENTRY_STRIDE = 0x24              # one stack frame entry
ENTRY_COUNT = 128                # the zeroing loop's trip count
MAX_FRAMES = 0x80                # the clamp
PLANT = 0xC0FFEE5A               # the pattern planted over the entry array
# The call shape fixes every address: machine.call puts its words at a fixed
# spot, PUSH EBP makes EBP that minus four, and the array sits at EBP-0x1200.
CALL_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
FRAMES = (CALL_BASE - 24 - 4 - 0x1200) & MASK
SAMPLED = (0, 63, 127)           # the entries the walk's sample reads
CALL_LIMIT = 20000

MUTATIONS = ("no_zeroing", "one_entry_short", "walk_compare_unsigned",
             "clamp_below_0x7f", "clamp_skipped", "walk_last_word_wrong",
             "dump_flags_swapped", "dump_ecx_is_callback", "skip_ret_zero",
             "dump_result_dropped")

OBSERVABLES = ("events", "ret")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    last_word = case["a3"] & MASK if mutation == "walk_last_word_wrong" \
        else case["a4"] & MASK
    events.append(("walk", (case["ctx"] & MASK, case["thread"] & MASK,
                            FRAMES, last_word)))
    sampled = []
    for index in SAMPLED:
        if mutation == "no_zeroing" or (mutation == "one_entry_short" and index == 127):
            words = [PLANT] * 9
        else:
            words = [0, 0, 0, 0, PLANT & 0xFFFF_FF00, 0, 0, 0, 0]
        sampled.append(tuple(words))
    events.append(("frames", tuple(sampled)))

    count = s32(case["count"])
    proceed = (count > 0) if mutation != "walk_compare_unsigned" \
        else ((case["count"] & MASK) > 0)
    if not proceed:
        ret = case["count"] & MASK
        return {"events": tuple(events), "ret": 0 if mutation == "skip_ret_zero" else ret}

    limit = 0x7F if mutation == "clamp_below_0x7f" else MAX_FRAMES
    if count > limit and mutation != "clamp_skipped":
        count = limit
    dump_count = count & MASK
    flags = (case["a2"], case["a3"])
    if mutation == "dump_flags_swapped":
        flags = (case["a3"], case["a2"])
    ecx_value = case["a0"] & MASK if mutation == "dump_ecx_is_callback" \
        else case["thread"] & MASK
    events.append(("dump", (ecx_value, FRAMES, dump_count,
                            case["a0"] & MASK, case["a1"] & MASK, *flags)))
    ret = case["dump_result"] & MASK
    if mutation == "dump_result_dropped":
        ret = 0
    return {"events": tuple(events), "ret": ret}


def plan(base, thread, ctx, count, a0, a1, a2, a3, a4, dump_result):
    """Plant one shape: every value the call receives and both answers."""
    del base                                        # the array lives on the stack
    return {"thread": thread, "ctx": ctx, "count": count & MASK,
            "a0": a0, "a1": a1 & MASK, "a2": a2 & MASK, "a3": a3 & MASK,
            "a4": a4 & MASK, "dump_result": dump_result & MASK}


FULL_ARGS = (0xAAAA_0000, 0x5A5A_0000, 3, 7)


def fixed_cases(base):
    """The covering configurations; see the module docstring."""
    return [
        plan(base, 0x1234, 0xBEEF_0000, 5, *FULL_ARGS, 9, 0xD00D),     # the full dump
        plan(base, 0x1234, 0xBEEF_0000, -1, *FULL_ARGS, 9, 0xD00D),    # a negative count
        plan(base, 0x1234, 0xBEEF_0000, 0, *FULL_ARGS, 9, 0xD00D),     # zero: no dump
        plan(base, 0x1235, 0xCAFE_0000, 200, *FULL_ARGS, 8, 0xE44),    # clamped to 0x80
        plan(base, 0x1236, 0xCAFE_0000, 0x80, *FULL_ARGS, 8, 0xF00D),  # the boundary
    ]


def random_case(rng, base):
    """A random shape within the bounds the fixed cases cover."""
    return plan(base, rng.getrandbits(16), rng.getrandbits(32),
                rng.randrange(-3, 300), rng.randrange(1 << 32),
                rng.randrange(1 << 24), rng.randrange(1 << 8),
                rng.randrange(1 << 8), rng.randrange(1 << 32),
                rng.getrandbits(32))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def sample_entry(machine, index):
    """The nine words of one array entry: four zeroed, the pattern's high
    bytes at B+0x10, then five more zeroed words."""
    base = FRAMES + index * ENTRY_STRIDE
    offsets = (0x0, 0x4, 0x8, 0xC, 0x10, 0x14, 0x18, 0x1C, 0x20)
    return tuple(machine.r32(base + offset) & MASK for offset in offsets)


class Rig:
    """One emulator; each run plants the pattern over the entry array and
    answers the scripted values. The walk and the dump are hooked leaves."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.script = {}
        machine = self.machine
        machine.hook(WALK, self.on_walk, 3)
        machine.hook(DUMP, self.on_dump, 5)
        self.base = 0                               # the array lives on the stack

    def on_walk(self, c):
        """The frame walk: log its three stack words and the ECX/EDX inputs,
        then sample the zeroed entries; answer the scripted count."""
        self.events.append(("walk", (c.mu.reg_read(UC_X86_REG_ECX) & MASK,
                                     c.arg(0) & MASK, c.arg(1) & MASK,
                                     c.arg(2) & MASK)))
        self.events.append(("frames", tuple(sample_entry(self.machine, index)
                                            for index in SAMPLED)))
        return self.script["count"] & MASK

    def on_dump(self, c):
        """The line dump: log the register inputs and the five stack words;
        answer the scripted result."""
        self.events.append(("dump", (c.mu.reg_read(UC_X86_REG_ECX) & MASK,
                                     c.mu.reg_read(UC_X86_REG_EDX) & MASK,
                                     *(c.arg(i) & MASK for i in range(5)))))
        return self.script["dump_result"] & MASK

    def setup(self, case):
        """Plant the pattern over the whole entry array before the call."""
        self.events = []
        self.script = case
        for index in range(ENTRY_COUNT):
            base = FRAMES + index * ENTRY_STRIDE
            for offset in (0x0, 0x4, 0x8, 0xC, 0x10, 0x14, 0x18, 0x1C, 0x20):
                self.machine.w32(base + offset, PLANT)

    def run(self, case):
        """Call FUN_00403070 with the thread in ECX, the context pointer in
        EDX and five stack words; check it returns cleanly."""
        machine = self.machine
        eax = machine.call(FUNC, case["a0"], case["a1"], case["a2"],
                           case["a3"], case["a4"], ecx=case["thread"],
                           edx=case["ctx"], limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = CALL_BASE                      # every word popped again by then
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return {"events": tuple(self.events), "ret": eax & MASK}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} thread_frame_dump")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()