# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0042fce0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sfile_open_probe.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0042fce0
# gaps-runs: FUN_00482e00

`FUNCS` holds one row per traced copy of this body: `FUN_0042fce0`
(`file_open_probe`) and `FUN_00482e00` (`file_open_probe_2`): the same instruction
sequence in the same 44 bytes, with the two `CALL` displacements taken relative to
where each copy sits, so the targets are the same absolute `0x4192f0` and
`0x4198d0` and the encoded bodies are not identical (the two disassemblies
compared 2026-12-05: /tmp/bk124-d.txt and /tmp/bk124-twin-d.txt, the same
mnemonics, the same +0x12 return and +0x1a close-arm offsets, and the six of
the two `CALL` rel32 bytes that differ).

`FUN_0042fce0` asks Storm whether the name in `ECX` opens, and gives the file
back straight away (`0x42fce0..0x42fc0c`, 44 bytes, a plain `RET`, one `ECX`
argument):

    PUSH EBP ; MOV EBP,ESP
    PUSH ECX                              ; [EBP-0x4] = ECX, the name
    LEA EAX,[EBP - 0x4]
    PUSH EAX ; PUSH 0x0 ; PUSH ECX ; PUSH 0x0
    CALL 0x004192f0                       ; (archive 0, name, flags 0, &slot)
    TEST EAX,EAX ; JNZ close
      MOV ESP,EBP ; POP EBP ; RET         ; the open's own 0 comes back in EAX
    close: MOV EDX,[EBP - 0x4]            ; the record the open stored
    PUSH EDX ; CALL 0x004198d0            ; (record)
    MOV EAX,0x1 ; MOV ESP,EBP ; POP EBP ; RET

So the archive-search entry point `0x4192f0` (the `SFileOpenFileEx` of
gateway-ini.md, which pops four words) receives 0, the incoming `ECX`, 0 and the
address of the frame slot the pushed `ECX` sits in; the same slot is both that
argument's storage and the fourth argument's target, so the record the callee
stores there is what `0x4198d0` (the `SFileCloseFile` of gateway-ini.md, which
pops one word) then receives. The open's answer decides the arm: a zero answer
returns that zero with the file left open, a non-zero one closes the file and
returns 1. `ECX` at the `ret` is whatever the last callee left, since the frame
is torn down with `MOV ESP,EBP` and nothing reloads `ECX` from the slot.
XrefsTo: 0 callers (2026-12-05).

Both callees are hooked (`machine.hook`, 4 and 1 stack words): the open hook
records its four arguments, stores a per-case record at its fourth argument only
when its per-case answer is non-zero, and leaves `ECX` a per-case value; the
close hook records the word it was handed and leaves `ECX` another per-case
value. Neither hook touches the name block.

The observables of a case are the 0x40-byte stack region the frame lives in
(0x30 bytes of guard below it, the caller's words above), the whole name block
with its guard, the four arguments the open hook saw, the word the close hook was
handed, `EAX`, `ESP`, `EBP`, `ECX` and `EIP`. The fixed cases pair zero and
non-zero answers (1, 0x7fffffff, 0x80000000, 0xffffffff) with records (0, 1,
0x5000, 0x7fffffff, 0x80000000, 0xffffffff) at each of the eight pointer
alignments, plus a null name and a null incoming `EBP`; `--mutation-check`
plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX,
                               UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNCS = ((0x42FCE0, "file_open_probe"), (0x482E00, "file_open_probe_2"))
OPEN = 0x4192F0              # (archive, name, flags, &record), pops 4
CLOSE = 0x4198D0             # (record), pops 1
RET_AFTER_OPEN = 0x12        # the CALL at 0x42fced returns to FUNC + 0x12
RET_AFTER_CLOSE = 0x23       # the CALL at 0x42fcfe returns to FUNC + 0x23
M32 = 0xFFFFFFFF
BLOCK = 0x40                       # the watched name block
GUARD = 0x40                       # bytes behind it that nothing may touch
BELOW = 0x30                       # bytes of stack region watched under ESP
FRAME = 0x40                       # the watched stack region
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4            # emu.call pushes RET_MAGIC and no stack word
ESP_AFTER_RET = SP_INIT            # the frame's own RET, over the return address
SLOT = SP_INIT - 12                # [EBP-0x4], the pushed ECX and the record
OFF_CALL, OFF_ARG0, OFF_ARG1 = 0x10, 0x14, 0x18      # region offsets
OFF_ARG2, OFF_ARG3 = 0x1C, 0x20                      # of the pushed words
OFF_SLOT, OFF_EBP, OFF_RET = 0x24, 0x28, 0x2C        # slot, saved EBP, RET_MAGIC
OFF_ABOVE = 0x30                                     # the caller's first word
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the name block and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + GUARD)
        self.machine.hook(OPEN, self.on_open, 4)
        self.machine.hook(CLOSE, self.on_close, 1)
        self.open_args = None
        self.close_arg = None

    def on_open(self, e):
        """Stand in for the archive search: record the four arguments, hand the
        record back through the fourth one when the answer is non-zero."""
        self.open_args = tuple(e.arg(i) for i in range(4))
        if self.flag:
            e.w32(e.arg(3), self.record)
        e.mu.reg_write(UC_X86_REG_ECX, self.ecx_open)
        return self.flag

    def on_close(self, e):
        """Stand in for the close: record the word it was handed."""
        self.close_arg = e.arg(0)
        e.mu.reg_write(UC_X86_REG_ECX, self.ecx_close)
        return self.close_result

    def run(self, func, case):
        """(block, name, flag, record, ecx_open, ecx_close, close_result,
        ebp_in, seed): call the function and return what it did and left behind."""
        (block, name, flag, record, ecx_open, ecx_close, close_result,
         ebp_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.flag, self.record = flag, record
        self.ecx_open, self.ecx_close = ecx_open, ecx_close
        self.close_result = close_result
        self.open_args, self.close_arg = None, None
        machine.mu.mem_write(self.block, pattern(BLOCK + GUARD, seed & 0x7F))
        machine.mu.mem_write(SP_INIT - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(func, ecx=name, regs={"ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "image": bytes(machine.read(SP_INIT - BELOW, FRAME)),
            "name_image": bytes(machine.read(self.block, BLOCK + GUARD)),
            "open_args": self.open_args,
            "close_arg": self.close_arg,
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }

FLAGS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
RECORDS = (0, 1, 0x5000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)


def fixed_cases(rig):
    """(block, name, flag, record, ecx_open, ecx_close, close_result, ebp_in,
    seed): each open answer (zero, one, the two sign extremes and the largest)
    against each record, at each of the eight pointer alignments, then a null
    name, a null EBP, a null record and the largest of both together."""
    cases = []
    for index, flag in enumerate(FLAGS):
        for record in RECORDS:
            cases.append((rig.block, rig.block + index % 8, flag, record,
                          0x20000 + index, 0x30000 + index, 0x40000 + index,
                          0x50000 + index, index))
    cases += [
        (rig.block, 0, 1, 0x5000, 0x60001, 0x60002, 0x60003, 0, 200),
        (rig.block, rig.block + 3, 0, 0, 0x60004, 0x60005, 0x60006, 0x70000, 201),
        (rig.block, rig.block + 5, 1, 0, 0x60007, 0x60008, 0x60009, 0x70001, 202),
        (rig.block, rig.block + 1, 0xFFFFFFFF, 0xFFFFFFFF, 0x6000A, 0x6000B,
         0x6000C, 0x70002, 203),
        (rig.block, rig.block + 7, 0x80000000, 0x7FFFFFFF, 0x6000D, 0x6000E,
         0x6000F, 0x70003, 204),
        (rig.block, rig.block + 2, 0x7FFFFFFF, 1, 0, 0, 0x60010, 0x70004, 205),
    ]
    return cases


def random_case(rng, rig):
    """A case that takes the close arm four times out of five, with a null name
    now and then and records that stay clear of the name pointer."""
    flag = (rng.getrandbits(32) or 1) if rng.randrange(5) else 0
    name = 0 if rng.randrange(16) == 0 else rig.block + rng.randrange(0, 8)
    return (rig.block, name, flag,
            rng.choice([0, 1, 0x5000, rng.getrandbits(32)]),
            rng.getrandbits(32) or 1, rng.getrandbits(32) or 2,
            rng.getrandbits(32), rng.choice([0, rng.getrandbits(32)]),
            rng.getrandbits(8))


def frame(writes, seed):
    """The stack region as the case should leave it: the pre-call pattern, the
    return address emu.call puts at OFF_RET, then each frame write."""
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    data[OFF_RET:OFF_RET + 4] = struct.pack('<I', emu.RET_MAGIC)
    for offset in sorted(writes):
        data[offset:offset + 4] = struct.pack('<I', writes[offset] & MASK)
    return bytes(data)


def model(func, case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (block, name, flag, record, ecx_open, ecx_close, close_result,
     ebp_in, seed) = case
    open_args = (0, name, 0, SLOT)
    writes = {OFF_EBP: ebp_in, OFF_SLOT: name, OFF_ARG3: SLOT, OFF_ARG2: 0,
              OFF_ARG1: name, OFF_ARG0: 0, OFF_CALL: func + RET_AFTER_OPEN}
    if mutation == "open_arg0_is_name":
        open_args = (name, name, 0, SLOT)
    elif mutation == "open_arg1_is_slot":
        open_args = (0, SLOT, 0, SLOT)
    elif mutation == "open_arg2_is_one":
        open_args = (0, name, 1, SLOT)
    elif mutation == "open_out_offset_plus_four":
        open_args = (0, name, 0, SLOT + 4)
    elif mutation == "open_out_is_name":
        open_args = (0, name, 0, name)
    elif mutation == "open_args_swapped":
        open_args = (name, 0, 0, SLOT)
    elif mutation == "open_not_called":
        open_args, writes = None, {OFF_EBP: ebp_in}
    close_arg = None
    eax, ecx = 0, ecx_open
    if open_args is not None:
        opened = bool(flag)
        if mutation == "arm_inverted":
            opened = not opened
        elif mutation == "arm_never_success":
            opened = False
        elif mutation == "arm_always_success":
            opened = True
        if opened:
            writes[OFF_SLOT] = record               # the open stored it at &slot
            writes[OFF_ARG3] = record               # PUSH EDX for the close
            writes[OFF_ARG2] = func + RET_AFTER_CLOSE
            close_arg = record
            eax, ecx = 1, ecx_close
        if mutation == "record_not_stored":
            writes[OFF_SLOT], writes[OFF_ARG3], close_arg = name, name, name
        elif mutation == "record_over_saved_ebp":
            writes[OFF_EBP] = record
        elif mutation == "record_stored_on_failure" and not opened:
            writes[OFF_SLOT] = record
        if opened:
            if mutation == "close_not_called":
                del writes[OFF_ARG3], writes[OFF_ARG2]
                close_arg = None
            elif mutation == "close_arg_is_name":
                writes[OFF_ARG3], close_arg = name, name
            elif mutation == "close_arg_is_slot":
                writes[OFF_ARG3], close_arg = SLOT, SLOT
            elif mutation == "close_arg_plus_one":
                writes[OFF_ARG3], close_arg = record + 1, record + 1
            elif mutation == "close_arg_is_open_flag":
                writes[OFF_ARG3], close_arg = flag, flag
        if mutation == "return_zero":
            eax = 0
        elif mutation == "return_open_flag":
            eax = flag
        elif mutation == "return_record":
            eax = record
    if mutation == "ebp_not_restored":
        ebp = 0
    else:
        ebp = ebp_in
    esp = ESP_AFTER_RET
    if mutation == "frame_not_torn_down":
        esp = ENTRY_ESP
    elif mutation == "extra_word_popped":
        esp = ESP_AFTER_RET + 4
    ecx_final = ecx
    if mutation == "ecx_is_open_value":
        ecx_final = ecx_open
    elif mutation == "ecx_is_name":
        ecx_final = name
    elif mutation == "ecx_is_zero":
        ecx_final = 0
    image = frame(writes, seed)
    if mutation == "caller_word_clobbered":
        writes[OFF_ABOVE] = name
        image = frame(writes, seed)
    names = bytearray(pattern(BLOCK + GUARD, seed & 0x7F))
    if mutation == "name_block_clobbered":
        names[0:4] = struct.pack('<I', record & MASK)
    return {
        "image": image,
        "name_image": bytes(names),
        "open_args": open_args,
        "close_arg": close_arg,
        "eax": eax,
        "ecx": ecx_final,
        "esp": esp,
        "ebp": ebp,
    }


MUTATIONS = ("open_arg0_is_name", "open_arg1_is_slot", "open_arg2_is_one",
             "open_out_offset_plus_four", "open_out_is_name",
             "open_args_swapped", "open_not_called", "arm_inverted",
             "arm_never_success", "arm_always_success", "record_not_stored",
             "record_over_saved_ebp", "record_stored_on_failure",
             "close_not_called", "close_arg_is_name", "close_arg_is_slot",
             "close_arg_plus_one", "close_arg_is_open_flag", "return_zero",
             "return_open_flag", "return_record", "ebp_not_restored",
             "frame_not_torn_down", "extra_word_popped",
             "caller_word_clobbered", "ecx_is_open_value", "ecx_is_name",
             "ecx_is_zero", "name_block_clobbered")

OBSERVABLES = ("image", "name_image", "open_args", "close_arg", "eax", "ecx",
               "esp", "ebp")


def describe(key, got, want):
    if key in ("image", "name_image"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(func, name, rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(func, case)
        want = model(func, case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{func:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{func:08x} did not return: eip={got['eip']:08x}"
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
    for func, name in FUNCS:
        difference = check(func, name, rig, args.seed, args.count)
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {rig.cases_run} cases for FUN_{func:08x} {name}")
        if args.mutation_check:
            for mutation in MUTATIONS:
                caught = check(func, name, rig, args.seed, args.count, mutation)
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught")
                print(f"caught FUN_{func:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
