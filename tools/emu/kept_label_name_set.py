# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_004524d0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python kept_label_name_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004524d0

`FUN_004524d0` (`0x4524d0..0x45250b`, 59 bytes, 12 instructions) takes ECX a
wide name, EDX and two stack arguments, and stores into the kept label the
cursor draw reads (`unit_label_set` mode 1, cursor-units.md):

    PUSH EBP ; MOV EBP,ESP
    TEST ECX,ECX
    PUSH ESI
    MOV ESI,EDX
    MOV word ptr [0x007a2c80],0x0        ; the kept text starts empty
    JZ 0x00452506                        ; a null name keeps the three dwords
    MOV EDX,ECX ; MOV ECX,0x007a2c80
    CALL 0x005267e0                      ; wide_copy: ECX dst, EDX src
    MOV EAX,[EBP + 0x8] ; MOV ECX,[EBP + 0xc]
    MOV dword ptr [0x007a2d20],ESI       ; the incoming EDX
    MOV [0x007a2d24],EAX                 ; the first stack argument
    MOV dword ptr [0x007a2d28],ECX       ; the second stack argument
    POP ESI ; POP EBP ; RET 0x8

So the word at 0x7a2c80 is cleared on each entry, the copy and the three stores
run only for a name that is not null, and `ESI`/`EBP` come back as they went in.
`EAX` is `wide_copy`'s answer only until the first stack argument is loaded.

`wide_copy` is hooked (it pops no stack word, a plain `RET`) and answers a fresh
per-case value; the observables of a case are the hook events (which callee, its
ECX and EDX, the ESP it is entered at, the return address of the call site), the
0x140-byte block holding 0x7a2c80 and 0x7a2d20..0x7a2d2b with a guard on each
side and the three dwords preset by the case, the 0x60-byte stack region, and
`EAX`, `ECX`, `EDX`, `ESI`, `EBP`, `ESP`, `EIP == emu.RET_MAGIC`. The fixed
cases use the names 0 and four non-null ones and preset the three dwords to
(pattern, 0, 1, 0x80000000, 0x7fffffff); `--mutation-check` plants one defect at
a time in the model.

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
FUNC = 0x4524D0
WIDE = 0x5267E0                # wide_copy: ECX dst, EDX src; no stack word
TEXT = 0x7A2C80                # the kept text, 0xa0 bytes
KEPT = 0x7A2D20                # the three dwords after it
TEXT_LEN, KEPT_LEN = 0xA0, 0xC
SITE_WIDE = 0x4524EF           # past the CALL
GUARD = 0x40                   # bytes on each side that nothing may touch
BLOCK = GUARD + TEXT_LEN + KEPT_LEN + GUARD
BASE = TEXT - GUARD
OFF_TEXT, OFF_KEPT = GUARD, GUARD + TEXT_LEN
BELOW = 0x40                   # bytes of stack region watched under ESP
FRAME = 0x60                   # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 12               # RET_MAGIC and the two stack arguments
ESP_AFTER_RET = ENTRY_ESP + 12         # RET 0x8 over the frame and the arguments
HOOK_ESP = ENTRY_ESP - 12              # PUSH EBP, PUSH ESI, then the CALL
OFF_RET, OFF_ARG0, OFF_ARG1 = BELOW, BELOW + 4, BELOW + 8
OFF_EBP, OFF_ESI = BELOW - 4, BELOW - 8          # PUSH EBP, PUSH ESI
OFF_SITE = BELOW - 12                            # the CALL's return word
WORD = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, offset, value, size=4):
    """One little-endian word at offset of an image."""
    data[offset:offset + size] = struct.pack(('<H', '<I')[size == 4], value & ((1 << (8 * size)) - 1))


class Rig:
    """One emulator; each case refills the globals block, the three dwords and
    the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(WIDE, self.on_wide, 0)
        self.events = None
        self.answer = None

    def on_wide(self, e):
        mu = self.machine.mu
        self.events.append(("wide", mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX),
                            mu.reg_read(UC_X86_REG_ESP) - ENTRY_ESP,
                            self.machine.r32(mu.reg_read(UC_X86_REG_ESP))))
        return self.answer

    def run(self, case):
        """(name, edx_in, eax_in, esi_in, ebp_in, arg0, arg1, kept0, kept1,
        kept2, wide, seed): preset the kept text and the stack region, call
        FUN_004524d0 and return what it did and left behind."""
        (name, edx_in, eax_in, esi_in, ebp_in, arg0, arg1,
         kept0, kept1, kept2, wide, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answer = [], wide
        machine.mu.mem_write(BASE, pattern(BLOCK, seed & 0x7F))
        for offset, value in ((KEPT, kept0), (KEPT + 4, kept1), (KEPT + 8, kept2)):
            machine.w32(offset, value)
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(FUNC, arg0, arg1, ecx=name, edx=edx_in,
                     regs={"eax": eax_in, "esi": esi_in, "ebp": ebp_in},
                     limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "image": bytes(machine.read(BASE, BLOCK)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def globals_image(case, mutation=None):
    """The globals block as the call should leave it: the pattern with the three
    dwords preset, the word at 0x7a2c80 cleared and, for a name that is not
    null, the three kept dwords stored."""
    (name, edx_in, eax_in, esi_in, ebp_in, arg0, arg1,
     kept0, kept1, kept2, wide, seed) = case
    data = bytearray(pattern(BLOCK, seed & 0x7F))
    for offset, value in ((OFF_KEPT, kept0), (OFF_KEPT + 4, kept1), (OFF_KEPT + 8, kept2)):
        put(data, offset, value)
    if mutation == "zero_word_is_one":
        put(data, OFF_TEXT, 1, 2)
    elif mutation == "zero_word_at_sibling":
        put(data, OFF_TEXT + 2, 0, 2)
    elif mutation == "zero_word_dropped":
        pass
    elif mutation == "zero_word_when_named":
        if name:
            put(data, OFF_TEXT, 0, 2)
    else:
        put(data, OFF_TEXT, 0, 2)
    ran = name != 0 or mutation == "stores_in_null_arm"
    if ran:
        values = [edx_in, arg0, arg1]
        if mutation == "x_is_name":
            values[0] = name
        elif mutation == "y_is_edx_in":
            values[1] = edx_in
        elif mutation == "z_is_x":
            values[2] = values[0]
        dropped = {"x_store_dropped": 0, "y_store_dropped": 1,
                   "z_store_dropped": 2}.get(mutation)
        where = {"rec_off_by_four": OFF_KEPT + 4, "rec_is_text": OFF_TEXT}.get(mutation, OFF_KEPT)
        for index, value in enumerate(values):
            if index != dropped:
                put(data, where + 4 * index, value)
    if mutation == "guard_low_written":
        data[GUARD // 2] = 0
    elif mutation == "guard_high_written":
        data[BLOCK - GUARD // 2] = 0
    elif mutation == "text_mid_written":
        data[OFF_TEXT + 0x40] = 0
    return bytes(data)


def frame_writes(case, called):
    """(offset, value) the call leaves in the stack region, in order: the two
    pushes, then the wide_copy CALL's return word when the call runs."""
    (_, _, _, esi_in, ebp_in, arg0, arg1, _, _, _, _, _) = case
    writes = [(OFF_EBP, ebp_in), (OFF_ESI, esi_in)]
    if called:
        writes.append((OFF_SITE, SITE_WIDE))
    return [(OFF_RET, emu.RET_MAGIC), (OFF_ARG0, arg0), (OFF_ARG1, arg1)] + writes


def frame_image(case, seed, called, mutation=None):
    """The stack region as the call should leave it: the pre-call pattern with
    each word the call writes."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    for offset, value in frame_writes(case, called):
        if mutation == "ebp_save_dropped" and offset == OFF_EBP:
            continue
        if mutation == "esi_save_dropped" and offset == OFF_ESI:
            continue
        if mutation == "call_word_dropped" and offset == OFF_SITE:
            continue
        if mutation == "ebp_is_esi" and offset == OFF_EBP:
            value = case[3]
        put(data, offset, value)
    if mutation == "frame_word_written":
        data[BELOW - 16] = 0
    return bytes(data)


NAMES = (0, 0x1000, 0x200400, 0x201000, 0x7ffc0000)
PRESETS = ((0x11111111, 0x22222222, 0x33333333), (0, 0, 0), (1, 0, 1),
           (0x7FFFFFFF, 0x80000000, WORD), (WORD, 1, 0))


def fixed_cases():
    """Five cases: the null name (no copy, no store) and four names, with the
    three kept dwords preset to (pattern, 0, 1, 0x80000000, 0xffffffff) values
    so each store overwrites what was there."""
    return [(NAMES[index], 0x300000 + index, 0x40000000 + index,
             0x50000000 + index, 0x60000000 + index, 0x70000000 + index,
             0x71000000 + index, *PRESETS[index], 0x720000 + index, index)
            for index in range(len(NAMES))]


def random_case(rng):
    """A null name once in four so both arms are reached, otherwise a wide
    string address; the registers and the three dwords random, one dword in four
    at a boundary."""
    name = rng.choice(NAMES) if rng.randrange(4) == 0 else rng.randrange(0x1000, 0x7FFFF000, 2)
    kept = [rng.choice([0, 1, 0x80000000, WORD]) if rng.randrange(4) == 0
            else rng.getrandbits(32) for _ in range(3)]
    return (name, rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0, WORD, 0x7FFE1234, rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), *kept,
            rng.getrandbits(32), rng.getrandbits(8))


def model(case, mutation=None):
    """What FUN_004524d0 should do, from the disassembly and the case only."""
    (name, edx_in, eax_in, esi_in, ebp_in, arg0, arg1,
     kept0, kept1, kept2, wide, seed) = case
    ran = (name == 0) if mutation == "test_inverted" else (name != 0)
    if mutation == "wide_not_called" or not ran:
        events = []
    else:
        dst = {"wide_dst_is_kept": KEPT, "wide_dst_off_by_four": TEXT + 4}.get(mutation, TEXT)
        src = {"wide_src_is_edx": edx_in}.get(mutation, name)
        events = [("wide", dst, src, HOOK_ESP - ENTRY_ESP, SITE_WIDE)]
    eax = arg0 if ran else eax_in
    if mutation == "eax_is_wide":
        eax = wide
    elif mutation == "eax_is_zero":
        eax = 0
    ecx = arg1 if ran else name
    if mutation == "ecx_is_edx_in":
        ecx = edx_in
    edx = name if ran else edx_in
    if mutation == "edx_is_zero":
        edx = 0
    esi = edx_in if mutation == "esi_not_restored" else esi_in
    ebp = 0 if mutation == "ebp_not_restored" else ebp_in
    return {"events": events, "image": globals_image(case, mutation),
            "frame": frame_image(case, seed, ran and mutation != "wide_not_called",
                                 mutation), "eax": eax, "ecx": ecx,
            "edx": edx, "esi": esi, "ebp": ebp,
            "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
            "eip": emu.RET_MAGIC}


MUTATIONS = ("zero_word_dropped", "zero_word_is_one", "zero_word_at_sibling",
             "zero_word_when_named", "wide_not_called", "wide_dst_is_kept",
             "wide_dst_off_by_four", "wide_src_is_edx", "test_inverted",
             "x_store_dropped", "y_store_dropped", "z_store_dropped",
             "x_is_name", "y_is_edx_in", "z_is_x", "rec_off_by_four",
             "rec_is_text", "guard_low_written", "guard_high_written",
             "text_mid_written", "eax_is_wide", "eax_is_zero", "ecx_is_edx_in",
             "edx_is_zero", "esi_not_restored", "ebp_not_restored",
             "ebp_save_dropped", "esi_save_dropped", "call_word_dropped",
             "ebp_is_esi", "frame_word_written", "esp_off_by_four")

OBSERVABLES = ("events", "image", "frame", "eax", "ecx", "edx", "esi", "ebp", "esp")


def describe(key, got, want):
    if key in ("image", "frame"):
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
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} kept_label_name_set")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
