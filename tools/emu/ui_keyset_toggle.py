# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's two-key-set window toggle (FUN_0046aa20).

Run: cd tools/emu && .venv/bin/python ui_keyset_toggle.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0046aa20

FUN_0046aa20 (fastcall ECX a flag, EDX a second parameter; plain RET after its
own `pop esi`; 181 bytes 0x46aa20..0x46aad4) swaps the window's key-message
handler rows between two sets, state in three dwords:

    0x7a7418  the last flag, stored at once (0046aa25 MOV [0x7a7418], ECX)
    0x7a7428  1 while the full key set is installed; keys_start/keys_stop
              (names.tsv 0046ac70/0046acb0) share this word and the same table
    0x7a7424  1 while the reduced second set is the active one

    flag != 0, installed == 0:  installed = 1; when the second parameter and
        0x7a7424 are both nonzero PUSH 2 then FUN_00451e10 removes the rows at
        0x712974 and 0x7a7424 clears; then PUSH 4, FUN_00451db0 always adds the
        full set at 0x712944 (the four WM_KEYDOWN/SYSKEYDOWN/KEYUP/SYSKEYUP
        rows keys_start installs: 0x100/0x104 -> 0x46a840, 0x101/0x105 ->
        0x46a940) on the window [0x7c8cbc].
    flag == 0, installed == 1:  installed = 0; PUSH 4, FUN_00451e10 removes
        the full set; when the second parameter is nonzero and 0x7a7424 is 0,
        PUSH 2, FUN_00451db0 adds the reduced set at 0x712974 and 0x7a7424 = 1.

The pushed window numbers reach the toggles as their stack argument: FUN_004f59a0
(`mov eax,[0x7c8cbc]; ret`, ui_state.py's "not FUN_004f59a0(7)") leaves the word
and FUN_00451db0/FUN_00451e10 pop it (`ret 4`), so both are hooked with nstack 1
and log ECX, EDX and arg(0).  Callers include FUN_00453ee0 at 0x453ef2 with
ECX=1, EDX=1 (npc-talk.md:156) and the ui_dispatch.py screen tables for
screens 5, 0xc, 0x17, 0x19 and 0x1a.  ui_dispatch.py and ui_state.py register
this address but only hook it as a callee, so its body never runs there.  No
MPQs are read; the window handle comes from the real getter of [0x7c8cbc].
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX, UC_X86_REG_EIP

FUNC = 0x46AA20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADD, REMOVE = 0x451DB0, 0x451E10
KEYSET, OTHERSET = 0x712944, 0x712974     # the full and reduced handler rows
SAVED, FLAG2, INSTALLED = 0x7A7418, 0x7A7424, 0x7A7428
HANDLE_WORD = 0x7C8CBC                   # what FUN_004f59a0 returns
HANDLE = 0x0A1B2C3D                      # the handle this oracle's window carries
CALL_LIMIT = 100_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: the == 1 gate of the off path (installed 2 does nothing), the
    == 0 gate of the on path (installed 1 does nothing), the remove-then-add
    order of the on path, both halves of the second-parameter and 0x7a7424
    conditions on each side, the stored flag and the two table bases with
    their window numbers."""
    return [
        # Off with installed == 1: the full set comes off and nothing returns.
        {"saved": 0x55, "flag2": 0, "installed": 1, "flag": 0, "second": 0},
        # Off with 0x7a7424 == 0: the reduced set goes back on (window 2).
        {"saved": 0, "flag2": 0, "installed": 1, "flag": 0, "second": 1},
        # Off while installed == 2: neither gate matches, nothing happens.
        {"saved": 0x11, "flag2": 1, "installed": 2, "flag": 0, "second": 1},
        # On with the second parameter zero: the reduced set stays, the full
        # one goes on even though 0x7a7424 is already 1.
        {"saved": 0, "flag2": 1, "installed": 0, "flag": 1, "second": 0},
        # On with both conditions set: the reduced set comes off first, then
        # the full one goes on; 0x7a7424 clears.
        {"saved": 0, "flag2": 1, "installed": 0, "flag": 1, "second": 1},
        # On while installed == 1: only the stored flag changes.
        {"saved": 7, "flag2": 1, "installed": 1, "flag": 1, "second": 1},
        # Off with 0x7a7424 set: nothing returns even with the second
        # parameter nonzero; 0x7a7424 stays 1.
        {"saved": 0, "flag2": 1, "installed": 1, "flag": 0, "second": 1},
    ]


def random_case(rng):
    """Random starting words (installed also outside {0, 1}) and parameters;
    second is any nonzero word half the time."""
    return {"saved": rng.getrandbits(32),
            "flag2": rng.choice((0, 0, 1, 1, rng.getrandbits(32))),
            "installed": rng.choice((0, 0, 0, 1, 1, 2, rng.getrandbits(32))),
            "flag": rng.choice((0, 0, 1, 1, rng.getrandbits(32))),
            "second": 0 if rng.random() < 0.4 else rng.getrandbits(32)}


class Rig:
    """One emulator; each case writes the three state words and the window
    handle, then calls FUN_0046aa20 with ECX/EDX.  The two toggles log ECX,
    EDX and their popped window number."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []

        def add(current):
            """FUN_00451db0: fastcall ECX the window, EDX the rows base, and
            the pushed window number below (ret 4)."""
            self.events.append(("add", current.mu.reg_read(UC_X86_REG_ECX),
                                current.mu.reg_read(UC_X86_REG_EDX), current.arg(0)))
            return 0

        def remove(current):
            """FUN_00451e10: the same convention."""
            self.events.append(("remove", current.mu.reg_read(UC_X86_REG_ECX),
                                current.mu.reg_read(UC_X86_REG_EDX), current.arg(0)))
            return 0

        machine.hook(ADD, add, 1)
        machine.hook(REMOVE, remove, 1)

    def run(self, case):
        machine = self.machine
        del self.events[:]
        machine.w32(SAVED, case["saved"])
        machine.w32(FLAG2, case["flag2"])
        machine.w32(INSTALLED, case["installed"])
        machine.w32(HANDLE_WORD, HANDLE)
        ret = machine.call(FUNC, ecx=case["flag"], edx=case["second"], limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        return {"events": list(self.events), "eip": eip, "ret": ret & 0xFFFFFFFF,
                "saved": machine.r32(SAVED), "flag2": machine.r32(FLAG2),
                "installed": machine.r32(INSTALLED)}


def model(case, mutation=None):
    """The events and the three words game.exe should leave behind.  Mutants
    bend one detail each."""
    flag2, installed = case["flag2"], case["installed"]
    flag, second = case["flag"], case["second"]
    events = []
    full = (KEYSET, 4) if mutation != "bases_swapped" else (OTHERSET, 2)
    reduced = (OTHERSET, 2) if mutation != "bases_swapped" else (KEYSET, 4)
    if flag == 0:
        off_ok = (installed == 1) or (mutation == "off_gate_loose" and installed != 0)
        if off_ok:
            installed = 0
            events.append(("remove", HANDLE, full[0], full[1]))
            if second != 0 and (flag2 == 0 or mutation == "restore_flag_dropped"):
                events.append(("add", HANDLE, reduced[0], reduced[1]))
                flag2 = 1
    else:
        on_ok = (installed == 0) or mutation == "on_gate_missing"
        if on_ok:
            installed = 1
            inner = second != 0 and flag2 != 0
            if inner and mutation == "pair_order_swapped":
                events.append(("add", HANDLE, full[0], full[1]))
                events.append(("remove", HANDLE, reduced[0], reduced[1]))
            else:
                if inner:
                    events.append(("remove", HANDLE, reduced[0], reduced[1]))
                    flag2 = 0
                events.append(("add", HANDLE, full[0], full[1]))
    return {"events": events, "ret": 0, "saved": case["saved"] if mutation == "saved_not_written" else flag,
            "flag2": flag2, "installed": installed}


MUTATIONS = ("off_gate_loose", "on_gate_missing", "pair_order_swapped",
             "restore_flag_dropped", "saved_not_written", "bases_swapped")


def describe(got, want):
    """A short line naming the first difference."""
    for index in range(max(len(got), len(want))):
        left = got[index] if index < len(got) else None
        right = want[index] if index < len(want) else None
        if left != right:
            return f"first difference at event {index}: got={left!r} want={right!r}"
    return ""


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        message = describe(got["events"], want["events"])
        if message:
            return f"case {number} FUN_{FUNC:08x}: {message}"
        for field in ("ret", "saved", "flag2", "installed"):
            got_value = got[field]
            if got_value != want[field]:
                return (f"case {number} FUN_{FUNC:08x}: {field} got=0x{got_value:x} "
                        f"want=0x{want[field]:x}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} ui_keyset_toggle ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()