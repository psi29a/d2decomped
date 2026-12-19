# SPDX-License-Identifier: GPL-3.0-or-lated
"""Verify FUN_005153c0 (sample_buffer_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sample_buffer_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005153c0

FUN_005153c0 is the per-sample DirectSound initialiser, fastcall-style:
EAX the 0x60 sample block, one stack word of flags (`RET 0x4`). Two
callers reach it (XrefsTo 0x5153c0, 2026-12-19): `sample_create`
(FUN_00515530 at 0x51557b, flags pushed in EBX) and `sample_reset`
(FUN_00516140 at 0x5161b1, the sample's own +0x34 word re-pushed).

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x2c ; PUSH EBX ; PUSH ESI
    MOV ESI,[EBP+8] ; AND ESI,1 ; MOV EDX,0 ; SETNZ DL ; ADD EDX,1
    LEA ECX,[EBP-0x18] ; MOV EDI,EAX
    CALL 0x516720                    ; sound_format_fill(&blob, 1 + (flags&1))
    NEG ESI ; SBB ESI,ESI ; AND ESI,0x20000 ; ADD ESI,0x20000   ; loc word
    MOV EAX,[0x881804] ; NEG EAX ; SBB EAX,EAX ; AND EAX,0x8000 ; ADD EAX,0xa0
    MOV EBX,ESI
    MOV ESI,[EBP+8] ; AND ESI,2      ; JZ -> OR EAX,0x40 else OR EAX,0x14
    block[EBP-0x2c] = (0x14, that word, loc, 0, &blob)
    CALL 0x513b50                    ; DAT_00881768
    MOV ECX,[EAX]
    PUSH 0 ; PUSH EDI ; LEA EDX,[EBP-0x2c] ; PUSH EDX ; PUSH EAX
    MOV EAX,[ECX+0xc] ; CALL EAX     ; the create, four words (0, sample, block, object)
    TEST EAX,EAX ; JL fail           ; signed HRESULT
    TEST ESI,ESI ; JZ tail           ; flags bit 1 clear: done
    ... QueryInterface chain on the created buffer ...
    tail: [EDI+4]=loc ; [EDI+8]=loc>>1 ; [EDI+34]=flags ; [EDI+30]=-1 ; EAX=1

The create runs through the object at `DAT_00881768` (slot +0xc,
four pushed words, the sample as its output); a negative HRESULT skips
the chain. With flags bit 1 set and `DAT_00881770` nonzero the created
buffer takes two QueryInterface calls -- the record `0x6de3d0` writing
sample+0xc (sound.md: the IDirectSound3DBuffer kept there), then the
record `0x6de410` writing sample+0x10 -- and the second object's slot
+0x14 sets a mode property with value 1 under the record `0x6de470`
(mode other than 1) or `0x6de490` (mode 1); its out word must have both
of bits 0 and 1. Any failure in that chain releases through vtable +8
(the second object first, when the property check rejects it) and
answers 0; the success tail stores the location words, the flags and -1
into the sample and answers 1.

The hooks stand in for the COM objects: `DAT_00881768` takes a fake
manager whose slot +0xc logs (object, block, output, zero) and writes
the scripted result into the sample; the created buffer, the record
objects each carry stub slots for QueryInterface (+0), Release (+8) and
the property call (+0x14). `sound_format_fill` and the three getters
(0x513b50 / 0x513b70 / 0x513b90) run for real over primed globals.
Observables: EAX, the ordered log (frame pointers read as EBP offsets)
and the sample block after the call. `--mutation-check` plants one
defect at a time in the model's prediction."""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x5153C0
MASK = 0xFFFFFFFF
LIMIT = 20_000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
G768 = 0x881768                 # the manager object the create goes through
G770 = 0x881770                 # the 3D on/off gate (sound_get_881770)
MODE = 0x881774                 # the 3D mode word (sound_3d_mode)
G804 = 0x881804                 # stored by sample_create, read here
GUID_3DB = 0x6DE3D0             # the record kept at sample+0xc (sound.md)
GUID_410 = 0x6DE410
GUID_470 = 0x6DE470
GUID_490 = 0x6DE490
SAMPLE_SIZE = 0x60              # the block sample_create allocates
PRESET = 0xDEADBEEF


def wrap32(value):
    return value & MASK


def signed(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def point(e, value):
    """A pointer word, frame addresses read as offsets from EBP."""
    if emu.STACK <= value < emu.STACK + emu.STACK_SIZE:
        return ("ebp", value - e.mu.reg_read(UC_X86_REG_EBP))
    return value


def blob_of(flags):
    """The 20 bytes sound_format_fill leaves, as its own evidence says."""
    dx = 1 + (flags & 1)
    t = (dx << 1) & MASK
    words = [wrap32(1 | (dx << 16)), 0x5622, wrap32(t * 0x5622),
             wrap32(t | (0x10 << 16)), 0]
    return tuple(words)


def predict(case, mutation=None):
    """What the disassembly says the case answers; `mutation` plants one
    defect at the exact decision it bends."""
    flags = case["flags"] & MASK
    bit0 = flags & 1
    loc = 0x40000 if bit0 else 0x20000
    if mutation == "loc_flip":
        loc = 0x20000 if bit0 else 0x40000
    base = 0x80A0 if case["g804"] else 0xA0
    if mutation == "g804_ignored":
        base = 0xA0
    or_term = 0x14 if flags & 2 else 0x40
    if mutation == "desc_or_swap":
        or_term = 0x40 if flags & 2 else 0x14
    val = base | or_term
    log = []
    writes = {}                     # sample offset -> dword, applied at the end
    fail_at = None                  # which step refused the chain, if any

    log.append(("create", case["mgr"], (0x14, val, loc, 0, ("ebp", -0x18)),
                case["sample"], 0))
    hr_create = signed(case["hr_create"])
    create_ok = (hr_create > 0) if mutation == "hr_zero_is_failure" else hr_create >= 0
    if create_ok:
        writes[0] = case["sec"]     # the handler stores the new buffer there
    else:
        fail_at = "create"

    if create_ok and (flags & 2):
        log.append(("qi1", case["sec"], GUID_3DB, case["sample_c"]))
        if signed(case["hr_qi1"]) < 0 and mutation != "qi1_negative_ignored":
            fail_at = "qi1"
        else:
            writes[0xC] = case["t3d"]
            # DAT_00881770 gates the second half of the chain only
            if case["g770"] != 0 or mutation == "gate770_ignored":
                log.append(("qi2", case["t3d"], GUID_410, case["sample_10"]))
                if signed(case["hr_qi2"]) < 0 and mutation != "qi2_negative_ignored":
                    fail_at = "qi2"
                else:
                    writes[0x10] = case["o410"]
                    guid = GUID_490 if case["mode"] == 1 else GUID_470
                    if mutation == "prop_guid_swapped":
                        guid = GUID_470 if case["mode"] == 1 else GUID_490
                    log.append(("prop", case["o410"], guid, 1, ("ebp", -4)))
                    if signed(case["hr_prop"]) < 0 and mutation != "prop_neg_ignored":
                        fail_at = "prop"
                    elif (case["outp"] & 3) != 3 and not (mutation == "validate_any_bits"
                                                          and case["outp"] & 3):
                        fail_at = "validate"

    if fail_at in ("qi1", "qi2"):
        log.append(("release", case["sec"]))
    elif fail_at in ("prop", "validate"):
        # a refused property call or a bad out word releases the second
        # object first, then the created buffer
        released = [case["o410"], case["sec"]]
        if mutation == "release_order_swapped":
            released.reverse()
        for obj in released:
            log.append(("release", obj))

    eax = 0
    if fail_at is None:
        writes[4] = loc
        writes[8] = loc if mutation == "shift_half_missing" else loc >> 1
        writes[0x34] = wrap32(flags & 3 if mutation == "tail_flags_masked" else flags)
        if mutation != "minus_one_skipped":
            writes[0x30] = 0xFFFF_FFFF
        eax = 1
    elif mutation == "fail_answers_one":
        eax = 1
    if mutation == "sec_write_dropped":
        writes.pop(0, None)

    image = bytearray(case["image"])
    for offset, value in sorted(writes.items()):
        image[offset:offset + 4] = wrap32(value).to_bytes(4, "little")
    return (eax, log, bytes(image))


MUTATIONS = {
    "loc_flip": "the location word takes the other channel's value",
    "desc_or_swap": "bit 1 selects the other OR term on the block word",
    "g804_ignored": "the DAT_00881804 word stops contributing its 0x8000 bit",
    "hr_zero_is_failure": "a create result of 0 counts as a failure",
    "fail_answers_one": "the failure paths answer 1",
    "gate770_ignored": "the DAT_00881770 gate does not stop the chain",
    "qi1_negative_ignored": "a negative first QueryInterface result runs on",
    "qi2_negative_ignored": "a negative second QueryInterface result runs on",
    "prop_guid_swapped": "the property call swaps the two record pointers",
    "validate_any_bits": "either of the two result bits counts as a pass",
    "prop_neg_ignored": "a negative property result validates anyway",
    "release_order_swapped": "the second release runs before the first",
    "tail_flags_masked": "the flags word is stored masked to two bits",
    "minus_one_skipped": "the -1 at +0x30 stops landing",
    "shift_half_missing": "+8 gets the location word unhalved",
    "sec_write_dropped": "the created buffer pointer stops reaching the sample",
}


def bent_predict(name, case):
    """One planted defect in the model's prediction of the same case."""
    return predict(case, name)


class Rig:
    """One machine, one set of fake COM objects; each case re-arms the
    scripted results and primes the globals before the call."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.result = {}            # scripted HRESULTs by name
        self.outp = 0
        self.places = {}
        for name in ("mgr", "sec", "t3d", "o410"):
            block = machine.alloc(8)
            vtable = machine.alloc(0x20)
            self.places[name] = (block, vtable)
        machine.w32(self.places["mgr"][0], self.places["mgr"][1])
        machine.w32(self.places["sec"][0], self.places["sec"][1])
        machine.w32(self.places["t3d"][0], self.places["t3d"][1])
        machine.w32(self.places["o410"][0], self.places["o410"][1])
        for slot, handler in ((0xC, self.create), (0x8, self.release)):
            address = self.stub(handler)
            machine.mu.mem_write(self.places["mgr"][1] + slot,
                                 (address).to_bytes(4, "little"))
        for slot, handler in ((0x0, self.qi1), (0x8, self.release)):
            address = self.stub(handler)
            machine.mu.mem_write(self.places["sec"][1] + slot,
                                 address.to_bytes(4, "little"))
        address = self.stub(self.qi2)
        machine.mu.mem_write(self.places["t3d"][1], address.to_bytes(4, "little"))
        for slot, handler in ((0x8, self.release), (0x14, self.prop)):
            address = self.stub(handler)
            machine.mu.mem_write(self.places["o410"][1] + slot,
                                 address.to_bytes(4, "little"))

    def stub(self, handler):
        """One STUB address bound to this rig's handler."""
        address = emu.STUB + 16 * (len(self.m.slots) + 1)
        self.m.slots[address] = ("sample_buffer_init", handler)
        return address

    def words(self, e, pointer, count):
        ebp = e.mu.reg_read(UC_X86_REG_EBP)
        out = []
        for i in range(count):
            value = e.r32(pointer + 4 * i)
            if emu.STACK <= value < emu.STACK + emu.STACK_SIZE:
                value = ("ebp", value - ebp)
            out.append(value)
        return tuple(out)

    def create(self, e):
        self.log.append(("create", e.arg(0), self.words(e, e.arg(1), 5),
                         e.arg(2), e.arg(3)))
        hr = wrap32(self.result["hr_create"])
        if signed(hr) >= 0:
            e.w32(e.arg(2), self.places["sec"][0])
        return (hr, 4)

    def qi1(self, e):
        self.log.append(("qi1", e.arg(0), e.arg(1), point(e, e.arg(2))))
        hr = wrap32(self.result["hr_qi1"])
        if signed(hr) >= 0:
            e.w32(e.arg(2), self.places["t3d"][0])
        return (hr, 3)

    def qi2(self, e):
        self.log.append(("qi2", e.arg(0), e.arg(1), point(e, e.arg(2))))
        hr = wrap32(self.result["hr_qi2"])
        if signed(hr) >= 0:
            e.w32(e.arg(2), self.places["o410"][0])
        return (hr, 3)

    def prop(self, e):
        self.log.append(("prop", e.arg(0), e.arg(1), e.arg(2), point(e, e.arg(3))))
        hr = wrap32(self.result["hr_prop"])
        if signed(hr) >= 0:
            e.w32(e.arg(3), self.outp)
        return (hr, 4)

    def release(self, e):
        self.log.append(("release", e.arg(0)))
        return (PRESET & 0xF0F0F0FF, 1)


FIXED_CASES = [
    {"name": "mono no chain, create ok",
     "flags": 0, "g804": 0, "g770": 1, "mode": 2,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": 0, "outp": 3},
    {"name": "stereo no chain, create ok",
     "flags": 1, "g804": 0, "g770": 1, "mode": 2,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": 0, "outp": 3},
    {"name": "bit 1 only, the whole chain mode 2",
     "flags": 2, "g804": 0, "g770": 1, "mode": 2,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": 0, "outp": 3},
    {"name": "both bits, g804 set, the whole chain mode 1",
     "flags": 3, "g804": 0x1234, "g770": 1, "mode": 1,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": 0, "outp": 3},
    {"name": "create refuses, bit 1 set",
     "flags": 2, "g804": 0, "g770": 1, "mode": 2,
     "hr_create": -2, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": 0, "outp": 3},
    {"name": "stereo with g804 set, no chain",
     "flags": 1, "g804": 9, "g770": 0, "mode": 2,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": 0, "outp": 3},
    {"name": "bit 1 set, DAT_00881770 zero gates the chain",
     "flags": 2, "g804": 1, "g770": 0, "mode": 2,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": 0, "outp": 3},
    {"name": "first QueryInterface fails",
     "flags": 2, "g804": 0, "g770": 1, "mode": 2,
     "hr_create": 0, "hr_qi1": -3, "hr_qi2": 0, "hr_prop": 0, "outp": 3},
    {"name": "second QueryInterface fails",
     "flags": 2, "g804": 0, "g770": 1, "mode": 1,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": -5, "hr_prop": 0, "outp": 3},
    {"name": "property call fails",
     "flags": 3, "g804": 0, "g770": 1, "mode": 2,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": -7, "outp": 3},
    {"name": "property out word lacks both bits",
     "flags": 2, "g804": 0, "g770": 1, "mode": 2,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": 0, "outp": 1},
    {"name": "high flags word rides to +0x34",
     "flags": 0x202, "g804": 5, "g770": 1, "mode": 1,
     "hr_create": 0, "hr_qi1": 0, "hr_qi2": 0, "hr_prop": 0, "outp": 3},
]


def make_case(rng):
    return {
        "name": "random",
        "flags": rng.choice([0, 1, 2, 3, rng.randrange(0x1_0000)]),
        "g804": rng.choice([0, rng.randrange(1, 0x1_0000)]),
        "g770": rng.choice([0, 1, rng.randrange(1, 0x1_0000)]),
        "mode": rng.choice([0, 1, 2, rng.randrange(0x1_0000)]),
        "hr_create": rng.choice([0, -2, rng.randrange(-(1 << 31), 1 << 31)]),
        "hr_qi1": rng.choice([0, -3, rng.randrange(-(1 << 31), 1 << 31)]),
        "hr_qi2": rng.choice([0, -5, rng.randrange(-(1 << 31), 1 << 31)]),
        "hr_prop": rng.choice([0, -7, rng.randrange(-(1 << 31), 1 << 31)]),
        "outp": rng.choice([3, 1, 2, rng.randrange(1 << 32)]),
    }


def scenario(machine, rig, case):
    """Fresh sample block and fresh fake objects; returns the addresses."""
    sample = machine.alloc(SAMPLE_SIZE)
    machine.mu.mem_write(sample, (PRESET).to_bytes(4, "little") * (SAMPLE_SIZE // 4))
    machine.w32(G768, rig.places["mgr"][0])
    machine.w32(G804, case["g804"])
    machine.w32(G770, case["g770"])
    machine.w32(MODE, case["mode"])
    case["sample"] = sample
    case["sample_c"] = sample + 0xC
    case["sample_10"] = sample + 0x10
    for name in ("mgr", "sec", "t3d", "o410"):
        case[name] = rig.places[name][0]
    case["image"] = machine.read(sample, SAMPLE_SIZE)


def compare(want, got):
    diffs = []
    want_eax, want_log, want_image = want
    got_eax, got_log, got_image = got
    if got_eax != want_eax:
        diffs.append(f"EAX is {got_eax:#010x}, the model says {want_eax:#010x}")
    if got_log != want_log:
        diffs.append(f"the calls are {got_log}, the model says {want_log}")
    if got_image != want_image:
        spot = next((i for i, (a, b) in enumerate(zip(got_image, want_image, strict=True))
                     if a != b), -1)
        diffs.append(f"the sample differs at byte {spot:#x}")
    return diffs


def run(machine, case, rig):
    value = machine.call(FUNC, case["flags"], regs={"eax": case["sample"]},
                         limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return (wrap32(value), list(rig.log),
            machine.read(case["sample"], SAMPLE_SIZE))


def rig_for(machine):
    rig = getattr(machine, "_sample_buffer_init_rig", None)
    if rig is None:
        rig = machine._sample_buffer_init_rig = Rig(machine)
    rig.log = []
    return rig


def check_case(machine, case):
    rig = rig_for(machine)
    scenario(machine, rig, case)
    rig.result = {"hr_create": case["hr_create"], "hr_qi1": case["hr_qi1"],
                  "hr_qi2": case["hr_qi2"], "hr_prop": case["hr_prop"]}
    rig.outp = case["outp"]
    want = predict(case)
    diffs = compare(want, run(machine, case, rig))
    if diffs:
        raise SystemExit(f"case {case['name']}: {'; '.join(diffs)}")


def mutated_check(machine, name, case):
    rig = rig_for(machine)
    scenario(machine, rig, case)
    rig.result = {"hr_create": case["hr_create"], "hr_qi1": case["hr_qi1"],
                  "hr_qi2": case["hr_qi2"], "hr_prop": case["hr_prop"]}
    rig.outp = case["outp"]
    bent = bent_predict(name, case)
    got = run(machine, case, rig)
    if got == bent:
        return None
    return (f"the real run gave eax {got[0]:#010x} and calls {got[1]}, "
            f"the bent model says eax {bent[0]:#010x} and calls {bent[1]}, "
            f"sample differs: {got[2] != bent[2]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases of FUN_{FUNC:08x} (sample_buffer_init), "
          f"{len(FIXED_CASES)} of them fixed")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()