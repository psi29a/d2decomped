# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0052a590 (srp_pow_mod_forward) of game.exe 1.14d against a model
transcribed from its disassembly and the five call sites in the SRP module.

Run: cd tools/emu && .venv/bin/python srp_pow_mod_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0052a590

`FUN_0052a590` is twenty-two bytes at 0x52a590..0x52a5a5 (`Disasm 0x52a590 0x52a5b0`,
2026-12-22), `55 8b ec 8b 45 0c 50 8b 45 08 50 52 51 e8 8e ad ef ff 5d c2 08 00`:

    0052a590  push ebp                 ; frame for the two stack words
    0052a591  mov ebp,esp
    0052a593  mov eax,[ebp+0xc]        ; the second stack word (the modulus m)
    0052a596  push eax                 ; forwarded fourth
    0052a597  mov eax,[ebp+8]          ; the first stack word (the exponent a)
    0052a59a  push eax                 ; forwarded third
    0052a59b  push edx                 ; forwarded second (the base g)
    0052a59c  push ecx                 ; forwarded first (the output A)
    0052a59d  call 0x425330            ; the stack-4 SBig wrapper (source-module.md):
                                       ;   A = g^a mod m via sbig_pow_mod (0x425150)
    0052a5a2  pop ebp
    0052a5a3  ret 8                    ; the two stack words are its own

The five call sites (XrefsTo, 2026-12-22) are all in the SRP module band:
srp_client_start (FUN_005286d0, names.tsv) at 0x528730 and FUN_00528010, FUN_005280c0,
FUN_005281d0, FUN_005289f0. srp-client-start.md documents the contract: out in ECX, the
base g in EDX and (a, m) on the stack; the power computes A = g^a mod N over the SBig
numbers, with the 0x425330 wrapper popping its four words itself (`RET 0x10`, read from
the image). This oracle hooks that wrapper to record what reaches it, then checks the
forwarder hands the four values through in order, returns whatever the helper answered,
restores EBP and leaves ESP twelve above entry (the return word plus its own two words).
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x52A590                        # push ebp; forward (ecx, edx, [ebp+8], [ebp+0xc]); ret 8
NAME = "srp_pow_mod_forward"
CALLEE = 0x425330                      # stack-4 wrapper (source-module.md); RET 0x10, calls sbig_pow_mod

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("558bec8b450c508b4508505251e88eadefff5dc20800")   # the twenty-two bytes above

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4 - 8            # two stack words of its own plus the return word
ESP_AFTER_RET = ENTRY_ESP + 12         # the RET 8 pops the return word and cleans its two

ANSWER = 0x5EEDBEEF                    # what the hooked sbig_pow_mod answers with

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Rig:
    """One emulator reused across cases: sbig_pow_mod is hooked with its four argument
    words, the forwarder runs over it natively."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.log = []
        machine.hook(CALLEE, self.on_pow_mod, 4)

    def on_pow_mod(self, e):
        self.log.append(("pow_mod_wrapper", self.machine.arg(0), self.machine.arg(1),
                         self.machine.arg(2), self.machine.arg(3)))
        return ANSWER

    def run(self, preset, out, base, exp_word, mod_word):
        machine = self.machine
        # ECX and EDX go in through the keyword arguments only: machine.call applies
        # regs after them, so a preset copy here would overwrite the forwarded pair.
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS
                if name not in ("ecx", "edx")}
        machine.call(FUNC, exp_word, mod_word, ecx=out, edx=base, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out_obs = {"log": tuple(self.log),
                   "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out_obs[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        self.log = []
        return out_obs


def fixed_presets():
    """Caller-shaped presets: the SRP callers keep EBP and their number handles live
    across the power (srp-client-start.md), so one preset carries a real EBP."""
    return [{"eax": 0x11110001, "ebx": 0x22220002, "ecx": 0x33330003,
             "edx": 0x44440004, "esi": 0x55550005, "edi": 0x66660006, "ebp": 0x7FFE1234},
            {"eax": 0xDEADBEEF, "ebx": 0xCAFEBABE, "ecx": 0xFEEDFACE,
             "edx": 0x0052A590, "esi": 0xFEE1DEAD, "edi": 0xBADC0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF}]


def random_presets(rng):
    return [{name: rng.getrandbits(32) for name in REGISTERS} for _ in range(6)]


# The forwarded values the fixed cases pair with: pointer-shaped handles and two exponent
# words that differ from each other and from zero, so a swapped or dropped word shows.
FIXED_ARGS = ((0x00882680, 0x0052A640, 0x1F00D0, 0x0088_273C),
              (0xDEADC0DE, 0xBEEF_F00D, 0x0000_0064, 0x00A0B1C2),
              (0, 0, 1, 0))


def model(preset, out, base, exp_word, mod_word, mutation=None):
    """What the forwarder should do from its twenty-two bytes and the case inputs only: one
    helper call carrying (out, base, a, m) in that order."""
    log = (("pow_mod_wrapper", out & 0xFFFFFFFF, base & 0xFFFFFFFF,
            exp_word & 0xFFFFFFFF, mod_word & 0xFFFFFFFF),)
    if mutation == "helper_skipped":                       # as if the call never happened
        log = ()
    elif mutation == "helper_twice":                       # as if the body ran a second time
        log = (log[0], log[0])
    elif mutation == "exp_mod_swapped":                    # as if the two stack words traded places
        log = (("pow_mod_wrapper", out & 0xFFFFFFFF, base & 0xFFFFFFFF,
                mod_word & 0xFFFFFFFF, exp_word & 0xFFFFFFFF),)
    elif mutation == "out_base_swapped":                   # as if ECX and EDX traded roles
        log = (("pow_mod_wrapper", base & 0xFFFFFFFF, out & 0xFFFFFFFF,
                exp_word & 0xFFFFFFFF, mod_word & 0xFFFFFFFF),)
    elif mutation == "ecx_zeroed":                         # as if the output handle were dropped
        log = (("pow_mod_wrapper", 0, base & 0xFFFFFFFF,
                exp_word & 0xFFFFFFFF, mod_word & 0xFFFFFFFF),)
    elif mutation == "edx_zeroed":                         # as if the base were dropped
        log = (("pow_mod_wrapper", out & 0xFFFFFFFF, 0,
                exp_word & 0xFFFFFFFF, mod_word & 0xFFFFFFFF),)

    eax = ANSWER
    if mutation == "helper_answer_lost":                   # as if EAX died on the way out
        eax = 0
    elif mutation == "eax_from_first_stack_arg":           # as if EAX answered with the exponent word
        eax = exp_word & 0xFFFFFFFF

    registers = {"eax": eax & 0xFFFFFFFF, "ebx": preset["ebx"] & 0xFFFFFFFF,
                 "ecx": out & 0xFFFFFFFF, "edx": base & 0xFFFFFFFF,
                 "esi": preset["esi"] & 0xFFFFFFFF, "edi": preset["edi"] & 0xFFFFFFFF,
                 "ebp": preset["ebp"] & 0xFFFFFFFF}
    if mutation == "registers_dropped":                    # as if the call cleared them on its way out
        registers = {name: 0 for name in REGISTERS}
    elif mutation == "ebx_zeroed":
        registers["ebx"] = 0
    elif mutation == "esi_zeroed":
        registers["esi"] = 0
    elif mutation == "edi_clobbered":                      # as if the helper's answer landed there too
        registers["edi"] = ANSWER
    elif mutation == "ebp_not_restored":                   # as if EBP came back at zero
        registers["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                    # as if the RET cleaned one word less
        esp -= 4
    elif mutation == "esp_long_by_four":                   # as if the RET cleaned one word more
        esp += 4

    return {"log": log, **registers, "esp": esp}


OBSERVABLES = ("log",) + REGISTERS + ("esp",)

MUTATIONS = ("helper_skipped", "helper_twice", "exp_mod_swapped", "out_base_swapped",
             "ecx_zeroed", "edx_zeroed", "helper_answer_lost", "eax_from_first_stack_arg",
             "registers_dropped", "ebx_zeroed", "esi_zeroed", "edi_clobbered",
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
            arg_sets.append((rng.getrandbits(32), rng.getrandbits(32),
                             rng.getrandbits(16), rng.getrandbits(16) | 0x8000_0000))
    for case_index in range(max(count, 8)):
        preset = presets[case_index]
        out, base, exp_word, mod_word = arg_sets[case_index]
        got = rig.run(preset, out, base, exp_word, mod_word)
        want = model(preset, out, base, exp_word, mod_word, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return f"case {case_index} FUN_{FUNC:08x} out=0x{out:08x} base=0x{base:08x} " \
                       f"a=0x{exp_word:08x} m=0x{mod_word:08x} {key}: {difference}"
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"one sbig_pow_mod call carrying the four values through", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()