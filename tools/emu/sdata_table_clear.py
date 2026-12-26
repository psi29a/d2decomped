# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044FA00 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sdata_table_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044FA00

`sdata_table_clear` (the gap map's 142 bytes at 0x44fa00, last instruction
RET at 0x44fa8b; thiscall ECX a table, one stack word a mode flag):

    PUSH ECX/EBX/EDI ; EDI := ECX ; EBX := 0 ; [EDI+0x10] := 0
    CALL FUN_0044f8e0 with ECX := EDI+4                ; empties the record list;
                                                        ;   bare RET, hooked here
    unsigned [EDI+0x18] <= 0 -> answer EAX (that call's result)
    counter := 0                                       ; [EBP-4]
    each pass over the buckets ([EDI+0x1c], 12 bytes each, index in EBX):
        W := s32([bucket+8])
        W <= 0 -> counter += 1 ; EBX += 0xc ; while counter < [EDI+0x18] again
        mode == 0: CALL [[EDI]] (the vtable's slot 0) with the bucket pushed;
                   the hook applies the case's memory effect, which is how a
                   real delete would make the next pass advance
        mode != 0: Q := [bucket] ; ESI := [Q+W]        ; a Storm link pair;
                   ESI == 0 -> the pass repeats; else EDX := s32([Q+W+4]); if
                   it is >= 0 then EDX += (Q+W) - [ESI+4], else EDX := ~EDX;
                   [EDX] := ESI; [[Q+W]+4] := [Q+W+4]; the pair at Q+W is
                   zeroed, and with a planted link into the bucket's own +4
                   that last write is the bucket's W word - negative ends the
                   entry, and a positive one chains to the pair at Q+W'
    when counter reaches the count unsigned: answer counter

net-join.md:552 describes it as "the same code as celcmp.md's FUN_00602800:
ECX table, stack flag; +0x10 = 0, empties the record list, then each bucket:
flag 0 deletes each record (vtable slot 0), else only unlinks it", and its
callers are FUN_00450210, FUN_00450520 and FUN_004510b0 (XrefsTo on
2026-12-24). The bucket layout is the one celcmp.md documents for the twin:
capacity +0x14, count +0x18, data +0x1c.

Hook rationale: FUN_0044f8e0 is hooked (bare RET at 0x44f921) logging its ECX
and answering a scripted result - on the zero-count path that result is the
function's answer, so it stays observable. The vtable slot 0 call goes through
a planted heap address hooked with one stack word (the bucket pushed before
the call); its handler logs the record and the bucket word and applies the
case's scripted memory effect. The unlink writes are game.exe's own code over
planted words; the observables are the event log, sampled memory words (the
pair slots, both write targets and the record's fields) and the answer. Fixed
cases cover the zero-count gate, a negative-valued unlink, a positive-valued
unlink chained through its second pair, three buckets with the stride, pads
only and a delete; random cases vary every planted value within those shapes.
Every mutant is caught by a fixed case, so `--count 1` proves the same as the
full run. The mutants: list_empty_ecx_wrong, word_0x10_kept, stride_0x10,
count_slot_off8, mode_inverted, jle_is_jl, pair_target_minus4,
sign_branch_inverted, delete_arg_zero, final_ret_zero.

Re-check: Ghidra headless `Disasm 0x44FA00 0x44FA8E`, `XrefsTo 0x44FA00`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44FA00                  # sdata_table_clear
LIST_EMPTY = 0x44F8E0            # bare RET, one register argument
PLANT = 0xC0FFEE5A               # the pattern over untouched words
REC8 = 0x30                      # the record's +8 word an unlink arithmetic reads
CHAIN_W = 0xEC                   # a positive unlink chains through Q+CHAIN_W
STEP_CAP = 64                    # a model that spins stops here and says so

MUTATIONS = ("list_empty_ecx_wrong", "word_0x10_kept", "stride_0x10",
             "count_slot_off8", "mode_inverted", "jle_is_jl",
             "pair_target_minus4", "sign_branch_inverted", "delete_arg_zero",
             "final_ret_zero")

OBSERVABLES = ("events", "mem", "ret")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    mem = dict(case["init"])
    events = []

    def read(address):
        return mem.get(address & MASK, 0) & MASK

    table = case["record"] & MASK
    if mutation != "word_0x10_kept":
        mem[(table + 0x10) & MASK] = 0
    empty_ecx = table if mutation == "list_empty_ecx_wrong" else (table + 4) & MASK
    events.append(("empties", (empty_ecx & MASK,)))
    slot_off = 0x14 if mutation == "count_slot_off8" else 0x18
    count = read((table + slot_off) & MASK)
    if count == 0:
        return {"events": tuple(events), "mem": case_sample(read, case),
                "ret": case["list_result"] & MASK}

    index = 0                                     # EBX
    counter = 0                                   # [EBP-4]
    step = 0x10 if mutation == "stride_0x10" else 0xC
    mode = case["mode"] & MASK
    if mutation == "mode_inverted":
        mode ^= 1
    for _ in range(STEP_CAP):
        bucket = (case["buckets"] + index) & MASK
        word = s32(read(bucket + 8))
        advance = word <= 0 and not (mutation == "jle_is_jl" and word == 0)
        if advance:
            counter += 1
            index += step
            if counter < count:                   # unsigned, as the CMP/JC are
                continue
            return {"events": tuple(events), "mem": case_sample(read, case),
                    "ret": 0 if mutation == "final_ret_zero" else counter & MASK}
        if mode != 0:
            queue = read(bucket)                  # [bucket], the pair's base
            link = read(queue + word)
            if link == 0:
                continue                          # the pass repeats unchanged
            slot = (queue + word) & MASK
            raw = s32(read(slot + 4))
            negative = raw < 0
            if mutation == "sign_branch_inverted":
                negative = not negative
            if negative:
                target = ~raw & MASK
            else:
                target = (raw + slot - read(link + 4)) & MASK
            if mutation == "pair_target_minus4":
                target = (target - 4) & MASK
            mem[target] = link
            second = read(slot)
            mem[(second + 4) & MASK] = read(slot + 4)
            mem[slot] = 0
            mem[(slot + 4) & MASK] = 0
            continue
        events.append(("deletes", (table & MASK,
                                   0 if mutation == "delete_arg_zero" else word)))
        for address, value in case["effect"] or ():
            mem[address & MASK] = value & MASK
    return {"events": tuple(events + [("step_cap",)]),
            "mem": case_sample(read, case), "ret": counter & MASK}


def sample_addresses(case):
    """The record's fields and every bucket and pair slot a pass can write;
    the same list serves the run and the model."""
    return ([case["record"] + off for off in (4, 8, 0xC, 0x10, 0x18)]
            + case["extra_samples"])


def case_sample(read, case):
    """The sampled words through one reader: the model's dictionary or the
    emulator's memory."""
    return tuple(read(address) & MASK for address in sample_addresses(case))


def plan(base, shapes, mode, list_result):
    """Plant one shape and return the case. Each entry is ("pad", word),
    ("neg", 0), ("pos", 0) or ("del", word). The queues come from the shared
    arena: a negative unlink's pair value unlinks the bucket's own W word, and
    a positive one chains through the second pair at Q+CHAIN_W."""
    table = base + 0x100
    buckets = base + 0x400
    queue_base = base + 0x800
    target_word = (base + 0xF00) & MASK           # ~ of the negative value lands here
    negative = ~(target_word) & MASK
    words = {table: base + 0x200, (table + 4) & MASK: PLANT,
             (table + 8) & MASK: REC8, (table + 0xC) & MASK: PLANT,
             (table + 0x10) & MASK: PLANT,
             (table + 0x14) & MASK: (len(shapes) + 3) & MASK,
             (table + 0x18) & MASK: len(shapes) & MASK,
             (table + 0x1C) & MASK: buckets}
    entries = []
    clears = []
    samples = [target_word]
    for number, shape in enumerate(shapes):
        bucket = (buckets + number * 0xC) & MASK
        words[(bucket + 4) & MASK] = PLANT
        words[bucket] = PLANT
        kind = shape[0]
        if kind == "pad":
            words[(bucket + 8) & MASK] = shape[1] & MASK
            entries.append({"bucket": bucket})
        elif kind == "del":
            words[(bucket + 8) & MASK] = shape[1] & MASK
            clears.append(((bucket + 8) & MASK, 0))
            entries.append({"bucket": bucket})
        else:
            queue = (queue_base + number * 0x200) & MASK
            words[bucket] = queue
            words[(bucket + 8) & MASK] = 4
            value = negative if kind == "neg" else CHAIN_W
            second_value = None if kind == "neg" else negative
            # the link points into the bucket's own +4, so the pair unlink
            # finishes by writing the bucket's W word
            words[(queue + 4) & MASK] = (bucket + 4) & MASK
            words[(queue + 8) & MASK] = value & MASK
            if second_value is not None:
                # a positive first pair chains: its target write lands on the
                # second slot, whose raw word ends the entry negative
                words[(queue + CHAIN_W + 4) & MASK] = second_value & MASK
                samples += [queue + CHAIN_W, queue + CHAIN_W + 4]
            samples += [queue + 4, queue + 8]
            entries.append({"bucket": bucket})
    if not (mode & 1):                       # a delete clears the bucket it is handed
        for entry in entries:
            clears.append(((entry["bucket"] + 8) & MASK, 0))
    return {"record": table, "buckets": buckets, "queue_base": queue_base,
            "mode": mode & MASK, "list_result": list_result & MASK,
            "effect": tuple(clears), "entries": entries,
            "extra_samples": samples, "init": words}


def fixed_cases(base):
    """The covering configurations; see the module docstring."""
    return [
        plan(base, [("neg", 0)], 1, 0xABC),          # an unlink that terminates
        plan(base, [("del", 5)], 0, 0x123),          # a delete through the vtable
        plan(base, [], 1, 0xF00D),                   # the zero-count gate
        plan(base, [("neg", 0), ("pos", 0), ("pad", -2)], 1, 0x55),   # the stride
        plan(base, [("pad", 0), ("pad", -3)], 1, 0x77),               # pads only
    ]


def random_case(rng, base):
    """A random shape within the bounds the fixed cases cover."""
    if rng.random() < 0.5:
        shapes = [("del", rng.randrange(1, 9))]      # a delete is one bucket only
        mode = 0
    else:
        kinds = (("neg", 0), ("pos", 0), ("pad", -2), ("pad", 0))
        shapes = [rng.choice(kinds) for _ in range(rng.randrange(0, 4))]
        mode = rng.randrange(0, 2)
    return plan(base, shapes, mode, rng.getrandbits(32))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case zeroes the arena, plants its words and points
    the vtable slot at the hooked heap address. FUN_0044f8e0 is hooked with no
    popped words; the vtable call with one (its caller pushed the bucket)."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.script = {}
        machine = self.machine
        machine.hook(LIST_EMPTY, self.on_list_empty, 0)
        self.slot_target = machine.alloc(16) & MASK
        machine.hook(self.slot_target, self.on_slot_zero, 1)
        self.base = machine.alloc(0x1000) & MASK

    def on_list_empty(self, c):
        """The record-list emptying: log its ECX and answer the script."""
        self.events.append(("empties", (c.mu.reg_read(UC_X86_REG_ECX) & MASK,)))
        return self.script["list_result"] & MASK

    def on_slot_zero(self, c):
        """The vtable slot 0 delete: log the record and the pushed bucket word
        and apply the case's scripted memory effect."""
        self.events.append(("deletes", (c.mu.reg_read(UC_X86_REG_ECX) & MASK,
                                        c.arg(0) & MASK)))
        for address, value in self.script["effect"]:
            self.machine.w32(address, value)
        return 0

    def setup(self, case):
        """Zero the arena, plant this case's words and wire the vtable."""
        machine = self.machine
        self.events = []
        self.script = case
        for offset in range(0, 0x1000, 4):
            machine.w32(self.base + offset, 0)
        for address, value in case["init"].items():
            machine.w32(address, value)
        machine.w32(machine.r32(case["record"]), self.slot_target)   # its slot 0

    def run(self, case):
        """Call FUN_0044FA00 with the table in ECX and the mode on the stack;
        check it returns cleanly and collect the sampled words."""
        machine = self.machine
        eax = machine.call(FUNC, case["mode"], ecx=case["record"], limit=200000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        mem = {address: machine.r32(address) for address in sample_addresses(case)}
        return {"events": tuple(self.events), "mem": case_sample(
            lambda a: mem[a], case), "ret": eax & MASK}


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} sdata_table_clear")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()