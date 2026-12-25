# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00414360 (pow10_table_ready_flag) of game.exe 1.14d against a model
transcribed from its disassembly and the three call sites.

Run: cd tools/emu && .venv/bin/python pow10_table_ready_flag.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00414360

`FUN_00414360` is sixteen bytes at 0x414360..0x41436f (`Disasm 0x414360 0x414378`,
2026-12-22), `e8 3b ff ff ff c7 05 dc 88 77 00 01 00 00 00 c3`:

    00414360  call 0x4142a0             ; storm_build_pow10_table (names.tsv)
    00414365  mov dword ptr [0x7788dc],1 ; the table is built now ...
    0041436f  ret                        ; ... and nothing else happens

Three sites reach it (XrefsTo, 2026-12-22). storm_init (FUN_0041bee0, names.tsv) tail
calls it after its two critical-section inits (source-storm-init.md), and the two number
parsers FUN_004144c0 and FUN_004146f0 each guard it lazily with the flag itself:

    004144e2  CMP dword ptr [0x7788dc],0 ; has the table been built?
    004144e9  JNZ 0x004144f0             ; yes, skip ...
    004144eb  CALL 0x00414360            ; ... no, build it and raise the flag here

So `DAT_007788dc` is the power-of-10 table's built flag — XrefsTo on the global lists
exactly this write plus the two parser reads. This oracle hooks storm_build_pow10_table
(with its own native oracle already covering the builder), seeds the flag with a pattern,
hands the wrapper caller-shaped register presets and checks that the helper ran once, that
the flag ends at 1 whatever it held before, that EAX hands back whatever the helper
answered (neither function writes EAX itself) and that the registers and ESP survive.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x414360                        # call storm_build_pow10_table; mov [flag],1; ret
NAME = "pow10_table_ready_flag"
BUILDER = 0x4142A0                     # storm_build_pow10_table (names.tsv)
FLAG = 0x7788DC                        # DAT_007788dc: the built flag

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("e83bffffffc705dc88770001000000c3")   # the sixteen bytes above

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # no argument of its own
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops only the return word

ANSWER = 0x5EEDBEEF                    # what the hooked builder answers with

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Rig:
    """One emulator reused across cases: the builder is hooked to answer with a fixed value,
    the flag is reseeded per case and the wrapper runs natively over it."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.log = []
        machine.hook(BUILDER, self.on_builder, 0)

    def on_builder(self, e):
        self.log.append(("pow10_build",))
        return ANSWER

    def run(self, preset, flag_seed):
        machine = self.machine
        machine.mu.mem_write(FLAG, (flag_seed & 0xFFFFFFFF).to_bytes(4, "little"))
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"log": tuple(self.log), "flag": int.from_bytes(bytes(machine.read(FLAG, 4)), "little"),
               "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        self.log = []
        return out


def fixed_presets():
    """Caller-shaped presets: the parsers keep their registers live across the lazy call and
    storm_init arrives from its own tail call, so one preset carries a real EBP."""
    return [{"eax": 0x11110001, "ebx": 0x22220002, "ecx": 0x33330003,
             "edx": 0x44440004, "esi": 0x55550005, "edi": 0x66660006, "ebp": 0x7FFE1234},
            {"eax": 0xDEADBEEF, "ebx": 0xCAFEBABE, "ecx": 0xFEEDFACE,
             "edx": 0x00414360, "esi": 0xFEE1DEAD, "edi": 0xBADC0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF}]


def random_presets(rng):
    return [{name: rng.getrandbits(32) for name in REGISTERS} for _ in range(6)]


# The flag seeds the fixed cases pair with: nonzero high bytes throughout, one zero and one
# that already reads 1 (the lazy parsers would skip the call there — this wrapper does not).
FIXED_FLAGS = (0x5A5A0000, 0, 0xDEAD_BEEF, 1)


def model(preset, flag_seed, mutation=None):
    """What the wrapper should do from its sixteen bytes and the case inputs only: one build
    call, then the flag at 1 whatever it held."""
    log = (("pow10_build",),)
    if mutation == "helper_skipped":                       # as if the call never happened
        log = ()
    elif mutation == "helper_twice":                       # as if the body ran a second time
        log = (("pow10_build",), ("pow10_build",))

    if mutation == "flag_keeps_seed":                      # as if the store never landed
        flag = flag_seed & 0xFFFFFFFF
    elif mutation == "flag_set_to_two":                    # as if it raised the wrong value
        flag = 2
    elif mutation == "flag_byte_write":                    # as if only the low byte were stored
        flag = (flag_seed & 0xFFFFFF00) | 1
    else:
        flag = 1

    eax = ANSWER
    if mutation == "eax_zeroed":                           # as if the wrapper cleared it on the way out
        eax = 0
    elif mutation == "eax_from_flag_seed":                 # as if EAX answered with the old flag
        eax = flag_seed & 0xFFFFFFFF

    registers = {"eax": eax & 0xFFFFFFFF, "ebx": preset["ebx"] & 0xFFFFFFFF,
                 "ecx": preset["ecx"] & 0xFFFFFFFF, "edx": preset["edx"] & 0xFFFFFFFF,
                 "esi": preset["esi"] & 0xFFFFFFFF, "edi": preset["edi"] & 0xFFFFFFFF,
                 "ebp": preset["ebp"] & 0xFFFFFFFF}
    if mutation == "registers_dropped":                    # as if the call cleared them on its way out
        registers = {name: 0 for name in REGISTERS}
    elif mutation == "ebx_dropped":
        registers["ebx"] = 0
    elif mutation == "ecx_zeroed":
        registers["ecx"] = 0
    elif mutation == "edx_clobbered":                      # as if the helper's answer landed there too
        registers["edx"] = 0
    elif mutation == "esi_zeroed":
        registers["esi"] = 0
    elif mutation == "edi_zeroed":
        registers["edi"] = 0
    elif mutation == "ebp_reset":                          # as if EBP came back at zero
        registers["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":                      # as if it cleaned an extra word
        esp += 4

    return {"log": log, "flag": flag, **registers, "esp": esp}


OBSERVABLES = ("log", "flag") + REGISTERS + ("esp",)

MUTATIONS = ("helper_skipped", "helper_twice", "flag_keeps_seed", "flag_set_to_two",
             "flag_byte_write", "eax_zeroed", "eax_from_flag_seed", "registers_dropped",
             "ebx_dropped", "ecx_zeroed", "edx_clobbered", "esi_zeroed", "edi_zeroed",
             "ebp_reset", "esp_off_by_four")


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
    """Run the fixed presets with their flag seeds then random ones and compare against the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    flags = list(FIXED_FLAGS)
    while len(presets) < max(count, 8):
        presets.extend(random_presets(rng))
        flags.extend(rng.getrandbits(32) for _ in range(6))
    for case_index in range(max(count, 8)):
        preset = presets[case_index]
        flag_seed = flags[case_index] & 0xFFFFFFFF
        got = rig.run(preset, flag_seed)
        want = model(preset, flag_seed, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return f"case {case_index} FUN_{FUNC:08x} flag_seed=0x{flag_seed:08x} " \
                       f"{key}: {difference}"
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
    fixed = len(FIXED_FLAGS)
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"one build call and the flag at 1", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()