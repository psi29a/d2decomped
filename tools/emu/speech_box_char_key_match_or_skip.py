# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004a1870 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python speech_box_char_key_match_or_skip.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004a1870

`FUN_004a1870` (`0x4a1870..0x4a18b6`, 71 bytes) takes one stack argument, a message record, and returns with
`ret 4`. It is row 5 of the seven-row table at `0x722600`: kind 0 (any message), code `0x102`, this handler.

    PUSH EBP ; MOV EBP,ESP
    MOV EDX,0x1
    PUSH ESI
    LEA ECX,[EDX+0x6]                          ; ECX = 7, the action id of the pair
    CALL 0x00469d90                            ; does that pair have a key that is not 0xffff?
    TEST EAX,EAX ; MOV ESI,[EBP+0x8] ; JZ tail ; ESI holds the record on either branch
    MOV EDX,0x1
    LEA ECX,[EDX+0x6]
    CALL 0x00469aa0                            ; keyconfig_key_of: the pair's key, 0xffff for none
    MOVZX EAX,AX ; CMP AX,0xffff ; JZ tail     ; no key bound to the pair
    CMP AX,0xdf ; JA tail                      ; a key above 0xdf (the mouse and wheel ones) is dropped
    MOVZX EAX,AX ; CMP [ESI+0x8],EAX ; JE done ; wParam equals that key: return, with no write
tail:
    PUSH ESI
    CALL 0x004a1770                            ; the skip handler, as a real call
done:
    POP ESI ; POP EBP ; RET 0x4

So the record is left alone exactly when the record's wParam equals the key bound to the pair (action 7,
slot 1) of controls.md "The table"; the remaining paths hand the record to `FUN_004a1770`. Both getter
calls are hooked here (each a plain `RET`), and so is `FUN_004a1770`, which only records that it ran.

A case's observations: the hook events with their call sites, the record block, a stack window below the
argument slot, and `EAX`, `ESI`, `EBP` with `ESP == SP_INIT` (what `ret 4` leaves) and `EIP == emu.RET_MAGIC`.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4A1870
KEY_BOUND = 0x469D90           # the pair has a key that is not 0xffff: plain RET
KEY_OF = 0x469AA0              # keyconfig_key_of: the key, 0xffff for none (controls.md "The table")
SKIP = 0x4A1770                # the handler of the panel's Esc and Space rows: receives the record

ACTION_ID, SLOT = 7, 1         # ECX and EDX of both getter calls
SITE_BOUND, SITE_KEY = 0x4A1881, 0x4A1895    # the instruction after each CALL
KEY_NONE, KEY_MAX = 0xFFFF, 0xDF       # no key bound, and the largest key taken
SKIP_RETURN_SITE = 0x4A18B2    # what the CALL to FUN_004a1770 pushes: the instruction after it
SKIP_RETURN = 0x1A2B3C4D       # what the SKIP stub answers, so EAX afterwards is visible
ESI_IN = 0x7FF1_0000 + 0x2A     # the ESI the cases bring in; PUSH ESI saves it and POP ESI restores it
EBP_IN = 0x7FFE_0000 + 0x3C     # likewise for PUSH EBP, so the epilogue's two pops are observable

PARAM_FIELD = 0x8              # the record's dword compared with the bound key
REC_SIZE, GUARD = 48, 0x20     # how much of the record block is watched, and the guards around it
WORD, MASK16 = 0xFFFFFFFF, 0xFFFF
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
    """One emulator; each case refills the record block, the stack window and the three answers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(REC_SIZE + 2 * GUARD)
        self.rec = self.block + GUARD
        self.events, self.gate, self.key = [], 0, 0
        self.machine.hook(KEY_BOUND, self.on_key_bound, 0)
        self.machine.hook(KEY_OF, self.on_key_of, 0)
        self.machine.hook(SKIP, self.on_skip, 1)

    def site(self):
        """The return address the CALL pushed: the hook runs on the stub."""
        return self.machine.r32(self.machine.mu.reg_read(UC_X86_REG_ESP))

    def on_key_bound(self, e):
        mu = self.machine.mu
        self.events.append(("bound", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX), self.site()))
        return self.gate & WORD

    def on_key_of(self, e):
        mu = self.machine.mu
        self.events.append(("key", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX), self.site()))
        return self.key & WORD

    def on_skip(self, e):
        self.events.append(("skip", self.site(), e.arg(0) - self.block))
        return SKIP_RETURN & WORD

    def run(self, case):
        """(gate, key, wparam, seed): preset both blocks and the window, then call."""
        (gate, key, wparam, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.gate, self.key = [], gate & WORD, key & WORD
        fill = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
        struct.pack_into('<I', fill, GUARD + PARAM_FIELD, wparam & WORD)   # the record's wParam
        mu.mem_write(self.block, bytes(fill))
        window = bytearray(pattern(FRAME_LEN, (seed + 3) & 0x7F))
        put(window, ENTRY_ESP, emu.RET_MAGIC)
        put(window, ENTRY_ESP + 4, self.rec)
        mu.mem_write(FRAME_START, bytes(window))
        machine.call(FUNC, self.rec, ecx=0x11111111, edx=0x22222222,
                     regs={"esi": ESI_IN, "ebp": EBP_IN}, limit=CALL_LIMIT)
        return {"events": tuple(self.events), "block": bytes(mu.mem_read(self.block, REC_SIZE + 2 * GUARD)),
                "window": bytes(mu.mem_read(FRAME_START, FRAME_LEN)),
                "eax": mu.reg_read(UC_X86_REG_EAX), "esi": mu.reg_read(UC_X86_REG_ESI),
                "ebp": mu.reg_read(UC_X86_REG_EBP), "esp": mu.reg_read(UC_X86_REG_ESP)}


def gate_passes(case, mutation):
    """Whether the 0x469d90 answer lets the keyconfig_key_of call run."""
    if mutation == "bound_gate_inverted":
        return case[0] & WORD == 0
    return case[0] & WORD != 0


def bound_key_passes(case, mutation):
    """Whether the key read out of the table gets as far as the wParam comparison."""
    key = case[1] & MASK16
    limit = KEY_MAX + 1 if mutation == "key_max_off_by_one" else KEY_MAX
    if mutation == "none_check_dropped":
        return True                      # 0xffff would be compared like any other key
    return key != KEY_NONE and key <= limit


def matches(case, key, mutation):
    """Whether the record's wParam equals that key, so the function returns without a skip."""
    wparam = case[2] & WORD
    if mutation == "wparam_low_word_only":
        return (wparam & MASK16) == (key & MASK16)
    return wparam == key


def block_image(seed):
    """The record block with only its wParam written: nothing else in it is stored."""
    return pattern(REC_SIZE + 2 * GUARD, seed & 0x7F)


def expect(rec, case, mutation=None):
    """What FUN_004a1870 should leave behind, from the disassembly and the case only."""
    gate, key, wparam, seed = case
    events = []
    window = bytearray(pattern(FRAME_LEN, (seed + 3) & 0x7F))
    put(window, ENTRY_ESP, emu.RET_MAGIC)          # written by emu.Emu.call's own frame
    put(window, ENTRY_ESP + 4, rec)
    put(window, ENTRY_ESP - 8, ESI_IN)             # the prologue's PUSH ESI: the incoming ESI
    put(window, ENTRY_ESP - 4, EBP_IN)             # and its PUSH EBP before that
    block = bytearray(pattern(REC_SIZE + 2 * GUARD, seed & 0x7F))
    struct.pack_into('<I', block, GUARD + PARAM_FIELD, wparam & WORD)

    if mutation != "bound_not_called":
        events.append(("bound", ACTION_ID, SLOT, SITE_BOUND))
    if gate_passes(case, mutation):
        if mutation == "key_of_not_called":
            return outcome(events, block, window, SKIP_RETURN, mutation)
        events.append(("key", ACTION_ID, SLOT, SITE_KEY))
        put(window, ENTRY_ESP - 12, SITE_KEY)       # that CALL's word stays until something pushes over it
        bound = key & MASK16
        if mutation == "none_check_dropped":
            bound &= MASK16          # 0xffff would reach the comparison like any other key
        if bound_key_passes(case, mutation) and matches(case, bound, mutation):
            return outcome(events, block, window, bound & MASK16, mutation)

    # Nothing matched: the tail pushes ESI over that word and calls FUN_004a1770.
    if mutation != "skip_call_dropped":
        events.append(("skip", SKIP_RETURN_SITE, GUARD))
        put(window, ENTRY_ESP - 16, SKIP_RETURN_SITE)
        if mutation == "tail_push_not_record":
            pass                        # a tail push of some other register: nothing recognisable lands there
        else:
            put(window, ENTRY_ESP - 12, rec)
    return outcome(events, block, window, SKIP_RETURN, mutation)


def outcome(events, block, window, eax, mutation=None):
    """The observations of one case: the calls it made, what it left behind and the registers."""
    return {"events": tuple(events), "block": bytes(block), "window": bytes(window), "eax": eax,
            "esi": 0 if mutation == "esi_not_restored" else ESI_IN,
            "ebp": 0 if mutation == "ebp_not_restored" else EBP_IN}


OBSERVABLES = ("events", "block", "window", "eax", "esi", "ebp")
REG_OBSERVABLES = ("esi", "ebp", "esp")

FIXED = ((0, 0x41, 0x41), (0, 0xFFFF, 0x41), (1, 0xFFFF, 0x41), (1, 0x41, 0x41),
         (1, 0xDF, 0xDF), (1, 0xE0, 0xE0), (1, 0x41, 0x42), (1, 0x73, 0x73), (1, 0x0, 0x1),
         (1, 0xFFFF, 0xFFFF), (1, 0x41, 0xFFFA0041))

MUTATIONS = ("bound_not_called", "bound_gate_inverted", "key_of_not_called",
             "none_check_dropped", "key_max_off_by_one", "wparam_low_word_only",
             "tail_push_not_record", "skip_call_dropped", "esi_not_restored", "ebp_not_restored")


def cases(count, seed):
    """The fixed rows first, then random gates and keys whose wParam sometimes matches."""
    rng = random.Random(seed)
    out = [row + (index,) for index, row in enumerate(FIXED)]
    while len(out) < max(1, count):
        key = rng.choice([0x41, 0xDF, 0xE0, 0xFFFF, 0x73]) if rng.randrange(2) == 0 else rng.getrandbits(16)
        wparam = (key + rng.choice([-1, 0, 1, 0x100])) & WORD if rng.randrange(2) else key
        out.append((rng.randrange(2), key & MASK16, wparam, rng.getrandbits(8)))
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
        if problems:
            return (f"case {number} gate={case[0]} key={case[1]:#x} wParam={case[2]:#x}: "
                    + "; ".join(problems))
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} speech_box_char_key_match_or_skip")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, rig.rec, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()