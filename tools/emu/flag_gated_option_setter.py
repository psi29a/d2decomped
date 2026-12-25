# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0044d760 (flag_gated_option_setter) of game.exe 1.14d against a model
transcribed from its disassembly, its jump target and the option table it serves.

Run: cd tools/emu && .venv/bin/python flag_gated_option_setter.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0044d760

`FUN_0044d760` is twelve bytes at 0x44d760..0x44d76b (`Disasm 0x44d760 0x44d76c`,
2026-12-22), `80 79 08 00 74 05 e9 75 9f 02 00 c3`:

    0044d760  cmp byte ptr [ecx+8],0     ; the option context's flag byte gates ...
    0044d764  jz  0x0044d76b             ; ... a zero flag straight to this ret ...
    0044d766  jmp 0x004776e0             ; ... any other byte tail-calls the real setter
    0044d76b  ret

The target is three self-contained instructions — `mov eax,1`, `mov [0x712ccc],eax`,
`mov [0x7bb38c],eax`, `ret` (`Disasm 0x4776e0 0x477730`) — so this oracle runs game.exe's own
code natively for both arms: with a no-zero-byte context block whose +8 byte is zero nothing
happens, and with any other byte value the two globals end at 1 and EAX comes back as 1.
run_option_setters (FUN_0044d9f0, run-option-setters.md) walks this function through three of
the 52 table slots at 0x70f488/0x70f48c/0x70f490; XrefsTo reports one computed call plus those
three data references (2026-12-22)."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x44D760                           # cmp byte [ecx+8],0; jz +5; jmp 0x4776e0; ret
TARGET = 0x4776E0                         # the setter the nonzero flag tail-calls into
GLOB_A = 0x712CCC                         # DAT_00712ccc: 3 at load, becomes 1 in the arm
GLOB_B = 0x7BB38C                         # DAT_007bb38c: 0 at load, becomes 1 in the arm

NAME = "flag_gated_option_setter"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("807908007405e9759f0200c3")   # the twelve bytes above
TARGET_REL32 = TARGET - (FUNC + 11)       # the jmp operand's own arithmetic

FLAG_FIELD = 8                            # the byte the gate reads inside the context
GLOB_A_INITIAL = 3                        # the value each case restores before the call
GLOB_B_INITIAL = 0

BLOCK_SIZE = 0x40                         # a fake option context; +8 must sit inside it

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # the return word only: this call takes no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops it

PRESERVED = ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")   # what it must hand back


def pattern(seed):
    """A block with no zero byte in it, so a flag byte of zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(BLOCK_SIZE))


class Rig:
    """One emulator reused across cases: the context block and both globals are rewritten per
    case from the same inputs the model gets, then the thunk runs natively."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        rel = int.from_bytes(machine.read(FUNC + 6 + 1, 4), "little", signed=True)
        if rel != TARGET_REL32:
            raise SystemExit(f"the jmp at {FUNC + 5:08x} names "
                             f"{machine.r32(FUNC + 7):08x}, not {TARGET:08x}")
        self.block = machine.alloc(BLOCK_SIZE)

    def run(self, preset, seed):
        """Rewrite the context block and restore both globals, call the thunk with one value in
        each register, then read back what it left."""
        machine = self.machine
        data = bytearray(pattern(seed))
        data[FLAG_FIELD] = preset["flag"]
        machine.mu.mem_write(self.block, bytes(data))
        machine.w32(GLOB_A, GLOB_A_INITIAL)
        machine.w32(GLOB_B, GLOB_B_INITIAL)
        regs = {"EAX": preset["eax"], "EBX": preset["ebx"], "EDX": preset["edx"],
                "ESI": preset["esi"], "EDI": preset["edi"], "EBP": preset["ebp"]}
        result = machine.call(FUNC, ecx=self.block, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        return {
            "eax": result & 0xFFFFFFFF,
            "registers": [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in PRESERVED],
            "globals": (machine.r32(GLOB_A), machine.r32(GLOB_B)),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_presets():
    """Three presets shaped like the option table's callers: one with a zero flag byte, one with
    1 and another with 0xff plus a nonzero EBP."""
    return [
        {"eax": 0x2A, "ebx": 0, "edx": 0, "esi": 0, "edi": 0, "ebp": 0, "flag": 0},
        {"eax": 0xFFFFFFFF, "ebx": 0xDEADBEEF, "edx": 0x9ABCDEF0, "esi": 0x0044D760,
         "edi": 0x0BADC0DE, "ebp": 0, "flag": 1},
        {"eax": 1, "ebx": 2, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF, "flag": 0xFF},
    ]


def random_presets(rng):
    return [{"eax": rng.getrandbits(32),
             "ebx": rng.choice((0, 1)) if rng.randrange(3) == 0 else rng.getrandbits(32),
             "edx": rng.getrandbits(32), "esi": rng.getrandbits(32), "edi": rng.getrandbits(32),
             "ebp": rng.choice([0x7FFE1234, rng.getrandbits(32)]),
             "flag": rng.choice([0, 0, 1, 0xFF, rng.randrange(0x100)])} for _ in range(6)]


def model(preset, gate_byte, ctx_block, mutation=None):
    """What the gate should do from its twelve bytes, the target's four instructions and the case
    inputs only: a zero gate byte returns with every register as it arrived, any other byte runs
    the setter, which ends both globals at 1 and answers with 1 in EAX. `gate_byte` is the byte
    the model believes the gate reads — the real +8 one, or a neighbour for the offset mutants."""
    jumps = gate_byte != 0

    eax = 1 if jumps else preset["eax"] & 0xFFFFFFFF
    if not jumps and mutation == "zero_arm_jumps":          # as if a zero flag still set things
        eax = 1
    elif jumps and mutation == "nonzero_arm_returns":       # as if any byte returned silently
        eax = preset["eax"] & 0xFFFFFFFF
    elif not jumps and mutation == "eax_zeroed_in_zero_arm":
        eax = 0

    setters_ran = jumps and mutation != "nonzero_arm_returns"
    if setters_ran:
        glob_a = 1 if mutation != "first_global_skipped" else GLOB_A_INITIAL
        glob_b = 1 if mutation != "second_global_skipped" else GLOB_B_INITIAL
        if mutation == "globals_set_to_two":
            glob_a, glob_b = 2, 2
    else:
        glob_a, glob_b = GLOB_A_INITIAL, GLOB_B_INITIAL

    after = [preset["ebx"] & 0xFFFFFFFF, ctx_block & 0xFFFFFFFF, preset["edx"] & 0xFFFFFFFF,
             preset["esi"] & 0xFFFFFFFF, preset["edi"] & 0xFFFFFFFF, preset["ebp"] & 0xFFFFFFFF]
    if mutation == "registers_dropped":                     # as if the call cleared them on its way out
        after = [0] * len(after)
    elif mutation == "ebx_dropped":
        after[0] = 0
    elif mutation == "esi_zeroed":
        after[3] = 0
    elif mutation == "edi_zeroed":
        after[4] = 0
    elif mutation == "ebp_reset":                           # as if EBP came back at zero
        after[5] = 0
    elif mutation == "ecx_zeroed_after_call":               # as if ECX came back null
        after[1] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":                       # as if it cleaned an extra word
        esp += 4
    elif mutation == "esp_not_restored":                    # as if the call never unwound
        esp -= 4

    return {
        "eax": eax & 0xFFFFFFFF,
        "registers": after,
        "globals": (glob_a & 0xFFFFFFFF, glob_b & 0xFFFFFFFF),
        "esp": esp,
    }


def check(exe, seed, count, mutation=None):
    """Run the fixed presets then random ones and compare against the model. The ECX slot of the
    model is filled per case the way check() hands the block over."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 6):
        presets.extend(random_presets(rng))
    presets = presets[:max(count, 6)]
    for case_index, preset in enumerate(presets):
        data = pattern(seed + case_index)
        got = rig.run(preset, seed + case_index)
        if mutation == "flag_offset_up":                    # as if it read the byte one lower
            gate_byte = data[FLAG_FIELD - 1]
        elif mutation == "flag_offset_down":                # as if it read one byte higher
            gate_byte = data[FLAG_FIELD + 1]
        else:
            gate_byte = preset["flag"]
        want = model(preset, gate_byte, rig.block, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} flag=0x{preset['flag']:02x} "
                        f"{key}: {difference}")
    return None


OBSERVABLES = ("eax", "registers", "globals", "esp")

MUTATIONS = ("zero_arm_jumps", "nonzero_arm_returns", "flag_offset_up", "flag_offset_down",
             "first_global_skipped", "second_global_skipped", "globals_set_to_two",
             "eax_zeroed_in_zero_arm", "registers_dropped",
             "ebx_dropped", "esi_zeroed", "edi_zeroed", "ebp_reset", "ecx_zeroed_after_call",
             "esp_off_by_four")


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
          f"a zero flag returns, any other byte runs the setter", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()