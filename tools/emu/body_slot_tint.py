# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00483a70 (the body-slot tint draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python body_slot_tint.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00483a70

FUN_00483a70 draws the verdict tint over one equipment slot's 20-byte record
(the caller FUN_004844a0, the body-slot highlight, d2common-items.md:19). It
is fastcall with no stack arguments and a plain RET: EAX the record pointer,
EDI the verdict kind. Kind 2 draws nothing. Otherwise it reads the signed dwords
at +0 (x) and +8 (y); either one negative or at or past the screen size -
[0x7a5220] wide, [0x7a521c] high - draws nothing; else it takes the palette
byte DAT_007bcad8[kind] and calls the rect helper FUN_0046efd0 with x in ECX, y
in EDX, the record's +0x10 byte in EAX and on the stack that byte, the +0x11
byte, the colour and 0. ESI is saved across the call. d2common_inventory_ui.py
hooks it as a callee of FUN_004844a0 ("draw_body"); no shipped oracle executes
this body, so this harness does: it plants the record, the screen sizes and the
palette bytes, runs the real function with the rect helper hooked and logged,
and checks the ordered draw (or its absence), the untouched record bytes, ESI
restored to its incoming sentinel and the stack back where it started.

Mutants, each on the model side only: kind 2 expected drawn anyway; the screen
bounds expected inclusive of their edges; the negative coordinates expected
drawn past them; the colour expected from palette entry 0 whatever the kind;
the height byte expected at +0x12 instead of +0x11; ESI expected clobbered.
Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x483A70
RECT_G = 0x46EFD0                   # rect helper (ECX x, EDX y, EAX w; stack h, colour, 0), ret 0xc
WIDTH_G = 0x7A5220                  # the screen width bound
HEIGHT_G = 0x7A521C                 # the screen height bound
PALETTE_G = 0x7BCAD8                # one palette byte per verdict kind
RECORD_SIZE = 20

M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine and the log of ordered rect calls."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(RECT_G, self.rect, 4)

    def rect(self, machine):
        entry = ("rect",
                 machine.mu.reg_read(emu.UC_X86_REG_ECX) & M32,
                 machine.mu.reg_read(emu.UC_X86_REG_EDX) & M32,
                 machine.arg(0) & M32,
                 machine.arg(1) & M32,
                 machine.arg(2) & M32,
                 machine.arg(3) & M32)
        self.log.append(entry)
        return 0


def plant(machine, case):
    """A junk-filled record with the case's fields; screen sizes and palette bytes."""
    record = case["record"]
    blob = bytearray()
    for index in range(RECORD_SIZE // 4):
        value = (case["junk"] ^ (index * 0x9E3779B1)) & M32
        blob += value.to_bytes(4, "little")
    machine.mu.mem_write(record, bytes(blob))
    # the record's own words win over the junk fill
    machine.w32(record, case["x"])
    machine.w32(record + 8, case["y"])
    machine.mu.mem_write(record + 0x10, bytes(case["bytes"]))
    machine.w32(HEIGHT_G, case["height"])
    machine.w32(WIDTH_G, case["width"])
    machine.mu.mem_write(PALETTE_G, bytes(bytearray(case["palette"])) + bytes([0x5E] * 8))
    return bytes(machine.read(record, RECORD_SIZE))


def bounds_pass(case, claim):
    width = case["width"] & M32
    height = case["height"] & M32
    x, y = case["x"] & M32, case["y"] & M32
    if claim == "negative_drawn":
        lower = 0
    else:
        lower = s32(x) < 0 or s32(y) < 0
        if lower:
            return False
    upper_x = width if claim != "bounds_inclusive" else width + 1
    upper_y = height if claim != "bounds_inclusive" else height + 1
    return not (s32(x) >= upper_x or s32(y) >= upper_y)


def expected_log(case, record_bytes, claim):
    if case["kind"] == 2 and claim != "kind_two_draws":
        return []
    if not bounds_pass(case, claim):
        return []
    palette = case["palette"]
    index = 0 if claim == "colour_from_entry_zero" else case["kind"] % len(palette)
    colour = palette[index]
    height_byte = record_bytes[0x12] if claim == "height_at_plus_12" else record_bytes[0x11]
    return [("rect", case["x"] & M32, case["y"] & M32, record_bytes[0x10],
             height_byte, colour, 0)]


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    before = plant(machine, case)
    machine.call(FUNC, limit=50_000,
                 regs={"EAX": case["record"], "EDI": case["kind"], "ESI": case["esi"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want_esi = 0 if claim == "esi_clobbered" else case["esi"]
    got_esi = machine.mu.reg_read(emu.UC_X86_REG_ESI) & M32
    if got_esi != (want_esi & M32):
        problems.append(f"ESI {s32(got_esi):#x}, want {s32(want_esi):#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(case, before, claim)
    if rig.log != want_log:
        for index, (got_entry, expect) in enumerate(zip(rig.log, want_log)):
            if got_entry != expect:
                rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in got_entry)
                wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in expect)
                problems.append(f"call {index}: {rendered}, want {wanted}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want_log)}")
    after = bytes(machine.mu.mem_read(case["record"], RECORD_SIZE))
    for index in range(RECORD_SIZE):
        if after[index] != before[index]:
            problems.append(f"record byte {index:#x} is {after[index]:#02x}, want {before[index]:#02x}")
            break
    return problems


def fixed_cases():
    def case(kind, x=5, y=7, width=640, height=480, record_bytes=(0x2A, 0x3B, 0xCC, 0xDD),
             palette=(0x11, 0x7E, 0x90, 0xA0, 0xB0, 0xC0, 0xD0, 0xE0), junk=0xA5A50000, esi=0xABCD1234):
        return {"kind": kind & M32, "x": x & M32, "y": y & M32, "width": width & M32,
                "height": height & M32, "bytes": bytes(record_bytes), "palette": tuple(palette),
                "junk": junk, "esi": esi & M32}

    return [
        case(2),                                                 # kind 2: nothing, bounds irrelevant
        case(1),                                                 # in bounds: the tint with palette entry 1
        case(3, x=0xFFFFFFFF),                                   # a negative x: nothing drawn
        case(0, y=480),                                          # y exactly at the height bound
        case(5, x=640),                                          # x exactly at the width bound
        case(0, x=0, y=0, width=0, record_bytes=(0, 0, 0, 0), esi=0, junk=0),   # everything zeroed
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        width = rng.choice((1, 640, 480, rng.randrange(M32 + 1)))
        height = rng.choice((1, 480, rng.randrange(M32 + 1)))
        cases.append({
            "kind": rng.randrange(8),
            "x": rng.choice((-1, -300, 0, 5, width - 1, width, M32, rng.randrange(M32 + 1))),
            "y": rng.choice((-1, 0, 7, height - 1, height, rng.randrange(M32 + 1))),
            "width": width & M32,
            "height": height & M32,
            "bytes": bytes((rng.randrange(256), rng.randrange(256), rng.randrange(256), rng.randrange(256))),
            "palette": tuple(rng.randrange(256) for _ in range(8)),
            "junk": rng.randrange(M32 + 1),
            "esi": (rng.randrange(M32 + 1) | 1),
        })
    return cases


CLAIMS = ("kind_two_draws", "bounds_inclusive", "negative_drawn", "colour_from_entry_zero",
          "height_at_plus_12", "esi_clobbered")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        case["record"] = machine.alloc(RECORD_SIZE + 16)
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} body_slot_tint")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(rig, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()