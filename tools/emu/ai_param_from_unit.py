# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_005A6190 (ai_param_from_unit) of game.exe 1.14d against a model
transcribed from its disassembly and the AI docs.

Run: cd tools/emu && .venv/bin/python ai_param_from_unit.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005a6190

`FUN_005A6190` is twenty-three bytes at 0x5a6190..0x5a61a6 (`Disasm 0x5a6190 0x5a61e0`,
2026-12-23), `85 c9 74 10 83 39 01 75 0b 8b 49 14 85 c9 74 04 8b 41 2c c3 33 c0 c3`:

    005a6190  test ecx,ecx                ; the unit argument
    005a6192  jz   0x5a61a4               ; null unit -> zero
    005a6194  cmp  dword [ecx],1          ; its tag word must be 1 (UNIT_MONSTER data)
    005a6197  jnz  0x5a61a4               ; anything else -> zero
    005a6199  mov  ecx,[ecx + 0x14]       ; the unit's pPathParamOrName.pPathParam
    005a619c  test ecx,ecx                ; null chain -> zero
    005a619e  jz   0x5a61a4
    005a61a0  mov  eax,[ecx + 0x2c]       ; the path param word itself
    005a61a3  ret
    005a61a4  xor  eax,eax
    005a61a6  ret

The two callers (XrefsTo, 2026-12-23) are the merc's `FUN_005e3930` "Following" move
(merc-ai.md) and the pet's `FUN_005e3ea0` follow (pet-ai.md); both docs name this getter
`GetAiParamFromUnit(unit)` and describe it as the unit's `pUnitDataMonster->pPathParamOrName.
pPathParam`, null unless the unit is a monster with path data, so the tag word at +0 guards
the two dereferences.

This oracle arms one fake unit per case (a bump-allocated block carrying the tag, the chain
pointer at +0x14 and decoy words around the result slot), runs the twenty-three native bytes
over it with random companion registers and compares against a model: the guarded chain
reads, the ECX that ends up as the chain pointer on the success path, the untouched
companion registers and the ESP after the plain RET. Sixteen planted model bugs each get
caught."""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x5A6190                        # guarded chain getter; no call, plain RET
NAME = "ai_param_from_unit"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("85c97410833901750b8b491485c974048b412cc333c0c3")

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # no argument of its own
ESP_AFTER_RET = ENTRY_ESP + 4          # the plain RET pops only the return word

MASK = 0xFFFFFFFF

TAG_UNIT_MONSTER = 1                   # the tag word the body compares against 1
CHAIN_AT = 0x14                        # unit -> pPathParamOrName.pPathParam
DECOY_CHAIN_AT = 0x18                  # where a planted wrong chain offset would read
RESULT_AT = 0x2C                       # chain -> the path param word itself

# Decoys differ from the real result so an off-by-offset read shows; the virtual answers
# stand in for what the two dropped null guards would dereference (address 0 unmapped).
DECOY_RESULT_C = 0xD0C0_1234           # [chain + 0xc]
DECOY_RESULT_14 = 0xE1E1_5678          # [chain + 0x14]
DECOY_CHAIN_RESULT = 0xFACE_9ABC       # [decoy chain + 0x2c]
VIRTUAL_UNIT_NULL_RESULT = 0x7F3A_9C21
VIRTUAL_CHAIN_NULL_RESULT = 0x5E1D_4B88

REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Rig:
    """One emulator reused across cases; each case arms a fresh fake unit and runs the
    native body over it."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")

    def arm(self, case):
        machine = self.machine
        unit = machine.alloc(0x600)
        chain = machine.alloc(0x200)
        decoy_chain = machine.alloc(0x200)
        machine.w32(unit, case["tag"] & MASK)
        machine.w32(unit + CHAIN_AT, chain if case["armed"] else 0)
        machine.w32(unit + DECOY_CHAIN_AT, decoy_chain)
        machine.w32(chain + RESULT_AT, case["result"])
        machine.w32(chain + 0xC, DECOY_RESULT_C)
        machine.w32(chain + 0x14, DECOY_RESULT_14)
        machine.w32(decoy_chain + RESULT_AT, DECOY_CHAIN_RESULT)
        return unit, chain

    def run(self, preset):
        machine = self.machine
        regs = {name.upper(): preset[name.lower()] for name in REGISTERS}
        machine.call(FUNC, regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the RET did not unwind to a real return")
        out = {"esp": machine.mu.reg_read(UC_X86_REG_ESP)}
        for name in REGISTERS:
            out[name] = machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
        return out


# Fixed cases cover the success chain, a wrong tag with an armed chain (a dropped tag check
# follows it), a null chain, a null unit and a tag whose low byte is 1 (a byte-sized tag
# compare passes). Each decoy differs from the real result.
FIXED = (
    {"tag": TAG_UNIT_MONSTER, "armed": True, "result": 0xBEEF_0123},   # success path
    {"tag": 7, "armed": True, "result": 0xCAFE_1234},                  # wrong tag
    {"tag": TAG_UNIT_MONSTER, "armed": False, "result": 0},            # null chain
    {"unit_null": True},                                               # null unit
    {"tag": 0x101, "armed": True, "result": 0x0099_00AB},              # low-byte-only match
)


def fixed_presets():
    return [{"eax": 0x1111_0001, "ebx": 0x2222_0002, "ecx": 0x3333_0003,
             "edx": 0x4444_0004, "esi": 0x5555_0005, "edi": 0x6666_0006, "ebp": 0x7FFE_1234},
            {"eax": 0xDEAD_BEEF, "ebx": 0xCAFE_BABE, "ecx": 0xFEED_FACE,
             "edx": 0x005A_6190, "esi": 0xFEE1_DEAD, "edi": 0xBADC_0FFE, "ebp": 0},
            {"eax": 1, "ebx": 2, "ecx": 3, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFE_FEFF}]


def random_case(rng):
    return {"tag": rng.choice((0, 1, 7, 0x101)), "armed": rng.choice((True, False)),
            "result": (rng.getrandbits(24) << 8) | rng.getrandbits(8)}


def model(preset, case, unit, chain):
    """What the native body hands back from the case spec alone: the guarded chain reads.

    `unit` is the armed block address (0 when the case passes a null unit). On the success
    path ECX ends up as the chain pointer; the other exits leave ECX where the zeroing
    branch found it."""
    if case.get("unit_null"):
        return {"eax": 0, "ecx": 0}
    tag = case["tag"] & MASK
    if tag != TAG_UNIT_MONSTER:
        return {"eax": 0, "ecx": unit & MASK}
    if not case["armed"]:
        return {"eax": 0, "ecx": 0}
    return {"eax": case["result"] & MASK, "ecx": chain & MASK}


def model_case(preset, case, unit, chain, mutation=None):
    """model() with the sixteen planted bugs available; see MUTATIONS."""
    want = dict(model(preset, case, unit, chain))

    if mutation == "unit_null_guard_dropped" and case.get("unit_null"):
        want = {"eax": VIRTUAL_UNIT_NULL_RESULT, "ecx": 0}         # as if address 0 held a tagged unit
    elif mutation == "tag_check_inverted" and not case.get("unit_null") \
            and case["tag"] & MASK == TAG_UNIT_MONSTER:
        want = {"eax": 0, "ecx": unit & MASK}                      # as if the tag check were inverted
    elif mutation in ("tag_compare_low_byte", "tag_check_dropped") and not case.get("unit_null"):
        low_tag_ok = (case["tag"] & 0xFF) == TAG_UNIT_MONSTER \
            if mutation == "tag_compare_low_byte" else True
        if low_tag_ok:                                             # as if a weaker tag gate let the chain run
            follow = bool(case["armed"])
            want = ({"eax": case["result"] & MASK, "ecx": chain & MASK} if follow
                    else {"eax": 0, "ecx": unit & MASK})
    elif mutation == "chain_null_guard_dropped" and not case.get("unit_null") \
            and case["tag"] & MASK == TAG_UNIT_MONSTER and not case["armed"]:
        want = {"eax": VIRTUAL_CHAIN_NULL_RESULT, "ecx": 0}        # as if a null chain still read +0x2c
    elif mutation in ("result_offset_wrong_c", "result_offset_wrong_14",
                      "chain_pointer_offset_wrong") and not case.get("unit_null"):
        want = {                                            # decoys differ from the real result
            "result_offset_wrong_c": {"eax": DECOY_RESULT_C, "ecx": chain & MASK},
            "result_offset_wrong_14": {"eax": DECOY_RESULT_14, "ecx": chain & MASK},
            "chain_pointer_offset_wrong": {"eax": DECOY_CHAIN_RESULT,
                                           "ecx": (unit + DECOY_CHAIN_AT) & MASK},
        }[mutation]

    registers = {name.lower(): preset[name.lower()] & MASK for name in REGISTERS}
    if mutation == "registers_cleared" and not case.get("unit_null"):
        registers = dict.fromkeys(REGISTERS, 0)
        want = {"eax": 0, "ecx": 0}
    elif mutation == "ebx_zeroed" and not case.get("unit_null"):
        registers["ebx"] = 0
    elif mutation == "esi_clobbered" and not case.get("unit_null") and case.get("armed"):
        registers["esi"] = want["eax"] & MASK                      # as if the answer landed in ESI too

    if mutation == "ecx_stale_unit" and not case.get("unit_null") \
            and case["tag"] & MASK == TAG_UNIT_MONSTER and case.get("armed"):
        want["ecx"] = unit & MASK                                  # as if ECX kept the unit on success
    elif mutation == "eax_lost" and not case.get("unit_null"):
        want["eax"] = 0
    elif mutation == "eax_byte_only" and not case.get("unit_null") and case.get("armed"):
        want["eax"] &= 0xFF

    esp = ESP_AFTER_RET
    if mutation == "esp_short_by_four":                         # as if the RET cleaned one word less
        esp -= 4
    elif mutation == "esp_long_by_four":                        # as if the RET cleaned one word more
        esp += 4

    want["ebx"] = registers["ebx"]
    want["edx"] = registers["edx"]
    want["esi"] = registers["esi"]
    want["edi"] = registers["edi"]
    want["ebp"] = registers["ebp"]
    want["esp"] = esp
    return want


OBSERVABLES = ("eax", "ecx") + ("ebx", "edx", "esi", "edi", "ebp") + ("esp",)

MUTATIONS = ("unit_null_guard_dropped", "tag_check_inverted", "tag_compare_low_byte",
             "tag_check_dropped", "chain_null_guard_dropped", "result_offset_wrong_c",
             "result_offset_wrong_14", "chain_pointer_offset_wrong", "registers_cleared",
             "ebx_zeroed", "esi_clobbered", "ecx_stale_unit", "eax_lost", "eax_byte_only",
             "esp_short_by_four", "esp_long_by_four")


def describe(key, got, want):
    """A short line naming the difference of an observable."""
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones and compare against the model (with the
    mutation applied)."""
    rng = random.Random(seed)
    rig = Rig(exe)
    cases = list(FIXED)
    while len(cases) < max(count, 8):
        cases.append(random_case(rng))
    for case_index in range(max(count, 8)):
        case = dict(cases[case_index])
        preset = fixed_presets()[case_index % 3] if case_index < len(FIXED) \
            else {name: rng.getrandbits(32) | 1 for name in REGISTERS}
        unit_null = case.get("unit_null", False)
        if unit_null:
            preset = dict(preset, ecx=0)
            unit, chain = 0, 0
        else:
            unit, chain = rig.arm(case)
            preset = dict(preset, ecx=unit)
        got = rig.run(dict(preset))
        want = model_case(preset, case, unit, chain, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            return (f"case {case_index} FUN_{FUNC:08x} tag=0x{case.get('tag', 0):x} "
                    f"armed={case.get('armed', False)} result=0x{case.get('result', 0):08x} "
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
          f"the guarded chain read with ECX ending as the chain pointer", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()