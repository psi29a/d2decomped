# SPDX-License-Identifier: GPL-3.0-or-later
"""The pending-interaction setter on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python pending_interact_set.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_00460780

A small leaf of the click code (collision.md "pending interact" describes what
the fields hold; click_unit_interact and click_object_by_id feed it):
  * FUN_00460780: fastcall ECX a kind word, EDX a record pointer P, two stack
    words type and id (RET 8). When P is non-null, the dword at P is 0 and the
    pointer at P+0x14 (the target T) is non-null, it writes into T: +0x150 = 1,
    +0x154 = ECX, +0x158 = type, +0x15c = id. Any failed gate leaves T untouched
    and EAX as it arrived; on the taken path EAX is the type word (the last
    value loaded into EAX before the stores).

There are no callees, so the oracle runs the real code on structs it builds:
each case pre-fills T's four fields with sentinels, then checks the written
fields, the untouched ones and EAX against the model. `--mutation-check`
plants defects in the model and requires each to be caught. Checks game.exe
only: d2d models these clicks differently (walk.cpp/commands.cpp).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x460780
SENTINEL = 0xA5A5_5A5A          # the fields start at this; 0x150..0x15c, four dwords


class Model:
    """The expected T fields and EAX from the case.
    The mutation is a planted defect in the model."""

    def __init__(self, kind, word1, word2, passed, mutation=None):
        self.kind = kind
        self.word1 = word1
        self.word2 = word2
        self.passed = passed
        self.mutation = mutation

    def run(self):
        m = self.mutation
        if not self.passed and m != "gate_ignored":
            fields = (SENTINEL,) * 4
            return (fields, 0)
        kind, w1, w2 = self.kind, self.word1, self.word2
        if m == "kind_swap":
            fields = (1, w1, w1, w2)
        elif m == "type_id_swap":
            fields = (1, kind, w2, w1)
        elif m == "one_short":
            fields = (1, kind, SENTINEL, SENTINEL)
        else:
            fields = (1, kind, w1, w2)
        if m == "ret_w2":
            return (fields, w2)
        return (fields, w1)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000

    def run_setter(self, kind, record, word1, word2):
        result = self.machine.call(FUNC, word1, word2, ecx=kind, edx=record, limit=100_000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty: {esp:08x} (want {self.base:08x})")
        return result


def build(rig, gate_word, t):
    """A record P whose +0 holds gate_word and +0x14 points at the T given."""
    machine = rig.machine
    record = machine.alloc(0x20)
    for offset in range(0x150, 0x160, 4):
        machine.w32(t + offset, SENTINEL)
    machine.w32(record + 0x0, gate_word)
    machine.w32(record + 0x14, t)
    return record, t


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    fixed = [
        # (gate word at P+0, target: True live T, None null T at +0x14, False null P)
        (0, True, 0x13, 7, 9),          # the taken path: the four-field write
        (1, True, 0x13, 7, 9),          # gate: *[P] != 0 -> nothing
        (0, None, 0x13, 7, 9),          # gate: T null (P+0x14 == 0) -> nothing
        (0, False, 0x13, 7, 9),         # gate: P null -> nothing, no fault
    ]
    cases = [tuple(c) for c in fixed]
    for _ in range(count):
        cases.append((rng.choice((0, 0, 0, 1)), rng.choice((True, True, None, False)),
                      rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32)))
    for number, (gate_word, target, kind, w1, w2) in enumerate(cases):
        machine = rig.machine
        if target is False:                       # P null: no record exists
            record, t = 0, None
        elif target is None:                      # live P whose +0x14 is 0
            record = machine.alloc(0x20)
            machine.w32(record + 0x0, gate_word)
            t = None
        else:
            record, t = build(rig, gate_word, machine.alloc(0x160))
        passed = gate_word == 0 and t is not None
        model = Model(kind, w1, w2, passed, mutation)
        want_fields, want_ret = model.run()
        got_ret = rig.run_setter(kind, record, w1, w2)
        if t is not None:
            got_fields = tuple(machine.r32(t + off) for off in range(0x150, 0x160, 4))
        else:
            got_fields = (SENTINEL,) * 4
        if (got_fields, got_ret) != (want_fields, want_ret):
            return (f"case {number} FUN_{FUNC:08x} gate={gate_word} target={target!r} "
                    f"kind={kind:#x} w1={w1:#x} w2={w2:#x}: got {[hex(v) for v in got_fields]} "
                    f"ret {got_ret:#x}, want {[hex(v) for v in want_fields]} ret {want_ret:#x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count + 4} cases of the pending-interaction setter")
    if args.mutation_check:
        for mutation in ("gate_ignored", "kind_swap", "type_id_swap", "one_short", "ret_w2"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()