# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_006611d0 (deref_second_dword) of game.exe 1.14d against a model
transcribed from its disassembly and the seven call sites.

Run: cd tools/emu && .venv/bin/python deref_second_dword.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 006611d0

`FUN_006611d0` is thirteen bytes at 0x6611d0..0x6611dc (`Disasm 0x6611d0 0x6611dd`,
2026-12-22), `55 8b ec 8b 45 08 8b 40 04 5d c2 04 00`:

    006611d0  push ebp                   ; the caller's frame pointer goes down ...
    006611d1  mov ebp,esp                ; ... and becomes the frame base for one word
    006611d3  mov eax,[ebp+8]            ; the stack argument is a record pointer
    006611d6  mov eax,[eax+4]            ; answer with its second dword
    006611d9  pop ebp                    ; the caller's frame pointer comes back untouched
    006611da  ret 4                      ; and the argument word is cleaned with it

Seven sites call it (XrefsTo, 2026-12-22): ai_speech_trigger pushes the value it gets as an
event argument, FUN_00580b70 compares it against a record's +0xa8 word before taking an item
down, and the others gate on it the same way — callers read it as an overhead node's expiry or
link word and compare, never as a pointer they dereference further. So this oracle hands the
getter a no-zero-byte record with a chosen second dword, one value in each register, and checks
the answer, every handed-back register, the untouched record and the cleaned stack."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x6611D0                           # push ebp; mov ebp,esp; mov eax,[ebp+8]; ... ret 4
NAME = "deref_second_dword"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("558bec8b45088b40045dc20400")   # the thirteen bytes above
FIELD = 4                              # the dword inside the record that becomes the answer

RECORD_DWORDS = 8                      # a fake overhead node; +4 must sit inside it
PREFIX_BYTES = 16                      # pattern words below the record, so a -4 read stays mapped

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8          # the return word plus one stack argument word
ESP_AFTER_RET = ENTRY_ESP + 8    # RET 4 pops the return word and cleans the argument

PRESERVED = ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")   # what it must hand back


def pattern(seed, length):
    """A block with no zero byte in it, so a stored zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(length))


class Rig:
    """One emulator reused across cases: the record and every incoming register are rewritten per
    case from the same inputs the model gets."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.base = machine.alloc(PREFIX_BYTES + 4 * RECORD_DWORDS)

    def run(self, preset, second_word, record_at, prefix, data):
        """Hand the getter a record pointer, one value in each register and nothing else on the
        stack, then read back what it left."""
        machine = self.machine
        image = bytearray(prefix + data[:FIELD] + second_word.to_bytes(4, "little")
                          + data[FIELD + 4:])
        machine.mu.mem_write(self.base, bytes(image))
        regs = {"EAX": preset["eax"], "EBX": preset["ebx"], "EDX": preset["edx"],
                "ESI": preset["esi"], "EDI": preset["edi"], "EBP": preset["ebp"]}
        result = machine.call(FUNC, record_at, ecx=preset["ecx"], regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "eax": result & 0xFFFFFFFF,
            "registers": [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in PRESERVED],
            "frame": bytes(machine.read(ENTRY_ESP, 8)),
            "record": bytes(machine.read(self.base, len(image))),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_presets():
    """Three caller-shaped presets: the sites pass a node pointer taken from +0xa4 fields, so one
    case keeps a nonzero EBP and another an ECX of its own (the getter must not touch it)."""
    return [
        {"eax": 0x2A, "ebx": 0, "ecx": 0x1234, "edx": 0, "esi": 0, "edi": 0, "ebp": 0},
        {"eax": 0xFFFFFFFF, "ebx": 0xDEADBEEF, "ecx": 0x0BADC0DE, "edx": 0x9ABCDEF0,
         "esi": 0x006611D0, "edi": 0xFEE1DEAD, "ebp": 0},
        # an EBP the getter must hand back untouched, with a high-half second word on purpose
        {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF},
    ]


def random_presets(rng):
    return [{"eax": rng.getrandbits(32),
             "ebx": rng.choice((0, 1)) if rng.randrange(3) == 0 else rng.getrandbits(32),
             "ecx": rng.getrandbits(32), "edx": rng.getrandbits(32), "esi": rng.getrandbits(32),
             "edi": rng.getrandbits(32), "ebp": rng.choice([0x7FFE1234, rng.getrandbits(32)])}
            for _ in range(6)]


def second_word_for(preset, index):
    """The chosen second dword: one fixed preset splits its halves on purpose."""
    if index == 2:
        return 0x1234_5678 ^ 0xA5A5_A5A5      # high and low halves differ in every bit group
    return (0xC0FF_E000 + index * 0x9E37) & 0xFFFFFFFF


def model(preset, second_word, prefix, data, record_at, mutation=None):
    """What the getter should do from its thirteen bytes and the case inputs only: the answer is
    the record's second dword, every other register rides through and RET 4 cleans the word."""
    value = second_word
    if mutation == "value_zeroed":
        value = 0
    elif mutation == "result_is_the_record_pointer":     # as if it answered with the pointer itself
        value = record_at & 0xFFFFFFFF

    eax = value & 0xFFFFFFFF
    if mutation == "offset_up":                          # as if it read one dword higher
        eax = int.from_bytes(data[FIELD + 4:FIELD + 8], "little")
    elif mutation == "offset_down":                      # as if it read the word just below
        eax = int.from_bytes(prefix[-4:], "little")
    elif mutation == "value_from_first_word":            # as if it read the record's first dword
        eax = int.from_bytes(data[0:4], "little")
    elif mutation == "value_low_word_sign_extended":     # as if only a word fit in the slot
        eax = value & 0xFFFF

    registers = [preset["ebx"] & 0xFFFFFFFF, preset["ecx"] & 0xFFFFFFFF,
                 preset["edx"] & 0xFFFFFFFF, preset["esi"] & 0xFFFFFFFF,
                 preset["edi"] & 0xFFFFFFFF, preset["ebp"] & 0xFFFFFFFF]
    if mutation == "registers_dropped":                  # as if the call cleared them on its way out
        registers = [0] * len(registers)
    elif mutation == "ebx_dropped":
        registers[0] = 0
    elif mutation == "ecx_zeroed_after_call":            # as if ECX came back at zero
        registers[1] = 0
    elif mutation == "esi_zeroed":
        registers[3] = 0
    elif mutation == "edi_zeroed":
        registers[4] = 0
    elif mutation == "ebp_reset":                        # as if EBP came back at zero
        registers[5] = 0

    frame = (emu.RET_MAGIC & 0xFFFFFFFF).to_bytes(4, "little") \
        + record_at.to_bytes(4, "little")
    if mutation == "entry_word_replaced":                # as if the return word was written over
        frame = record_at.to_bytes(4, "little") * 2

    record_image = bytearray(prefix + data[:FIELD] + value.to_bytes(4, "little")
                             + data[FIELD + 4:])
    if mutation == "adjacent_word_zeroed":               # as if it wrote over the next dword too
        cut = len(prefix) + FIELD + 4
        record_image[cut:cut + 4] = b"\0\0\0\0"

    esp = ESP_AFTER_RET
    if mutation == "arg_not_cleaned":                    # as if RET were plain and left the word
        esp -= 4
    elif mutation == "esp_off_by_four":                  # as if it cleaned two extra words
        esp += 8

    return {
        "eax": eax & 0xFFFFFFFF,
        "registers": registers,
        "frame": frame if isinstance(frame, bytearray) else bytes(frame),
        "record": record_image if isinstance(record_image, bytearray) else bytes(record_image),
        "esp": esp,
    }


OBSERVABLES = ("eax", "registers", "frame", "record", "esp")

MUTATIONS = ("value_zeroed", "result_is_the_record_pointer", "offset_up", "offset_down",
             "value_from_first_word", "value_low_word_sign_extended", "registers_dropped",
             "ebx_dropped", "ecx_zeroed_after_call", "esi_zeroed", "edi_zeroed", "ebp_reset",
             "entry_word_replaced", "adjacent_word_zeroed", "arg_not_cleaned")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, tuple) and isinstance(want, tuple):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return describe(key + f"[{index}]", a, b)
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, list) and isinstance(want, list):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return f"{key}[{index}] got=0x{a & 0xFFFFFFFF:08x} want=0x{b & 0xFFFFFFFF:08x}" \
                    if isinstance(a, int) else f"{key}[{index}] got={a!r} want={b!r}"
        return None
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"{key} first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x}")
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed presets then random ones and compare against the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 6):
        presets.extend(random_presets(rng))
    presets = presets[:max(count, 6)]
    for case_index, preset in enumerate(presets):
        second_word = second_word_for(preset, case_index)
        prefix = pattern(0x5A + case_index, PREFIX_BYTES)
        data = pattern(seed + case_index, 4 * RECORD_DWORDS)
        record_at = rig.base + PREFIX_BYTES
        got = rig.run(preset, second_word, record_at, prefix, data)
        want = model(preset, second_word, prefix, data, record_at, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} "
                        f"{key}: {difference}")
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = 3
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"RET 4 cleans the argument word", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()