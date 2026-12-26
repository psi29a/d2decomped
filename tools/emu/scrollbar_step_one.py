# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00508030 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python scrollbar_step_one.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00508030

`scrollbar_step_one` (the gap map's 143 bytes at 0x508030, last instruction
RET at 0x5080bc; ECX a record, EDX a scrollbar, one stack word the notches):

    PUSH EBP/ESI/EDI ; ESI := EDX ; EDI := ECX
    [ESI] != 5 -> PUSH 0x99 ; CALL FUN_00408090 (the site helper) ; PUSH its
                  answer ; PUSH DAT_0x6cc837 ; CALL FUN_00408a60 (the
                  diagnostic) ; ADD ESP,0xc ; PUSH -1 ; CALL FUN_00681e09,
                  which exits and never returns                ; the type assert
    [ESI+0x58] != 0 -> answer 0                                 ; the gate word
    s32(notches) > 0  -> [ESI+0x4c] -= 1 ; [ESI+0x40] := 1
    s32(notches) < 0  -> [ESI+0x4c] += 1 ; [ESI+0x44] := 1     ; whatever the size
    pos := [ESI+0x4c]; pos < 0 -> pos := 0 ; pos > [ESI+0x48] -> pos := that
    tb := [ESI+0x54]; tb != 0 -> CALL FUN_004fba30 (ECX=tb, EDX=pos)
    cb := [ESI+0x5c]; cb != 0 -> PUSH record ; CALL cb          ; ECX is whatever
    POP EDI ; XOR EAX,EAX ; RET 4                               ; the callee leaves

d2win-messages.md:232 describes it exactly: "asserts type 5 (line 0x99). With
+0x58 clear, a positive count takes one off the position (+0x4c) and sets
+0x40, and a negative count adds one and sets +0x44, whatever the count's
size. The position stays in 0 .. +0x48. Then the linked text box (+0x54)
scrolls to the position (FUN_004fba30) and the +0x5c callback runs with the
record." Its only caller per XrefsTo on 2026-12-24 is FUN_004fa340 at
0x4fa3cd, the wheel handler; FUN_004fba30 is `textbox_set_topkind`
(names.tsv). The three assert helpers are the ones account_list_entry_add.py
documents: the site helper answers with the address its CALL left (0x508048
here), the diagnostic logs, and the exit raises through the emulation.

Hook rationale: the three assert helpers are hooked as in that oracle; FUN_004fba30
is hooked because its own behaviour is another claim's - it logs ECX/EDX,
answers a scripted word and leaves a scripted residue in ECX, which is what
the +0x5c callback then receives on the taken path (on the null-textbox path
the code passes whatever [ESI+0x54] held, zero). The callback lives at a
planted heap address hooked with one stack word (the record pushed before the
call), logging the residue it receives. Observables: the event log, whether
the call exited through FUN_00681e09, the three touched words (+0x40, +0x44,
+0x4c) and the answer (always 0 on return). Fixed cases cover a passing
assert, the failing one, the gate word, both signs, both clamps, no notches
and each null link; random cases vary every planted value. Every mutant is
caught by a fixed case, so `--count 1` proves the same as the full run. The
mutants: assert_line_wrong, assert_falls_through, gate_inverted,
sign_sets_the_other_flag, step_of_two, clamp_low_skipped, clamp_high_skipped,
topkind_gets_the_old_pos, callback_record_dropped, returns_one.

Re-check: Ghidra headless `Disasm 0x508030 0x5080BD`, `XrefsTo 0x508030`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x508030                  # scrollbar_step_one
SITE_HELPER = 0x408090           # answers with the address its CALL left
DIAGNOSTIC = 0x408A60            # logs the site, the string and the line
FATAL_EXIT = 0x681E09            # exits(-1); raises through the emulation here
TOPKIND = 0x4FBA30               # textbox_set_topkind, another claim's code
SITE_WORD = 0x508048             # the address the site helper answers with
TYPE_WORD = 0x99                 # the asserted line
FILE_NAME = 0x6CC837             # its file-name string
CALL_LIMIT = 20000

MUTATIONS = ("assert_line_wrong", "assert_falls_through", "gate_inverted",
             "sign_sets_the_other_flag", "step_of_two", "clamp_low_skipped",
             "clamp_high_skipped", "topkind_gets_the_old_pos",
             "callback_record_dropped", "returns_one")

OBSERVABLES = ("events", "ended", "mem", "ret")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    mem = dict(case["words"])
    control = case["control"] & MASK

    line = TYPE_WORD - 1 if mutation == "assert_line_wrong" else TYPE_WORD
    kind = mem.get(control, 0)
    assert_fails = kind != 5 and mutation != "assert_falls_through"
    if assert_fails:
        events.append(("address", (line, SITE_WORD)))
        events.append(("report", (FILE_NAME, SITE_WORD, line)))
        events.append(("exit", (MASK,)))
        return {"events": tuple(events), "ended": "exit",
                "mem": case_sample(mem, case), "ret": None}

    gate = mem.get((control + 0x58) & MASK, 0) != 0
    blocked = (not gate) if mutation == "gate_inverted" else gate
    notches = s32(case["notches"])
    step = 2 if mutation == "step_of_two" else 1
    pre = mem.get((control + 0x4C) & MASK, 0)
    if not blocked:
        if notches > 0:
            mem[(control + 0x4C) & MASK] = (pre - step) & MASK
            word = 0x40 if mutation != "sign_sets_the_other_flag" else 0x44
            mem[(control + word) & MASK] = 1
        elif notches < 0:
            mem[(control + 0x4C) & MASK] = (pre + step) & MASK
            word = 0x44 if mutation != "sign_sets_the_other_flag" else 0x40
            mem[(control + word) & MASK] = 1
        position = s32(mem[(control + 0x4C) & MASK])
        maximum = mem.get((control + 0x48) & MASK, 0) & MASK
        if position < 0 and mutation != "clamp_low_skipped":
            mem[(control + 0x4C) & MASK] = 0
        elif position > maximum and mutation != "clamp_high_skipped":
            mem[(control + 0x4C) & MASK] = maximum
    textbox = mem.get((control + 0x54) & MASK, 0)
    top = (pre if mutation == "topkind_gets_the_old_pos"
           else mem.get((control + 0x4C) & MASK, 0)) & MASK
    if textbox and not blocked:
        events.append(("topkind_set", (textbox & MASK, top & MASK)))
    callback = mem.get((control + 0x5C) & MASK, 0)
    if callback and not blocked:
        record = 0 if mutation == "callback_record_dropped" else case["record"] & MASK
        residue = 0 if not textbox else case["residue"] & MASK
        events.append(("callback", (residue, record)))
    return {"events": tuple(events), "ended": "return",
            "mem": case_sample(mem, case),
            "ret": 1 if mutation == "returns_one" else 0}


def case_sample(machine_or_mem, case):
    """The sampled words through one reader: the model's dictionary or the
    emulator's memory."""
    control = case["control"] & MASK
    addresses = [(control + off) & MASK for off in (0x40, 0x44, 0x4C)]
    if hasattr(machine_or_mem, "r32"):
        return tuple(machine_or_mem.r32(a) & MASK for a in addresses)
    return tuple(machine_or_mem.get(a, 0) & MASK for a in addresses)


def plan(base, control, notches, position, maximum, flags, textbox, callback,
         residue, kind=5, gate=0):
    """Plant one shape and return the case; kind is the type word at the
    control's start, gate the +0x58 word."""
    words = {control: kind, (control + 0x40) & MASK: flags[0],
             (control + 0x44) & MASK: flags[1], (control + 0x48) & MASK: maximum,
             (control + 0x4C) & MASK: position, (control + 0x54) & MASK: textbox,
             (control + 0x58) & MASK: gate, (control + 0x5C) & MASK: callback}
    return {"record": base + 0x300, "control": control, "notches": notches,
            "residue": residue, "words": words}


def fixed_cases(base, callback_target):
    """The covering configurations; see the module docstring."""
    control = base + 0x100
    return [
        plan(base, control, 3, 10, 20, (0, 0), base + 0x200, callback_target,
             0xABCD),                              # a positive move, both links set
        plan(base, control, -2, 5, 20, (0, 0), base + 0x210, callback_target,
             0x1234),                              # a negative move
        plan(base, control + 8, 1, 4, 9, (7, 8), 0, 0, 0, kind=9),
        # the failing assert, neither link set
        plan(base, control, 1, 6, 20, (0, 0), base + 0x200, callback_target,
             0, gate=1),                           # the gate word blocks the move
        plan(base, control, 3, -2, 9, (0, 0), base + 0x200, callback_target,
             0),                                   # the low clamp writes zero
        plan(base, control, -5, 7, 2, (0, 0), base + 0x200, callback_target,
             0),                                   # the high clamp writes max
        plan(base, control, 0, 8, 20, (1, 1), base + 0x200, callback_target,
             0),                                   # no notches, flags untouched
    ]


def random_case(rng, base, callback_target):
    """A random shape within the bounds the fixed cases cover."""
    control = (base + 0x100 + rng.randrange(0, 3) * 0x40) & MASK
    textbox = 0 if rng.random() < 0.3 else base + 0x200 + rng.randrange(0, 2) * 0x10
    callback = 0 if rng.random() < 0.3 else callback_target
    return plan(base, control, rng.randrange(-6, 7), rng.randrange(-4, 30),
                rng.randrange(0, 30), (rng.getrandbits(8), rng.getrandbits(8)),
                textbox, callback, rng.getrandbits(32))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


class Rig:
    """One emulator; each case zeroes the arena and plants its words. The
    three assert helpers, the top kind setter and the planted callback are
    hooked; the callback with one stack word (its caller pushed the record)."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.script = {}
        machine = self.machine
        machine.hook(SITE_HELPER, self.on_address, 0)
        machine.hook(DIAGNOSTIC, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        machine.hook(TOPKIND, self.on_topkind, 0)
        self.callback_target = machine.alloc(16) & MASK
        machine.hook(self.callback_target, self.on_callback, 1)
        self.base = machine.alloc(0x400) & MASK

    def on_address(self, c):
        """The site helper: log the line word it receives and answer with the
        address its CALL left."""
        site = c.r32(c.mu.reg_read(UC_X86_REG_ESP)) & MASK
        self.events.append(("address", (c.arg(0) & MASK, site)))
        return site

    def on_report(self, c):
        """The diagnostic: log the string, the site and the line; answer 0."""
        self.events.append(("report", tuple(c.arg(i) & MASK for i in range(3))))
        return 0

    def on_exit(self, c):
        """The fatal exit, which only a failing assert reaches."""
        self.events.append(("exit", (c.arg(0) & MASK,)))
        raise Fatal(c.arg(0) & MASK)

    def on_topkind(self, c):
        """textbox_set_topkind: log its two registers, answer the script and
        leave the scripted residue in ECX for whatever runs next."""
        self.events.append(("topkind_set", tuple(
            c.mu.reg_read(reg) & MASK for reg in (UC_X86_REG_ECX, UC_X86_REG_EDX))))
        c.mu.reg_write(UC_X86_REG_ECX, self.script["residue"] & MASK)
        return 0

    def on_callback(self, c):
        """The +0x5c callback: log the residue ECX carries and the record its
        caller pushed; answer 0."""
        self.events.append(("callback", (c.mu.reg_read(UC_X86_REG_ECX) & MASK,
                                         c.arg(0) & MASK)))
        return 0

    def setup(self, case):
        """Zero the arena, plant this case's words and wire its callback."""
        machine = self.machine
        self.events = []
        self.script = case
        for offset in range(0, 0x400, 4):
            machine.w32(self.base + offset, 0)
        for address, value in case["words"].items():
            machine.w32(address, value)

    def run(self, case):
        """Call FUN_00508030 with the record in ECX, the scrollbar in EDX and
        the notches on the stack; report how it ended."""
        machine = self.machine
        ended = "return"
        eax = None
        try:
            eax = machine.call(FUNC, case["notches"], ecx=case["record"],
                               edx=case["control"], limit=CALL_LIMIT)
        except Fatal:
            ended = "exit"
        if ended == "return":
            if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                raise RuntimeError("did not return")
            esp = machine.mu.reg_read(UC_X86_REG_ESP)
            expected = emu.STACK + emu.STACK_SIZE - 0x1000
            if esp != expected:
                raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return {"events": tuple(self.events), "ended": ended,
                "mem": case_sample(machine, case),
                "ret": (eax & MASK) if eax is not None else None}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base, rig.callback_target)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base, rig.callback_target))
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} scrollbar_step_one")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()