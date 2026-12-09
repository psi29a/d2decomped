# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a6310 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python controls_leave_path_message.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a6310

`FUN_004a6310` (`0x4a6310..0x4a634f`, 64 bytes with its `int3` padding after it) takes one stack argument, a message
record, and returns with `ret 4`. It is short: the leave flag gates entry, then one call with a constant in ECX, then the
record is marked handled and handed back.

    PUSH EBP ; MOV EBP,ESP
    CALL 0x0044da30                          ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
    TEST EAX,EAX ; JNE unmarked
    MOV eax,[ebp+0x8] ; [eax+0x18],0 / POP EBP / RET 0x4      ; left unmarked, and nothing else runs
unmarked:                                    ; 0x4a632a
    MOV ecx,0x100                            ; a constant, the only value this function puts in ECX
    CALL 0x004a6260                          ; the controls screen's leave path (see below)
    MOV eax,[ebp+0x8] ; push eax             ; the record; the callee's return value is not used here
    [eax+0x18],1 / [eax+0x1c],0              ; handled, no result
    CALL 0x00420290                          ; hands it back
    POP EBP / RET 0x4

`FUN_004a6260` is what gives this row weight. Its own body: it calls `d2d_keyconfig_assign` (`0x469c20`, a port our repo
has verified) with ECX set to the first dword of the selected row of the table at `DAT_0x724264` and EDX from
`DAT_0x7246d4`; when that returns non-zero it unregisters four control tables through `FUN_00451e10`, calls
`window_controls_set` (`0x454980`) and clears `DAT_0x7c02b8`. Otherwise it reads an output word from its own frame into
`DAT_0x7c02c4` and stores the result of a call through `ds:0x6cc260` at `DAT_0x7c02c8`. So this row asks for that leave
path with 0x100 as its argument, whatever the difference between that value and the ones in neighbouring rows decides.

The observations of a case: the hook events with the call's ECX, the record block, and EAX, EBP with ESP where `ret 4`
leaves it. The callee is hooked at its entry, so its own state changes stay out of this oracle's scope.

Where this row is reached from is not established here: a pointer to it sits at `.data` VA 0x724734 with the dword 0x207
immediately before it, in a block whose other entries pair 0x201/0x204 with `FUN_004a6000`, 0x100/0x104 with
`FUN_004a60b0`, 0x101/0x105 with `FUN_004a61a0`, and 0x20a with `FUN_004a63b0`. No instruction embeds that block's base as
an immediate, so the code that walks it was not located in this trace.

`d2d` has no counterpart of this function: d2d routes its own mouse and key events (`apps/d2d/frontend`).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4A6310
LEAVE_FLAG = 0x44DA30         # mov eax,[ds:0x7a0620]; ret
LEAVE_PATH = 0x4A6260         # d2d_keyconfig_assign then the controls screen's unregister/reinstall
NOTIFY = 0x420290             # hands the record back

CALL_ARGUMENT = 0x100         # what ECX holds for that call; a constant, with no input feeding it

HANDLED_FIELD, RESULT_FIELD = 0x18, 0x1C
REC_SIZE, GUARD = 48, 0x20    # how much of the record block is watched, and the guards around it
SENTINEL = 0xFACE_CAFE        # what each watched word holds before the call


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the record block and arms the gate's answer."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(REC_SIZE + 2 * GUARD)
        self.rec = self.block + GUARD
        self.events, self.gate = [], 0
        self.machine.hook(LEAVE_FLAG, self.on_leave_flag, 0)
        self.machine.hook(LEAVE_PATH, self.on_leave_path, 0)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_leave_flag(self, e):
        self.events.append(("leave_flag",))
        return self.gate & 0xFFFFFFFF

    def on_leave_path(self, e):
        mu = self.machine.mu
        self.events.append(("leave_path", mu.reg_read(UC_X86_REG_ECX)))
        return SENTINEL & 0xFFFFFFFF

    def on_notify(self, e):
        self.events.append(("notify", e.arg(0) - self.block))
        return SENTINEL & 0xFFFFFFFF

    def run(self, case):
        """(gate, seed): preset the block and the gate's answer, then call."""
        (gate, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.gate = [], gate & 0xFFFFFFFF
        mu.mem_write(self.block, pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
        machine.call(FUNC, self.rec, regs={"ebp": SENTINEL}, limit=100000)
        return {"events": tuple(self.events), "block": bytes(mu.mem_read(self.block, REC_SIZE + 2 * GUARD)),
                "eax": mu.reg_read(UC_X86_REG_EAX), "ebp": mu.reg_read(UC_X86_REG_EBP),
                "esp": mu.reg_read(UC_X86_REG_ESP)}


def gate_blocks(case, mutation=None):
    """Whether the function takes the unmarked exit: the leave flag read and non-zero."""
    if mutation == "leave_flag_not_called":
        return False                       # that call is not made, so its value gates nothing
    return (case[0] & 0xFFFFFFFF) != 0 and mutation != "leave_test_inverted"


def expect(rec, case, mutation=None):
    """What FUN_004a6310 should leave behind, from the disassembly and the case only."""
    (gate, seed) = case
    block = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
    events = [("leave_flag",)]

    if gate_blocks(case, mutation):
        struct.pack_into('<I', block, GUARD + HANDLED_FIELD,
                         SENTINEL if mutation == "unmarked_write_dropped" else 0)
        return {"events": tuple(events), "block": bytes(block),
                "eax": rec, "ebp": SENTINEL, "esp": sp_init_expected()}

    argument = CALL_ARGUMENT if mutation not in ("argument_is_101", "argument_is_zero") else {
        "argument_is_101": 0x101, "argument_is_zero": 0}[mutation]
    if mutation != "call_dropped":
        events.append(("leave_path", argument))

    struct.pack_into('<I', block, GUARD + HANDLED_FIELD, SENTINEL if mutation == "handled_write_dropped" else 1)
    result = 1 if mutation == "result_stored_one" else 0
    struct.pack_into('<I', block, GUARD + RESULT_FIELD,
                     SENTINEL if mutation == "result_not_written" else result & 0xFFFFFFFF)
    if mutation != "notify_dropped":
        events.append(("notify", GUARD))
    return {"events": tuple(events), "block": bytes(block), "eax": SENTINEL & 0xFFFFFFFF,
            "ebp": 0 if mutation == "ebp_not_restored" else SENTINEL, "esp": sp_init_expected()}


SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000


def sp_init_expected():
    """Where ret 4 over the frame and the argument leaves ESP."""
    return SP_INIT


OBSERVABLES = ("events", "block", "eax", "ebp")

MUTATIONS = ("leave_flag_not_called", "leave_test_inverted", "unmarked_write_dropped", "call_dropped",
             "argument_is_101", "argument_is_zero", "handled_write_dropped", "result_stored_one",
             "result_not_written", "notify_dropped", "ebp_not_restored")


def cases(count, seed):
    """The gate on each side, so both exits are covered."""
    rng = random.Random(seed)
    out = [(0, 0), (1, 1), (0, 2), (1, 3)]
    while len(out) < max(1, count):
        out.append((rng.randrange(2), rng.getrandbits(8)))
    return out


def describe(field, got, want):
    if field == "block":
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} want=0x{want[i]:02x} "
                        f"(length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if field == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{field}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, cases, mutation=None):
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expect(rig.rec, case, mutation)
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return f"case {number}: did not return to emu.RET_MAGIC (eip={eip:08x})"
        problems = [f"{field}: {describe(field, got[field], want[field])}"
                    for field in OBSERVABLES if got[field] != want[field]]
        if got["esp"] != SP_INIT:      # ret 4 over the frame and the argument
            problems.append(f"esp={got['esp']:08x} want={SP_INIT:08x}")
        if problems:
            return f"case {number} gate={case[0]}: " + "; ".join(problems)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=64)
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
    sweep = cases(args.count, args.seed)
    difference = check(rig, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} controls_leave_path_message")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()