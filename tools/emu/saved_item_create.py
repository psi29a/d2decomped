# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c0f20 (saved_item_create) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python saved_item_create.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c0f20

The tracing agent chose the name; items.md's routine table calls it the
saved-item unit constructor, and its callers (FUN_004c20b0 and siblings)
feed it saved-item packets before assigning the result to the cursor.

Calling convention: EBX is a packet block — [ebx+2] a size byte whose minus
8 feeds both readers, [ebx+4] the unit id, [ebx+8] the bitstream buffer —
EAX an already-parsed header pointer (or 0), and three stdcall stack words
(x, y, and a notify gate). With no parsed header it calls saved_item_header_60
on its own first. Then unit_create(id, class from hdr+0, x, y, type 4, mode
from hdr+8) builds the unit; item_read_bitstream(unit, buffer, size-8, 0, 0,
0x60, &err) loads it, and a nonzero err removes the unit from table A
(unit_remove_table_a(id, 4)) and returns 0. On success, when hdr+0xc's bit 1
is set the unit's flag word ([unit+0x14]+0x18) drops bit 1; with the third
stack argument nonzero and that word missing bit 0x10 afterwards, it asks
FUN_00478680 (ECX 0x37, EDX id) about the unidentified item. It returns the
unit or 0.

Hooks: saved_item_header_60, unit_create, item_read_bitstream,
unit_remove_table_a and FUN_00478680 are scripted; FUN_006287a0 (an & mask),
FUN_006280d0/FUN_006280a0 (the flag word's clear/test against unit+0x14) run
natively against a fake unit struct, so the model's flag-word arithmetic is
checked on real code. --mutation-check plants one defect at a time in the
model; fixed cases must catch each mutant. --count defaults to 200 runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4C0F20
HEADER_PARSE = 0x62E410        # saved_item_header_60(buffer, size, 0, out)
UNIT_CREATE = 0x4661C0         # unit_create: ECX id; stack x, y, type, mode
READ_BITSTREAM = 0x62E430      # item_read_bitstream(unit, buffer, bytes, .., err_out)
REMOVE_A = 0x465EE0            # unit_remove_table_a: ECX id, EDX type
NOTIFY = 0x478680              # the unidentified-item query (ECX 0x37, EDX id)
NOTIFY_ECX = 0x37              # what the target passes in ECX to that query
FLAG_WORD_OFF = 0x18           # inside the unit's +0x14 data block
HDR_MODE_OFF = 0x8             # byte the header gives unit_create as the mode
HDR_CLASS_BIT_OFF = 0xC        # its bit 1 gates the flag-word drop
IDENTIFIED_BIT = 0x10          # the flag-bit test on the notify gate


class CaseFailure(Exception):
    pass


class Rig:
    """Scripts the five callees and records each call's arguments."""

    def __init__(self):
        self.header_bytes = bytes(24)       # what the parse hook writes when used
        self.create_result = 0              # what unit_create returns
        self.read_ok = True                 # item_read_bitstream's err_out value
        self.calls = {}

    def reset(self):
        self.calls = {"header": [], "create": [], "read": [], "remove": [], "notify": []}

    def hook_up(self, machine):
        machine.hook(HEADER_PARSE, self._header_parse, 4)
        machine.hook(UNIT_CREATE, self._unit_create, 4)
        machine.hook(READ_BITSTREAM, self._read_bitstream, 7)
        machine.hook(REMOVE_A, self._remove_a, 0)
        machine.hook(NOTIFY, self._notify, 0)

    def _header_parse(self, current):
        out = current.arg(3)
        self.calls["header"].append((current.arg(0), current.arg(1), current.arg(2)))
        current.mu.mem_write(out, self.header_bytes[:24])
        return 0

    def _unit_create(self, current):
        self.calls["create"].append((current.mu.reg_read(UC_X86_REG_ECX),
                                     current.mu.reg_read(UC_X86_REG_EDX),
                                     current.arg(0), current.arg(1),
                                     current.arg(2), current.arg(3)))
        return self.create_result

    def _read_bitstream(self, current):
        self.calls["read"].append((current.arg(0), current.arg(1), current.arg(2),
                                   current.arg(3), current.arg(4), current.arg(5)))
        current.w32(current.arg(6), 0 if self.read_ok else 1)
        return 0

    def _remove_a(self, current):
        self.calls["remove"].append((current.mu.reg_read(UC_X86_REG_ECX),
                                     current.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def _notify(self, current):
        # only CL carries the 0x37 tag; the upper ECX bits are caller leftovers.
        self.calls["notify"].append((current.mu.reg_read(UC_X86_REG_ECX) & 0xFF,
                                     current.mu.reg_read(UC_X86_REG_EDX)))
        return 0


def header_bytes_for(spec):
    """The 24-byte saved-item header the target would read its fields from."""
    raw = bytearray(24)
    raw[0:4] = spec["class_word"].to_bytes(4, "little")
    raw[HDR_MODE_OFF] = spec["mode_byte"] & 0xFF
    raw[HDR_CLASS_BIT_OFF:HDR_CLASS_BIT_OFF + 2] = spec["hdr_c_word"].to_bytes(2, "little")
    return bytes(raw)


def build_case(machine, spec):
    """The fake packet block and (when the unit is created) its data block."""
    case = dict(spec)
    pkt = machine.alloc(0x20)
    buffer_len = spec["size_byte"] - 8
    machine.mu.mem_write(pkt + 0x2, bytes([spec["size_byte"]]))
    machine.w32(pkt + 0x4, spec["unit_id"])
    machine.w32(pkt + 0x8, machine.alloc(buffer_len + 16))
    case["pkt"] = pkt
    case["hdr_ptr"] = 0
    if spec.get("has_header"):
        hdr = machine.alloc(24)
        machine.mu.mem_write(hdr, header_bytes_for(spec))
        case["hdr_ptr"] = hdr
    case["unit"] = None
    case["data"] = None
    if spec["create_ok"]:
        unit = machine.alloc(0x60)
        data = machine.alloc(0x20)
        machine.w32(unit, spec["unit_type"])
        machine.w32(unit + 0x14, data)
        machine.w32(data + FLAG_WORD_OFF, spec["data_flags"])
        case["unit"], case["data"] = unit, data
    return case


def class_bit(case):
    """hdr+0xc's bit 1: the gate on the flag-word drop."""
    return (case["hdr_c_word"] >> 1) & 1


def expected(case, mutation=None):
    """(return value, flags word after the call or None, notify calls list)."""
    create_ok, read_ok = case["create_ok"], case["read_ok"]
    if not read_ok and mutation != "read_fail_continues":
        return 0, None, []                       # the failure path removes and stops here
    ret = case["unit"] if create_ok else 0
    drop = class_bit(case) or mutation == "hdr_class_bit_ignored"
    gate = case["param3"] == 1 or mutation == "param3_gate_dropped"
    test_mask = 0x20 if mutation == "notify_test_bit_is_0x20" else IDENTIFIED_BIT
    after = None
    notified = False
    if create_ok:
        flags = case["data_flags"]
        if drop and case["unit_type"] == 4:
            after = (flags | 2) if mutation == "flag_word_set_inverse" else flags & ~2
        word = after if after is not None else flags
        # the native flag test refuses non-item units, so it reads 0 for them.
        bit_clear = True if case["unit_type"] != 4 else not (word & test_mask)
        notified = class_bit(case) and gate and (bit_clear != (mutation == "notify_flag_inverted"))
    else:
        # the flag helpers see a null unit and do nothing; the test still reads 0.
        notified = class_bit(case) and gate
    if mutation == "notify_requires_unit":
        notified = notified and create_ok
    return ret, after, [(NOTIFY_ECX, case["unit_id"])] if notified else []


def expected_records(case, mutation=None):
    """The per-channel records the rig must show for this case."""
    size_bytes = case["size_byte"] - 8
    header_calls = [] if case.get("has_header") else [(case["pkt"] + 8, size_bytes, 0)]
    mode_byte = case["hdr_c_word"] & 0xFF if mutation == "mode_arg_from_hdr_c" else case["mode_byte"]
    x, y = case["x"], case["y"]
    if mutation == "xy_swapped":
        x, y = y, x
    create_calls = [(case["unit_id"], case["class_word"], x, y, 4, mode_byte)]
    read_calls = [(case["unit"] if case["create_ok"] else 0,
                   case["pkt"] + 8, size_bytes, 0, 0, 0x60)]
    if not case["read_ok"]:
        remove_calls = [(case["unit_id"], 4)]
        if mutation == "remove_a_args_swapped":
            remove_calls = [(4, case["unit_id"])]
    else:
        remove_calls = []
    return header_calls, create_calls, read_calls, remove_calls


def run_case(machine, rig, case, mutation=None):
    want_ret, want_flags, want_notify = expected(case, mutation)
    rig.reset()
    eax = machine.call(ADDR, case["x"], case["y"], case["param3"],
                       regs={"ebx": case["pkt"], "eax": case["hdr_ptr"]}, limit=4000)
    if eax != want_ret:
        raise CaseFailure(f"unit {case['unit_id']:#x}: eax {eax:#x} != return {want_ret!r}")
    exp_header, exp_create, exp_read, exp_remove = expected_records(case, mutation)
    for name, got, want in (("header", rig.calls["header"], exp_header),
                            ("create", rig.calls["create"], exp_create),
                            ("read", rig.calls["read"], exp_read),
                            ("remove", rig.calls["remove"], exp_remove)):
        if got != want:
            raise CaseFailure(f"{name} calls differ:\n  got  {got}\n  want {want}")
    if rig.calls["notify"] != want_notify:
        raise CaseFailure(f"notify calls {rig.calls['notify']} != {want_notify}")
    if want_flags is not None and machine.r32(case["data"] + FLAG_WORD_OFF) != want_flags:
        raise CaseFailure("flag word differs")


def run_case_now(machine, rig, spec, mutation=None):
    case = build_case(machine, spec)
    rig.header_bytes = header_bytes_for(spec) if not spec.get("has_header") else b""
    rig.create_result = case["unit"] or 0
    rig.read_ok = spec["read_ok"]
    run_case(machine, rig, case, mutation=mutation)


FIXED_SPECS = [
    ("parsed_header_plain", {"has_header": True, "size_byte": 24, "unit_id": 0x123, "class_word": 0x67,
                             "mode_byte": 7, "hdr_c_word": 0x334, "x": 0x1234, "y": 0x5678,
                             "param3": 0, "unit_type": 4, "data_flags": 0x17,
                             "read_ok": True, "create_ok": True}),
    ("header_parse_path", {"has_header": False, "size_byte": 24, "unit_id": 0x123,
                           "class_word": 0x67, "mode_byte": 7, "hdr_c_word": 0x337,
                           "x": 0x1234, "y": 0x5678, "param3": 0, "unit_type": 4,
                           "data_flags": 0x15, "read_ok": True, "create_ok": True}),
    ("class_bit_clears_flag", {"has_header": True, "size_byte": 24, "unit_id": 0x456, "class_word": 0x67,
                               "mode_byte": 7, "hdr_c_word": 0x337, "x": 0x1234, "y": 0x5678,
                               "param3": 0, "unit_type": 4, "data_flags": 0x07,
                               "read_ok": True, "create_ok": True}),
    ("notify_unidentified", {"has_header": True, "size_byte": 24, "unit_id": 0x789, "class_word": 0x67,
                             "mode_byte": 7, "hdr_c_word": 0x337, "x": 0x1234, "y": 0x5678,
                             "param3": 1, "unit_type": 4, "data_flags": 0x26,
                             "read_ok": True, "create_ok": True}),
    ("notify_skipped_identified", {"has_header": True, "size_byte": 24, "unit_id": 0x111, "class_word": 0x67,
                                   "mode_byte": 7, "hdr_c_word": 0x337, "x": 0x1234,
                                   "y": 0x5678, "param3": 1, "unit_type": 4,
                                   "data_flags": 0x36, "read_ok": True, "create_ok": True}),
    ("silent_when_param3_zero", {"has_header": True, "size_byte": 24, "unit_id": 0x222, "class_word": 0x67,
                                 "mode_byte": 7, "hdr_c_word": 0x337, "x": 0x1234,
                                 "y": 0x5678, "param3": 0, "unit_type": 4,
                                 "data_flags": 0x06, "read_ok": True, "create_ok": True}),
    ("read_fail", {"has_header": True, "size_byte": 24, "unit_id": 0x333, "class_word": 0x67,
                   "mode_byte": 7, "hdr_c_word": 0x337, "x": 0x1234, "y": 0x5678,
                   "param3": 1, "unit_type": 4, "data_flags": 0x15, "read_ok": False,
                   "create_ok": True}),
    ("null_unit", {"has_header": True, "size_byte": 24, "unit_id": 0x444, "class_word": 0x67,
                   "mode_byte": 7, "hdr_c_word": 0x337, "x": 0x1234, "y": 0x5678,
                   "param3": 1, "unit_type": 4, "data_flags": 0, "read_ok": True,
                   "create_ok": False}),
    ("non_item_unit", {"has_header": True, "size_byte": 24, "unit_id": 0x555, "class_word": 0x67,
                       "mode_byte": 7, "hdr_c_word": 0x337, "x": 0x1234, "y": 0x5678,
                       "param3": 1, "unit_type": 3, "data_flags": 0x15, "read_ok": True,
                       "create_ok": True}),
]


MUTATIONS = [
    "hdr_class_bit_ignored",     # the hdr+0xc bit-1 gate around the flag drop goes away
    "flag_word_set_inverse",     # the flag word gains bit 1 instead of losing it
    "notify_test_bit_is_0x20",   # the unidentified test looks at bit 5 instead of 4
    "param3_gate_dropped",       # the notify fires without the third stack argument
    "notify_flag_inverted",      # the notify fires exactly when bit 0x10 is set
    "notify_requires_unit",      # a null unit never reaches the query at all
    "read_fail_continues",       # a failed bitstream read still returns the unit
    "remove_a_args_swapped",     # table A removal gets type and id the other way round
    "mode_arg_from_hdr_c",       # unit_create's mode comes from hdr+0xc's low byte
    "xy_swapped",                # the x and y stack arguments exchange places
]


def random_spec(rng):
    spec = {"size_byte": rng.randrange(9, 40), "unit_id": rng.randrange(1 << 16),
            "class_word": rng.randrange(1 << 24), "mode_byte": rng.randrange(256),
            "hdr_c_word": rng.randrange(1 << 16), "x": rng.randrange(1 << 16),
            "y": rng.randrange(1 << 16), "param3": rng.randrange(2),
            "unit_type": rng.choice([4, 4, 4, 3]),
            "data_flags": rng.choice([rng.randrange(1 << 8), 0x15, 0x26, 0x36, 0x07, 0x06]),
            "read_ok": rng.random() < 0.85, "create_ok": rng.random() < 0.9,
            "has_header": rng.random() < 0.85}
    return spec


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    rig = Rig()
    rig.hook_up(machine)

    specs = [(label, dict(spec)) for label, spec in FIXED_SPECS]
    rng = random.Random(args.seed)
    while len(specs) < args.count:
        specs.append(("random", random_spec(rng)))

    failures = 0
    for index, (label, spec) in enumerate(specs):
        try:
            run_case_now(machine, rig, spec)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} ({label}): FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (_, spec) in enumerate(specs):
                try:
                    run_case_now(machine, rig, spec, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(FIXED_SPECS):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()