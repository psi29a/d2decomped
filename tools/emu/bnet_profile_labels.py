# SPDX-License-Identifier: GPL-3.0-or-later
r"""bnet_profile_labels against game.exe (FUN_00443d50).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u bnet_profile_labels.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00443d50

FUN_00443d50 labels the Battle.net profile box (chatdlg.md:145 "The profile":
entries 0x8b..0x8e and 0x92 with strings 0x1493, 0x1494, 0x1496, 0x1497 and
0x1492 - Name, Gender, Location, Description and PLAYER PROFILE; 0x1495 is
skipped). Callers FUN_00445a80 at 0x445bdd and FUN_00445c70 at 0x445dcc (E8
byte scan of .text on 2026-12-24). No arguments, plain RET through a tail
jump. The disassembly (0x443d50..0x443e09) runs five identical triples:

- FUN_004f93c0 - the record processor of char-create-table.md:177 - with the
  label record at 0x70e860, 0x70e890, 0x70e8c0, 0x70e8f0 and 0x70e9b0; its
  answer is stored to DAT_00798c90, c94, c98, c9c and ca8 (note the gap).
- FUN_00524a30 - the TBL string lookup - with the id 0x1493, 0x1494, 0x1496,
  0x1497 or 0x1492.
- FUN_004fd060 (ECX the stored entry, EDX the string) sets the label's text;
  the fifth call is a tail jump, so the function returns its answer.

The oracle hooks the three callees, feeding queued entry and string pointers
and a sentinel from the last one, pre-sets the five globals per case and
reads them back. Observables: the event trace (each lookup's record address,
each string id, each set_text pair), the final EAX, the five globals and
kept EBX/ESI/EDI plus ESP. Ten mutants - `lookup_skipped`, `string_ids_wrong`,
`entry_order_swapped`, `string_order_reversed`, `set_text_args_swapped`,
`last_record_stride_wrong`, `a8_left_alone`, `preset_kept`,
`return_not_forwarded` and `first_triple_dropped` - each diverge on the fixed
case (the self-check proves it) and are caught at the default count and at
`--count 1`. Checks game.exe only.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EDX, UC_X86_REG_ECX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x443D50                 # bnet_profile_labels: no arguments, plain RET

RECORD_PROC = 0x4F93C0          # the record processor; pops its own word
STRING_GET = 0x524A30           # the TBL string lookup; ECX the id
LABEL_SET = 0x4FD060            # sets a control's text; ECX, EDX

RECORD_ARGS = (0x70E860, 0x70E890, 0x70E8C0, 0x70E8F0, 0x70E9B0)
STRING_IDS = (0x1493, 0x1494, 0x1496, 0x1497, 0x1492)   # 0x1495 skipped
GLOBAL_BASE = 0x798C90          # c90, c94, c98, c9c ... and ca8 (a gap)
GLOBAL_STRIDE = 4
LAST_GLOBAL = 0x798CA8

MASK = 0xFFFFFFFF
SET_RET = 0x5A5A0001            # what the label setter answers; lands in EAX
PRESET_FILL = 0xC0C0C000

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

# call() with no stack arguments leaves the return word at BASE - 4; a plain
# RET ends four bytes above it.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4

CALL_LIMIT = 500


class CaseFailure(Exception):
    pass


def model(case, defect=None):
    """The events, the final EAX and the globals; a claim bends one."""
    entries = list(case["entries"])
    strings = list(case["strings"])
    ids = list(STRING_IDS)
    records = list(RECORD_ARGS)
    if defect == "string_ids_wrong":
        ids[2], ids[3] = ids[3], ids[2]
    if defect == "last_record_stride_wrong":
        records[4] = 0x70E920
    if defect == "entry_order_swapped":
        entries[1], entries[2] = entries[2], entries[1]
    if defect == "string_order_reversed":
        strings.reverse()

    triples = []
    for index in range(5):
        entry, text = entries[index], strings[index]
        if defect == "set_text_args_swapped":
            entry, text = text, entry
        triples.append([("lookup", records[index]), ("string", ids[index]),
                        ("set_text", entry, text)])
    if defect == "first_triple_dropped":
        triples = triples[1:]
    if defect == "lookup_skipped":
        for triple in triples:
            triple.pop(0)

    events = [event for triple in triples for event in triple]
    addresses = [GLOBAL_BASE + GLOBAL_STRIDE * i for i in range(4)] + [LAST_GLOBAL]
    if defect == "preset_kept":
        wants = {address: case["preset"][i] for i, address in enumerate(addresses)}
    else:
        stored = triples[1:] if defect == "first_triple_dropped" else triples
        offset = 1 if defect == "first_triple_dropped" else 0
        wants = {address: case["preset"][i] for i, address in enumerate(addresses)}
        for index, triple in enumerate(stored):
            wants[addresses[index + offset]] = triple[-1][1]
        if defect == "a8_left_alone":
            wants[LAST_GLOBAL] = case["preset"][4]
    eax = SET_RET if defect != "return_not_forwarded" else 1
    return events, eax, wants


def build(machine, case):
    """Pre-set the five globals so a missed write shows."""
    for index in range(4):
        machine.w32(GLOBAL_BASE + GLOBAL_STRIDE * index, case["preset"][index])
    machine.w32(LAST_GLOBAL, case["preset"][4])


class Rig:
    """Feeds queued pointers to the three callees and records every call."""

    def __init__(self, machine):
        self.events = []
        self.entries = []
        self.strings = []
        machine.hook(RECORD_PROC, self.lookup, 1)
        machine.hook(STRING_GET, self.string_get, 0)
        machine.hook(LABEL_SET, self.label_set, 0)

    def lookup(self, machine):
        self.events.append(("lookup", machine.arg(0) & MASK))
        return self.entries.pop(0)

    def string_get(self, machine):
        self.events.append(("string", machine.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return self.strings.pop(0)

    def label_set(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX) & MASK
        edx = machine.mu.reg_read(UC_X86_REG_EDX) & MASK
        self.events.append(("set_text", ecx, edx))
        return SET_RET


def fixed_cases():
    """The one straight-line run; the entries and strings vary per case."""
    return [{"seed": 0}]


def random_case(rng):
    return {"seed": rng.getrandbits(31)}


def prepare(machine, case):
    """Fresh entry and string pointers and preset globals from the case seed."""
    case["entries"] = [machine.alloc(0x20) for _ in range(5)]
    case["strings"] = [machine.alloc(0x20) for _ in range(5)]
    case["preset"] = [(PRESET_FILL + case["seed"] * 7 + i * 0x101) & MASK
                      for i in range(5)]


def describe(case):
    return f"seed={case['seed']}"


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    prepare(machine, case)
    build(machine, case)
    rig.events = []
    rig.entries = list(case["entries"])
    rig.strings = list(case["strings"])
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax, want_globals = model(case, mutation)

    eax = machine.call(FUNC, limit=CALL_LIMIT,
                       regs={"esi": ESI_KEEP, "edi": EDI_KEEP,
                             "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")
    for address, want in sorted(want_globals.items()):
        got = machine.r32(address)
        if got != want:
            raise CaseFailure(
                f"{label}: global {address:#x} is {got:#x}, model says {want:#x}")
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, plain RET wants {EXIT_ESP:#x}")


CLAIMS = (
    "lookup_skipped",
    "string_ids_wrong",
    "entry_order_swapped",
    "string_order_reversed",
    "set_text_args_swapped",
    "last_record_stride_wrong",
    "a8_left_alone",
    "preset_kept",
    "return_not_forwarded",
    "first_triple_dropped",
)


def main():
    parser = argparse.ArgumentParser(description="the profile box's labels")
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
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} bnet_profile_labels")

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