# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004069f0 (set_file_pointer_forward) of game.exe 1.14d against a model
transcribed from its disassembly, the automap wrapper family and the call sites.

Run: cd tools/emu && .venv/bin/python set_file_pointer_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004069f0

`FUN_004069f0` is twenty-three bytes at 0x4069f0..0x406a06 (`Disasm 0x4069f0 0x406a10`,
2026-12-23), `55 8b ec 8b 45 0c 50 8b 45 08 50 52 51 ff 15 ac c1 6c 00 5d c2 08 00`:

    004069f0  push ebp
    004069f1  mov ebp,esp
    004069f3  mov eax,[ebp+0xc]        ; the fourth input word
    004069f6  push eax                 ; forwarded last
    004069f7  mov eax,[ebp+8]          ; the third input word
    004069fa  push eax                 ; forwarded third
    004069fb  push edx                 ; forwarded second (the distance)
    004069fc  push ecx                 ; forwarded first (the file handle)
    004069fd  call [0x6cc1ac]          ; the SetFilePointer import slot (pefile: KERNEL32)
    00406a03  pop ebp
    00406a04  ret 8                    ; its own two words are the caller's

automap.md documents the wrapper family this belongs to (`FUN_00406960` CreateFileA, ...
`FUN_004069d0` WriteFile, `FUN_004069f0` SetFilePointer), and thirteen call sites in six
caller functions reach it (XrefsTo, 2026-12-23): the automap save paths (FUN_00457f40,
FUN_00458200, FUN_004586e0, FUN_00458750), FUN_0043caa0 and d2d_bnftp_recv_file
(0x51ebb0, names.tsv) — the bnftp site loads a handle in ECX and an offset in EDX with two
zero words on the stack (Disasm 0x51ebd0 0x51ec20), exactly the layout the adapter
forwards. The import takes four stack arguments and pops them itself (nstack 4); its
answer passes back through unchanged.

This oracle replaces the SetFilePointer stub with a recording handler, runs the adapter
natively over it and checks the four forwarded words in order, the untouched ECX/EDX, the
helper's answer, EBP and ESP.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x4069F0                        # frame; forward (ecx, edx, [ebp+8], [ebp+0xc]); ret 8
NAME = "set_file_pointer_forward"
IAT = 0x6CC1AC                         # the SetFilePointer import slot (automap.md family)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("558bec8b450c508b4508505251ff15acc16c005dc20800")

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 - 8            # the return word plus its own two stack words
ESP_AFTER_RET = ENTRY_ESP + 12         # the RET 8 pops the return word and cleans its two

ANSWER = 0x5EEDBEEF                    # what the hooked SetFilePointer answers with

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
FORWARDED = tuple(r for r in REGISTERS if r not in ("ecx", "edx"))  # what a preset supplies; ECX/EDX go by keyword


class Rig:
    """One emulator reused across cases: the SetFilePointer stub is replaced by a
    recording handler, the adapter runs over it natively."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.log = []
        stub = machine.r32(IAT)                      # where the import maps in this image
        machine.slots[stub] = ("SetFilePointer", self.on_set_file_pointer)

    def on_set_file_pointer(self, e):
        self.log.append(("SetFilePointer", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return ANSWER, 4                            # the import pops its four words itself

    def run(self, preset, handle, distance, word_one, word_two):
        machine = self.machine
        # ECX and EDX go in through the keyword arguments only: machine.call applies
        # regs after them, so a preset copy here would overwrite the forwarded pair.
        regs = {name.upper(): preset[name.lower()] for name in FORWARDED}
        machine.call(FUNC, word_one, word_two, ecx=handle, edx=distance, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"log": tuple(self.log),
               "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        self.log = []
        return out


# The fixed cases pair caller-shaped values: the bnftp handle and offset shapes from
# 0x51ec01..0x51ec05, two zero words like its pushes, and one case where all four inputs
# differ so a swap or a drop shows.
FIXED_ARGS = ((0x0088_1234, 0x0000_0000, 0x0000_0000, 0x0000_0000),
              (0x0000_1F00, 0x0000_2C80, 0x0088_9A40, 0x0000_0001),
              (0xDEAD_C0DE, 0x005E_D0C0, 0xBEEF_F00D, 0x00A0_B1C2))


def fixed_presets():
    """Caller-shaped presets: the automap and bnftp callers keep their handles and live
    registers across the call (automap.md, net-join.md neighbours), so one preset carries
    a real EBP."""
    return [{"eax": 0x1111_0001, "ebx": 0x2222_0002,
             "edx": 0x4444_0004, "esi": 0x5555_0005, "edi": 0x6666_0006, "ebp": 0x7FFE_1234},
            {"eax": 0xDEAD_BEEF, "ebx": 0xCAFE_BABE,
             "edx": 0x0040_69F0, "esi": 0xFEE1_DEAD, "edi": 0xBADC_0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFE_FEFF}]


def random_presets(rng):
    return [{name: rng.getrandbits(32) for name in FORWARDED} for _ in range(6)]


def model(preset, handle, distance, word_one, word_two, mutation=None):
    """What the adapter should do from its twenty-three bytes and the case inputs only: one
    import call carrying (handle, distance, word1, word2) in that order."""
    log = (("SetFilePointer", handle & 0xFFFFFFFF, distance & 0xFFFFFFFF,
            word_one & 0xFFFFFFFF, word_two & 0xFFFFFFFF),)
    if mutation == "import_skipped":                       # as if the call never happened
        log = ()
    elif mutation == "import_twice":                       # as if the body ran a second time
        log = (log[0], log[0])
    elif mutation == "words_swapped":                      # as if the two stack words traded places
        log = (("SetFilePointer", handle & 0xFFFFFFFF, distance & 0xFFFFFFFF,
                word_two & 0xFFFFFFFF, word_one & 0xFFFFFFFF),)
    elif mutation == "handle_dist_swapped":                # as if ECX and EDX traded roles
        log = (("SetFilePointer", distance & 0xFFFFFFFF, handle & 0xFFFFFFFF,
                word_one & 0xFFFFFFFF, word_two & 0xFFFFFFFF),)
    elif mutation == "ecx_zeroed":                         # as if the handle were dropped
        log = (("SetFilePointer", 0, distance & 0xFFFFFFFF,
                word_one & 0xFFFFFFFF, word_two & 0xFFFFFFFF),)
    elif mutation == "edx_zeroed":                         # as if the distance were dropped
        log = (("SetFilePointer", handle & 0xFFFFFFFF, 0,
                word_one & 0xFFFFFFFF, word_two & 0xFFFFFFFF),)

    eax = ANSWER
    if mutation == "helper_answer_lost":                   # as if EAX died on the way out
        eax = 0
    elif mutation == "eax_from_first_word":                # as if EAX answered with the third word
        eax = word_one & 0xFFFFFFFF

    registers = {"eax": eax & 0xFFFFFFFF, "ebx": preset["ebx"] & 0xFFFFFFFF,
                 "ecx": handle & 0xFFFFFFFF, "edx": distance & 0xFFFFFFFF,
                 "esi": preset["esi"] & 0xFFFFFFFF, "edi": preset["edi"] & 0xFFFFFFFF,
                 "ebp": preset["ebp"] & 0xFFFFFFFF}

    if mutation == "registers_dropped":                    # as if the call cleared them on its way out
        registers = {name: 0 for name in REGISTERS}
    elif mutation == "ebx_zeroed":
        registers["ebx"] = 0
    elif mutation == "esi_clobbered":                      # as if the answer landed there too
        registers["esi"] = ANSWER
    elif mutation == "edi_clobbered":                      # as if the handle landed there too
        registers["edi"] = handle & 0xFFFFFFFF
    elif mutation == "ebp_not_restored":                   # as if EBP came back at zero
        registers["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                    # as if the RET cleaned one word less
        esp -= 4
    elif mutation == "esp_long_by_four":                   # as if the RET cleaned one word more
        esp += 4

    return {"log": log, **registers, "esp": esp}


OBSERVABLES = ("log",) + REGISTERS + ("esp",)

MUTATIONS = ("import_skipped", "import_twice", "words_swapped", "handle_dist_swapped",
             "ecx_zeroed", "edx_zeroed", "helper_answer_lost", "eax_from_first_word",
             "registers_dropped", "ebx_zeroed", "esi_clobbered", "edi_clobbered",
             "ebp_not_restored", "esp_short_by_four", "esp_long_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (list, tuple)) and isinstance(want, (list, tuple)):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return f"{key}[{index}]: got={a!r} want={b!r}"
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases with their forwarded values then random ones and compare against
    the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    arg_sets = list(FIXED_ARGS)
    while len(presets) < max(count, 8):
        presets.extend(random_presets(rng))
        for _ in range(6):
            arg_sets.append((rng.getrandbits(32), rng.getrandbits(16),
                             rng.getrandbits(32), rng.getrandbits(32)))
    for case_index in range(max(count, 8)):
        preset = presets[case_index]
        handle, distance, word_one, word_two = arg_sets[case_index]
        got = rig.run(preset, handle, distance, word_one, word_two)
        want = model(preset, handle, distance, word_one, word_two, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            return (f"case {case_index} FUN_{FUNC:08x} handle=0x{handle:08x} dist=0x{distance:08x} "
                    f"w1=0x{word_one:08x} w2=0x{word_two:08x} {key}: {difference}")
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
    fixed = len(FIXED_ARGS)
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, 8)} cases for FUN_{FUNC:08x} {NAME}; "
          f"{fixed} fixed argument sets; one SetFilePointer call carrying the four values through",
          flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()