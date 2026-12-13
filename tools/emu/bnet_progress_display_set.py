# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x42f990 Bnet progress display of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_progress_display_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0042f990

`FUN_0042f990` (129 bytes, 0x42f990..0x42fa11) takes no stack word and ends
on a bare `RET`.

    0042f990  PUSH EBP
    0042f993  MOV ECX,dword ptr [0x00779978]      ; the text record
    0042f99d  CALL 0x004fb6a0                     ; the record clearer
    0042f9a2  MOV EAX,[0x0077abf0]                ; the Battle.net client
    0042f9a7  MOV ECX,dword ptr [EAX + 0x4c]
    0042f9aa  CALL ECX                            ; its progress answer
    0042f9ac  MOV ESI,EAX
    0042f9ae  CMP ESI,0x64
    0042f9b1  JLE 0x0042f9b8
    0042f9b3  MOV ESI,0x64                        ; clamped to 100
    0042f9b8  MOV EDX,dword ptr [0x0077997c]      ; the image control
    0042f9be  PUSH EDX
    0042f9bf  CALL 0x004fd1b0                     ; image_frame_count, RET 4
    0042f9c6  IMUL ECX,ESI
    0042f9c9  MOV EAX,0x51eb851f
    0042f9ce  IMUL ECX
    0042f9d0  SAR EDX,0x5
    0042f9d3  MOV EAX,EDX
    0042f9d5  SHR EAX,0x1f
    0042f9d8  ADD EAX,EDX                         ; the percent of frames
    0042f9da  PUSH EAX
    0042f9db  MOV EAX,[0x0077997c]
    0042f9e0  PUSH EAX
    0042f9e1  CALL 0x004fd110                     ; image_set_40_clamped, RET 8
    0042f9e6  PUSH ESI
    0042f9ea  PUSH 0x6d415c                       ; "%d%%"
    0042f9ef  PUSH ECX                            ; the 0x64-byte stack buffer
    0042f9f0  CALL 0x006823fd                     ; the formatter, cdecl
    0042f9fb  ADD ESP,0xc
    0042f9fe  TEST ECX,ECX
    0042fa00  POP ESI
    0042fa01  JZ 0x0042fa0d
    0042fa03  PUSH 0x0
    0042fa05  LEA EDX,[EBP + -0x64]
    0042fa08  CALL 0x004fcff0                     ; FUN_004fcff0(record, text, 0)
    0042fa0d  MOV ESP,EBP
    0042fa10  RET

The record at `DAT_00779978` is cleared through `FUN_004fb6a0` (null
tolerant, bare `RET`) before the client at `DAT_0077abf0` answers through
the slot at `+0x4c` — the same slot the routine at `0x43b850` compares
with 101. The
answer clamps to 100 on a signed `JLE`, the control at `DAT_0077997c` gives
its frame count through `image_frame_count`, the two multiply with `IMUL`
and divide the 64-bit product by the magic `0x51eb851f` (`SAR EDX,5` then
the sign bit added — the signed quotient of the product by 2^37, which is
the percent of the frame count truncated toward zero), and the quotient
plus the control go to `image_set_40_clamped`. `"%d%%"` (the string at
`0x6d415c`) is formatted into the 0x64-byte buffer at `[EBP-0x64]` through
the cdecl formatter at `0x6823fd` (`ADD ESP,0xc`), and when the record is
set the buffer goes to `FUN_004fcff0(record, text, 0)`, which cleans its
word (`RET 4` at `0x4fd059`).

`XrefsTo 0x42f990` on 2026-12-11 lists one reference, the call at
`0043b868 -> 0042f990 [UNCONDITIONAL_CALL]` at `(no func)`: the `ret 4`
routine that calls it when the client slot answers other than 101 and
`sevt_connect_aborted_get` (`FUN_0042fa30`) answers 0. The record and the
control are set by `FUN_0042f890`.

The rig hooks the clearer, the frame count, the frame set, the formatter
and the text set, and replaces the client's `+0x4c` slot through a stub
address written into a fake client object at `DAT_0077abf0`, so the oracle
records the wiring and the registers around it. The percent arithmetic runs
as game.exe's own. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x42F990
NAME = "bnet_progress_display_set"
CLEAR = 0x4FB6A0                              # the record clearer, bare RET
FRAME_COUNT = 0x4FD1B0                        # image_frame_count, RET 4
SET_40 = 0x4FD110                             # image_set_40_clamped, RET 8
FORMATTER = 0x6823FD                          # the cdecl formatter
TEXT_SET = 0x4FCFF0                           # FUN_004fcff0(record, text, 0), RET 4
RECORD_GLOBAL = 0x00779978                    # the text record
CONTROL_GLOBAL = 0x0077997C                   # the image control
BNET_GLOBAL = 0x0077ABF0                      # the Battle.net client
SLOT_4C = 0x4C                                # the client's progress slot
FMT_STRING = 0x6D415C                         # "%d%%"
MAGIC = 0x51EB851F                            # the divide-by-100 magic
FORMATTER_RETURN = 0x42F9F5                   # the address the formatter CALL left
TEXT_SET_RETURN = 0x42FA0D                    # the address the text-set CALL left
BNET_OBJ = emu.HEAP + 0x34000
RECORD = emu.HEAP + 0x44000
CONTROL = emu.HEAP + 0x45000
BUFFER_SIZE = 0x64                            # the stack buffer at [EBP-0x64]
STACK_WINDOW = 0x80
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                       # machine.call reserves the return word
ESP_AFTER_RET = SP_INIT                       # the bare RET pops it
CALL_LIMIT = 200000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"               # PUSH EBP
                      "8bec"             # MOV EBP,ESP
                      "8b0d78997700"     # MOV ECX,[0x779978]
                      "83ec64"           # SUB ESP,0x64
                      "56"               # PUSH ESI
                      "e8febc0c00"       # CALL 0x4fb6a0
                      "a1f0ab7700"       # MOV EAX,[0x77abf0]
                      "8b484c"           # MOV ECX,[EAX+0x4c]
                      "ffd1"             # CALL ECX
                      "8bf0"             # MOV ESI,EAX
                      "83fe64"           # CMP ESI,0x64
                      "7e05"             # JLE 0x42f9b8
                      "be64000000"       # MOV ESI,0x64
                      "8b157c997700"     # MOV EDX,[0x77997c]
                      "52"               # PUSH EDX
                      "e8ecd70c00"       # CALL 0x4fd1b0
                      "8bc8"             # MOV ECX,EAX
                      "0fafce"           # IMUL ECX,ESI
                      "b81f85eb51"       # MOV EAX,0x51eb851f
                      "f7e9"             # IMUL ECX
                      "c1fa05"           # SAR EDX,0x5
                      "8bc2"             # MOV EAX,EDX
                      "c1e81f"           # SHR EAX,0x1f
                      "03c2"             # ADD EAX,EDX
                      "50"               # PUSH EAX
                      "a17c997700"       # MOV EAX,[0x77997c]
                      "50"               # PUSH EAX
                      "e82ad70c00"       # CALL 0x4fd110
                      "56"               # PUSH ESI
                      "8d4d9c"           # LEA ECX,[EBP-0x64]
                      "685c416d00"       # PUSH 0x6d415c
                      "51"               # PUSH ECX
                      "e8082a2500"       # CALL 0x6823fd
                      "8b0d78997700"     # MOV ECX,[0x779978]
                      "83c40c"           # ADD ESP,0xc
                      "85c9"             # TEST ECX,ECX
                      "5e"               # POP ESI
                      "740a"             # JZ 0x42fa0d
                      "6a00"             # PUSH 0x0
                      "8d559c"           # LEA EDX,[EBP-0x64]
                      "e8e3d50c00"       # CALL 0x4fcff0
                      "8be5"             # MOV ESP,EBP
                      "5d"               # POP EBP
                      "c3")              # RET
assert len(STOCK) == 0x42FA11 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def put(block, offset, value):
    """A dword at a negative window offset below the block's end."""
    out = bytearray(block)
    index = len(block) + offset
    out[index:index + 4] = dword(value)
    return bytes(out)


def to_signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def values_of(case):
    """The case values: the record, the control, the client's progress
    answer and the frame count the rig feeds."""
    (seed, shape) = case
    low = seed & 0xFFFF
    return {"record": 0 if shape == 0 else RECORD,
            "control": CONTROL,
            "progress": {0: 300 + (low & 0x7), 1: 1 + (low & 0x3F), 2: 300 + (low & 0x7),
                         3: MASK - (1 + (low & 0x3F)), 4: 0, 5: 100}[shape],
            "frames": 0x2AAAAAAB if shape == 5 else 1 + (low & 0x3F)}


def answers_of(seed):
    """The answers the hooked callees give: the clearer 0, the frame set 1,
    and a distinctive value from the formatter and the text set."""
    low = seed & 0xFFFF
    return {"clear": 0, "set_40": 1,
            "format": 0x5AA0000 + low, "set_text": 0x6BB0000 + low}


def incoming_of(case):
    """The registers the entry sees; the function reads only the globals."""
    (seed, _) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x4C000000 + low,
            "ebp": 0x2A2A0000 + low}


def clamped_of(values, mutation):
    """The signed clamp: the answer kept when it is at most 100, else 100."""
    raw = values["progress"]
    if mutation == "clamp_missing":
        return to_signed(raw)
    if mutation == "clamp_unsigned":
        return to_signed(100 if raw > 100 else raw)
    signed = to_signed(raw)
    return signed if signed <= 100 else 100


def quotient_of(values, mutation):
    """The percent of the frame count: the two multiply with IMUL, the 64-bit
    product divides by 2^37 through the magic, and the sign bit joins the
    high half — the signed quotient truncated toward zero. Returns the
    quotient and the shifted high half the `EDX` keeps on the null path."""
    clamped = clamped_of(values, mutation)
    frames = values["frames"]
    product = clamped * clamped if mutation == "frames_not_used" else clamped * frames
    n32 = to_signed(product & MASK)
    prod = n32 * MAGIC
    hi5 = prod >> (36 if mutation == "shift_wrong" else 37)
    high = hi5 & MASK
    if mutation == "sign_correction_missing":
        return high, high
    if mutation == "sign_correction_always":
        return (hi5 + 1) & MASK, high
    if mutation == "trunc_to_floor":
        return (n32 // 100) & MASK, high
    return (hi5 + (1 if hi5 < 0 else 0)) & MASK, high


def window_of(case, mutation):
    """The 0x80 bytes below the entry ESP: the saved `EBP` and `ESI`, the
    0x64-byte buffer (the hooked formatter writes nothing into it), then the
    transient words — the clamped value or the pushed 0, the format string
    or the text-set return address, the buffer address and the formatter
    return address."""
    (seed, shape) = case
    values = values_of(case)
    incoming = incoming_of(case)
    clamped = clamped_of(values, mutation)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "window_ebp_missing":
        below = put(below, -0x04, incoming["ebp"])
    if shape == 0:
        if mutation != "window_esi_missing":
            below = put(below, -0x6C, incoming["esi"])
        if mutation != "window_clamped_missing":
            below = put(below, -0x70, clamped & MASK)
    else:
        below = put(below, -0x70, TEXT_SET_RETURN)
        below = put(below, -0x6C, 0)      # the PUSH 0x0 lands on the saved ESI slot
    below = put(below, -0x74, FMT_STRING)
    if mutation != "window_buffer_word_missing":
        below = put(below, -0x78, ENTRY_ESP - 0x68)
    if mutation != "window_retaddr_missing":
        below = put(below, -0x7C, FORMATTER_RETURN)
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave: the calls, the registers and `ESP`."""
    (seed, shape) = case
    values = values_of(case)
    answers = answers_of(seed)
    incoming = incoming_of(case)
    registers = dict(incoming)
    null_record = (shape == 0)
    clamped = clamped_of(values, mutation)
    quotient, high = quotient_of(values, mutation)
    buffer_addr = ENTRY_ESP - 0x68
    calls = []
    if mutation != "clear_call_missing":
        calls.append(("clear", (0 if mutation == "clear_arg_not_record"
                                else values["record"],)))
    if mutation != "progress_call_missing":
        calls.append(("progress", ()))
    if mutation != "frame_count_call_missing":
        calls.append(("frame_count", (0 if mutation == "frame_count_arg_not_control"
                                      else values["control"],)))
    set_40 = (values["control"], quotient)
    if mutation == "set40_args_swapped":
        set_40 = (quotient, values["control"])
    if mutation == "set40_value_not_quotient":
        set_40 = (values["control"], clamped & MASK)
    if mutation != "set40_call_missing":
        calls.append(("set_40", set_40))
    fmt_value = (to_signed(values["progress"]) if mutation == "format_value_not_clamped"
                 else clamped) & MASK
    if mutation != "format_call_missing":
        calls.append(("format", (buffer_addr,
                                 0 if mutation == "format_fmt_not_string" else FMT_STRING,
                                 fmt_value)))
    if not null_record:
        if mutation != "set_text_call_missing":
            calls.append(("set_text", (values["record"], buffer_addr,
                                       1 if mutation == "set_text_arg_not_zero" else 0)))
    elif mutation == "set_text_on_null_record":
        calls.append(("set_text", (values["record"], buffer_addr, 0)))
    if null_record:
        registers["eax"] = 0 if mutation == "eax_not_answer_on_null" else answers["format"]
        registers["ecx"] = 0
        registers["edx"] = 0 if mutation == "edx_not_highest_on_null" else high
    else:
        registers["eax"] = 0 if mutation == "eax_not_answer_on_set" else answers["set_text"]
        registers["ecx"] = 0 if mutation == "ecx_not_record_on_set" else values["record"]
        registers["edx"] = 0 if mutation == "edx_not_buffer_on_set" else buffer_addr
    if mutation == "esi_clobbered_kept":
        registers["esi"] = clamped & MASK
    if mutation == "ebx_not_incoming":
        registers["ebx"] = 0
    esp = ENTRY_ESP if mutation == "esp_not_after_ret" else ESP_AFTER_RET
    return {"calls": tuple(calls), "ended": "return", "registers": registers,
            "esp": esp, "below": window_of(case, mutation)}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the five callees hooked and the client's +0x4c slot
    answered from a stub address in a fake client object."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.answers = {}
        slot = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[slot] = ("bnet_slot_4c", lambda current: self.on_progress())
        self.progress_slot = slot
        machine.hook(CLEAR, self.on_clear, 0)
        machine.hook(FRAME_COUNT, self.on_frame_count, 1)
        machine.hook(SET_40, self.on_set_40, 2)
        machine.hook(FORMATTER, self.on_format, 0)
        machine.hook(TEXT_SET, self.on_text_set, 1)

    def on_progress(self):
        """Answer the client's progress slot; the call takes no words."""
        self.calls.append(("progress", ()))
        return (self.answers["progress"], 0)

    def on_clear(self, current):
        self.calls.append(("clear", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return self.answers["clear"]

    def on_frame_count(self, current):
        self.calls.append(("frame_count", (current.arg(0),)))
        return self.answers["frame_count"]

    def on_set_40(self, current):
        self.calls.append(("set_40", (current.arg(0), current.arg(1))))
        return self.answers["set_40"]

    def on_format(self, current):
        self.calls.append(("format", (current.arg(0), current.arg(1),
                                      current.arg(2))))
        return self.answers["format"]

    def on_text_set(self, current):
        self.calls.append(("set_text", (current.mu.reg_read(UC_X86_REG_ECX),
                                        current.mu.reg_read(UC_X86_REG_EDX),
                                        current.arg(0))))
        return self.answers["set_text"]

    def run(self, case):
        """(the seed, the shape): the observables the entry leaves."""
        machine = self.machine
        mu = machine.mu
        (seed, _) = case
        values = values_of(case)
        mu.mem_write(RECORD_GLOBAL, dword(values["record"]))
        mu.mem_write(CONTROL_GLOBAL, dword(values["control"]))
        mu.mem_write(BNET_GLOBAL, dword(BNET_OBJ))
        mu.mem_write(BNET_OBJ + SLOT_4C, dword(self.progress_slot))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.answers = dict(answers_of(seed))
        self.answers["progress"] = values["progress"]
        self.answers["frame_count"] = values["frames"]
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, ecx=incoming["ecx"],
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {"calls": tuple(self.calls), "ended": "return",
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}

MUTATIONS = ("clamp_missing", "clamp_unsigned", "frames_not_used",
             "shift_wrong", "sign_correction_missing", "sign_correction_always",
             "trunc_to_floor", "clear_call_missing", "clear_arg_not_record",
             "progress_call_missing", "frame_count_call_missing",
             "frame_count_arg_not_control", "set40_call_missing",
             "set40_args_swapped", "set40_value_not_quotient",
             "format_call_missing", "format_fmt_not_string",
             "format_value_not_clamped", "set_text_call_missing",
             "set_text_on_null_record", "set_text_arg_not_zero",
             "eax_not_answer_on_null", "eax_not_answer_on_set",
             "ecx_not_record_on_set", "edx_not_buffer_on_set",
             "edx_not_highest_on_null", "esi_clobbered_kept",
             "ebx_not_incoming", "window_ebp_missing", "window_esi_missing",
             "window_clamped_missing", "window_buffer_word_missing",
             "window_retaddr_missing", "esp_not_after_ret")


def fixed_cases():
    """Six shapes: the null record, a mid-range answer, an answer above 100,
    a negative answer, a zero answer and the boundary 100 with a frame count
    that overflows the multiply, each twice under different seeds."""
    return [(821, 0), (822, 1), (823, 2), (824, 3), (825, 4), (826, 5),
            (827, 1), (828, 2), (829, 3), (830, 4), (831, 5), (832, 0)]


def random_case(rng):
    """The seed and one of the six shapes."""
    return (rng.getrandbits(24), rng.randrange(6))


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} shape={case[1]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    raise SystemExit(main())