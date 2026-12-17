# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00516070 (sample_release) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sample_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00516070

FUN_00516070 runs with the sample in ESI, which its caller FUN_005160d0 holds
(src-frontier.md, `sample_reset` names it as one of the two frees). It stops the
sample through `sample_stop` (FUN_00515ee0) with the sample in ECX, then walks
three owned objects: `+0x10`, `+0xc` and `+0`, in that order. Each one that is
filled gets its release run - the vtable at the object's first word, the slot at
`+8` called with the vtable in ECX and the object pushed - and the field is
zeroed. Last comes the CRT memset at 0x681ef0 with the sample, 0 and 0x60, so
the block's first 0x60 bytes end up clear and EAX carries the sample's address.

`sample_stop` is hooked here (it logs the sample it received); the three releases
run for real against fake vtables whose `+8` slot is a free STUB entry, and the
memset runs for real too. The comparison covers EAX, the ordered log and the
sample block after the call.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x516070                # the release block itself
SAMPLE_STOP = 0x515EE0         # sample_stop: hooked, logs the sample
MEMSET = 0x681EF0              # the CRT memset: runs for real
FIELDS = (0x10, 0xc, 0x0)      # the order the owned objects are released in
SAMPLE_SIZE = 0x80
CLEAR = 0x60                   # the memset covers this many bytes
FILL = 0x5A5A
LIMIT = 2000


def wrap32(value):
    return value & 0xFFFFFFFF


def free_stub(machine):
    """One callable address in the STUB region, registered for this machine."""
    address = emu.STUB + 16 * (len(machine.slots) + 1)
    machine.slots[address] = ("slot", None)
    return address


class Rig:
    """One case: the sample, its fake vtables, and the call log."""

    def __init__(self, machine, case=None):
        self.machine = machine
        self.log = []
        self.stubs = {}
        machine.hook(SAMPLE_STOP, self.on_stop, 0)

    def reset(self):
        self.log = []

    def on_stop(self, e):
        self.log.append(("stop", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def release(self, e, offset):
        vtable = e.mu.reg_read(UC_X86_REG_ECX)
        pushed = e.r32(e.mu.reg_read(UC_X86_REG_ESP) + 4)
        self.log.append(("release", offset, vtable, pushed))
        return (0, 1)

    def object_at(self, machine, case, offset):
        """One owned object with its own vtable, or 0 when the case leaves it empty.
        The block, its vtable and the STUB entry are allocated once per offset."""
        if not case["fields"][offset]:
            return 0
        if offset not in self.stubs:
            block = machine.alloc(0x10)
            vtable = machine.alloc(0x10)
            address = free_stub(machine)
            machine.slots[address] = (f"release_{offset:x}",
                                      lambda e, slot=offset: self.release(e, slot))
            self.stubs[offset] = (block, vtable, address)
        block, vtable, address = self.stubs[offset]
        machine.mu.mem_write(vtable, bytes(0x10))
        machine.mu.mem_write(block, bytes(0x10))
        machine.w32(vtable + 8, address)
        machine.w32(block, vtable)
        return block


def scenario(machine, case):
    """Build the sample block and its owned objects."""
    sample = machine.alloc(SAMPLE_SIZE)
    machine.mu.mem_write(sample, struct.pack("<H", FILL) * (SAMPLE_SIZE // 2))
    case["sample"] = sample
    for offset in FIELDS:
        machine.w32(sample + offset, case["objects"][offset])
    case["image"] = machine.read(sample, SAMPLE_SIZE)


def predict(case):
    """What must happen, from inputs only: (eax, the call log, the sample after)."""
    log = [("stop", case["sample"])]
    for offset in FIELDS:
        block = case["objects"][offset]
        if block:
            log.append(("release", offset, case["vtables"][offset], block))
    out = bytearray(case["image"])
    out[:CLEAR] = bytes(CLEAR)
    return (case["sample"], log, bytes(out))


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    answer, log, image = predict(case)
    if name == "field_order_is_different":
        ordered = [entry for entry in log if entry[0] == "release"]
        ordered = sorted(ordered, key=lambda entry: FIELDS.index(entry[1]), reverse=True)
        head = [entry for entry in log if entry[0] == "stop"]
        log = head + ordered
    elif name == "last_field_is_skipped":
        log = [entry for entry in log if not (entry[0] == "release" and entry[1] == 0x0)]
    elif name == "stop_runs_last":
        head = [entry for entry in log if entry[0] == "release"]
        log = head + [entry for entry in log if entry[0] == "stop"]
    elif name == "stop_is_missing":
        log = [entry for entry in log if entry[0] != "stop"]
    elif name == "memset_covers_fewer_bytes":
        out = bytearray(case["image"])
        out[:CLEAR - 0x10] = bytes(CLEAR - 0x10)
        image = bytes(out)
    elif name == "block_is_left_alone":
        image = case["image"]
    elif name == "release_takes_the_vtable":
        log = [("release", entry[1], entry[2], entry[2]) if entry[0] == "release" else entry
               for entry in log]
    elif name == "answer_is_zero":
        answer = 0
    return (answer, log, image)


MUTATIONS = {
    "field_order_is_different": "the owned objects are released in the other order",
    "last_field_is_skipped": "the object at +0 keeps its slot",
    "stop_runs_last": "the sample is stopped after the releases",
    "stop_is_missing": "the sample is released without being stopped",
    "memset_covers_fewer_bytes": "the block is cleared over a shorter span",
    "block_is_left_alone": "the sample block keeps its contents",
    "release_takes_the_vtable": "the release receives the vtable as its argument",
    "answer_is_zero": "the block answers 0 instead of the sample's address",
}


def make_case(rng):
    return {"fields": {offset: rng.choice([True, True, False]) for offset in FIELDS}}


FIXED_CASES = [
    {"fields": {0x10: True, 0xc: True, 0x0: True}},    # three owned objects
    {"fields": {0x10: True, 0xc: False, 0x0: False}},  # only the first
    {"fields": {0x10: False, 0xc: False, 0x0: True}},  # only the last
    {"fields": {0x10: False, 0xc: True, 0x0: False}},  # only the middle
    {"fields": {0x10: False, 0xc: False, 0x0: False}},  # none
]


def compare(case, want, got):
    diffs = []
    eax, log, image = got
    want_eax, want_log, want_image = want
    if eax != want_eax:
        diffs.append(f"EAX is {eax:#010x}, the model says {want_eax:#010x}")
    if log != want_log:
        diffs.append(f"the calls are {log}, the model says {want_log}")
    if image != want_image:
        spot = next((i for i, (a, b) in enumerate(zip(image, want_image, strict=True)) if a != b), -1)
        diffs.append(f"the sample differs at byte {spot:#x}")
    return diffs


def run(machine, case, rig):
    """One call; the observables are EAX, the call log and the sample after."""
    value = machine.call(FUNC, regs={"esi": case["sample"]}, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return (wrap32(value), list(rig.log), machine.read(case["sample"], SAMPLE_SIZE))


def rig_for(machine):
    """One Rig per emulator: the sample_stop hook and the STUB entries are made once."""
    rig = getattr(machine, "_sample_release_rig", None)
    if rig is None:
        rig = machine._sample_release_rig = Rig(machine)
    rig.reset()
    return rig


def check_case(machine, case):
    case["objects"] = {}
    case["vtables"] = {}
    case["rig"] = rig_for(machine)
    for offset in FIELDS:
        block = case["rig"].object_at(machine, case, offset)
        case["objects"][offset] = block
        case["vtables"][offset] = machine.r32(block) if block else 0
    scenario(machine, case)
    want = predict(case)
    diffs = compare(case, want, run(machine, case, case["rig"]))
    if diffs:
        raise SystemExit(f"case FAIL fields={case['fields']}: {'; '.join(diffs)}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    case["objects"] = {}
    case["vtables"] = {}
    case["rig"] = rig_for(machine)
    for offset in FIELDS:
        block = case["rig"].object_at(machine, case, offset)
        case["objects"][offset] = block
        case["vtables"][offset] = machine.r32(block) if block else 0
    scenario(machine, case)
    bent = mutated_predict(name, case)
    got = run(machine, case, case["rig"])
    if got == bent:
        return None
    return (f"the real run gave eax {got[0]:#010x}, calls {got[1]}, "
            f"the bent model says eax {bent[0]:#010x}, calls {bent[1]}, "
            f"sample differs: {got[2] != bent[2]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} sample_release")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()