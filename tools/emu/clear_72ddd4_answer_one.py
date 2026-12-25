# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004f9190 (clear_72ddd4_answer_one) of game.exe 1.14d against a model
transcribed from its disassembly and the twelve caller functions.

Run: cd tools/emu && .venv/bin/python clear_72ddd4_answer_one.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004f9190

`FUN_004f9190` is sixteen bytes at 0x4f9190..0x4f919f (`Disasm 0x4f9190 0x4f91a8`,
2026-12-22), `c7 05 d4 dd 72 00 00 00 00 00 b8 01 00 00 00 c3`:

    004f9190  mov dword ptr [0x72ddd4],0 ; the screen-loop flag clears ...
    004f919a  mov eax,1                  ; ... and the call answers 1
    004f919f  ret

Twelve caller functions reach it (XrefsTo, 2026-12-22): bnet_poll (FUN_00441500) on its
state-2 accept path, mainmenu_bnet_poll (FUN_00431c90), frontend_char_enter (FUN_00434a00),
frontend_bnet_poll_a and _b (FUN_0043b8e0 / FUN_0043b940) as flush steps, and the screen
loop steps that end their loop on a finished command (FUN_00435e10, FUN_004365b0,
FUN_00437620, FUN_0043f590, FUN_0043fe40, FUN_0043ffa0, FUN_00443840; mainmenu-bnet-poll.md,
frontend-bnet-poll-a.md, chatdlg.md). The one global it writes is `DAT_0072ddd4`: XrefsTo on
that dword lists this single write plus reads and stores inside FUN_004fa590, which uses the
dword as a live-loop handle (a null check at 0x4fa5a7, a store at 0x4fa5de, a retest at
0x4fa67a and a set-to-1 exit at 0x4fa699). This oracle has no helper to hook: the function
runs natively, each case reseeds `DAT_0072ddd4` with a pattern and hands it caller-shaped
register presets, then checks the dword ends at 0 whatever it held, EAX is 1, the other
registers survive and the plain RET leaves ESP one word above entry.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x4F9190                        # mov [0x72ddd4],0; mov eax,1; ret
NAME = "clear_72ddd4_answer_one"
FLAG = 0x72DDD4                        # DAT_0072ddd4: the screen-loop handle/flag

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("c705d4dd720000000000b801000000c3")   # the sixteen bytes above

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # no argument of its own
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops only the return word

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Rig:
    """One emulator reused across cases: the global is reseeded per case and the function
    runs natively over it."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")

    def run(self, preset, flag_seed):
        machine = self.machine
        machine.mu.mem_write(FLAG, (flag_seed & 0xFFFFFFFF).to_bytes(4, "little"))
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"flag": int.from_bytes(bytes(machine.read(FLAG, 4)), "little"),
               "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        return out


def fixed_presets():
    """Caller-shaped presets: the bnet poll handlers keep their registers live across the
    call and the screen loop steps arrive from their dispatchers, so one preset carries a
    real EBP."""
    return [{"eax": 0x11110001, "ebx": 0x22220002, "ecx": 0x33330003,
             "edx": 0x44440004, "esi": 0x55550005, "edi": 0x66660006, "ebp": 0x7FFE1234},
            {"eax": 0xDEADBEEF, "ebx": 0xCAFEBABE, "ecx": 0xFEEDFACE,
             "edx": 0x004F9190, "esi": 0xFEE1DEAD, "edi": 0xBADC0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF}]


def random_presets(rng):
    return [{name: rng.getrandbits(32) for name in REGISTERS} for _ in range(6)]


# The flag seeds the fixed cases pair with: nonzero low and high bytes throughout (so a
# byte-only store differs from the real dword write), one zero and one that already reads 0.
FIXED_FLAGS = (0x5A5A1234, 0, 0xDEAD_BEEF, 0)


def model(preset, flag_seed, mutation=None):
    """What the function should do from its sixteen bytes and the case inputs only: the
    dword at 0 and EAX holding 1 whatever the seed."""
    if mutation == "flag_keeps_seed":                       # as if the store never landed
        flag = flag_seed & 0xFFFFFFFF
    elif mutation == "flag_set_one":                        # as if it stored the wrong value
        flag = 1
    elif mutation == "flag_low_byte_write":                 # as if only the low byte were stored
        flag = (flag_seed & 0xFFFFFF00) | 0
    elif mutation == "flag_high_byte_clear":                # as if only the high bytes were cleared
        flag = flag_seed & 0x000000FF
    else:
        flag = 0

    if mutation == "eax_zeroed":                            # as if it left EAX at zero
        eax = 0
    elif mutation == "eax_from_flag_old":                   # as if EAX answered with the old global
        eax = flag_seed & 0xFFFFFFFF
    elif mutation == "eax_set_two":                         # as if it loaded 2 instead of 1
        eax = 2
    else:
        eax = 1

    registers = {"eax": eax & 0xFFFFFFFF, "ebx": preset["ebx"] & 0xFFFFFFFF,
                 "ecx": preset["ecx"] & 0xFFFFFFFF, "edx": preset["edx"] & 0xFFFFFFFF,
                 "esi": preset["esi"] & 0xFFFFFFFF, "edi": preset["edi"] & 0xFFFFFFFF,
                 "ebp": preset["ebp"] & 0xFFFFFFFF}
    if mutation == "registers_dropped":                     # as if the call cleared them on its way out
        registers = {name: 0 for name in REGISTERS}
    elif mutation == "ebx_dropped":
        registers["ebx"] = 0
    elif mutation == "ecx_zeroed":
        registers["ecx"] = 0
    elif mutation == "edx_zeroed":
        registers["edx"] = 0
    elif mutation == "esi_zeroed":
        registers["esi"] = 0
    elif mutation == "edi_zeroed":
        registers["edi"] = 0
    elif mutation == "ebp_reset":                           # as if EBP came back at zero
        registers["ebp"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":                       # as if it cleaned an extra word
        esp += 4

    return {"flag": flag, **registers, "esp": esp}


OBSERVABLES = ("flag",) + REGISTERS + ("esp",)

MUTATIONS = ("flag_keeps_seed", "flag_set_one", "flag_low_byte_write", "flag_high_byte_clear",
             "eax_zeroed", "eax_from_flag_old", "eax_set_two", "registers_dropped",
             "ebx_dropped", "ecx_zeroed", "edx_zeroed", "esi_zeroed", "edi_zeroed",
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
          f"the global at 0 and EAX holding 1", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()