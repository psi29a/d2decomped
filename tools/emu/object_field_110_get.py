# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006bc810 of game.exe 1.14d, the null-guarded read of the dword at
+0x110 of its one stack word, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python object_field_110_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc810

`FUN_006bc810` is 24 bytes. `DumpBytes 0x6bc810 0x6bc830 16` on 2026-12-10:

    55 8b ec 8b 45 08 85 c0 75 04 5d c2 04 00 8b 80 10 01 00 00 5d c2 04 00 ...

so the body is `PUSH EBP`, `MOV EBP,ESP`, the stack word loaded into `EAX`
(`[EBP+8]`), `TEST EAX,EAX`, `JNZ` past a `POP EBP` / `RET 0x4` pair, and for a
nonnull word `MOV EAX,[EAX+0x110]` before the same `POP EBP` / `RET 0x4`. Both
exits clean the one stack word, so the answer is 0 for a null word and the
dword at +0x110 otherwise, and there is no callee.

`XrefsTo 0x6bc810` on 2026-12-10 lists three `UNCONDITIONAL_CALL`s, at
0x449b3c in `FUN_00449b30`, at 0x44a00b in `FUN_00449fb0` and at 0x44a0c1 in
`FUN_0044a070`. The first pushes `DAT_00798fb4`, which chatdlg.md line 179
calls the realm connection, tests the answer for null and then passes it as
`this` to `FUN_0040dee0`; the gap map puts this function in the `SRC` module
like `FUN_006bc680` (`guarded_flag_set`), which also takes one stack word and
returns through `RET 0x4`.

The oracle runs the original code, so what this claims is the whole function:
the answer for a null word and for a live one, the seven registers at the
return, the `ESP` the `RET 0x4` leaves, the stack windows under and above the
entry `ESP` and that the 0x120 bytes of the object come out as they went in.
`--mutation-check` plants one defect at a time in the model: the answer
(`field_not_read`, `null_answer_is_one`, `null_answer_is_object`,
`field_offset_below`, `field_offset_above`, `eax_is_zero`, `eax_is_argument`),
registers it would clobber (`esi_clobbered`, `edi_clobbered`, `ebx_clobbered`,
`ecx_clobbered`, `edx_clobbered`, `ebp_not_restored`), memory it would write
(`object_written`), the stack (`below_written`, `above_written`,
`ebp_word_missing`) and an `ESP` off by four or by none.

`d2d` has no counterpart of this read (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006BC810
NAME = "object_field_110_get"
FIELD = 0x110                          # the member the nonnull path reads
OBJECT = emu.HEAP + 0x4000             # the stack word when it is not null
STOCK = ((FUNC, "558bec8b450885c075045dc204008b80100100005dc20400", "body"),
         (FUNC + 24, "cc" * 8, "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
OBJECT_WINDOW = 0x120
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8               # one stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 8         # the RET 0x4 pops it
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(index):
    """The registers the call is entered with, one distinct value per register
    so a dropped one shows."""
    low = index & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x20000000 + low, "edx": 0x60000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def field_of(seed):
    """The dword the pattern leaves at +0x110 of the object."""
    return int.from_bytes(pattern(OBJECT_WINDOW, seed)[FIELD:FIELD + 4], "little")


def fixed_cases():
    """(seed, index, null): five entry states, the low bit of the index picking
    the null word and the live one."""
    return ((0, 0, True), (1, 1, False), (2, 2, True), (3, 3, False),
            (4, 0x1234, False))


def random_case(rng):
    """A seed, an index of its own and a null flag taken from that index."""
    index = rng.getrandbits(16)
    return (index, index, bool(index & 1))


def model(case, mutation):
    """What the call should do, from the disassembly and the case inputs only:
    answer 0 for a null word, the member at +0x110 otherwise."""
    (seed, index, null) = case
    incoming = incoming_of(index)
    answer = 0 if null else field_of(seed)
    if mutation == "field_not_read":
        answer = 0
    if mutation == "null_answer_is_one":
        answer = 1
    if mutation == "null_answer_is_object":
        answer = 0 if not null else OBJECT
    if mutation == "field_offset_below":
        answer = 0 if null else int.from_bytes(
            pattern(OBJECT_WINDOW, seed)[FIELD - 4:FIELD], "little")
    if mutation == "field_offset_above":
        answer = 0 if null else int.from_bytes(
            pattern(OBJECT_WINDOW, seed)[FIELD + 4:FIELD + 8], "little")
    registers = dict(incoming)
    registers["eax"] = answer
    if mutation == "eax_is_zero":
        registers["eax"] = 0
    if mutation == "eax_is_argument":
        registers["eax"] = 0 if null else OBJECT
    for name, mutation_name in (("esi", "esi_clobbered"), ("edi", "edi_clobbered"),
                                ("ebx", "ebx_clobbered"), ("ecx", "ecx_clobbered"),
                                ("edx", "edx_clobbered")):
        if mutation == mutation_name:
            registers[name] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    below = pattern(STACK_WINDOW - 4, seed) + dword(incoming["ebp"])
    if mutation == "ebp_word_missing":
        below = pattern(STACK_WINDOW, seed)
    below = bytes(below)
    word = 0 if null else OBJECT
    above = dword(emu.RET_MAGIC) + dword(word) + pattern(STACK_WINDOW, seed)[8:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    object_memory = pattern(OBJECT_WINDOW, seed)
    if mutation == "object_written":
        object_memory = object_memory[:FIELD] + dword(0) + object_memory[FIELD + 4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    if mutation == "esp_off_by_zero":
        esp = ENTRY_ESP
    return {"answer": answer, "esp": esp, "object": bytes(object_memory),
            "below": below, "above": above, **registers}


OBSERVABLES = ("answer", "esp", "object", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("field_not_read", "null_answer_is_one", "null_answer_is_object",
             "field_offset_below", "field_offset_above", "eax_is_zero",
             "eax_is_argument", "esi_clobbered", "edi_clobbered",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "ebp_not_restored", "object_written", "ebp_word_missing",
             "below_written", "above_written", "esp_off_by_four",
             "esp_off_by_zero")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "object"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the original code; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")

    def run(self, case):
        """(seed, index, null): run the call and read back what it left."""
        (seed, index, null) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(index)
        mu.mem_write(OBJECT, pattern(OBJECT_WINDOW, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, 0 if null else OBJECT, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"answer": mu.reg_read(UC_X86_REG_EAX),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "object": bytes(mu.mem_read(OBJECT, OBJECT_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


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
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())