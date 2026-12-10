# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x66aa20 COF table slot store of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python cof_table_slot_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0066aa20

`FUN_0066aa20` (94 bytes, 0x66aa20..0x66aa7d) is fastcall on a unit in the first
stack word with a second stack word and ends on `RET 0x8`.

    0066aa20  PUSH EBP
    0066aa21  MOV EBP,ESP
    0066aa23  SUB ESP,0x10
    0066aa26  MOV EAX,dword ptr [0x00749de0]   ; the stack cookie
    0066aa2b  XOR EAX,EBP
    0066aa2d  MOV dword ptr [EBP - 0x4],EAX
    0066aa30  MOV EAX,dword ptr [EBP + 0x8]    ; the unit
    0066aa33  PUSH EBX
    0066aa34  XOR ECX,ECX
    0066aa36  PUSH -0x1                        ; mode
    0066aa38  MOV dword ptr [EBP - 0xc],ECX    ; the out slot
    0066aa3b  MOV dword ptr [EBP - 0x8],ECX
    0066aa3e  MOV ECX,dword ptr [EAX + 0x60]   ; inv
    0066aa41  PUSH ECX
    0066aa42  PUSH 0x1                         ; special
    0066aa44  PUSH 0x0                         ; full
    0066aa46  LEA EDX,[EBP - 0x10]             ; &wclass
    0066aa49  PUSH EDX
    0066aa4a  LEA ECX,[EBP - 0xc]              ; &out
    0066aa4d  PUSH ECX
    0066aa4e  PUSH EAX                         ; the unit
    0066aa4f  MOV dword ptr [EBP - 0x10],0x0
    0066aa56  CALL 0x0064fa00                  ; ret 0x1c, seven words
    0066aa5b  LEA EBX,[EBP - 0xc]
    0066aa5e  CALL 0x0066a8f0
    0066aa63  TEST EAX,EAX
    0066aa65  POP EBX
    0066aa66  JZ 0x0066aa6e
    0066aa68  MOV EDX,dword ptr [EBP + 0xc]    ; the second stack word
    0066aa6b  MOV dword ptr [EAX + 0xc],EDX
    0066aa6e  MOV ECX,dword ptr [EBP - 0x4]
    0066aa71  XOR ECX,EBP
    0066aa73  CALL 0x00681a48                  ; __security_check_cookie
    0066aa78  MOV ESP,EBP
    0066aa7a  POP EBP
    0066aa7b  RET 0x8

`FUN_0064fa00(unit, out, &wclass, full, special, inv, mode)` is `ret 0x1c`
(compcode.md:117), which is what the seven pushed words and the missing `ADD
ESP` before the next call add up to; here it runs with full 0, special 1, `inv`
from `unit + 0x60` and mode -1. `FUN_0066a8f0` is the AnimTbls lookup
(datatbls.md:257 lists it beside `FUN_0066a9b0` and `FUN_0066aa80`) and takes
the address of the out slot in `EBX`. `FUN_00681a48` is
`__security_check_cookie` (crt.md, source-error-detail.md:33). `XrefsTo
0x66aa20` on 2026-12-10 lists no reference.

The emu stub writes `EAX` and leaves the other registers alone, so at the
return `EAX` is the cookie check's answer, `ECX` the cookie itself (the two
`XOR`s cancel), `EDX` the second stack word when the lookup answered a table and
the address of the wclass slot otherwise, `EBX` comes back from its `POP` and
`ESP` is the entry ESP + 0xc over the `RET 0x8`. The observables are the ordered
calls, the seven registers, `ESP`, the 0x10 frame bytes, the 0x24 bytes below
the entry `ESP` and the dword at `table + 0xc`. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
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

FUNC = 0x66AA20
NAME = "cof_table_slot_store"
COOKIE = 0x749DE0                            # the stack cookie global
COF = 0x64FA00                               # ret 0x1c, seven stack words
ANIM = 0x66A8F0                              # the AnimTbls lookup
CHECK = 0x681A48                             # __security_check_cookie
COF_RETURN = 0x66AA5B                        # the address the COF CALL left
ANIM_RETURN = 0x66AA63                       # the address the lookup CALL left
CHECK_RETURN = 0x66AA78                      # the address the check CALL left
UNIT = emu.HEAP + 0x10000                    # the unit the first stack word holds
TABLE = emu.HEAP + 0x20000                   # the table the lookup answers
SLOT = TABLE + 0xC                           # the dword the store writes
UNIT_SIZE = 0x80
STACK_WINDOW = 0x24                          # the seven words and the return addresses
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12                     # the return word and the two stack words
FRAME_EBP = ENTRY_ESP - 4                    # PUSH EBP; MOV EBP,ESP
OUT_ADDR = FRAME_EBP - 0xC                   # LEA ECX,[EBP-0xc], the out slot
WCLASS_ADDR = FRAME_EBP - 0x10               # LEA EDX,[EBP-0x10], the wclass slot
FRAME_SIZE = 0x10
ESP_AFTER_RET = ENTRY_ESP + 0xC              # the RET 0x8 over the return word
BELOW_BASE = ENTRY_ESP - 0x38                # the deepest word the COF CALL wrote
CALL_LIMIT = 40000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
COF_RETURN_WORD = 0x00                       # ENTRY_ESP - 0x38, in the window
COF_UNIT_WORD = 0x04                         # ENTRY_ESP - 0x34, in the window
COF_OUT_WORD = 0x08                          # ENTRY_ESP - 0x30, in the window
COF_WCLASS_WORD = 0x0C                       # ENTRY_ESP - 0x2c, in the window
COF_FULL_WORD = 0x10                         # ENTRY_ESP - 0x28, in the window
COF_SPECIAL_WORD = 0x14                      # ENTRY_ESP - 0x24, in the window
COF_INV_WORD = 0x18                          # ENTRY_ESP - 0x20, in the window
ANIM_RETURN_WORD = 0x1C                      # ENTRY_ESP - 0x1c, over the mode word
CHECK_RETURN_WORD = 0x20                     # ENTRY_ESP - 0x18, over the saved EBX
FRAME_WCLASS = 0x00                          # [EBP-0x10], in the frame
FRAME_OUT = 0x04                             # [EBP-0xc], in the frame
FRAME_UNUSED = 0x08                          # [EBP-0x8], in the frame
FRAME_COOKIE = 0x0C                          # [EBP-0x4], in the frame
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"              # PUSH EBP, MOV EBP,ESP
                      "83ec10"              # SUB ESP,0x10
                      "a1e09d7400"          # MOV EAX,[0x749de0]
                      "33c5"                # XOR EAX,EBP
                      "8945fc"              # MOV [EBP-0x4],EAX
                      "8b4508"              # MOV EAX,[EBP+0x8]
                      "53"                  # PUSH EBX
                      "33c9"                # XOR ECX,ECX
                      "6aff"                # PUSH -0x1
                      "894df4"              # MOV [EBP-0xc],ECX
                      "894df8"              # MOV [EBP-0x8],ECX
                      "8b4860"              # MOV ECX,[EAX+0x60]
                      "51"                  # PUSH ECX
                      "6a01"                # PUSH 0x1
                      "6a00"                # PUSH 0x0
                      "8d55f0"              # LEA EDX,[EBP-0x10]
                      "52"                  # PUSH EDX
                      "8d4df4"              # LEA ECX,[EBP-0xc]
                      "51"                  # PUSH ECX
                      "50"                  # PUSH EAX
                      "c745f000000000"      # MOV dword ptr [EBP-0x10],0x0
                      "e8a54ffeff"          # CALL 0x64fa00
                      "8d5df4"              # LEA EBX,[EBP-0xc]
                      "e88dfeffff"          # CALL 0x66a8f0
                      "85c0"                # TEST EAX,EAX
                      "5b"                  # POP EBX
                      "7406"                # JZ 0x66aa6e
                      "8b550c"              # MOV EDX,[EBP+0xc]
                      "89500c"              # MOV [EAX+0xc],EDX
                      "8b4dfc"              # MOV ECX,[EBP-0x4]
                      "33cd"                # XOR ECX,EBP
                      "e8d06f0100"          # CALL 0x681a48
                      "8be5"                # MOV ESP,EBP
                      "5d"                  # POP EBP
                      "c20800")             # RET 0x8
assert len(STOCK) == 0x66AA7E - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees: the unit in the first stack word, the
    second stack word on top of it."""
    seed = case[0]
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def arguments_of(case):
    """The two stack words and the word the COF name reads out of the unit."""
    (seed, _, inv, second) = case
    return {"unit": UNIT, "second": second, "inv": inv}


def answers_of(case):
    """What the COF name writes into its two slots, what the lookup answers
    and what the cookie check answers."""
    seed = case[0]
    return {"out": 0x5A5A0000 + (seed & 0xFFFF),
            "wclass": 0x3C3C0000 + (seed & 0xFFFF),
            "anim": TABLE if (seed & 1) else 0, "check": 0}


def table_seed(case):
    """What the run finds in the table block before the store."""
    return pattern(0x20, case[0])


def initial_cookie(case):
    """The value the run reads out of the cookie global."""
    return 0x77000000 + (case[0] & 0xFFFFF)


def cookie_of(case, mutation):
    """The word the frame keeps at [EBP-0x4]."""
    value = initial_cookie(case) ^ FRAME_EBP
    if mutation == "cookie_is_not_the_global_xor_frame":
        value = initial_cookie(case)
    return value


def below_of(case, mutation):
    """The 0x24 bytes below the entry ESP: the seven words the COF name took
    and the return addresses the three CALLs left."""
    (seed, _, inv, second) = case
    arguments = arguments_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))

    def put(offset, value):
        below[offset:offset + 4] = dword(value)

    if mutation != "cof_return_missing":
        put(COF_RETURN_WORD, COF_RETURN)
    if mutation != "unit_is_not_the_first_argument":
        put(COF_UNIT_WORD, arguments["unit"])
    if mutation != "out_pointer_is_not_the_slot":
        put(COF_OUT_WORD, OUT_ADDR)
    if mutation != "wclass_pointer_is_not_the_slot":
        put(COF_WCLASS_WORD, WCLASS_ADDR)
    if mutation != "full_is_not_zero":
        put(COF_FULL_WORD, 0)
    if mutation != "special_is_not_one":
        put(COF_SPECIAL_WORD, 1)
    if mutation != "inv_is_not_the_unit_word":
        put(COF_INV_WORD, inv)
    if mutation != "anim_return_missing":
        put(ANIM_RETURN_WORD, ANIM_RETURN)
    if mutation != "check_return_missing":
        put(CHECK_RETURN_WORD, CHECK_RETURN)
    return bytes(below)


def frame_of(case, mutation):
    """The 0x10 frame bytes: the two slots the COF name fills, the unused word
    and the cookie."""
    (seed, _, _, _) = case
    answers = answers_of(case)
    out = bytearray(pattern(FRAME_SIZE, seed))
    if mutation != "wclass_word_missing":
        out[FRAME_WCLASS:FRAME_WCLASS + 4] = dword(answers["wclass"])
    if mutation != "out_word_missing":
        out[FRAME_OUT:FRAME_OUT + 4] = dword(answers["out"])
    if mutation != "unused_word_is_not_zero":
        out[FRAME_UNUSED:FRAME_UNUSED + 4] = dword(0)
    if mutation != "cookie_word_missing":
        out[FRAME_COOKIE:FRAME_COOKIE + 4] = dword(cookie_of(case, mutation))
    return bytes(out)


def slot_of(case, mutation):
    """The dword at the table's +0xc, which only a table the lookup answered
    takes the second stack word."""
    (_, _, _, second) = case
    if not answers_of(case)["anim"]:
        if mutation == "slot_is_written_when_the_table_is_absent":
            return dword(second)
        return table_seed(case)[0xC:0x10]
    if mutation == "slot_takes_the_first_argument":
        return dword(UNIT)
    if mutation == "slot_offset_is_not_0xc":
        return pattern(4, case[0])
    return dword(second)


def model(case, mutation=None):
    """What the entry should leave."""
    (_, _, _, _) = case
    incoming = incoming_of(case)
    answers = answers_of(case)
    arguments = arguments_of(case)
    registers = dict(incoming)
    registers["eax"] = answers["check"]          # the cookie check stub's answer
    registers["ecx"] = initial_cookie(case)      # the two XORs cancel
    if answers["anim"]:
        registers["edx"] = arguments["second"]   # MOV EDX,[EBP+0xc]
    else:
        registers["edx"] = WCLASS_ADDR           # LEA EDX,[EBP-0x10] stands
    if mutation == "edx_is_not_the_second_argument":
        registers["edx"] = WCLASS_ADDR
    if mutation == "edx_is_not_the_wclass_pointer":
        registers["edx"] = arguments["second"]
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_clobbered":
        registers["ebp"] = 0
    if mutation == "ecx_is_not_the_cookie":
        registers["ecx"] = FRAME_EBP
    if mutation == "eax_is_not_the_check_answer":
        registers["eax"] = 0x5A5A0000
    esp = ENTRY_ESP + 0xC if mutation != "esp_is_not_after_ret" else ENTRY_ESP
    return {"calls": calls_of(case, mutation), "registers": registers, "esp": esp,
            "frame": frame_of(case, mutation), "below": below_of(case, mutation),
            "slot": slot_of(case, mutation)}


def calls_of(case, mutation):
    """The COF name and then the lookup."""
    (_, _, inv, second) = case
    arguments = arguments_of(case)
    answers = answers_of(case)
    calls = []
    if mutation != "cof_call_missing":
        words = [arguments["unit"], OUT_ADDR, WCLASS_ADDR, 0, 1, inv, 0xFFFFFFFF]
        if mutation == "full_is_not_zero":
            words[3] = 1
        if mutation == "special_is_not_one":
            words[4] = 0
        if mutation == "mode_is_not_minus_one":
            words[6] = 0
        if mutation == "inv_is_not_the_unit_word":
            words[5] = 0
        if mutation == "out_pointer_is_not_the_slot":
            words[1] = WCLASS_ADDR
        if mutation == "wclass_pointer_is_not_the_slot":
            words[2] = OUT_ADDR
        if mutation == "unit_is_not_the_first_argument":
            words[0] = 0
        calls.append(("cof", tuple(words)))
    if mutation != "anim_call_missing":
        calls.append(("anim", (OUT_ADDR if mutation != "ebx_is_not_the_out_slot"
                               else WCLASS_ADDR,)))
    if mutation != "check_word_is_not_the_cookie":
        calls.append(("check", (initial_cookie(case),)))
    else:
        calls.append(("check", (FRAME_EBP,)))
    return tuple(calls)


MUTATIONS = ("cof_call_missing", "anim_call_missing", "ebx_is_not_the_out_slot",
             "unit_is_not_the_first_argument", "out_pointer_is_not_the_slot",
             "wclass_pointer_is_not_the_slot", "full_is_not_zero",
             "special_is_not_one", "mode_is_not_minus_one",
             "inv_is_not_the_unit_word", "cof_return_missing",
             "anim_return_missing", "check_return_missing",
             "cookie_is_not_the_global_xor_frame", "cookie_word_missing",
             "out_word_missing", "wclass_word_missing",
             "unused_word_is_not_zero", "slot_is_written_when_the_table_is_absent",
             "slot_takes_the_first_argument", "slot_offset_is_not_0xc",
             "eax_is_not_the_check_answer", "ecx_is_not_the_cookie",
             "edx_is_not_the_second_argument", "edx_is_not_the_wclass_pointer",
             "ebx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "esp_is_not_after_ret",
             "check_word_is_not_the_cookie")


def fixed_cases():
    """Four shapes: the lookup answers a table or not, and two seeds that
    differ only in the word the unit holds at +0x60."""
    return [(11, UNIT, 0x1234, 0x9ABC),
            (10, UNIT, 0x4321, 0x5678),
            (12, UNIT, 0, 0),
            (13, UNIT, 0xFFFF, 1)]


def random_case(rng):
    """The seed, an unused word, the inv word and the second stack word."""
    return (rng.getrandbits(24), UNIT, rng.choice((0, 1, 0xFFFF, 0x1234)),
            rng.choice((0, 1, 0x5678, 0x9ABC)))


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
    """One emulator with the COF name, the lookup and the cookie check hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.answers = {}
        self.case = None
        machine.hook(COF, self.on_cof, 7)
        machine.hook(ANIM, self.on_anim, 0)
        machine.hook(CHECK, self.on_check, 0)

    def on_cof(self, current):
        """The COF name: seven stack words, and it fills the two slots."""
        self.calls.append(("cof", tuple(current.arg(index) for index in range(7))))
        answers = self.answers
        current.mu.mem_write(current.arg(1), dword(answers["out"]))
        current.mu.mem_write(current.arg(2), dword(answers["wclass"]))
        return 0

    def on_anim(self, current):
        """The AnimTbls lookup: the address of the out slot in EBX."""
        self.calls.append(("anim", (current.mu.reg_read(UC_X86_REG_EBX),)))
        return self.answers["anim"]

    def on_check(self, current):
        """__security_check_cookie: the word in ECX."""
        self.calls.append(("check", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return self.answers["check"]

    def run(self, case):
        """(the seed, the unit, the unused word, the second stack word)."""
        machine = self.machine
        mu = machine.mu
        self.calls = []
        self.answers = answers_of(case)
        self.case = case
        mu.mem_write(UNIT, pattern(UNIT_SIZE, case[0]))
        mu.mem_write(UNIT + 0x60, dword(arguments_of(case)["inv"]))
        mu.mem_write(TABLE, pattern(0x20, case[0]))
        mu.mem_write(COOKIE, dword(initial_cookie(case)))
        mu.mem_write(BELOW_BASE, pattern(STACK_WINDOW, case[0]))
        mu.mem_write(FRAME_EBP - 0x10, pattern(FRAME_SIZE, case[0]))
        incoming = incoming_of(case)
        machine.call(FUNC, UNIT, arguments_of(case)["second"], limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {"calls": tuple(self.calls), "registers":
                dict((name, mu.reg_read(REGISTER[name])) for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "frame": bytes(mu.mem_read(FRAME_EBP - 0x10, FRAME_SIZE)),
                "below": bytes(mu.mem_read(BELOW_BASE, STACK_WINDOW)),
                "slot": bytes(mu.mem_read(SLOT, 4))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:06x} "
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