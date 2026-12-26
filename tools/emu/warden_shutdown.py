# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00480340 (warden_shutdown) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python warden_shutdown.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00480340

No arguments, plain RET: the Warden client manager's shutdown (bnclient.md
line 361). A pending module (0x7bc994) is destroyed through pe_image_free
(FUN_004e06a0) and then read back from its slot: still set, it is
destroyed again and freed at WardenClient.cpp line 0x117; the slot is
cleared either way. warden_unload (FUN_004801d0) runs unconditionally, the
seed (-1) at 0x721c94 and the API (0) at 0x7bc998 are reset, and a saved
buffer (0x7bc988) is freed at line 0x24f with its size cell cleared.
warden_client.py runs this body inside its manager world but needs mpq-cat
and the MPQ stack to build that world, which this machine does not have;
its pe_image_free is hooked there "never run", so nothing else checks the
re-read branch where a destructor clears the slot. This oracle hooks the
three callees as event recorders and runs the body itself on both behaviors.

Mutants, each on the model side only: the pending gate inverted; the slot
never cleared after the frees; the re-read ignored so a clearing destructor
still expects two destroys and a free; the saved-buffer free reported at
line 0x117; the seed left alone; the size cell kept. Each must fail some
case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x480340
M32 = 0xFFFFFFFF

PENDING = 0x7BC994                    # the pending module's slot
SAVED = 0x7BC988                      # the saved buffer and its size at +4
SAVED_SIZE = 0x7BC98C
SEED = 0x721C94                       # reset to -1
API = 0x7BC998                        # the Bnclient API, reset to 0
PENDING_PTR = 0x2A100000              # a scripted pending module
SAVED_PTR = 0x2A101000                # a scripted saved buffer


class Rig:
    """Hooks the three callees as event recorders; records what ran."""

    def __init__(self, machine):
        self.calls = []
        self.clears_slot = False       # what pe_image_free does to the slot
        machine.hook(0x4E06A0, self.destroy, 0)
        machine.hook(0x412650, self.free, 4)
        machine.hook(0x4801D0, self.unload, 0)

    def destroy(self, machine):
        self.calls.append(("destroy", machine.mu.reg_read(emu.UC_X86_REG_ECX)))
        if self.clears_slot:
            machine.w32(PENDING, 0)
        return 0

    def free(self, machine):
        """SMemFree's stack words are the pointer, the file string and the line."""
        self.calls.append(("free", machine.arg(0), machine.arg(2)))
        return 0

    def unload(self, machine):
        self.calls.append(("unload",))
        return 0


FILE_STRING = 0x6D8E18                 # ".\\WARDEN\\WardenClient.cpp"


def expect(case, rig, pending_skips=False, slot_never_cleared=False, re_read_ignored=False,
           saved_line_wrong=False, seed_kept=False, size_kept=False):
    """The (calls, globals) a case must leave; each flag is one mutant's bend."""
    calls = []
    pending = case["pending"]
    if pending != 0 or pending_skips:
        calls.append(("destroy", pending))
        slot_after = 0 if rig.clears_slot else pending
        if re_read_ignored:
            slot_after = pending
        if slot_after != 0:
            calls.append(("destroy", slot_after))
            calls.append(("free", slot_after, 0x117))
    calls.append(("unload",))
    saved = case["saved"]
    if saved != 0:
        line = 0x117 if saved_line_wrong else 0x24F
        calls.append(("free", saved, line))
    seed_out = case["seed"] if seed_kept else (-1) & M32
    size_out = case["size"] if size_kept else 0
    slot_out = pending if (slot_never_cleared or pending == 0) else 0
    return calls, {"pending": slot_out, "seed": seed_out, "api": 0, "saved": 0, "size": size_out}


def scenario(machine, case):
    """Seed the six globals; each pointer stands for a scripted object."""
    machine.w32(PENDING, case["pending"])
    machine.w32(SAVED, case["saved"])
    machine.w32(SAVED_SIZE, case["size"])
    machine.w32(SEED, case["seed"])
    machine.w32(API, case["api"])


FIXED_CASES = [
    # Nothing loaded and nothing saved: only the unload runs, globals reset.
    {"pending": 0, "saved": 0, "size": 0x77, "seed": 0xDEADBEEF, "api": 0x1234},
    # A pending module and a saved buffer: two destroys, the line 0x117 free,
    # the unload and the line 0x24f free; every global cleared or reset.
    {"pending": PENDING_PTR, "saved": SAVED_PTR, "size": 9, "seed": 5, "api": 7},
    # The destructor clears the slot: one destroy only, no line 0x117 free.
    {"pending": PENDING_PTR, "saved": 0, "size": 0, "seed": 1, "api": 2, "clears": True},
    # A saved buffer without a pending module: the line 0x24f free alone.
    {"pending": 0, "saved": SAVED_PTR, "size": 3, "seed": 9, "api": 4},
]


def make_case(rng):
    """A scripted world: either object or none, a clearing destructor half the time."""
    return {"pending": rng.choice((0, PENDING_PTR)),
            "saved": rng.choice((0, SAVED_PTR)),
            "size": rng.getrandbits(32),
            "seed": rng.choice((0, 1, (-1) & M32, rng.getrandbits(32))),
            "api": rng.getrandbits(32),
            "clears": rng.random() < 0.5}


def verify(machine, rig, case, bend=None):
    """Run the real function and diff the event log and globals against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    scenario(machine, case)
    rig.calls.clear()
    rig.clears_slot = bool(case.get("clears"))
    machine.call(ADDR, limit=5_000)
    problems = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through a plain RET")
    want_calls, want_globals = expect(case, rig, **(bend or {}))
    if rig.calls != want_calls:
        problems.append(f"calls {rig.calls}, the model says {want_calls}")
    got = {"pending": machine.r32(PENDING), "seed": machine.r32(SEED) & M32,
           "api": machine.r32(API), "saved": machine.r32(SAVED), "size": machine.r32(SAVED_SIZE)}
    for name, want in want_globals.items():
        if got[name] != (want & M32 if want is not None else want):
            problems.append(f"{name} {got[name]:#x}, the model says {want:#x}")
    return problems


MUTATION_BENDS = {
    "pending_gate_inverted": {"pending_skips": True},
    "slot_never_cleared": {"slot_never_cleared": True},
    "re_read_ignored": {"re_read_ignored": True},
    "saved_free_line_0x117": {"saved_line_wrong": True},
    "seed_left_alone": {"seed_kept": True},
    "size_cell_kept": {"size_kept": True},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = [dict(fixed) for fixed in FIXED_CASES]
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        problems = verify(machine, rig, case)
        if problems:
            raise SystemExit(f"case {index}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} warden_shutdown")

    if args.mutation_check:
        for name, bend in MUTATION_BENDS.items():
            caught = None
            for index, case in enumerate(cases):
                problems = verify(machine, rig, case, bend)
                if problems:
                    caught = (index, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {name} not caught")
            print(f"caught FUN_{ADDR:08x}.{name} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()