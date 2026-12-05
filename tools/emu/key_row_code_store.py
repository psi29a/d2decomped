# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_004535f0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python key_row_code_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004535f0

`FUN_004535f0` (`0x4535f0..0x453635`, 69 bytes, 17 instructions) takes the row
index in ESI, the key table's pair in EBX (function) and EDI (slot), and two
stack arguments - the panel at `[EBP + 0x8]` and a default word at
`[EBP + 0xc]`:

    PUSH EBP ; MOV EBP,ESP
    CMP ESI,-0x1 ; JZ 0x00453631            ; row -1: no call, no store
    MOV EDX,EDI ; MOV ECX,EBX
    CALL 0x00469d90                         ; the pair's key is not 0xffff: 1 or 0
    TEST EAX,EAX ; JZ 0x00453620
    MOV EDX,EDI ; MOV ECX,EBX
    CALL 0x00469aa0                         ; keyconfig_key_of: the key, 0xffff for none
    MOVZX EAX,AX ; CMP AX,0xffff ; JZ 0x00453620
    CMP AX,0xdf ; MOVZX EAX,AX ; JBE 0x00453624
    MOVZX EAX,word ptr [EBP + 0xc]          ; the default's low word
    MOV EDX,dword ptr [EBP + 0x8]
    MOV EDX,dword ptr [EDX + 0x20]          ; the panel's row array
    LEA ECX,[ESI + ESI*0x2]
    MOV dword ptr [EDX + ECX*0x4 + 0x4],EAX ; row 4 + 12 * ESI
    POP EBP ; RET 0x8

So the stored dword is the bound key (zero-extended, and only when `0x469d90`
says the pair has a key, that key is not `0xffff` and it is at most `0xdf`) and
the low word of the second stack argument otherwise. Row -1 stores nothing and
calls neither callee.

Both callees are hooked (each is a plain `RET`, no stack word) and answer a fresh
per-case value; the observables of a case are the hook events (which callee, its
ECX and EDX, the ESP it is entered at, the return address of its call site), the
panel block and the row-array block, each with a guard on both sides and its
dwords preset, the 0x50-byte stack region, and `EAX`, `ECX`, `EDX`, `ESI`, `EBX`,
`EDI`, `EBP`, `ESP`, `EIP == emu.RET_MAGIC`. The fixed cases put the row index at
-1, -2, 0 and 1..8 (the store then stays inside the watched block), the gate at 0
and nonzero, and the key at 0, 0x41, 0xdf, 0xe0, 0x8000 and 0xffff with a nonzero
high word, so each test is seen on both sides; `--mutation-check` plants one
defect at a time in the model.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu
import structs

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4535F0
PRESENT = 0x469D90              # the pair's key is not 0xffff: plain RET
KEY_OF = 0x469AA0               # keyconfig_key_of: the key, 0xffff for none
SITE_PRESENT, SITE_KEY = 0x453601, 0x45360E      # past their CALL
ROW_SKIP, ROW_STRIDE, ROW_OFF = -1, 12, 4        # row -1 stores nothing
KEY_NONE, KEY_MAX = 0xFFFF, 0xDF
PANEL_ARRAY = structs.FIELDS["key_panel"]["rows"][0]      # the panel's row array (+0x20)
GUARD = 0x40                    # bytes on each side that nothing may touch
SLOTS = 8
PANEL = 4 * SLOTS
PANEL_BLOCK = PANEL + 2 * GUARD
ARRAY_AT = GUARD + 0x40        # the row array starts here in its block, so a
ARRAY_BLOCK = 0x200            # row below 0 still lands inside it
BELOW = 0x30                    # bytes of stack region watched under ESP
FRAME = 0x50                    # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 12               # RET_MAGIC and the two stack arguments
ESP_AFTER_RET = ENTRY_ESP + 12         # RET 0x8 over the frame and the arguments
HOOK_ESP = ENTRY_ESP - 8               # PUSH EBP, then the CALL's word
OFF_RET, OFF_ARG0, OFF_ARG1 = BELOW, BELOW + 4, BELOW + 8
OFF_EBP = BELOW - 4                            # PUSH EBP
OFF_SITE = BELOW - 8                            # the last CALL's return word
WORD, MASK16 = 0xFFFFFFFF, 0xFFFF
EBP_IN = 0x7FFE0000                # the EBP the cases bring in


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the panel and the row array, the stack
    region and the answers of the two callees."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.panel = self.machine.alloc(PANEL_BLOCK)
        self.rows = self.machine.alloc(ARRAY_BLOCK)
        self.array = self.rows + ARRAY_AT
        self.machine.hook(PRESENT, self.on_present, 0)
        self.machine.hook(KEY_OF, self.on_key_of, 0)
        self.events = None
        self.gate, self.key = None, None

    def site(self, e):
        """The return address the call site pushed: the hook runs on the stub."""
        return self.machine.r32(self.machine.mu.reg_read(UC_X86_REG_ESP))

    def on_present(self, e):
        mu = self.machine.mu
        self.events.append(("present", mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX),
                            mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP, self.site(e)))
        return self.gate

    def on_key_of(self, e):
        mu = self.machine.mu
        self.events.append(("key", mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX),
                            mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP, self.site(e)))
        return self.key

    def run(self, case):
        """(row, function, slot, panel, default, gate, key_low, key_high, seed):
        preset the panel's array pointer, both blocks and the stack region, call
        FUN_004535f0 and return what it did and left behind."""
        (row, function, slot, panel, array, default, gate, key_low, key_high, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.gate, self.key = [], gate, ((key_high << 16) | key_low) & WORD
        machine.mu.mem_write(self.panel, pattern(PANEL_BLOCK, seed & 0x7F))
        machine.mu.mem_write(self.rows, pattern(ARRAY_BLOCK, (seed + 2) & 0x7F))
        machine.view("key_panel", panel).rows = array            # structs.tsv, by name
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(FUNC, panel, default,
                     ecx=0x11111111, edx=0x22222222,
                     regs={"esi": row, "ebx": function, "edi": slot, "ebp": EBP_IN},
                     limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "panel": bytes(machine.read(self.panel, PANEL_BLOCK)),
            "rows": bytes(machine.read(self.rows, ARRAY_BLOCK)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def put(data, offset, value):
    """One little-endian dword at offset of an image."""
    data[offset:offset + 4] = struct.pack('<I', value & WORD)


def signed_row(row):
    """The row index as the 32-bit ESI the function scales."""
    return row - (WORD + 1) if row >> 31 else row


def store_offset(case, mutation=None):
    """Where in the row array the dword lands: +4 and 12 bytes a row."""
    if mutation == "store_at_panel":
        return None
    return {"row_off_dropped": 0, "row_off_is_eight": 8}.get(mutation, ROW_OFF) + \
        {"stride_is_eight": 8, "scale_is_one": 1}.get(mutation, ROW_STRIDE) * signed_row(case[0])


def rows_image(case, mutation=None):
    """The row-array block as the call should leave it: the pattern with the one
    dword the store writes (nothing else, the guards included)."""
    (row, function, slot, panel, array, default, gate, key_low, key_high, seed) = case
    data = bytearray(pattern(ARRAY_BLOCK, (seed + 2) & 0x7F))
    offset = store_offset(case, mutation)
    if offset is not None and row != ROW_SKIP & WORD:
        if mutation == "row_store_dropped":
            return bytes(data)
        put(data, ARRAY_AT + offset, stored_value(case, mutation))
    if mutation == "array_guard_written":
        data[GUARD // 2] = 0
    elif mutation == "other_row_written":
        put(data, ARRAY_AT + ROW_STRIDE * (signed_row(row) + 1) + ROW_OFF, 0)
    return bytes(data)


def stored_value(case, mutation=None):
    """The dword the store writes: the bound key, else the default's low word."""
    (_, _, _, _, _, default, gate, key_low, key_high, _) = case
    if mutation == "key_always_taken":
        return key_low
    if mutation == "default_is_dword":
        return default
    # 0xffff is above 0xdf, so the key's "is none" test adds nothing to the bound
    taken = gate_passes(case, mutation) and key_low != KEY_NONE
    limit = {"key_max_off_by_one": KEY_MAX + 1, "key_max_is_mask": MASK16}.get(mutation, KEY_MAX)
    if taken and key_low > limit:
        taken = False
    if not taken:
        return default & MASK16
    if mutation == "default_arm_when_key_taken":
        return default & MASK16
    if mutation == "key_high_word_kept":
        return (key_high << 16) | key_low
    return key_low


def panel_image(case, mutation=None):
    """The panel block: nothing is stored in it, its +0x20 keeps the array
    pointer the case put there."""
    (row, function, slot, panel, array, default, gate, key_low, key_high, seed) = case
    data = bytearray(pattern(PANEL_BLOCK, seed & 0x7F))
    put(data, GUARD + PANEL_ARRAY, array)
    if mutation == "panel_guard_written":
        data[GUARD // 2] = 0
    elif mutation == "panel_word_written":
        put(data, GUARD + PANEL_ARRAY + 4, 0)
    return bytes(data)


def site_of(case, mutation=None):
    """The CALL's return word left in the stack slot: the last callee that ran."""
    (row, _, _, _, _, _, gate, _, _, _) = case
    if row == ROW_SKIP & WORD and mutation != "row_test_dropped":
        return None
    if gate != 0 or mutation == "gate_test_inverted":
        return SITE_KEY
    return SITE_PRESENT


def frame_image(case, seed, mutation=None):
    """The stack region as the call should leave it: the pre-call pattern with
    each word the call writes."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    put(data, OFF_RET, emu.RET_MAGIC)
    put(data, OFF_ARG0, case[3])
    put(data, OFF_ARG1, case[5])
    if mutation != "ebp_save_dropped":
        put(data, OFF_EBP, EBP_IN)
    site = site_of(case, mutation)
    if site is not None and mutation != "call_word_dropped":
        put(data, OFF_SITE, site)
    if mutation == "frame_word_written":
        data[BELOW - 12] = 0
    return bytes(data)


FIXED = ((-1, 0x24, 1, 1, 0x41, 0x1234),      # row -1: no callee, no store
         (0, 0x22, 0, 0, 0x41, 0x1234),       # the gate says none: the default
         (1, 0x24, 1, 1, 0xFFFF, 0x1234),     # the key is none: the default
         (2, 0x2A, 0, 1, 0x0, 0xFFFF),        # key 0, a high word the MOVZX drops
         (3, 0x25, 1, 1, 0xDF, 0),            # the largest key taken
         (4, 0x22, 0, 1, 0xE0, 0),            # one past it: the default
         (5, 0x24, 1, 1, 0x8000, 0),          # the top half: the default
         (6, 0x25, 0, 1, 0x41, 0x7777),       # the key taken
         (-2, 0x22, 1, 1, 0x99, 0),           # a row below the array
         (8, 0x24, 0, 1, 0x7A, 0))            # the largest row of the fixed set
ROWS = tuple(range(-2, 9))
KEYS = (0x0, 0x41, 0xDF, 0xE0, 0x8000, 0xFFFF, 0x12B, 0x7010)


def fixed_cases(rig):
    """The rows -1, -2 and 0..8, the gate at 0 and nonzero and the key at 0,
    0x41, 0xdf, 0xe0, 0x8000 and 0xffff, each with a default whose high word is
    set, so each test is seen on both sides."""
    panel = rig.panel + GUARD
    return [(row & WORD, function, slot, panel, rig.array,
             0xABCD0000 | (0x1234 + index), gate, key_low, key_high, index)
            for index, (row, function, slot, gate, key_low, key_high)
            in enumerate(FIXED)]


def random_case(rng, rig):
    """A row in -2..8, the gate none once in three, and a key from the boundary
    set now and then; the registers and the default random."""
    panel = rig.panel + GUARD
    row = rng.choice(ROWS)
    key_low = rng.choice(KEYS) if rng.randrange(2) == 0 else rng.getrandbits(16)
    return (row & WORD, rng.getrandbits(32), rng.choice([0, 1, rng.getrandbits(32)]),
            panel, rig.array, rng.getrandbits(32),
            0 if rng.randrange(3) == 0 else rng.getrandbits(32),
            key_low, rng.getrandbits(16), rng.getrandbits(8))


def gate_passes(case, mutation):
    """Whether the 0x469d90 answer lets the keyconfig_key_of call run."""
    gate = case[6]
    return (gate == 0) if mutation == "gate_test_inverted" else (gate != 0)


def model(case, mutation=None):
    """What FUN_004535f0 should do, from the disassembly and the case only."""
    (row, function, slot, panel, array, default, gate, key_low, key_high, seed) = case
    skipping = row == ROW_SKIP & WORD and mutation != "row_test_dropped"
    events = []
    if not skipping and mutation != "present_not_called":
        events.append(("present", function, slot, HOOK_ESP - ENTRY_ESP, SITE_PRESENT))
    if not skipping and gate_passes(case, mutation) and mutation != "key_not_called":
        events.append(("key", function, slot, HOOK_ESP - ENTRY_ESP, SITE_KEY))
    value = stored_value(case, mutation)
    eax = 0 if skipping else value
    if mutation == "eax_is_gate":
        eax = gate
    ecx = 0x11111111 if skipping else (3 * row) & WORD
    if mutation == "ecx_is_zero":
        ecx = 0
    edx = 0x22222222 if skipping else array
    if mutation == "edx_is_panel":
        edx = panel
    return {"events": events, "rows": rows_image(case, mutation),
            "panel": panel_image(case, mutation), "frame": frame_image(case, seed, mutation),
            "eax": eax, "ecx": ecx, "edx": edx,
            "esi": 0 if mutation == "esi_zeroed" else row,
            "ebx": 0 if mutation == "ebx_zeroed" else function,
            "edi": 0 if mutation == "edi_zeroed" else slot,
            "ebp": 0 if mutation == "ebp_not_restored" else EBP_IN,
            "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
            "eip": emu.RET_MAGIC}


MUTATIONS = ("row_test_dropped", "gate_test_inverted", "present_not_called",
             "key_not_called", "key_max_off_by_one", "key_always_taken",
             "key_high_word_kept",
             "key_max_is_mask", "default_arm_when_key_taken",
             "default_is_dword", "row_store_dropped", "row_off_dropped",
             "row_off_is_eight", "stride_is_eight", "scale_is_one",
             "store_at_panel", "panel_word_written", "panel_guard_written",
             "array_guard_written", "other_row_written", "ebp_save_dropped",
             "call_word_dropped", "frame_word_written", "eax_is_gate",
             "ecx_is_zero", "edx_is_panel", "esi_zeroed", "ebx_zeroed",
             "edi_zeroed", "ebp_not_restored", "esp_off_by_four")

OBSERVABLES = ("events", "rows", "panel", "frame", "eax", "ecx", "edx",
               "esi", "ebx", "edi", "ebp", "esp")


def describe(key, got, want):
    if key in ("rows", "panel", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    cases.extend(random_case(rng, rig) for _ in range(max(0, count - len(cases))))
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
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} key_row_code_store")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
