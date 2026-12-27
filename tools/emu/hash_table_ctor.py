# SPDX-License-Identifier: GPL-3.0-or-later
r"""hash_table_ctor against game.exe (FUN_004506b0).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u hash_table_ctor.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004506b0

FUN_004506b0 is the TSHashTable<SGAMEDATA,HASHKEY_NONE> constructor
(net-join.md). Its only caller is FUN_00451100 at 0x451104 (E8 byte scan of
.text on 2026-12-24). `__fastcall` ECX the object, no stack word, plain RET;
the flow from the disassembly (0x4506b0..0x45075a):

- The vtable pointer 0x6d5e5c goes to +0; +8 becomes a self link and +0xC
  its complement. The list word at +4 takes the debug fill 0xDDDDDDDD on
  every call, so storm_list_drain_44f8e0 FUN_0044f8e0 always runs on it (the
  compare against 0xC below it is dead on this entry) before it takes 0xC.
- +0x10..+0x23 are zeroed and the bucket mask at +0x24 becomes 3; then
  FUN_00450110 (ECX the sub-object at +0x14, one stack word 4, `ret 4`) sets
  up four buckets: it stores the count in its +4 and the bucket array in its
  +8 (this object's +0x1C).
- Each of the four 0xC-byte bucket elements whose first word is not already 4
  is drained through FUN_0044f8e0 and re-initialised: tag 4, a self link at
  +4 and its complement at +8. An element that already reads 4 stays as it
  is. The answer is the object itself.

The oracle presets the object with a recognisable fill and each bucket
element with either a live tag (left untouched) or a dead one, so every word
the constructor writes shows against the model. The observables are the call
trace (drain targets in order, the bucket request), the whole object image
and every element read back after the call, the final EAX (the object),
EIP/ESP and kept EBX/ESI/EDI. Ten mutants - `vtable_wrong`, `tag_not_set`,
`self_link_missing`, `link_complement_off_by_four`, `mask_wrong`,
`buckets_arg_wrong`, `zero_run_short`, `drain_skipped`, `list_word_left` and
`reinit_link_wrong` - each diverge on a fixed case (the self-check proves it)
and are caught at the default count and at `--count 1`. Checks game.exe
only: d2d keeps its own front end, no Storm hash table.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4506B0                 # hash_table_ctor: ECX the object, plain RET
DRAIN = 0x44F8E0                # storm_list_drain_44f8e0: thiscall, plain RET
SET_BUCKETS = 0x450110          # (sub-object, count) with `ret 4`

VTABLE = 0x6D5E5C               # the vtable array's first slot is FUN_004503f0
LIST_TAG = 0xC                  # what +4 must read once set up
BUCKET_TAG = 4                  # what each bucket element reads once set up
BUCKETS = 4                     # the mask at +0x24 stays 3: four elements
MASK = 0xFFFFFFFF

OBJ_SIZE = 0x60                 # the fields this constructor writes end at +0x24
OBJ_FILL = 0xAAAAAAAA           # the object starts entirely as this fill
ELEMENT_STRIDE = 0xC
CLEAN_WORD = 0xBEEB0000         # a live element keeps its own three words
LIVE_TAIL = (0xC0C00000, 0xD0D00000)

ESI_KEEP = 0xE51E51E5           # the constructor restores all three pushes
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

# call() with no stack word leaves the return word at BASE - 4; a plain RET
# ends four bytes above it.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4

CALL_LIMIT = 500                # no loops beyond the four buckets


class CaseFailure(Exception):
    pass


def element_words(addr, number, dead, mutation=None):
    """An element's three words after construction: re-initialised or kept."""
    live = (BUCKET_TAG, CLEAN_WORD + number, LIVE_TAIL[0] + number)
    if dead:
        link = addr + 4
        if mutation == "reinit_link_wrong":
            return (BUCKET_TAG, link, (~addr) & MASK)
        return (BUCKET_TAG, link, (~link) & MASK)
    return live


def model(case, obj_addr, defect=None):
    """The events and the expected object image; a claim bends one."""
    events = []
    drain_first = defect != "drain_skipped"
    if drain_first:
        events.append(("drain", (obj_addr + 4) & MASK))
    events.append(("set_buckets", (obj_addr + 0x14) & MASK,
                   BUCKETS + 1 if defect == "buckets_arg_wrong" else BUCKETS))
    for number, tag in enumerate(case["elem_tags"]):
        if tag != BUCKET_TAG:
            events.append(("drain", case["bucket_addr"] + number * ELEMENT_STRIDE))

    image = {
        0x00: 0x6D5E70 if defect == "vtable_wrong" else VTABLE,
        0x04: (0xDDDDDDDD if defect == "list_word_left"
               else 0xD if defect == "tag_not_set" else LIST_TAG),
        0x08: OBJ_FILL if defect == "self_link_missing" else (obj_addr + 8) & MASK,
        0x0C: (~(obj_addr + 4) & MASK) if defect == "link_complement_off_by_four"
        else (~(obj_addr + 8)) & MASK,
        0x10: OBJ_FILL if defect == "zero_run_short" else 0,
        0x14: 0,
        0x18: BUCKETS,
        0x1C: case["bucket_addr"],
        0x20: 0,
        0x24: BUCKETS if defect == "mask_wrong" else BUCKETS - 1,
    }
    return events, image


def build(machine, case):
    """The object's fresh fill and the bucket elements' preset words."""
    obj = machine.alloc(OBJ_SIZE)
    for offset in range(0, OBJ_SIZE - 3, 4):
        machine.w32(obj + offset, OBJ_FILL)
    bucket = case["bucket_addr"]
    for number, tag in enumerate(case["elem_tags"]):
        addr = bucket + number * ELEMENT_STRIDE
        if tag == BUCKET_TAG:
            machine.w32(addr, tag)
            machine.w32(addr + 4, CLEAN_WORD + number)
            machine.w32(addr + 8, LIVE_TAIL[0] + number)
        else:
            machine.w32(addr, tag & MASK)
            machine.w32(addr + 4, LIVE_TAIL[1] + number)
            machine.w32(addr + 8, LIVE_TAIL[0] + number)
    return obj


class Rig:
    """Hooks the drain and the bucket setup; everything else is memory."""

    def __init__(self, machine):
        self.events = []
        self.bucket_addr = 0
        machine.hook(DRAIN, self.drain, 0)
        machine.hook(SET_BUCKETS, self.set_buckets, 1)

    def drain(self, machine):
        self.events.append(("drain", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def set_buckets(self, machine):
        count = machine.arg(0) & MASK
        sub = machine.mu.reg_read(UC_X86_REG_ECX)
        machine.w32(sub + 4, count)             # what the real one stores
        machine.w32(sub + 8, self.bucket_addr)  # and where its buckets live
        self.events.append(("set_buckets", sub, count))
        return 0


def fixed_cases():
    """All elements live, mixed element tags, every element dead, and an
    element that reads 4 but carries other words."""
    return [
        {"elem_tags": [BUCKET_TAG] * 4},
        {"elem_tags": [0, BUCKET_TAG, 0x5A5A0000, 4]},
        {"elem_tags": [0, LIST_TAG, 0xFFFFFFFF, 9]},
        {"elem_tags": [BUCKET_TAG, BUCKET_TAG, 0, BUCKET_TAG]},
    ]


def random_case(rng):
    tags = []
    for _ in range(BUCKETS):
        tags.append(rng.choice([BUCKET_TAG, BUCKET_TAG, 0, rng.getrandbits(32)]))
    return {"elem_tags": tags}


def describe(case):
    return f"elems={[t & MASK for t in case['elem_tags']]}"


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    bucket = machine.alloc(BUCKETS * ELEMENT_STRIDE + 16)
    case["bucket_addr"] = bucket
    obj = build(machine, case)
    rig.events = []
    rig.bucket_addr = bucket
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_image = model(case, obj, mutation)

    eax = machine.call(FUNC, ecx=obj, regs={"ebx": EBX_KEEP, "esi": ESI_KEEP,
                                            "edi": EDI_KEEP}, limit=CALL_LIMIT)
    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != obj:
        raise CaseFailure(f"{label}: EAX {eax:#x}, the object is {obj:#x}")
    for offset, want in want_image.items():
        got = machine.r32(obj + offset)
        if got != want & MASK:
            raise CaseFailure(f"{label}: [obj+{offset:#x}] is {got:#x},"
                              f" want {want & MASK:#x}")
    for number, tag in enumerate(case["elem_tags"]):
        addr = bucket + number * ELEMENT_STRIDE
        dead = tag != BUCKET_TAG
        words = element_words(addr, number, dead, mutation)
        for slot in range(3):
            got = machine.r32(addr + 4 * slot)
            if got != words[slot] & MASK:
                raise CaseFailure(f"{label}: element {number} word {slot} is"
                                  f" {got:#x}, want {words[slot] & MASK:#x}")
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, a plain RET wants "
                          f"{EXIT_ESP:#x}")


CLAIMS = (
    "vtable_wrong",
    "tag_not_set",
    "self_link_missing",
    "link_complement_off_by_four",
    "mask_wrong",
    "buckets_arg_wrong",
    "zero_run_short",
    "drain_skipped",
    "list_word_left",
    "reinit_link_wrong",
)


def main():
    parser = argparse.ArgumentParser(description="the Storm hash table constructor")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} hash_table_ctor")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()