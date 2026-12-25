# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0044D080 (phase_five_push_two) of game.exe 1.14d against a model
transcribed from its disassembly and net-join.md.

Run: cd tools/emu && .venv/bin/python phase_five_push_two.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0044d080

`FUN_0044D080` is twenty-four bytes at 0x44d080..0x44d097 (`Disasm 0x44d080 0x44d0e0`,
2026-12-23), `a1 18 ef 70 00 83 f8 05 75 0d 8d 48 fd e8 ae e3 ff ff a1 18 ef 70 00 c3`:

    0044d080  mov  eax,[0x70ef18]         ; the phase word net-join.md tracks
    0044d085  cmp  eax,5
    0044d088  jnz  0x44d097               ; any other phase: return it untouched
    0044d08a  lea  ecx,[eax - 3]          ; in phase 5 the value 2
    0044d08d  call 0x44b440               ; slot_push_five (names.tsv) on that value
    0044d092  mov  eax,[0x70ef18]         ; re-read the phase for the answer
    0044d097  ret

net-join.md's Game.cpp table states it outright: "no args: when `DAT_0070ef18` is 5,
`FUN_0044b440` with ECX 2. Returns `DAT_0070ef18`", and slot-push-five.md records the same
pair. Its callers (XrefsTo, 2026-12-23): a computed call at `0x44b957` inside
`FUN_0044b8a0` (the app-start driver set_quit_program and game_wndproc reference) plus a
data reference from the table word at `0x70ee60`.

This oracle seeds DAT_0070ef18 per case, hooks slot_push_five (no stack word; ECX carries
the value) logging what it receives and answering with a chosen value, and checks which
phases push, with which value, that the answer is the phase re-read after the call and not
the callee's return, that ECX ends as the pushed value on the push path, and that the ESP
balances. Thirteen planted model bugs each get caught."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP, UC_X86_REG_ECX

import emu

FUNC = 0x44D080                        # one compare, one call on the phase, plain RET
NAME = "phase_five_push_two"
PHASE = 0x70EF18                       # the phase word net-join.md tracks
TRIGGER = 5                            # the only phase that pushes
SLOT = 0x44B440                        # slot_push_five (names.tsv): ECX a value, no stack word

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("a118ef700083f805750d8d48fde8aee3ffffa118ef7000c3")

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # the call pushed the return word only
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops it

MASK = 0xFFFFFFFF

SLOT_ANSWER = 0xD0D0_D0D0              # what the hooked slot push would return (dropped)

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

class Rig:
    """One emulator reused across cases: DAT_0070ef18 is seeded per case and slot_push_five
    is hooked to log its ECX word and answer with a chosen value; the body runs natively."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.log = []
        self.answer = SLOT_ANSWER
        machine.hook(SLOT, self.on_slot, 0)

    def on_slot(self, e):
        value = self.machine.mu.reg_read(UC_X86_REG_ECX)
        self.log.append(("slot_push", value & MASK))
        return self.answer

    def run(self, preset, phase_seed):
        machine = self.machine
        machine.w32(PHASE, phase_seed)
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"log": tuple(self.log), "phase": machine.r32(PHASE) & MASK,
               "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        self.log = []
        return out


# Fixed phases span the trigger and its neighbours; slot answers differ from the phases they accompany
# so a dropped re-read shows.
FIXED = ((5, SLOT_ANSWER), (4, SLOT_ANSWER), (6, SLOT_ANSWER), (0, SLOT_ANSWER))


def fixed_presets():
    return [{"eax": 0x1111_0001, "ebx": 0x2222_0002, "ecx": 0x3333_0003,
             "edx": 0x4444_0004, "esi": 0x5555_0005, "edi": 0x6666_0006, "ebp": 0x7FFE_1234},
            {"eax": 0xDEAD_BEEF, "ebx": 0xCAFE_BABE, "ecx": 0xFEED_FACE,
             "edx": 0x0044_D080, "esi": 0xFEE1_DEAD, "edi": 0xBADC_0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFE_FEFF}]


def random_presets(rng):
    return [{name: rng.getrandbits(32) | 1 for name in REGISTERS} for _ in range(6)]


def model(preset, phase_seed, slot_answer, mutation=None):
    """What the twenty-four bytes should hand back from the case inputs alone: a push of 2
    and the phase re-read only in phase 5; otherwise the untouched input registers."""
    pushes = (phase_seed == TRIGGER)

    if mutation == "phase_check_inverted":                 # as if the test inverted and the others pushed
        pushes = phase_seed != TRIGGER
    elif mutation == "phase_check_never_fires":            # as if no phase pushed
        pushes = False

    if not pushes:
        log = ()
    else:
        value = (phase_seed - 2) & MASK if mutation == "pushed_value_off_by_one" \
            else (TRIGGER - 3) & MASK
        log = (("slot_push", value),)
        if mutation == "slot_called_twice":                # as if the push ran a second time
            log = (log[0], log[0])

    eax = phase_seed                                       # the re-read phase
    registers = {name: preset[name.lower()] & MASK for name in REGISTERS}

    if pushes:
        registers["ecx"] = ((phase_seed - 3) & MASK)       # ECX ends on the pushed value

    if mutation == "slot_call_skipped":                    # as if the push failed to run
        log = ()
    elif mutation == "answer_not_reloaded":                # as if the callee's answer won
        eax = slot_answer & MASK
    elif mutation == "phase_seed_leaked":                  # as if the seed itself answered
        eax = (slot_answer ^ phase_seed) & MASK
    elif mutation == "eax_byte_only":                      # as if only the low byte survived
        eax &= 0xFF

    if mutation == "ecx_zeroed_when_skipped" and not pushes:
        registers["ecx"] = 0                               # as if the skip cleared ECX
    elif mutation == "registers_cleared":                  # as if the body cleared them
        registers = dict.fromkeys(REGISTERS, 0)
    elif mutation == "esi_clobbered" and pushes:           # as if the value landed in ESI too
        registers["esi"] = log[0][1]

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                    # as if a word stayed down
        esp -= 4
    elif mutation == "esp_long_by_four":                   # as if an extra pop ran
        esp += 4

    return {"log": log, "phase": phase_seed & MASK, **registers, "eax": eax, "esp": esp}


OBSERVABLES = ("log", "phase") + REGISTERS + ("esp",)

MUTATIONS = ("phase_check_inverted", "phase_check_never_fires", "pushed_value_off_by_one",
             "slot_called_twice", "slot_call_skipped", "answer_not_reloaded",
             "phase_seed_leaked", "eax_byte_only", "ecx_zeroed_when_skipped",
             "registers_cleared", "esi_clobbered", "esp_short_by_four", "esp_long_by_four")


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
    """Run the fixed cases then random ones and compare against the model (with the
    mutation applied)."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 8):
        presets.extend(random_presets(rng))
    for case_index in range(max(count, 8)):
        preset = presets[case_index]
        if case_index < len(FIXED):
            phase_seed, slot_answer = FIXED[case_index]
        else:
            phase_seed = rng.choice((0, 4, 5, 5, 6)) | rng.getrandbits(27) << 3 & ~7
            slot_answer = rng.getrandbits(32) | 0xD0D0_0000
        rig.answer = slot_answer
        got = rig.run(preset, phase_seed)
        want = model(preset, phase_seed, slot_answer, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            return (f"case {case_index} FUN_{FUNC:08x} phase=0x{phase_seed:08x} "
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
    fixed = len(FIXED)
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME}; "
          f"phase 5 pushes 2 and the re-read phase answers", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()
