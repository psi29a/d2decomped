# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0052b7e0 (net_mode_local_gate) of game.exe 1.14d against a model
transcribed from its disassembly and the documented mode word DAT_00882d10.

Run: cd tools/emu && .venv/bin/python net_mode_local_gate.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0052b7e0

`FUN_0052b7e0` is twenty-two bytes at 0x52b7e0..0x52b7f5 (`Disasm 0x52b7e0 0x52b800`,
2026-12-23), `a1 10 2d 88 00 83 f8 01 75 01 c3 33 c9 83 f8 02 0f 94 c1 8b c1 c3`:

    0052b7e0  mov eax,[0x882d10]     ; the net mode word (net-join.md: set at init)
    0052b7e5  cmp eax,1
    0052b7e8  jnz 0x52b7eb           ; mode 1 answers here ...
    0052b7ea  ret                    ; ... with EAX still 1 and ECX untouched
    0052b7eb  xor ecx,ecx
    0052b7ed  cmp eax,2
    0052b7f0  setz cl                ; mode 2 sets the answer to 1 ...
    0052b7f3  mov eax,ecx            ; ... any other mode to 0; ECX carries it too
    0052b7f5  ret

So the gate answers 1 exactly when DAT_00882d10 holds 1 or 2 — the two local modes
(net-join.md, packet-split-enqueue.md) — and 0 otherwise; mode 1 returns early with ECX
preserved, every other mode clobbers ECX with the answer. net_store_882d10
(FUN_0052b810, names.tsv) is what writes the word at init; bncs_socket_is_connected
(FUN_0052a640) and tcp_socket_send (FUN_0052ae00), both named in names.tsv, test the gate
to tell the local modes apart.

This oracle runs the stock body natively: no callee to hook. Each case reseeds the mode
word, hands the function register presets and checks EAX, ECX, the other registers, ESP
and that the word itself survives.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x52B7E0                       # read the mode word; answer 1 for modes 1 and 2
NAME = "net_mode_local_gate"
MODE = 0x882D10                       # DAT_00882d10: the net mode word (net-join.md)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("a1102d880083f8017501c333c983f802 0f94c18bc1c3".replace(" ", ""))

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # no argument of its own
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops only the return word

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Rig:
    """One emulator reused across cases: the mode word is reseeded per case and the stock
    body runs natively over it."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")

    def run(self, preset, mode_seed):
        machine = self.machine
        machine.w32(MODE, mode_seed)
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"mode": machine.r32(MODE),
               "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        return out


# The fixed modes cover both local values, the two neighbouring non-local ones and the
# word's extremes; the presets carry ECX shapes (non-zero high bits) so a lost xor or a
# clobbered early-path ECX shows.
FIXED = ((0x0000_0000, {"ecx": 0xABCD1234}),
         (0x0000_0001, {"ecx": 0xDEADBEEF}),
         (0x0000_0002, {"ecx": 0xFFFF_FFFF}),
         (0x0000_0003, {"ecx": 0x0000_0001}),
         (0xFFFF_FFFF, {"ecx": 0x5A5A_0000}))


def shaped_preset(ecx_seed):
    """A caller-shaped preset: the net clients keep their registers live across the gate
    (net-join.md's init path), so one preset carries a real EBP and the given ECX."""
    return {"eax": 0x1111_0001, "ebx": 0x2222_0002, "ecx": ecx_seed & 0xFFFFFFFF,
            "edx": 0x4444_0004, "esi": 0x5555_0005, "edi": 0x6666_0006, "ebp": 0x7FFE_1234}


def random_preset(rng):
    return {"eax": rng.getrandbits(32), "ebx": rng.getrandbits(32), "ecx": rng.getrandbits(32),
            "edx": rng.getrandbits(32), "esi": rng.getrandbits(32), "edi": rng.getrandbits(32),
            "ebp": 0x7FFE_1234 if rng.getrandbits(1) else rng.getrandbits(32)}


def model(preset, mode_seed, mutation=None):
    """The expected observable set from the case inputs alone."""
    mode = mode_seed & 0xFFFF_FFFF
    early = mode == 1 and mutation != "one_not_local"
    if early:                                             # the mode-1 path keeps ECX, answers 1
        answer = 1
        ecx_out = preset["ecx"] & 0xFFFFFFFF
    else:                                                 # the general path clobbers ECX
        answer = 1 if mode == 2 else 0
        ecx_out = answer
        if mutation == "one_not_local":                   # as if mode 1 fell through here too
            answer, ecx_out = (1 if mode == 2 else 0), (1 if mode == 2 else 0)
        elif mutation == "two_not_local":                 # as if only mode 1 answered 1
            answer, ecx_out = 0, 0
        elif mutation == "accepts_le_two":                # as if the comparison were <= 2
            answer, ecx_out = (1, 1) if mode in (0, 2) else (0, 0)
        elif mutation == "odd_values_local":              # as if any odd word answered 1
            if mode % 2:
                answer, ecx_out = 1, 1
        elif mutation == "setz_is_setne":                 # as if the flag were inverted
            answer, ecx_out = (0 if mode == 2 else 1), (0 if mode == 2 else 1)

    registers = {"eax": answer, "ebx": preset["ebx"] & 0xFFFFFFFF, "ecx": ecx_out,
                 "edx": preset["edx"] & 0xFFFFFFFF,
                 "esi": preset["esi"] & 0xFFFFFFFF, "edi": preset["edi"] & 0xFFFFFFFF,
                 "ebp": preset["ebp"] & 0xFFFFFFFF}
    if early and mutation == "early_path_zeroes_ecx":     # as if the early path cleared ECX too
        registers["ecx"] = 0
    if not early:
        if mutation == "eax_equals_val":                  # as if EAX kept the mode word
            registers["eax"] = mode
        elif mutation == "xor_removed":                   # as if only the low byte changed
            registers["ecx"] = (preset["ecx"] & 0xFFFFFF00) | ecx_out

    if mutation == "registers_dropped":
        registers = {name: 0 for name in REGISTERS}
    elif mutation == "ebx_zeroed":
        registers["ebx"] = 0
    elif mutation == "esi_clobbered":
        registers["esi"] = answer
    elif mutation == "edi_clobbered":
        registers["edi"] = preset["ecx"] & 0xFFFFFFFF
    elif mutation == "ebp_not_restored":                  # as if EBP came back at zero
        registers["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                   # as if the RET cleaned one word less
        esp -= 4
    elif mutation == "esp_long_by_four":                  # as if the RET cleaned one word more
        esp += 4

    return {"mode": mode_seed & 0xFFFFFFFF, **registers, "esp": esp}


OBSERVABLES = REGISTERS + ("mode", "esp")

MUTATIONS = ("one_not_local", "two_not_local", "accepts_le_two", "odd_values_local",
             "setz_is_setne", "early_path_zeroes_ecx", "eax_equals_val", "xor_removed",
             "registers_dropped", "ebx_zeroed", "esi_clobbered", "edi_clobbered",
             "ebp_not_restored", "esp_short_by_four", "esp_long_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases with their mode words then random ones and compare against the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    cases = [(mode_seed, shaped_preset(shape["ecx"])) for mode_seed, shape in FIXED]
    while len(cases) < max(count, 8):
        cases.append((rng.choice((0, 1, 2, 3, rng.getrandbits(32))), random_preset(rng)))
    for case_index in range(max(count, 8)):
        mode_seed, preset = cases[case_index]
        got = rig.run(preset, mode_seed)
        want = model(preset, mode_seed, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            return (f"case {case_index} FUN_{FUNC:08x} mode=0x{mode_seed:08x} {key}: "
                    f"{describe(key, got[key], want[key])}")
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
    fixed = len(FIXED)
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"1 only for the two local mode words", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()