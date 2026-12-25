# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_005C2AD0 (item_make_superior) of game.exe 1.14d against a model
transcribed from its disassembly and drops.md's item-generation trace.

Run: cd tools/emu && .venv/bin/python item_make_superior.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005c2ad0

`FUN_005C2AD0` is twenty-three bytes at 0x5c2ad0..0x5c2ae6 (`Disasm 0x5c2ad0 0x5c2b30`,
2026-12-23), `56 57 8b f1 56 8b fa e8 94 7b 06 00 57 8b ce e8 8c fe ff ff 5f 5e c3`:

    005c2ad0  push esi                 ; save the companion registers
    005c2ad1  push edi
    005c2ad2  mov  esi,ecx             ; obj: the argument
    005c2ad4  push esi                 ; forward it to the data read as a stack word
    005c2ad5  mov  edi,edx             ; rec: the second argument
    005c2ad7  call 0x62a670            ; item_data_30 (names.tsv): its answer is dropped
    005c2adc  push edi                 ; forward rec as thiscall's stack word
    005c2add  mov  ecx,esi             ; the object again
    005c2adf  call 0x5c2970            ; the superior attempt; returns the success flag
    005c2ae4  pop  edi                 ; and with them: plain RET
    005c2ae5  pop  esi
    005c2ae6  ret

Both callees clean their stack word themselves (item_data_30 `RET 4`, the other
`RET 0x4`, `Disasm 0x62a670 0x62a6b8` and `0x5c2970..0x5c2abf`), so the frame balances
and EAX carries the superior attempt's flag out. drops.md documents the reading: the rare
roll path "remakes it superior (FUN_005c2ad0) and normal when that fails (FUN_005572a0)".

Callers (XrefsTo, 2026-12-23): `0x557374` tail-jumped from inside the FUN_00557320 region
and `0x5575e9` called from FUN_00557450 (both behind drops.md's rare-roll fallback);
each sets ECX to a dereferenced object and EDX to a record, then tests the answer
(non-zero = superior took).

This oracle hooks both callees, answering with chosen values, and checks the call sequence
with its forwarded words, that EAX carries the second callee's answer out unchanged, that
the companion registers come back as they went in and that the ESP balances. Sixteen
planted model bugs each get caught."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x5C2AD0                        # two pushes, two forwarding calls, plain RET
NAME = "item_make_superior"
GETTER = 0x62A670                      # item_data_30 (names.tsv): stack word in, answer dropped
ATTEMPT = 0x5C2970                     # the superior attempt: thiscall, RET 4, flag out

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("56578bf1568bfae8947b0600578bcee88cfeffff5f5ec3")

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # the call pushed the return word only
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops it; the frame balanced inside

MASK = 0xFFFFFFFF

DATA_ANSWER = 0xDEAD_BEEF              # what the dropped data read would return

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Rig:
    """One emulator reused across cases: both callees are hooked, answering with the
    case's values; the body runs natively over them."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.log = []
        self.answer = 0
        machine.hook(GETTER, self.on_getter, 1)
        machine.hook(ATTEMPT, self.on_attempt, 1)

    def on_getter(self, e):
        self.log.append(("item_data_30", e.arg(0)))
        return DATA_ANSWER

    def on_attempt(self, e):
        self.log.append(("superior_attempt", e.arg(0)))
        return self.answer

    def run(self, preset):
        machine = self.machine
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"log": tuple(self.log), "esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        self.log = []
        return out


# Fixed answers span the flag values and a wide word; obj and rec are distinct pointers
# from each other and from the companion-register patterns, so a swapped or stale word shows.
FIXED = ((1, 0x0BEEF_0123, 0xCAFE_4567),          # superior took
         (0, 0xD00D_1234, 0xFACE_9ABC),           # it did not
         (0xFFFF_FFEE, 0x1234_5678, 0x9ABC_DEF0))


def fixed_presets():
    return [{"eax": 0x1111_0001, "ebx": 0x2222_0002, "ecx": 0x3333_0003,
             "edx": 0x4444_0004, "esi": 0x5555_0005, "edi": 0x6666_0006, "ebp": 0x7FFE_1234},
            {"eax": 0xDEAD_BEEF, "ebx": 0xCAFE_BABE, "ecx": 0xFEED_FACE,
             "edx": 0x005C_2AD0, "esi": 0xFEE1_DEAD, "edi": 0xBADC_0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFE_FEFF}]


def random_presets(rng):
    return [{name: rng.getrandbits(32) | 1 for name in REGISTERS} for _ in range(6)]


def model(preset, answer, obj, rec, mutation=None):
    """What the twenty-three bytes should hand back from the case inputs alone: the
    dropped data read first, then thiscall on rec with the object, and the attempt's
    flag coming out through EAX."""
    log = (("item_data_30", obj & MASK), ("superior_attempt", rec & MASK))

    if mutation == "data_read_skipped":                     # as if the first call did not happen
        log = log[1:]
    elif mutation == "calls_order_swapped":                 # as if thiscall went first
        log = (log[1], log[0])
    elif mutation == "data_read_twice":                     # as if the read ran a second time
        log = (log[0], log[0], log[1])
    elif mutation == "rec_dropped_in_thiscall":             # as if the stack word carried zero
        log = (log[0], ("superior_attempt", 0))
    elif mutation == "obj_rec_swapped_in_getter":           # as if rec went into the data read
        log = (("item_data_30", rec & MASK), log[1])

    eax = answer & MASK
    registers = {name: preset[name.lower()] & MASK for name in REGISTERS}

    if mutation == "eax_lost":                              # as if the flag died on the way out
        eax = 0
    elif mutation == "eax_byte_only":                       # as if only the low byte survived
        eax &= 0xFF
    elif mutation == "eax_is_getter_result":                # as if the dropped read's answer won
        eax = DATA_ANSWER & MASK

    if mutation == "esi_not_restored":                      # as if the pop lost it
        registers["esi"] = 0
    elif mutation == "edi_not_restored":
        registers["edi"] = 0
    elif mutation == "edi_clobbered_with_rec":              # as if rec came back in EDI
        registers["edi"] = rec & MASK
    elif mutation == "registers_cleared":                   # as if the body cleared them
        registers = dict.fromkeys(REGISTERS, 0)
    elif mutation == "ecx_zeroed_at_exit":                  # as if the object did not survive
        registers["ecx"] = 0
    elif mutation == "edx_zeroed_at_exit":                  # as if rec did not survive
        registers["edx"] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                     # as if one saved word stayed down
        esp -= 4
    elif mutation == "esp_long_by_four":                    # as if an extra pop ran
        esp += 4

    return {"log": log, **registers, "eax": eax, "esp": esp}


OBSERVABLES = ("log",) + REGISTERS + ("esp",)

MUTATIONS = ("data_read_skipped", "calls_order_swapped", "data_read_twice",
             "rec_dropped_in_thiscall", "obj_rec_swapped_in_getter", "eax_lost",
             "eax_byte_only", "eax_is_getter_result", "esi_not_restored",
             "edi_not_restored", "edi_clobbered_with_rec", "registers_cleared",
             "ecx_zeroed_at_exit", "edx_zeroed_at_exit", "esp_short_by_four",
             "esp_long_by_four")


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
    """Run the fixed cases with their answers then random ones and compare against the
    model (with the mutation applied)."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 8):
        presets.extend(random_presets(rng))
    for case_index in range(max(count, 8)):
        preset = presets[case_index]
        if case_index < len(FIXED):
            answer, obj, rec = FIXED[case_index]
        else:
            answer = rng.getrandbits(32)
            obj, rec = rng.getrandbits(32) | 0x1000_0000, rng.getrandbits(32) | 0x2000_0000
        preset = dict(preset, ecx=obj, edx=rec)
        rig.answer = answer
        got = rig.run(preset)
        want = model(preset, answer, obj, rec, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            return (f"case {case_index} FUN_{FUNC:08x} answer=0x{answer:08x} "
                    f"obj=0x{obj:08x} rec=0x{rec:08x} {key}: {difference}")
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
          f"the dropped data read then the attempt's flag through EAX", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()