# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a6350 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python controls_mouse_leave_message.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a6350

`FUN_004a6350` (`0x4a6350..0x4a639c`, 78 bytes with its `int3` padding after it) takes one stack argument, a message
record, and returns with `ret 4`. It is the same shape as `FUN_004a6310` with one difference: which constant reaches the
controls screen's leave path depends on a word in the record.

    PUSH EBP ; MOV EBP,ESP
    CALL 0x0044da30                          ; DAT_0x7a0620, the flag net-join.md:1041 calls the leave flag
    TEST EAX,EAX ; JNE unmarked
    MOV eax,[ebp+0x8] ; [eax+0x18],0 / POP EBP / RET 0x4      ; left unmarked, and nothing else runs
unmarked:                                    ; 0x4a636a
    PUSH   esi
    MOV    esi,[ebp+0x8]                     ; the record
    MOVZX  eax,word ptr [esi+0xa]            ; a word of the record, read zero-extended
    SUB    eax,0x1
    JE     one                                ; that word is 1: the call runs with 0x101
    SUB    eax,0x1
    JNE    marked                             ; anything else: the call is skipped
    MOV    ecx,0x102                          ; that word was 2: the call runs with 0x102
one:                                         ; 0x4a6383
    MOV    ecx,0x101
    CALL   0x004a6260                         ; the controls screen's leave path (see below)
marked:                                      ; 0x4a638d
    PUSH esi ; [esi+0x18],1 / [esi+0x1c],0   ; handled, no result
    CALL 0x00420290                          ; hands the record back
    POP ESI ; POP EBP / RET 0x4

`FUN_004a6260`, the callee both this row and `controls_leave_path_message` use, calls `d2d_keyconfig_assign` (`0x469c20`)
with ECX set to the first dword of the selected row of the table at `DAT_0x724264` and EDX from `DAT_0x7246d4`; on a
non-zero result it unregisters four control tables through `FUN_00451e10`, calls `window_controls_set` (`0x454980`) and
clears `DAT_0x7c02b8`. So this row asks for that path with 0x101 or 0x102 depending on the word at +0xa, and asks nothing
for any other value of it.

Where this row is reached from is not established here: a pointer to it sits at `.data` VA 0x724788 with the dword 0x20b
immediately before it, in the same block whose other entries pair 0x201/0x204 with `FUN_004a6000`, 0x100/0x104 with
`FUN_004a60b0`, 0x101/0x105 with `FUN_004a61a0`, 0x207 with `FUN_004a6310` and 0x20a with `FUN_004a63b0`. No instruction
embeds that block's base as an immediate, so the code that walks it was not located in this trace.

The observations of a case: the hook events including the call's ECX, the record block, and EAX, EBP with ESP where `ret 4`
leaves it. The callee is hooked at its entry, so its own state changes stay out of this oracle's scope.

`d2d` has no counterpart of this function: d2d routes its own events (`apps/d2d/frontend`).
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
FUNC = 0x4A6350
LEAVE_FLAG = 0x44DA30         # mov eax,[ds:0x7a0620]; ret
LEAVE_PATH = 0x4A6260         # d2d_keyconfig_assign then the controls screen's unregister/reinstall
NOTIFY = 0x420290             # hands the record back

VALUE_FIELD = 0xA             # the record word this function reads, zero-extended
ARGUMENTS = {1: 0x101, 2: 0x102}   # the constant each of those two values puts in ECX
REC_SIZE, GUARD = 48, 0x20    # how much of the record block is watched, and the guards around it
SENTINEL = 0xFACE_CAFE        # what each watched word holds before the call
HANDLED_FIELD, RESULT_FIELD = 0x18, 0x1C


def argument_for(word, mutation=None):
    """What ECX holds for the call, or None when this row asks the leave path nothing."""
    value = word & 0xFFFF
    if mutation == "index_read_as_byte":
        value &= 0xFF         # the read's width as its defect
    if mutation in ("acts_on_zero_and_one",):
        value = (word + 1) & 0xFFFF
    if mutation == "argument_is_constant":
        return 0x100          # what FUN_004a6310 passes, whatever the word says
    if value not in ARGUMENTS:
        return None
    swapped = mutation in ("one_maps_to_102", "two_maps_to_101")
    return {1: 0x102, 2: 0x101}.get(value, 0x101) if swapped else ARGUMENTS[value]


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
        """(gate, record word, seed): preset the block and the gate's answer, then call."""
        (gate, word, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.gate = [], gate & 0xFFFFFFFF
        fill = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
        struct.pack_into('<H', fill, GUARD + VALUE_FIELD, word & 0xFFFF)
        mu.mem_write(self.block, bytes(fill))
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
    """What FUN_004a6350 should leave behind, from the disassembly and the case only."""
    (gate, word, seed) = case
    block = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
    struct.pack_into('<H', block, GUARD + VALUE_FIELD, word & 0xFFFF)   # the case sets that word itself
    events = [("leave_flag",)]

    if gate_blocks(case, mutation):
        struct.pack_into('<I', block, GUARD + HANDLED_FIELD,
                         SENTINEL if mutation == "unmarked_write_dropped" else 0)
        return {"events": tuple(events), "block": bytes(block),
                "eax": rec, "ebp": SENTINEL, "esp": sp_init_expected()}

    argument = argument_for(word, mutation)
    if argument is not None and mutation != "call_dropped":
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
             "index_read_as_byte", "acts_on_zero_and_one", "argument_is_constant", "one_maps_to_102",
             "two_maps_to_101", "handled_write_dropped", "result_stored_one", "result_not_written",
             "notify_dropped", "ebp_not_restored")


def cases(count, seed):
    """The two words that act, the ones beside them, a word whose top byte would fool a byte read."""
    rng = random.Random(seed)
    out = [(0, 1, 0), (0, 2, 1), (0, 0, 2), (0, 3, 3), (1, 1, 4), (1, 2, 5),
           (0, 0x8001, 6), (0, 0xFFFF, 7), (0, SENTINEL & 0xFFFF, 8)]
    while len(out) < max(1, count):
        out.append((rng.randrange(2), rng.choice([0, 1, 2, 3, 0x8001, rng.getrandbits(16)]), rng.getrandbits(8)))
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
            return f"case {number} gate={case[0]} word={case[1]:#x}: " + "; ".join(problems)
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} controls_mouse_leave_message")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()