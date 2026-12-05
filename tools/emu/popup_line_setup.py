# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00430520 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python popup_line_setup.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00430520

`FUN_00430520` builds four popup-list records, marks the first of them modal,
enables the four and puts one TBL string into the last box (`0x430520..0x43058f`,
112 bytes, 30 instructions, no argument and no `ret` cleanup):

    PUSH ESI
    MOV ECX,0xcd ; CALL 0x0042f3a0 ; MOV ESI,EAX         ; a popup record
    PUSH 0x1 ; PUSH ESI ; CALL 0x004fa470                ; (record, 1): modal
    PUSH 0x1 ; PUSH ESI ; CALL 0x004fa420                ; (record, 1): enabled
    MOV ECX,0xce ; CALL 0x0042f3a0
    PUSH 0x1 ; PUSH EAX ; CALL 0x004fa420
    MOV ECX,0xcf ; CALL 0x0042f3a0
    PUSH 0x1 ; PUSH EAX ; CALL 0x004fa420
    MOV ECX,0xd0 ; CALL 0x0042f3a0 ; MOV ESI,EAX
    PUSH 0x1 ; PUSH ESI ; CALL 0x004fa420
    PUSH 0x0 ; PUSH 0x0 ; PUSH 0x0
    MOV ECX,0x14b7 ; CALL 0x00524a30                     ; a TBL string
    MOV EDX,EAX ; MOV ECX,ESI ; CALL 0x004fc9b0          ; a line in that box
    POP ESI ; RET

So `0x42f3a0` (the popup-list record builder frontend-mainmenus.md reads, no
stack word) is called with `ECX` 0xcd, 0xce, 0xcf and 0xd0 in that order and its
four answers are the controls; `0xcd`'s record alone also goes to `0x4fa470`
(the modal control of that doc) with the flag 1, and each of the four records
goes to `0x4fa420` (the `+8` bit 3 setter of that doc) with 1; then the three
zero words `0x4fc9b0` takes on the stack, the string `0x14b7` from `0x524a30`
(the TBL string lookup) in `EDX` and the 0xd0 record in `ECX` go to it, and the
answer of that last call is what the function returns. `ESI` is the only saved
register and comes back from the frame's `POP ESI`; `ECX`, `EDX` and `EAX` are
not saved. XrefsTo: 1 caller, `FUN_004365b0` at 0x436674 (2026-12-05).

All five callees are hooked (`machine.hook`, 0, 2, 2, 0 and 3 stack words). The
record builder answers a fresh per-case record for each of its four calls, the
string lookup a fresh per-case pointer, the modal and the enable setters a fresh
per-case value the function drops, and the line setter a fresh per-case value
that becomes the returned `EAX`. Each hook records what it was handed.

The observables of a case are the ordered list of what the five hooks were
handed, the 0x30-byte stack region the pushes live in (0x20 bytes of guard below
them, the caller's words above), a watched heap block with its guard that nothing
may touch, `EAX`, `ESI`, `ESP` and `EIP`. The fixed cases vary the four records
and the string over 0, 1, 0x5000, 0x7fffffff, 0x80000000 and 0xffffffff, with
one null record in each of the four positions, a null string and a null incoming
`ESI`; `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x430520
MAKE = 0x42F3A0              # (ECX an index), pops 0
MODAL = 0x4FA470             # (control, flag), pops 2
ENABLE = 0x4FA420            # (control, on), pops 2
STRING = 0x524A30            # (ECX an id), pops 0
ADD = 0x4FC9B0               # (ECX a box, EDX a string, three stack words), pops 3
INDICES = (0xCD, 0xCE, 0xCF, 0xD0)
STRING_ID = 0x14B7
RET_AFTER_ADD = 0x6E         # the CALL at 0x430589 returns to FUNC + 0x6e
M32 = 0xFFFFFFFF
BLOCK = 0x40                       # the watched block nothing may touch
GUARD = 0x40                       # bytes around it that nothing may touch
BELOW = 0x20                       # bytes of stack region watched under ESP
FRAME = 0x30                       # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes RET_MAGIC and no stack word
ESP_AFTER_RET = SP_INIT            # the frame's own RET, over the return address
OFF_ADD_RET, OFF_WORD3, OFF_WORD2 = 0x08, 0x0C, 0x10
OFF_WORD1, OFF_ESI, OFF_RET = 0x14, 0x18, 0x1C
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the watched block and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + 2 * GUARD)
        self.watched = self.block + GUARD
        self.machine.hook(MAKE, self.on_make, 0)
        self.machine.hook(MODAL, self.on_modal, 2)
        self.machine.hook(ENABLE, self.on_enable, 2)
        self.machine.hook(STRING, self.on_string, 0)
        self.machine.hook(ADD, self.on_add, 3)
        self.calls = None

    def on_make(self, e):
        """Stand in for the record builder: a fresh record per call."""
        self.calls.append(("make", e.mu.reg_read(UC_X86_REG_ECX)))
        index = self.made
        self.made += 1
        return self.records[index] if index < 4 else 0

    def on_modal(self, e):
        self.calls.append(("modal", e.arg(0), e.arg(1)))
        return self.modal_result

    def on_enable(self, e):
        self.calls.append(("enable", e.arg(0), e.arg(1)))
        return self.enable_result

    def on_string(self, e):
        self.calls.append(("string", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.string

    def on_add(self, e):
        self.calls.append(("add", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1),
                           e.arg(2)))
        return self.add_result

    def run(self, case):
        """(block, records, string, modal_result, enable_result, add_result,
        esi_in, seed): call FUN_00430520 and return what it did and left behind."""
        (block, records, string, modal_result, enable_result, add_result,
         esi_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.records, self.string = records, string
        self.modal_result, self.enable_result = modal_result, enable_result
        self.add_result, self.made = add_result, 0
        self.calls = []
        machine.mu.mem_write(self.block, pattern(BLOCK + 2 * GUARD, seed & 0x7F))
        machine.mu.mem_write(SP_INIT - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(FUNC, regs={"esi": esi_in}, limit=CALL_LIMIT)
        return {
            "calls": list(self.calls),
            "image": bytes(machine.read(SP_INIT - BELOW, FRAME)),
            "heap": bytes(machine.read(self.block, BLOCK + 2 * GUARD)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }

VALUES = (0, 1, 0x5000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)


def fixed_cases(rig):
    """(block, records, string, modal_result, enable_result, add_result,
    esi_in, seed): the four records over the values above (each of the four
    positions null in turn, the largest of them together), a null string and a
    null incoming ESI."""
    cases = []
    for index, value in enumerate(VALUES):
        records = tuple(value if slot == index % 4 else VALUES[(slot + 1) % 6]
                        for slot in range(4))
        cases.append((rig.watched, records, VALUES[(index + 2) % 6],
                      VALUES[(index + 3) % 6], VALUES[(index + 4) % 6],
                      VALUES[(index + 5) % 6], 0x60000 + index, index))
    cases += [
        (rig.watched, (0, 0, 0, 0), 0, 0, 0, 0, 0, 200),
        (rig.watched, (0xFFFFFFFF,) * 4, 0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF,
         0xFFFFFFFF, 0x70000, 201),
        (rig.watched, (0x5000, 0, 0x7FFFFFFF, 0x80000000), 0x5000, 1, 2, 3,
         0x70001, 202),
    ]
    return cases


def random_case(rng, rig):
    """Fresh records, a fresh string and a fresh answer per case; the records
    stay distinct so a wrong pointer shows in the log."""
    records = tuple(rng.getrandbits(32) for _ in range(4))
    return (rig.watched, records, rng.getrandbits(32) or 0x40000000,
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(8))


def frame(writes, seed):
    """The stack region as the case should leave it: the pre-call pattern, then
    each word the frame leaves behind."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    for offset in sorted(writes):
        data[offset:offset + 4] = struct.pack('<I', writes[offset] & MASK)
    return bytes(data)


def model(case, mutation=None):
    """What FUN_00430520 should do, from the disassembly and the case only."""
    (block, records, string, modal_result, enable_result, add_result,
     esi_in, seed) = case
    r_cd, r_ce, r_cf, r_d0 = records
    calls = [("make", INDICES[0]), ("modal", r_cd, 1), ("enable", r_cd, 1),
             ("make", INDICES[1]), ("enable", r_ce, 1),
             ("make", INDICES[2]), ("enable", r_cf, 1),
             ("make", INDICES[3]), ("enable", r_d0, 1),
             ("string", STRING_ID), ("add", r_d0, string, 0, 0, 0)]
    if mutation == "make_index_off_by_one":
        calls[0] = ("make", INDICES[0] - 1)
    elif mutation == "make_ce_dropped":
        del calls[3:5]
    elif mutation == "make_d0_first":
        calls = [("make", INDICES[3]), ("make", INDICES[0]), ("make", INDICES[1]),
                 ("make", INDICES[2])] + calls[3:]
    elif mutation == "modal_flag_zero":
        calls[1] = ("modal", r_cd, 0)
    elif mutation == "modal_is_enable":
        calls[1] = ("enable", r_cd, 1)
    elif mutation == "modal_after_enable":
        calls[1], calls[2] = calls[2], calls[1]
    elif mutation == "enable_flag_zero":
        calls = [c if c[0] != "enable" else ("enable", c[1], 0) for c in calls]
    elif mutation == "enable_control_is_previous":
        calls[5] = ("enable", r_cd, 1)
    elif mutation == "enable_d0_dropped":
        del calls[8]
    elif mutation == "string_id_plus_one":
        calls[9] = ("string", STRING_ID + 1)
    elif mutation == "string_before_add":
        calls[9], calls[10] = calls[10], calls[9]
        calls[10] = ("add", r_d0, string, 0, 0, 0)
    elif mutation == "add_box_is_ce":
        calls[10] = ("add", r_ce, string, 0, 0, 0)
    elif mutation == "add_string_dropped":
        calls[10] = ("add", r_d0, 0, 0, 0, 0)
    elif mutation == "add_words_are_ones":
        calls[10] = ("add", r_d0, string, 1, 1, 1)
    elif mutation == "add_word_count_two":
        calls[10] = ("add", r_d0, string, 0, 0)
    eax = add_result
    if mutation == "return_zero":
        eax = 0
    elif mutation == "return_string":
        eax = string
    elif mutation == "return_record":
        eax = r_d0
    elif mutation == "return_enable_value":
        eax = enable_result
    esi = esi_in
    if mutation == "esi_not_restored":
        esi = 0
    elif mutation == "esi_is_ce_record":
        esi = r_ce
    esp = ESP_AFTER_RET
    if mutation == "frame_word_not_popped":
        esp = ENTRY_ESP
    elif mutation == "extra_word_popped":
        esp = ESP_AFTER_RET + 4
    writes = {OFF_ADD_RET: FUNC + RET_AFTER_ADD, OFF_WORD3: 0, OFF_WORD2: 0,
              OFF_WORD1: 0, OFF_ESI: esi_in, OFF_RET: emu.RET_MAGIC}
    if mutation == "esi_slot_dropped":
        del writes[OFF_ESI]
    elif mutation == "zero_words_are_ones":
        writes[OFF_WORD3] = writes[OFF_WORD2] = writes[OFF_WORD1] = 1
    elif mutation == "ret_addr_store_dropped":
        del writes[OFF_RET]
    elif mutation == "add_call_addr_off_by_one":
        writes[OFF_ADD_RET] = FUNC + RET_AFTER_ADD + 1
    heap = pattern(BLOCK + 2 * GUARD, seed & 0x7F)
    if mutation == "heap_written":
        heap = heap[:4] + struct.pack('<I', r_cd & MASK) + heap[8:]
    return {
        "calls": calls,
        "image": frame(writes, seed),
        "heap": heap,
        "eax": eax,
        "esi": esi,
        "esp": esp,
    }


MUTATIONS = ("make_index_off_by_one", "make_ce_dropped", "make_d0_first",
             "modal_flag_zero", "modal_is_enable", "modal_after_enable",
             "enable_flag_zero", "enable_control_is_previous",
             "enable_d0_dropped", "string_id_plus_one", "string_before_add",
             "add_box_is_ce", "add_string_dropped", "add_words_are_ones",
             "add_word_count_two", "return_zero", "return_string",
             "return_record", "return_enable_value", "esi_not_restored",
             "esi_is_ce_record", "frame_word_not_popped", "extra_word_popped",
             "esi_slot_dropped", "zero_words_are_ones", "ret_addr_store_dropped",
             "add_call_addr_off_by_one", "heap_written")

OBSERVABLES = ("calls", "image", "heap", "eax", "esi", "esp")


def describe(key, got, want):
    if key in ("image", "heap"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"call[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} popup_line_setup")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
