# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044FC60 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sdata_reuse_list_drain.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044FC60

`sdata_reuse_list_drain` (the gap map's 135 bytes at 0x44fc60, last
instruction RET at 0x44fce6; ECX the record list):

    [EBP-4] := ECX                                  ; the list
    EBX := 0                                        ; the sentinel constant
    loop:
        EDI := [[EBP-4] + 8]                        ; the head record pointer
        s32(EDI) <= 0 -> pop frame, RET             ; done when it is not positive
        ESI := [EDI+0xc]; EAX := EDI+0xc            ; pair A: links at +0xc/+0x10
        ESI == 0 -> skip that unlink
        EDX := [EAX+4]                              ; the pair's second word (w1)
        s32(EDX) >= 0 -> EDX := EDX + (&link - [ESI+4])   ; forward link: fold the
        else           -> EDX := ~EDX                       ; sentinel in as the offset
        [EDX] := ESI                                ; relink past this node
        [[EAX]+4] := [EAX+4]                        ; unconditional patch write
        [EAX] := 0; [EAX+4] := 0                    ; the link pair is cleared
        ESI := [EDI+4]; EAX := EDI+4                ; pair B: the same block at +4/+8
        ... (identical unlink rules) ...
        PUSH 0 ; PUSH -2 ; PUSH 0x70f56c ; PUSH EDI
        CALL FUN_00412650                           ; smem_free(record, tag, -2, 0);
                                                    ; runs hooked, pops its four words
        JMP loop

net-join.md describes it as "ECX record list: while its first record (+8) is
positive, unlinks that record's +0xc and +4 links and frees it (tag
`.?AUSGAMEDATA@@`)"; the tag address 0x70f56c is the string in
game_table_records_free.py. The callers per XrefsTo on 2026-12-24 are
FUN_00450690 (the chunk-list destructor, which then drains this list),
FUN_00450760 (TSHashTableReuse's destructor - the doc calls it "the reuse
list") and vtable slot 3 of 0x6d5e7c/0x6d5e90/0x6d5ea4. The unlink block is
the Storm rule documented in net_list_destroy_a.md and implemented by
tools/emu/net_list_destroy_a.py: for a link pair at &link with words w0, w1,
a nonzero w0 relinks (`dest = ~w1` or `w1 + &link - [w0+4]`, `[dest] = w0`),
patches `[w0+4] := w1` unconditionally and zeroes the pair. The list head
word itself advances only through those writes, so progress and termination
are part of what the cases must plant: intermediate records relink the next
record over the head word, the last record patches a negative sentinel into
it to end the loop.

Hook rationale: FUN_00412650 is the smem free helper hooked with four stack
words in game_table_records_free.py (the callee pops its own pushed words);
here it logs every (record, tag, line, flag) tuple and answers 0, which the
function ignores. The function itself writes only link pairs, the relink
targets, the head word and whatever `[w0+4]` points at, so the observables
are those words plus the event log and the return value (EAX still holds the
list address when the loop exits). Fixed cases cover an empty list, a
negative head from the start, one record with a skipped pair B, two records
with both record-0 arm variants of pair B and a three-record chain; random
cases vary the count, the styles and every planted word. Every mutant is
caught by a fixed case, so `--count 1` proves the same as the full run. The
mutants: skip_pair_a, skip_pair_b, decode_unsigned, dest_without_record_base,
no_unconditional_patch, zero_guard_inverted, links_not_cleared,
wrong_free_tag, free_line_positive, stop_after_first_record.

Re-check: Ghidra headless `Disasm 0x44FC60 0x44FCE8`, `XrefsTo 0x44FC60`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44FC60                  # sdata_reuse_list_drain
FN_SMEM_FREE = 0x412650          # the free helper, hooked here
TAG_ADDR = 0x70F56C              # ".?AUSGAMEDATA@@" (net-join.md)
FREE_LINE = MASK - 1             # the pushed word -2
ARENA_SIZE = 0x400               # one block holds the list, records and slack
CALL_LIMIT = 20000

MUTATIONS = ("skip_pair_a", "skip_pair_b", "decode_unsigned",
             "dest_without_record_base", "no_unconditional_patch",
             "zero_guard_inverted", "links_not_cleared", "wrong_free_tag",
             "free_line_positive", "stop_after_first_record")

OBSERVABLES = ("events", "memory", "ret")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def plan(base, count, pair_b="zero"):
    """Plant one list shape and return the case: `init` holds every word the
    generator writes (the model defaults everything else to 0, matching the
    zeroed arena), `watch` the words the run reports. Record i sits at
    base + 0x40*(i+1); its pair A is at +0xc/+0x10 and its pair B at +4/+8.
    Intermediate records relink the next record over the head word (positive
    arm) and take the head away with a patch; the last record patches a
    negative sentinel into it, which ends the loop."""
    init = {}

    def put(address, value):
        init[address & MASK] = value & MASK

    extras = set()
    lst = base
    head = (lst + 8) & MASK
    records = [base + 0x40 * (i + 1) for i in range(count)]
    slack = [base + 0x180 + 0x40 * i for i in range(max(0, count - 1))]
    target = base + 0x240                # record 0's pair B link target
    b0dest = base + 0x280                # its relink destination
    last_dest = base + 0x300             # the terminating record's destination
    extras.add(last_dest)
    extras.add(b0dest)

    junk = set()

    if count == 0:
        put(head, 0)
        return {"list": lst & MASK, "head": head & MASK, "init": init,
                "watch": sorted(set(init) | extras), "junk": sorted(junk)}

    put(head, records[0])
    for index in range(count - 1):       # the intermediate records
        next_record = records[index + 1]
        put(records[index] + 0xC, next_record)     # w0 of pair A: the next record
        put(records[index] + 0x10, slack[index])   # w1 >= 0; dest folds onto head
        put(next_record + 4,
            (slack[index] + records[index] + 0xC - head) & MASK)
        # the pair A patch will overwrite next_record+4 with slack[index];
        # its pair B then reads that as w0, so its own second word sends the
        # relink to a watched slack slot
        put(records[index] + 8, (~(base + 0x360 + 0x20 * index)) & MASK)
        extras.add(base + 0x360 + 0x20 * index)
    last = records[-1]
    put(last + 0xC, lst + 4)                     # w0: the patch hits the head word
    put(last + 0x10, (~last_dest) & MASK)        # negative arm; dest watched

    if pair_b == "zero":
        put(records[0] + 4, 0)                   # record 0's pair B is skipped
        put(records[0] + 8, 0x5A5A_0000 & MASK)
    elif pair_b == "negative":
        put(target + 4, 0xC0DE_0100 & MASK)      # the planted word behind w0
        put(records[0] + 4, target)
        put(records[0] + 8, (~b0dest) & MASK)    # negative arm; dest watched
    else:
        positive = 0x0041_0000                   # a forward link word (>= 0)
        put(target + 4,
            (positive + records[0] + 4 - b0dest) & MASK)
        put(records[0] + 4, target)
        put(records[0] + 8, positive)

    if count > 1:
        # the last record's pair B w0 is the previous patch (a slack pointer);
        # its second word relinks to another watched slot
        put(last + 8, (~(base + 0x3A0)) & MASK)
        extras.add(base + 0x3A0)
    for slot in slack:                 # w0 words the patches leave behind must be
        put(slot + 4, 0xE0E0_0000)     # readable at +4 like any planted word

    for record in records:             # jitter-eligible words only: the pair B
        junk.add(record + 8)           # second words (negative stays negative
    for slot in slack:                 # under an added delta) and the planted
        junk.add(slot + 4)             # words behind a pair B link target
    if pair_b != "zero":
        junk.add(target + 4)
    return {"list": lst & MASK, "head": head & MASK, "init": init,
            "watch": sorted(set(init) | extras), "junk": sorted(junk)}


def model(case, mutation=None):
    """The observables from the case and the disassembly alone: a literal run
    of the loop over planted words, unplanted ones reading as 0."""
    memory_words = dict(case["init"])
    events = []
    head = case["head"]

    def read(address):
        return memory_words.get(address & MASK, 0) & MASK

    def write(address, value):
        memory_words[address & MASK] = value & MASK

    steps = 0
    while steps < 24:                    # a bound only mutants can reach
        steps += 1
        record = read(head)
        if mutation == "loop_test_unsigned":
            stop = record == 0
        else:
            stop = s32(record) <= 0
        if stop:
            break
        for which in ("a", "b"):
            if (which == "a" and mutation == "skip_pair_a") or \
                    (which == "b" and mutation == "skip_pair_b"):
                continue
            link = record + 0xC if which == "a" else record + 4
            first = read(link)
            skip = first == 0
            if mutation == "zero_guard_inverted":
                skip = not skip
            if skip:
                continue
            second = read(link + 4)
            negative = (second >= 0x8000_0000) and mutation != "decode_unsigned"
            if negative:
                dest = (~second) & MASK
            elif mutation == "dest_without_record_base":
                dest = (second - read(first + 4)) & MASK
            else:
                dest = (second + link - read(first + 4)) & MASK
            write(dest, first)
            if mutation != "no_unconditional_patch":
                write(first + 4, second)
            if mutation != "links_not_cleared":
                write(link, 0)
                write(link + 4, 0)
        tag = (TAG_ADDR + 4) if mutation == "wrong_free_tag" else TAG_ADDR
        line = 2 if mutation == "free_line_positive" else FREE_LINE
        events.append(("free", record & MASK, tag & MASK, line & MASK, 0))
        if mutation == "stop_after_first_record":
            break

    memory = {address: memory_words.get(address, 0) & MASK for address in case["watch"]}
    return {"events": tuple(events), "memory": memory,
            "ret": case["list"] & MASK}


def fixed_cases(base):
    """The covering configurations; see the module docstring. Every case shares
    the arena: setup() zeroes it and replants, so nothing leaks between cases."""
    empty = plan(base, 0)
    negative_head = {**empty, "init": {empty["head"]: (~base - 0x300) & MASK}}
    return [
        empty,                                          # the head word is 0
        negative_head,                                  # s32-negative from the start
        plan(base, 1, pair_b="zero"),                   # one record, pair B skipped
        plan(base, 2, pair_b="negative"),               # chain; both arms seen
        plan(base, 3, pair_b="positive"),               # three records
        plan(base, 1, pair_b="negative"),               # the last record's pair B runs
    ]


def random_case(rng, base):
    """A random list length, pair B style and planted words; the jitter only
    moves the eligible words by a small positive delta, so every relink still
    lands inside the arena and the terminating word stays negative."""
    count = rng.randrange(0, 4)
    case = plan(base, count, pair_b=rng.choice(("zero", "negative", "positive")))
    for address in case["junk"]:
        if rng.random() < 0.5:
            # a multiple of four keeps every relink destination word-aligned,
            # so the model's word-level writes match byte-level reality
            delta = rng.choice(range(4, 0x41, 4))
            case["init"][address] = (case["init"][address] + delta) & MASK
    return case


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case zeroes the arena, plants its words and calls.
    The free helper is hooked with four stack words."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        machine = self.machine
        machine.hook(FN_SMEM_FREE, self.on_free, 4)
        self.base = machine.alloc(ARENA_SIZE) & MASK

    def on_free(self, c):
        """The free helper: log the record, tag, line and flag; answer 0,
        which the function ignores."""
        self.events.append(("free", c.arg(0) & MASK, c.arg(1) & MASK,
                            c.arg(2) & MASK, c.arg(3) & MASK))
        return 0

    def setup(self, case):
        machine = self.machine
        self.events = []
        for offset in range(0, ARENA_SIZE, 4):
            machine.w32(self.base + offset, 0)
        for address, value in case["init"].items():
            machine.w32(address, value)

    def run(self, case):
        """Call FUN_0044FC60 with the list in ECX and check it returns
        cleanly; its answer is the return value (EAX keeps the list)."""
        machine = self.machine
        eax = machine.call(FUNC, ecx=case["list"], limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return eax & MASK

    def memory(self, case):
        return {address: self.machine.r32(address) for address in case["watch"]}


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
            got_ret = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        got = {"events": tuple(rig.events), "memory": rig.memory(case), "ret": got_ret}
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} sdata_reuse_list_drain")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()