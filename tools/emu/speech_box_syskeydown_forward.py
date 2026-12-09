# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a18c0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python speech_box_syskeydown_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a18c0

`FUN_004a18c0` (`0x4a18c0..0x4a18d5`, 22 bytes, five instructions) takes one stack argument, a message record, and
returns with `ret 4`. It is row 6 of the seven-row table at `0x722600`: kind 0 (any message), code `0x104`, this
handler.

    PUSH EBP ; MOV EBP,ESP
    MOV    eax,[ebp+0x8]                       ; the record
    CMP    [eax+0x8],0x73                      ; its wParam against that one code
    JE     done                                ; this code: return without a word of work
    PUSH   eax
    CALL   0x004a1870                          ; the character handler of row 5, as a real call
done:
    POP EBP ; RET 0x4

So it is a filter in front of `FUN_004a1870`: one wParam value keeps the record here and every other one hands it
on. It stores nothing in the record, on either path.

The observations of a case: whether the callee ran (with the pointer it got and the call site), the record block, a
32-byte stack window under the argument slot, `EAX` (which stays at what the caller brought in when the filter
answers) and `EBP` with `ESP` back where the call started.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4A18C0
FORWARD_TO = 0x4A1870          # the character handler of row 5; hooked, so it answers per case

FILTERED_CODE = 0x73           # the only wParam that keeps the record here
SITE_CALL = 0x4A18D2           # what the CALL pushes: the instruction after it

PARAM_FIELD = 0x8              # the record's dword compared with that code
ALT_FIELD = 0xC                # a second dword in the same block, so a wrong field read shows up
REC_SIZE, GUARD = 48, 0x20     # how much of the record block is watched, and the guards around it
EBP_IN = 0x7FFE_0000 + 0x3C    # likewise for EBP, so PUSH/POP EBP are observable

WORD = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8        # [ESP] = emu.RET_MAGIC, [ESP+4] = the record
FRAME_START = ENTRY_ESP - 24   # the watched stack window: it ends just past the argument slot
FRAME_LEN = 32
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, address, value):
    """One little-endian dword at an absolute address inside the watched window."""
    data[address - FRAME_START:address - FRAME_START + 4] = struct.pack('<I', value & WORD)


class Rig:
    """One emulator; each case refills the record block, the stack window and the callee's answer."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(REC_SIZE + 2 * GUARD)
        self.rec = self.block + GUARD
        self.events, self.answer = [], FORWARD_TO
        self.machine.hook(FORWARD_TO, self.on_forward, 1)

    def on_forward(self, e):
        self.events.append(("forward", SITE_CALL, e.arg(0) - self.block))
        return self.answer & WORD

    def run(self, case):
        """(wparam, alt, answer, seed): preset both blocks and the window, then call."""
        (wparam, alt, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answer = [], answer & WORD
        fill = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
        struct.pack_into('<I', fill, GUARD + PARAM_FIELD, wparam & WORD)
        struct.pack_into('<I', fill, GUARD + ALT_FIELD, alt & WORD)
        mu.mem_write(self.block, bytes(fill))
        window = bytearray(pattern(FRAME_LEN, (seed + 3) & 0x7F))
        put(window, ENTRY_ESP, emu.RET_MAGIC)          # written by emu.Emu.call's own frame
        put(window, ENTRY_ESP + 4, self.rec)
        put(window, ENTRY_ESP - 4, EBP_IN)             # the prologue's PUSH EBP
        mu.mem_write(FRAME_START, bytes(window))
        machine.call(FUNC, self.rec, regs={"ebp": EBP_IN}, limit=CALL_LIMIT)
        return {"events": tuple(self.events), "block": bytes(mu.mem_read(self.block, REC_SIZE + 2 * GUARD)),
                "window": bytes(mu.mem_read(FRAME_START, FRAME_LEN)),
                "eax": mu.reg_read(UC_X86_REG_EAX), "ebp": mu.reg_read(UC_X86_REG_EBP),
                "esp": mu.reg_read(UC_X86_REG_ESP)}


def block_image(wparam, alt, seed):
    """The record block as the call should leave it: the two watched dwords and nothing else."""
    data = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
    struct.pack_into('<I', data, GUARD + PARAM_FIELD, wparam & WORD)
    struct.pack_into('<I', data, GUARD + ALT_FIELD, alt & WORD)
    return bytes(data)


def filtered(case, mutation):
    """Whether the record's wParam keeps it here: the filter test, with its defects."""
    wparam = case[0] & WORD
    if mutation == "wparam_field_at_c":
        wparam = case[1] & WORD
    compared = (wparam & 0xFF) if mutation == "wparam_low_byte_only" else wparam
    return (compared == FILTERED_CODE) ^ (mutation == "wparam_test_inverted")


def expect(rec, case, mutation=None):
    """What FUN_004a18c0 should leave behind, from the disassembly and the case only."""
    wparam, alt, answer, seed = case
    window = bytearray(pattern(FRAME_LEN, (seed + 3) & 0x7F))
    put(window, ENTRY_ESP, emu.RET_MAGIC)
    put(window, ENTRY_ESP + 4, rec)
    put(window, ENTRY_ESP - 4, 0 if mutation == "ebp_not_saved" else EBP_IN)

    # Both paths run the same MOV EAX,[EBP+0x8], so a filtered record comes back with it in EAX.
    if filtered(case, mutation) and mutation != "wparam_test_dropped":
        return {"events": (), "block": block_image(wparam, alt, seed), "window": bytes(window),
                "eax": rec, "ebp": EBP_IN}

    if mutation != "callee_skipped":
        ev = [("forward", SITE_CALL, GUARD)]
        put(window, ENTRY_ESP - 12, SITE_CALL)
        put(window, ENTRY_ESP - 8, 0 if mutation == "arg_not_record" else rec)
    else:
        ev = []
    return {"events": tuple(ev), "block": block_image(wparam, alt, seed), "window": bytes(window),
            "eax": answer & WORD, "ebp": EBP_IN}


OBSERVABLES = ("events", "block", "window", "eax", "ebp")

MUTATIONS = ("wparam_test_dropped", "wparam_test_inverted", "wparam_field_at_c",
             "wparam_low_byte_only", "callee_skipped", "arg_not_record", "ebp_not_saved")


def cases(count, seed):
    """The filtered code itself, a value on each side of it and one that matches the neighbouring field."""
    rng = random.Random(seed)
    out = [(FILTERED_CODE, 0x1, 7, 0), (FILTERED_CODE - 1, 0x2, 8, 1), (FILTERED_CODE + 1, 0x3, 9, 2),
           (FILTERED_CODE | 0x100, FILTERED_CODE, 10, 3), (FILTERED_CODE | 0x273, 0, 11, 4),
           (0, 0, 12, 5)]
    while len(out) < max(1, count):
        code = rng.choice([FILTERED_CODE, FILTERED_CODE - 1, FILTERED_CODE + 1]) if rng.randrange(2) == 0 \
            else rng.getrandbits(32) & WORD
        alt = FILTERED_CODE if rng.randrange(4) == 0 else rng.getrandbits(32) & WORD
        out.append((code, alt, rng.getrandbits(32), rng.getrandbits(8)))
    return out


def describe(field, got, want):
    if field in ("block", "window"):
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


def check(rig, rec, cases, mutation=None):
    """Run each case and return a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expect(rec, case, mutation)
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return f"case {number}: did not return to emu.RET_MAGIC (eip={eip:08x})"
        problems = [f"{field}: {describe(field, got[field], want[field])}"
                    for field in OBSERVABLES if got[field] != want[field]]
        if got["esp"] != SP_INIT:
            problems.append(f"esp={got['esp']:08x} want={SP_INIT:08x}")
        if problems:
            return (f"case {number} wParam={case[0]:#x} alt={case[1]:#x}: " + "; ".join(problems))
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
    difference = check(rig, rig.rec, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} speech_box_syskeydown_forward")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, rig.rec, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()