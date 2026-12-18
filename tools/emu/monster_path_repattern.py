"""monster_path_repattern — game.exe 1.14d, FUN_00649ff0 (230 bytes).

    cd tools/emu && .venv/bin/python monster_path_repattern.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00649ff0

The gated repattern, the sibling of unit_path_repattern (FUN_00649ca0,
collision.md:1192): two stack words (unit, flag), RET 8. A non-zero flag
returns at once with the incoming EAX. A null unit or a unit type other
than 1 runs the abort trio (code 0x542, site 0x64a016). The path record
at unit +0x2c must exist and carry the stamp bits 0x8000 at +0x4c — the
3 by 3 rectangle quests-act1.md:450 gives for FUN_00649f70 — or the call
returns with EAX carrying the type word the load at 0x64a005 left.

Reading (Disasm 0x649ff0 0x64a0d6, 2026-12-18):

- The pattern: FUN_00620510 (the size, RET 4) feeds FUN_00648580
  (unit_path_pattern, unit + SizeX, RET 8) — the pair collision.md:1192
  gives for the sibling, except the size comes from the getter here, not
  from the path's +0x44. Then FUN_00463860 (thiscall ECX the unit, plain
  RET: the MonStats BaseId class, monster-ai.md:801) answers; a signed
  class below the MonStats count at [0x744304 + 0xa80] that is 0x26,
  0x9d, 0x9e or 0x13f overrides the pattern to 5.
- With a room (FUN_00620bb0, unit_roomtype, RET 4): FUN_00649560
  (unit, 1) lifts the old stamp, the pattern stores at path +0x48 (the
  record reloaded from the unit), FUN_00648c30 (path_restamp_bits, RET 8)
  stores the bits 0x100, and FUN_00649400 (unit_stamp_by_type, RET 4)
  answers the return. With no room the store and the 0x100 restamp run
  alone and the restamp's answer is the return.
- The pop counts ride the POP EBX / POP EDI / POP ESI / POP EBP balance:
  the size getter RET 4 over the unit, the pattern RET 8 over the pair,
  the class getter plain RET, the room lookup RET 4, the lift RET 8, the
  restamp RET 8 and the stamp RET 4; the function itself RET 8 over its
  two words.

Callers: FUN_004aedd0 (client_monster_init, names.tsv:1216) at 0x4aeedc
pushes (unit, 0) — client-monster-init.md:18 — and the client's
MonsterMessage (FUN_004aff60, path.md:103) at 0x4affa8 pushes (unit, 0)
for the unit states 0x8 and 0x9 excepted; both discard the answer.
tools/emu/client_monster_init.py:391 hooks it as a 2-word stub.

The oracle plants a 0x40-byte unit and a 0x60-byte path record at fixed
heap addresses, points 0x744304 at a block whose +0xa80 word is the
planted MonStats count, hooks the abort trio and the seven callees — each
answering a planted value and popping its own args — runs the function
and claims the ordered call log, the EAX (the incoming sentinel on the
flag gate, the type word on the two record gates) and the path record:
the pattern word at +0x48 as the model stored it, the bits at +0x4c and
the rest of the record untouched.

`--mutation-check` flips one expectation per defect, walking the fixed
list first so `--count 1` reaches it.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x649FF0
STOCK = bytes.fromhex("558BEC837D0C000F85D5000000568B750885F674078B0683F801741F68420500")
assert len(STOCK) == 32, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
ADDRESS_CALL = 0x408090       # FUN_00408090: hands back the call site that pushed it
REPORT = 0x408A60             # FUN_00408a60: the diagnostic
TEXT = 0x6CC837               # DAT_006cc837, the empty string the diagnostic takes
FATAL_EXIT = 0x681E09         # FUN_00681e09, exit(-1)
SIZE_GET = 0x620510           # the unit size, RET 4 (collision.md:1175, :1217)
PATTERN = 0x648580            # unit_path_pattern (unit, SizeX), RET 8
CLASS_GET = 0x463860          # the MonStats BaseId class, thiscall ECX, plain RET
ROOMTYPE = 0x620BB0           # unit_roomtype: the unit alone, RET 4
LIFT = 0x649560               # the stamp lift (unit, 1), RET 8
RESTAMP = 0x648C30            # path_restamp_bits (path, bits), RET 8
STAMP = 0x649400              # unit_stamp_by_type, RET 4
ABORT_CODE = 0x542            # the assert code the type gate pushes
ABORT_SITE = 0x64A016         # the site the address call hands back
CLASS_SET = (0x26, 0x9D, 0x9E, 0x13F)   # the classes whose pattern becomes 5
OVERRIDE = 5
EAX_SENT = 0xABCDEF00         # the EAX the untouched returns must keep
UNIT_MEM = emu.HEAP + 0x60000  # the fake unit (0x40 bytes planted)
PATH_MEM = emu.HEAP + 0x70000  # the fake path record (0x60 bytes planted)
TABLES = emu.HEAP + 0x80000    # the block behind 0x744304 (+0xa80 the count)
UNIT_TYPE = 0x00              # the unit type word
UNIT_PATH = 0x2C              # the unit's path record pointer
PATH_PATTERN = 0x48           # the pattern word the function stores
PATH_BITS = 0x4C              # the stamp bits the gate reads


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""

    def __init__(self, code):
        super().__init__(f"exit {code:#x}")
        self.code = code


def _u32(v):
    return v & MASK


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator running the function with the abort trio hooked and the
    seven callees answered by recorders: each pops its own args (the RET 4
    / RET 8 split between the size getter and the pattern pick, the plain-RET
    class thiscall) and hands back a planted value."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"head bytes the oracle reads")
        machine.hook(ADDRESS_CALL, self._address, 0)
        machine.hook(REPORT, self._report, 0)
        machine.hook(FATAL_EXIT, self._exit, 0)
        machine.hook(SIZE_GET, self._size, 1)
        machine.hook(PATTERN, self._pattern, 2)
        machine.hook(CLASS_GET, self._class, 0)
        machine.hook(ROOMTYPE, self._roomtype, 1)
        machine.hook(LIFT, self._lift, 2)
        machine.hook(RESTAMP, self._restamp, 2)
        machine.hook(STAMP, self._stamp, 1)

    def _address(self, e):
        """FUN_00408090: the pushed code and the call site it hands back."""
        site = _u32(e.r32(e.mu.reg_read(UC_X86_REG_ESP)))
        self.log.append(("address", _u32(e.arg(0)), site))
        return site

    def _report(self, e):
        """FUN_00408a60: the text and the site, and 0."""
        self.log.append(("report", _u32(e.arg(0)), _u32(e.arg(1))))
        return 0

    def _exit(self, e):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.log.append(("exit", _u32(e.arg(0))))
        raise Fatal(_u32(e.arg(0)))

    def _size(self, e):
        """FUN_00620510: the unit, then the planted size."""
        self.log.append(("size", _u32(e.arg(0))))
        return _u32(self.cfg["size"])

    def _pattern(self, e):
        """FUN_00648580: the unit and the size answer, then the planted pattern."""
        self.log.append(("pattern", _u32(e.arg(0)), _u32(e.arg(1))))
        return _u32(self.cfg["pattern"])

    def _class(self, e):
        """FUN_00463860: ECX the unit, then the planted MonStats class."""
        self.log.append(("class_query", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.cfg["cls"])

    def _roomtype(self, e):
        """FUN_00620bb0: the unit, then the planted room type."""
        self.log.append(("roomtype", _u32(e.arg(0))))
        return _u32(self.cfg["room"])

    def _lift(self, e):
        """FUN_00649560: the unit and the 1, then the planted lift answer."""
        self.log.append(("lift", _u32(e.arg(0)), _u32(e.arg(1))))
        return _u32(self.cfg["lift_answer"])

    def _restamp(self, e):
        """FUN_00648c30: the path and the bits, then the planted answer —
        on the no-room path its answer is the function's EAX."""
        self.log.append(("restamp", _u32(e.arg(0)), _u32(e.arg(1))))
        return _u32(self.cfg["restamp_answer"])

    def _stamp(self, e):
        """FUN_00649400: the unit; its answer is the function's EAX on the
        room path."""
        self.log.append(("stamp", _u32(e.arg(0))))
        return _u32(self.cfg["stamp_answer"])


def build(machine, rig, seed, **overrides):
    """Plant the unit, the path record and the table block behind 0x744304,
    each patterned so a stray write shows."""
    rng = random.Random(seed)
    cfg = {"type": rng.choice((1, 1, 1, 1, 1, 1, 0, 2, 3)),
           "flag": rng.choice((0, 0, 0, 0, 0, 0, 0, 1, 2)),
           "unit_null": rng.choice((False,) * 11 + (True,)),
           "path_null": rng.choice((False,) * 10 + (True,)),
           "bits": rng.choice((0x8000,) * 8 + (0x0, 0x18000, 0x8001)),
           "size": rng.choice((0, 1, 2, 3, 4, 0xFFFF, 0x7FFFFFFF)),
           "pattern": rng.choice((0, 1, 2, 3, 4, 5, 0x1234)),
           "cls": rng.choice((1, 0x26, 0x9D, 0x9E, 0x13F, 0x27, 0x50,
                              0xFFFF8000, 0, 0x1FF)),
           "count": rng.choice((0x200, 0x200, 0x100, 0x27, 0x9E, 1)),
           "room": rng.choice((0, 0, 0x2A, 1, 0x1234)),
           "lift_answer": rng.choice((0x77, 0x88, 0)),
           "restamp_answer": rng.choice((0x111, 0x222, 0, 0xABCD)),
           "stamp_answer": rng.choice((0x333, 0x444, 0, 0x5150))}
    cfg.update(overrides)
    machine.mu.mem_write(UNIT_MEM, pattern(0x40, seed))
    machine.w32(UNIT_MEM + UNIT_TYPE, _u32(cfg["type"]))
    machine.w32(UNIT_MEM + UNIT_PATH, 0 if cfg["path_null"] else PATH_MEM)
    machine.mu.mem_write(PATH_MEM, pattern(0x60, seed + 1))
    machine.w32(PATH_MEM + PATH_BITS, _u32(cfg["bits"]))
    machine.w32(TABLES + 0xA80, _u32(cfg["count"]))
    machine.w32(0x744304, TABLES)
    return dict(cfg)


def expected(cfg, claim):
    """Replay the gates, the pattern pick, the class override and the two
    stamp branches, one defect planted. Returns (log, eax, exit_code,
    stores): stores is the (want +0x44, want +0x48) pair of the path
    record, a None entry meaning the word keeps its planted value."""
    log = []
    unit = 0 if cfg["unit_null"] else UNIT_MEM
    flag = _u32(cfg["flag"])
    if flag != 0 and claim != "flag_gate_ignored":
        return [], EAX_SENT, None, (None, None)
    typ = _u32(cfg["type"])
    aborts = cfg["unit_null"]
    if not aborts:
        if claim == "type_gate_still_aborts":
            aborts = True
        elif typ != 1 and claim != "type_gate_missing":
            aborts = True
    if aborts:
        code = 0x543 if claim == "abort_code_wrong" else ABORT_CODE
        site = 0x64A011 if claim == "abort_site_wrong" else ABORT_SITE
        text = 0x6CC838 if claim == "report_text_wrong" else TEXT
        return ([("address", code, site), ("report", text, site),
                 ("exit", MASK)], None, MASK, (None, None))
    # past the type gate EAX carries the type word the load left, so the
    # two record gates hand that back, not the incoming sentinel
    typ_eax = _u32(typ)
    if cfg["path_null"] and claim != "path_null_proceeds":
        return [], typ_eax, None, (None, None)
    bits_planted = _u32(cfg["bits"])
    if claim == "stamp_gate_masked":
        gate = (bits_planted & 0xFFFF) == 0x8000
    elif claim == "stamp_gate_inverted":
        gate = bits_planted != 0x8000
    else:
        gate = bits_planted == 0x8000
    if not gate:
        return [], typ_eax, None, (None, None)
    size = _u32(cfg["size"])
    pat = _u32(cfg["pattern"])
    log.append(("size", unit))
    if claim == "pattern_args_swapped":
        log.append(("pattern", size, unit))
    else:
        log.append(("pattern", unit, 0 if claim == "pattern_size_arg_zero" else size))
    if claim != "class_query_skipped":
        log.append(("class_query", unit))
    cls = _u32(cfg["cls"])
    count = _u32(cfg["count"])
    signed = cls - (1 << 32) if cls >= 0x80000000 else cls
    override_set = CLASS_SET
    if claim == "class_set_missing_26":
        override_set = (0x9D, 0x9E, 0x13F)
    elif claim == "class_set_missing_9d_9e":
        override_set = (0x26, 0x13F)
    elif claim == "class_set_missing_13f":
        override_set = (0x26, 0x9D, 0x9E)
    elif claim == "class_set_extra_27":
        override_set = CLASS_SET + (0x27,)
    in_range = 0 <= signed < count
    if claim == "class_count_gate_dropped":
        in_range = True
    stored = pat
    if in_range and cls in override_set and claim != "class_query_skipped":
        stored = 6 if claim == "override_value_wrong" else OVERRIDE
    if claim == "path_null_proceeds":
        return log, _u32(cfg["restamp_answer"]), None, (None, None)
    log.append(("roomtype", unit))
    room = _u32(cfg["room"])
    has_room = room != 0
    if claim == "room_gate_inverted":
        has_room = not has_room
    bits = 0x200 if claim == "restamp_bits_wrong" else 0x100
    restamp_answer = _u32(cfg["restamp_answer"])
    stamp_answer = _u32(cfg["stamp_answer"])
    if has_room:
        if claim != "lift_skipped":
            log.append(("lift", unit, 0 if claim == "lift_args_wrong" else 1))
        if claim != "restamp_skipped":
            log.append(("restamp", PATH_MEM, bits))
        if claim != "stamp_skipped":
            log.append(("stamp", unit))
            eax = stamp_answer if claim != "final_eax_wrong" else restamp_answer
        else:
            eax = restamp_answer
    else:
        if claim != "restamp_skipped":
            log.append(("restamp", PATH_MEM, bits))
        eax = 0 if claim == "no_room_eax_wrong" else restamp_answer
    if claim == "stored_pattern_wrong":
        stores = (None, 0)
    elif claim == "store_slot_wrong":
        stores = (stored, None)
    else:
        stores = (None, stored)
    return log, eax, None, stores


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    rig.cfg = cfg
    unit_b = machine.read(UNIT_MEM, 0x40)
    path_b = machine.read(PATH_MEM, 0x60)
    b44, b48 = machine.r32(PATH_MEM + 0x44), machine.r32(PATH_MEM + PATH_PATTERN)
    ended, code, eax = "return", None, None
    unit = 0 if cfg["unit_null"] else UNIT_MEM
    try:
        eax = machine.call(FUNC, unit, _u32(cfg["flag"]), limit=CALL_LIMIT,
                           regs={"eax": EAX_SENT})
    except Fatal as err:
        ended, code = "exit", err.code
    if ended == "return":
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}")
    want_log, want_eax, want_code, stores = expected(cfg, claim)
    if rig.log != want_log:
        raise CaseFailure(f"call log: got {rig.log} want {want_log}")
    if ended == "exit":
        if want_code is None:
            raise CaseFailure(f"the run exited ({code:#x}) but the model answers {want_eax}")
        if code != want_code:
            raise CaseFailure(f"exit code: got {code:#x} want {want_code:#x}")
    else:
        if want_code is not None:
            raise CaseFailure(f"the model exits ({want_code:#x}) but the run answers {_u32(eax):#x}")
        if _u32(eax) != want_eax:
            raise CaseFailure(f"eax: got {_u32(eax):#x} want {want_eax}")
    if machine.read(UNIT_MEM, 0x40) != unit_b:
        raise CaseFailure("the unit record changed")
    want_path = bytearray(path_b)
    want_path[0x44:0x48] = struct.pack("<I", _u32(b44 if stores[0] is None else stores[0]))
    want_path[0x48:0x4C] = struct.pack("<I", _u32(b48 if stores[1] is None else stores[1]))
    if machine.read(PATH_MEM, 0x60) != bytes(want_path):
        raise CaseFailure("the path record does not match the model: "
                          f"+0x44 got {machine.r32(PATH_MEM + 0x44):#x} "
                          f"want {_u32(b44 if stores[0] is None else stores[0]):#x}, "
                          f"+0x48 got {machine.r32(PATH_MEM + PATH_PATTERN):#x} "
                          f"want {_u32(b48 if stores[1] is None else stores[1]):#x}")
    return cfg


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


FIXED = [
    ("flag_nonzero", {"unit_null": False, "path_null": False,
                      "flag": 1, "type": 1, "bits": 0x8000, "size": 3,
                      "pattern": 2, "cls": 0x26, "count": 0x200, "room": 0x2A,
                      "restamp_answer": 0x111, "stamp_answer": 0x444}),
    ("stamp_gate_high_bit", {"unit_null": False, "path_null": False,
                             "type": 1, "flag": 0, "bits": 0x18000, "size": 1,
                             "pattern": 1, "cls": 0x50, "count": 0x200, "room": 0x2A,
                             "restamp_answer": 0x111, "stamp_answer": 0x333}),
    ("null_unit", {"unit_null": True, "path_null": False,
                   "flag": 0, "type": 1, "bits": 0x8000}),
    ("null_path", {"unit_null": False, "type": 1, "flag": 0,
                   "path_null": True, "bits": 0x8000}),
    ("abort_type_zero", {"unit_null": False, "path_null": False,
                         "type": 0, "flag": 0, "bits": 0x8000, "size": 1,
                         "pattern": 1, "cls": 1, "count": 0x200, "room": 0}),
    ("room_override_26", {"unit_null": False, "path_null": False,
                          "type": 1, "flag": 0, "bits": 0x8000, "size": 3,
                          "pattern": 2, "cls": 0x26, "count": 0x200, "room": 0x2A,
                          "restamp_answer": 0x111, "stamp_answer": 0x444}),
    ("room_no_override", {"unit_null": False, "path_null": False,
                          "type": 1, "flag": 0, "bits": 0x8000, "size": 1,
                          "pattern": 1, "cls": 0x50, "count": 0x200, "room": 0x2A,
                          "restamp_answer": 0x111, "stamp_answer": 0x333}),
    ("no_room", {"unit_null": False, "path_null": False,
                 "type": 1, "flag": 0, "bits": 0x8000, "size": 2, "pattern": 3,
                 "cls": 0x50, "count": 0x200, "room": 0,
                 "restamp_answer": 0x222, "stamp_answer": 0x333}),
    ("class_negative", {"unit_null": False, "path_null": False,
                        "type": 1, "flag": 0, "bits": 0x8000, "size": 1,
                        "pattern": 4, "cls": 0xFFFF8000, "count": 0x200, "room": 0,
                        "restamp_answer": 0x111, "stamp_answer": 0x222}),
    ("class_at_count", {"unit_null": False, "path_null": False,
                        "type": 1, "flag": 0, "bits": 0x8000, "size": 1,
                        "pattern": 2, "cls": 0x26, "count": 0x26, "room": 0x2A,
                        "restamp_answer": 0x111, "stamp_answer": 0x333}),
    ("override_9d", {"unit_null": False, "path_null": False,
                     "type": 1, "flag": 0, "bits": 0x8000, "size": 2,
                     "pattern": 1, "cls": 0x9D, "count": 0x200, "room": 0,
                     "restamp_answer": 0x111, "stamp_answer": 0x222}),
    ("override_13f", {"unit_null": False, "path_null": False,
                      "type": 1, "flag": 0, "bits": 0x8000, "size": 4,
                      "pattern": 0, "cls": 0x13F, "count": 0x200, "room": 0x2A,
                      "restamp_answer": 0x111, "stamp_answer": 0x333}),
    ("class_27_keeps", {"unit_null": False, "path_null": False,
                        "type": 1, "flag": 0, "bits": 0x8000, "size": 3,
                        "pattern": 2, "cls": 0x27, "count": 0x200, "room": 0x2A,
                        "restamp_answer": 0x111, "stamp_answer": 0x444}),
]

CLAIMS = [
    "flag_gate_ignored", "type_gate_missing", "type_gate_still_aborts",
    "abort_code_wrong", "abort_site_wrong", "report_text_wrong",
    "path_null_proceeds", "stamp_gate_inverted", "stamp_gate_masked",
    "pattern_size_arg_zero", "pattern_args_swapped", "class_query_skipped",
    "class_count_gate_dropped", "class_set_missing_26", "class_set_missing_9d_9e",
    "class_set_missing_13f", "class_set_extra_27", "override_value_wrong",
    "room_gate_inverted", "lift_skipped", "lift_args_wrong", "stored_pattern_wrong",
    "store_slot_wrong", "restamp_bits_wrong", "restamp_skipped", "stamp_skipped",
    "final_eax_wrong", "no_room_eax_wrong",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261218)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, rig, 500_470 + index * 83, **over)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, rig, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00649ff0 monster_path_repattern")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_470 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {500_470 + probe * 83})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_470 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00649ff0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()