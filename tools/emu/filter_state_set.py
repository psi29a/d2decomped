# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006b2030 (filter_state_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python filter_state_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b2030

FUN_006b2030 sets the D3D filter state, ECX the kind, plain RET with no
stack argument of its own (video-drivers.md, the device-slot table). It
reads the cached state at DAT_00970e5c and takes no device calls when the
kind equals a non-zero cached value. Otherwise a kind of 1 or 2 runs two
calls through the device at DAT_00970e78: the vtable entry at +0xa0 with
(obj, 0, 0x10, kind) then (obj, 0, 0x11, kind), a stdcall-style four-word
call the callee pops. Any other kind only stores. The store of the kind at
DAT_00970e5c runs on the three processing paths.

EAX comes back as the second device call's return value for kinds 1 and 2,
as kind - 2 for the other kinds, and as the cached value on the no-op path.
ECX and EDX keep the kind on the paths without device calls and hold the
vtable pointer and the entry address on the device-call paths.

XrefsTo measured thirteen call sites (2026-12-17; the queue line counts the
two carried callers), the sprite and tile blitters calling it with 1 or 2
before their device work (video-drivers.md lines for FUN_006b6730 and
FUN_006b9170).

The oracle builds a fake device: an object block, a vtable block whose +0xa0
entry is a stub slot that records the four words and returns a scripted
value.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B2030
STATE_GLOBAL = 0x970E5C               # the cached filter state
DEVICE_GLOBAL = 0x970E78              # the device object pointer
VTABLE_OFFSET = 0xA0                  # the state-call entry
LIMIT = 200
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # entry ESP sits 4 below; bare RET


class Rig:
    """A fake device object with the +0xa0 entry on a stub slot."""

    def __init__(self, machine):
        self.machine = machine
        self.ret = 0
        self.calls = []
        slot = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[slot] = ("d3d_state", self.on_state)
        self.slot = slot
        self.obj = machine.alloc(8)
        self.vtable = machine.alloc(0xB0)
        machine.w32(self.obj, self.vtable)
        machine.w32(self.vtable + VTABLE_OFFSET, slot)
        machine.w32(DEVICE_GLOBAL, self.obj)

    def on_state(self, machine):
        """The state call: record the four words; the callee pops them."""
        self.calls.append(tuple(machine.arg(i) for i in range(4)))
        return (self.ret, 4)


def scenario(machine, case, rig):
    rig.ret = case["ret"]
    rig.calls = []
    machine.w32(STATE_GLOBAL, case["current"])
    case["obj"] = rig.obj


def predict(case):
    """What must happen, from inputs only."""
    kind, current = case["kind"], case["current"]
    if current != 0 and kind == current:
        return ("done", current, current, [])
    if kind in (1, 2):
        calls = [(case["obj"], 0, 0x10, kind), (case["obj"], 0, 0x11, kind)]
        return ("done", case["ret"], kind, calls)
    return ("done", (kind - 2) & 0xFFFFFFFF, kind, [])


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    kind, current = case["kind"], case["current"]
    want = predict(case)
    if name == "equal_path_runs":                    # the no-op path runs the device calls
        if current != 0 and kind == current and kind in (1, 2):
            calls = [(case["obj"], 0, 0x10, kind), (case["obj"], 0, 0x11, kind)]
            return ("done", case["ret"], kind, calls)
        return want
    if name == "zero_current_skips":                 # a cached 0 also takes the no-op path
        if current == 0:
            return ("done", 0, 0, [])
        return want
    if name == "first_code_wrong":                   # the first call carries 0x11
        if kind in (1, 2):
            return ("done", case["ret"], kind,
                    [(case["obj"], 0, 0x11, kind), (case["obj"], 0, 0x11, kind)])
        return want
    if name == "second_code_wrong":                  # the second call carries 0x10
        if kind in (1, 2):
            return ("done", case["ret"], kind,
                    [(case["obj"], 0, 0x10, kind), (case["obj"], 0, 0x10, kind)])
        return want
    if name == "kind_word_drops":                    # the kind word reads 1 whatever the kind is
        if kind in (1, 2) and not (current != 0 and kind == current):
            calls = [(case["obj"], 0, 0x10, 1), (case["obj"], 0, 0x11, 1)]
            return ("done", case["ret"], kind, calls)
        return want
    if name == "second_call_missing":                # only the 0x10 call runs
        if kind in (1, 2):
            return ("done", case["ret"], kind, [(case["obj"], 0, 0x10, kind)])
        return want
    if name == "first_call_missing":                 # only the 0x11 call runs
        if kind in (1, 2):
            return ("done", case["ret"], kind, [(case["obj"], 0, 0x11, kind)])
        return want
    if name == "state_not_stored":                   # the cache keeps the old value
        return ("done", want[1], current, want[3])
    other = kind not in (1, 2) and not (current != 0 and kind == current)
    if name == "other_kind_calls":                   # the other kinds call too
        if other:
            return ("done", want[1], kind, [(case["obj"], 0, 0x10, kind)])
        return want
    if name == "other_kind_eax_zero":                # the other kinds answer 0
        if other:
            return ("done", 0, kind, [])
        return want
    if name == "equal_path_eax_zero":                # the no-op path answers 0
        if current != 0 and kind == current:
            return ("done", 0, current, [])
        return want
    if name == "ret_dropped":                        # the device return value drops to 0
        if kind in (1, 2):
            calls = [(case["obj"], 0, 0x10, kind), (case["obj"], 0, 0x11, kind)]
            return ("done", 0, kind, calls)
        return want


MUTATIONS = {
    "equal_path_runs": "the kind equal to the cache still runs the device calls",
    "zero_current_skips": "a cached 0 takes the no-op path",
    "first_code_wrong": "the first device call carries 0x11 instead of 0x10",
    "second_code_wrong": "the second device call carries 0x10 instead of 0x11",
    "kind_word_drops": "the fourth word reads 1 whatever the kind is",
    "second_call_missing": "the 0x11 call drops out",
    "first_call_missing": "the 0x10 call drops out",
    "state_not_stored": "the cache keeps its old value",
    "other_kind_calls": "kinds past 1 and 2 run a device call",
    "other_kind_eax_zero": "the other kinds answer 0 instead of kind - 2",
    "equal_path_eax_zero": "the no-op path answers 0 instead of the cached value",
    "ret_dropped": "the second call's return value drops to 0",
}


def make_case(rng):
    kind = rng.choice((0, 1, 2, rng.randrange(0, 0x100000000)))
    current = rng.choice((0, 1, 2, kind, rng.randrange(0, 0x100000000)))
    return {"kind": kind, "current": current, "ret": rng.randrange(1, 0x100000000)}


FIXED_CASES = [
    {"kind": 1, "current": 0, "ret": 0x11223344},    # first set: two calls, store 1
    {"kind": 1, "current": 1, "ret": 0x0A0B0C0D},    # the cache holds 1: no-op
    {"kind": 2, "current": 1, "ret": 0x44556677},    # 1 to 2: two calls with kind 2
    {"kind": 2, "current": 2, "ret": 0x8899AABB},    # the cache holds 2: no-op
    {"kind": 0, "current": 0, "ret": 0x12345678},    # other kind: store 0, EAX 0xfffffffe
    {"kind": 0, "current": 1, "ret": 0x9ABCDEF0},    # other kind against cache 1
    {"kind": 3, "current": 0, "ret": 0x0F0F0F0F},    # other kind 3: EAX 1
    {"kind": 1, "current": 2, "ret": 0x77777777},    # 2 to 1: two calls with kind 1
    {"kind": 7, "current": 5, "ret": 0x13572468},    # other kinds: EAX 5
]


def describe(outcome):
    kind, eax, saved, calls = outcome
    parts = [f"EAX {eax:#010x}", f"cache {saved:#010x}", f"{len(calls)} call(s)"]
    for call in calls:
        parts.append("call " + " ".join(f"{v:#x}" for v in call))
    return ", ".join(parts)


def run(machine, case):
    """One call. Returns the left-behind registers."""
    mu = machine.mu
    machine.call(FUNC, ecx=case["kind"], limit=LIMIT,
                 regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
    return {"eax": mu.reg_read(UC_X86_REG_EAX), "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX), "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI), "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP), "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP)}


def check_case(machine, case, rig):
    scenario(machine, case, rig)
    want = predict(case)
    got = run(machine, case)
    outcome = ("done", got["eax"], machine.r32(STATE_GLOBAL), rig.calls)
    diffs = []
    if outcome != want:
        diffs.append(f"the run gave {describe(outcome)}, the model says {describe(want)}")
    device_path = want[3] != []
    want_ecx = rig.vtable if device_path else case["kind"]
    want_edx = rig.slot if device_path else 0
    if got["ecx"] != want_ecx:
        diffs.append(f"ECX came back {got['ecx']:#010x}, want {want_ecx:#010x}")
    if got["edx"] != want_edx:
        diffs.append(f"EDX came back {got['edx']:#010x}, want {want_edx:#010x}")
    for name, keep in (("ebx", EBX_KEEP), ("esi", ESI_KEEP), ("edi", EDI_KEEP)):
        if got[name] != keep:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {keep:#010x}")
    if got["ebp"] != 0:
        diffs.append(f"EBP came back {got['ebp']:#010x}, want 0")
    if got["esp"] != FINAL_ESP:
        diffs.append(f"ESP came back {got['esp']:#010x}, want {FINAL_ESP:#010x}")
    if got["eip"] != emu.RET_MAGIC:
        diffs.append(f"EIP came back {got['eip']:#010x}, want {emu.RET_MAGIC:#010x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, name, case, rig):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case, rig)
    bent = mutated_predict(name, case)
    got = run(machine, case)
    outcome = ("done", got["eax"], machine.r32(STATE_GLOBAL), rig.calls)
    if outcome == bent:
        return None
    return f"the real run gave {describe(outcome)}, the bent model says {describe(bent)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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
            check_case(machine, case, Rig(machine))
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} filter_state_set")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            rig = Rig(machine)
            problem = mutated_check(machine, name, case, rig)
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