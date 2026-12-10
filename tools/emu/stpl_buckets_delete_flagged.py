# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60ffd0 flagged delete of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_buckets_delete_flagged.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060ffd0

`FUN_0060ffd0` (43 bytes, 0x60ffd0..0x60fffb) takes a pointer in `ECX` and a
flags word in its one stack word. It runs `FUN_0060f610` on the pointer, then,
when bit 0 of the flags word is set and the pointer is not null, calls
`FUN_00412650` with the pointer, the string at `0x6cc824` (which reads `delete`),
`-1` and `0`. The pointer goes back in `EAX`. The teardown at `FUN_0060f610` is
the bucket-array destructor names.tsv names `stpl_bucket_array_free` for
`TSExplicitList<StringEntry>`, and `FUN_00412650` is the free the
`delete_flagged` rows of names.tsv already name; both are hooked, so what this
claims is the flag test, the four words the delete is handed and the frame the
entry leaves. The body is the same 43 bytes as `FUN_00610050`
(`stpl_delete_flagged`), `FUN_0060f160` (`stpl_node_delete_flagged`) and
`FUN_00610780` (`stpl_records_delete_flagged`) apart from the first `CALL`
target and the displacement that goes with it.

    0060ffd4  MOV ESI,ECX
    0060ffd6  CALL 0x0060f610
    0060ffdb  TEST byte ptr [EBP + 0x8],0x1    ; bit 0 of the stack word
    0060ffdf  JZ 0x0060fff4
    0060ffe1  TEST ESI,ESI
    0060ffe3  JZ 0x0060fff4                    ; a null pointer is left alone
    0060ffe5  PUSH 0x0
    0060ffe7  PUSH -0x1
    0060ffe9  PUSH 0x6cc824                    ; "delete"
    0060ffee  PUSH ESI
    0060ffef  CALL 0x00412650
    0060fff4  MOV EAX,ESI
    0060fff8  RET 0x4

`XrefsTo 0x60ffd0` on 2026-12-10 lists no reference at all, call or data, so
nothing in the loaded image names this entry. The fixed cases walk six shapes,
among them a null pointer with the flag set and a real pointer with the flag
clear; the random cases draw a flags word and a pointer shape at random.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only.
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

FUNC = 0x60FFD0
NAME = "stpl_buckets_delete_flagged"
CLEAR = 0x60F610                          # stpl_bucket_array_free, TSExplicitList<StringEntry>
DELETE = 0x412650                         # the free the delete_flagged rows name
TAG = 0x6CC824                            # the string "delete"
COUNT = 0xFFFFFFFF                        # the -1 the delete is handed
LAST = 0                                  # the last word the delete is handed
CLEAR_ANSWER = 0x5A5A5A5A
DELETE_ANSWER = 0xA5A5A5A5
OBJECT = 0x28                             # the bytes around the pointer
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "56"                # PUSH ESI
                      "8bf1"              # MOV ESI,ECX
                      "e835f6ffff")       # CALL FUN_0060f610
TAIL_AT = FUNC + 0x24
TAIL = bytes.fromhex("8bc65e5dc20400")    # MOV EAX,ESI, POP ESI, POP EBP, RET 0x4
MASK = 0xFFFFFFFF
EDGE = 0x10                               # the bytes read on either side of the object
WINDOW = 0x24                             # the frame the entry builds
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # the return word and the one stack argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees: the pointer in ECX."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x20000000 + seed, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def fixed_cases():
    """Six shapes: the flag set and clear, a null pointer, and the flag words
    whose bit 0 reads 0 however the rest is set."""
    flags = (1, 0, 1, 2, 0xFFFFFFFE, 0x80000001)
    pointers = (1, 1, 1, 0, 1, 0)
    return [(flags[number], pointers[number] * 0x20000000, 0x1234 + number,
             incoming_of(number + 1), number + 1)
            for number in range(len(flags))]


def random_case(rng):
    """A random flags word and a pointer that is sometimes null."""
    flags = rng.getrandbits(32)
    pointer = 0 if rng.randrange(4) == 0 else 0x20000000 + rng.getrandbits(8)
    seed = rng.getrandbits(8)
    return (flags, pointer, 0, incoming_of(seed), seed)


def resolve(rig, raw):
    """Attach the object block the pointer lands in."""
    (flags, pointer, _, incoming, seed) = raw
    registers = dict(incoming)
    registers["ecx"] = pointer
    return (flags, pointer, rig.object, registers, seed)


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case inputs only:
    the calls it makes, the pointer it returns and the frame it leaves."""
    (flags, pointer, object, incoming, seed) = case
    bit = 2 if mutation == "flag_test_is_bit_1" else 1
    flag = bool(flags & bit)
    if mutation == "flag_test_always":
        flag = True
    elif mutation == "flag_test_never":
        flag = False
    runs = flag and (pointer != 0 or mutation == "null_check_missing")
    if mutation == "delete_call_not_made":
        runs = False

    calls = []
    if mutation != "clear_call_not_made":
        calls.append(("clear", pointer, None))
    if runs:
        calls.append(("delete", pointer, pointer,
                      0 if mutation == "delete_tag_is_zero" else TAG,
                      0xFFFFFFFE if mutation == "delete_count_is_minus_2" else COUNT,
                      1 if mutation == "delete_last_arg_is_1" else LAST))

    kept = dict(incoming)
    kept["eax"] = 0 if mutation == "eax_is_zero" else pointer
    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0

    below = bytearray(pattern(WINDOW, seed))
    below[0x20:0x24] = dword(incoming["ebp"])        # the PUSH EBP
    below[0x1C:0x20] = dword(incoming["esi"])        # the PUSH ESI of the entry, before MOV ESI,ECX
    if runs:
        below[0x18:0x1C] = dword(LAST)                    # the PUSH 0x0
        below[0x14:0x18] = dword(COUNT)                   # the PUSH -0x1
        below[0x10:0x14] = dword(TAG)                     # the PUSH of the string
        below[0x0C:0x10] = dword(pointer)                 # the PUSH ESI of the delete
        below[0x08:0x0C] = dword(FUNC + 0x24)            # the return word the delete CALL left
    else:
        below[0x18:0x1C] = dword(FUNC + 0x0B)            # the return word the clear CALL left
    if mutation == "below_caller_written":
        below[0x00:0x04] = dword(MASK)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)                # the return word the CALL left
    above[4:8] = dword(flags)                        # the stack word the caller left
    if mutation == "above_caller_written":
        above[8:12] = dword(0)

    esp = ENTRY_ESP + 8                              # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    whole = {"object": pattern(OBJECT + 2 * EDGE, seed)[EDGE:EDGE + OBJECT],
             "below": bytes(below),
             "above": bytes(above), "calls": calls, "esp": esp}
    whole.update(kept)
    return whole


OBSERVABLES = ("object", "below", "above", "calls", "esp") + REGISTERS

MUTATIONS = ("flag_test_is_bit_1", "flag_test_always", "flag_test_never",
             "null_check_missing", "clear_call_not_made", "delete_call_not_made",
             "delete_tag_is_zero", "delete_count_is_minus_2",
             "delete_last_arg_is_1", "eax_is_zero", "below_caller_written",
             "above_caller_written", "ebx_not_kept", "esi_not_kept",
             "edi_not_kept", "ebp_not_kept", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("object", "below", "above"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the two callees hooked; each case re-rolls the object
    block and the sentinels around the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not end with the bytes the oracle rebuilds")
        self.seen = []
        machine.hook(CLEAR, self.clear_call, 0)
        machine.hook(DELETE, self.delete_call, 4)
        self.object = machine.alloc(OBJECT + 2 * EDGE) + EDGE

    def clear_call(self, machine):
        """Take the pointer the entry hands to the clear."""
        ecx = machine.mu.reg_read(x86_const.UC_X86_REG_ECX)
        self.seen.append(("clear", ecx, None))
        return CLEAR_ANSWER

    def delete_call(self, machine):
        """Take the four words the entry hands to the delete."""
        ecx = machine.mu.reg_read(x86_const.UC_X86_REG_ECX)
        self.seen.append(("delete", ecx, machine.arg(0), machine.arg(1),
                          machine.arg(2), machine.arg(3)))
        return DELETE_ANSWER

    def run(self, case):
        """(flags, pointer, ...): write the object, call the entry and read back
        what it did."""
        (flags, pointer, object, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = []
        mu.mem_write(object - EDGE, pattern(OBJECT + 2 * EDGE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.call(FUNC, flags, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"object": bytes(mu.mem_read(object, OBJECT)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "calls": list(self.seen),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = [resolve(rig, raw) for raw in fixed_cases()]
    cases.extend(resolve(rig, random_case(rng))
                 for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} flags=0x{case[0]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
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


if __name__ == "__main__":
    main()