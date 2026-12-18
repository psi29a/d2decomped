# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0064bf60 (unit_room_member_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_room_member_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064bf60

FUN_0064bf60 (`0x64bf60..0x64c039`, 218 bytes; EDI the unit, ESI the room,
one stack word the callee pops with `RET 4`) answers whether the unit sits
away from the room's unit list, after gating the unit's position into the
room's rect:

    0064bf67  LEA EAX,[EBP-0x20] / PUSH EAX / PUSH ESI / CALL 0x619730
              ; the room rect copy: FUN_00619730 writes the eight dwords at
              ; room +0x4c into the buffer (a 0 room zeroes it); this
              ; function leaves the buffer unread, so the call decides nothing
    0064bf71  MOV EAX,[EDI] / CMP EAX,2 / JZ ... / CMP EAX,3 / JLE ...
              ; CMP EAX,5 / JLE ... : the unit type at +0. Types 2, 4 and 5
              ; take the position from the dwords at path +0xc and +0x10
              ; (the static fields unit_room_pos_query_61acd0 reads,
              ; names.tsv:640), the path at unit +0x2c dereferenced without
              ; a null test. The other types take path_get_x/path_get_y
              ; (FUN_006488c0/FUN_00648900, the zero-extended words at
              ; path +2/+6, names.tsv:3545) over that path, or 0 and 0 when
              ; it is 0
    0064bfc7  TEST ESI,ESI / JZ 0x64c036       ; a 0 room: internal error 0x2e
    0064bfcb..0064bfea ; the rect gate: room +0x4c/+0x50 the x/y origin,
              ; +0x54/+0x58 the width/height; x and y compare signed against
              ; the origin and against the wrapped origin+size sum; outside,
              ; the internal error 0x2e
    0064bfec  MOV EAX,[ESI+0x74]               ; the room's unit list head,
              ; the list room_has_unit and room_unit_list_sort walk (next at
              ; +0xe8, names.tsv:3582/3579); 0 the list answers 1 at once
    ; the walk: the unit on the list answers, with the stack word 0, 0, and
    ; with a nonzero stack word takes the internal error 0x3c; the walk off
    ; the end answers 1
    ; both fatal paths run the abort trio: PUSH code, FUN_00408090 (which
    ; hands back its call site 0x64c021), FUN_00408a60 with DAT_006cc837
    ; (the empty string), then FUN_00681e09(-1); the code 0x2e arrives
    ; through 0x64c036, the 0x3c through 0x64c01a

Callers (`XrefsTo 0x64bf60` on 2026-12-18): one call site, FUN_0064c2c0 at
0x64c2f5, which passes the stack word 1 after asserting a non-null unit
(its line 0x48) and room (0x49). collision.md:1206 ("Add to the room's
list, `FUN_0064c350`", the names.tsv row `unit_link_in`) describes
`FUN_0064c2c0`: it fails (lines 0x52, 0x57) when `FUN_0064bf60(1)` or
`FUN_00619f60()` gives nothing, pushes the unit on the list the latter
returns (the old head goes to unit +0xe8), runs `FUN_0064c040(unit)`, and
for a player (type 0) or a monster with `FUN_006259b0` = 2 calls
`FUN_00619ee0(room)`. The stack word 1 makes an already-listed unit take
the internal-error path, so the caller's 0x52 branch is unreachable from
this call.

## The oracle

The unit, the room, the path record and up to two foreign list nodes are
planted per run at fixed heap addresses. The rect copy FUN_00619730 is
hooked as a recorder (ret 8, the buffer a dead local), and so are the
abort trio's three callees; path_get_x/path_get_y run as game.exe's own
code. The call runs and the model replays the type split, the position
reads, the signed rect gate, the list walk and the answer against the
ordered call log, the EAX (1 or 0) or the fatal code, and the watched
words, which the function leaves alone.

`--mutation-check` flips one expectation per defect, walking the fixed
list first so `--count 1` reaches it.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x64BF60
STOCK = bytes.fromhex("558bec83ec20538d45e05056e8bfd7fcff"
                      "8b0783f802741f83f8037e0583f8057e15")
assert len(STOCK) == 0x64BF82 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
RECT_COPY = 0x619730          # FUN_00619730: the room rect into the caller's buffer, ret 8
ADDRESS_CALL = 0x408090       # FUN_00408090: hands back the call site that pushed it
REPORT = 0x408A60             # FUN_00408a60: the diagnostic
TEXT = 0x6CC837               # DAT_006cc837, the empty string the diagnostic takes
FATAL_EXIT = 0x681E09         # FUN_00681e09, exit(-1)
REPORT_SITE = 0x64C021        # the site FUN_00408090 hands back on the two fatal paths
GATE_CODE = 0x2E              # the room-null and out-of-rect internal error
MEMBER_CODE = 0x3C            # the already-listed internal error
UNIT = emu.HEAP + 0x10000     # the unit the search looks for
UNIT_SIZE = 0xF0
ROOM = emu.HEAP + 0x20000     # the room
ROOM_SIZE = 0x80
PATH = emu.HEAP + 0x30000     # the unit's path record
PATH_SIZE = 0x20
NODE2 = emu.HEAP + 0x40000    # a foreign list node, head of a longer chain
NODE2_SIZE = 0xF0
NODE3 = emu.HEAP + 0x50000    # a foreign list node, deeper in the chain
NODE3_SIZE = 0xF0
UNIT_TYPE = 0x0
UNIT_PATH = 0x2C
ROOM_X = 0x4C
ROOM_Y = 0x50
ROOM_W = 0x54
ROOM_H = 0x58
ROOM_HEAD = 0x74              # the room's unit list head
ROOM_AFTER_HEAD = 0x78        # a word past the head (the offset mutant reads it)
LINK = 0xE8                   # the list next link, unit and nodes alike
PATH_X = 0x2                  # path_get_x: the zero-extended word
PATH_Y = 0x6                  # path_get_y: the zero-extended word
PATH_SX = 0xC                 # the static x for types 2, 4, 5
PATH_SY = 0x10                # the static y for types 2, 4, 5


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""

    def __init__(self, code):
        super().__init__(f"exit {code:#x}")
        self.code = code


def _u32(v):
    return v & MASK


def _signed(v):
    v &= MASK
    return v - 0x100000000 if v >= 0x80000000 else v


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator running the function with the rect copy and the abort
    trio hooked; path_get_x/path_get_y stay game.exe's own."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"head bytes the oracle reads")
        machine.hook(RECT_COPY, self._rect, 2)
        machine.hook(ADDRESS_CALL, self._address, 0)
        machine.hook(REPORT, self._report, 0)
        machine.hook(FATAL_EXIT, self._exit, 0)

    def _rect(self, e):
        """FUN_00619730: the room; the buffer the copy fills is a dead local."""
        self.log.append(("rect", _u32(e.arg(0))))
        return 0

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


def watched():
    """The dwords the model reads and the post-call compare covers."""
    return [ROOM + ROOM_X, ROOM + ROOM_Y, ROOM + ROOM_W, ROOM + ROOM_H,
            ROOM + ROOM_HEAD, ROOM + ROOM_AFTER_HEAD,
            UNIT + UNIT_TYPE, UNIT + UNIT_PATH, UNIT + LINK,
            NODE2 + LINK, NODE3 + LINK]


def build(machine, rig, seed, **overrides):
    """Plant the unit, the room, the path record and the list nodes."""
    rng = random.Random(seed)
    cfg = {"type": rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 0xFFFFFFFF)),
           "px2": rng.choice((0, 8, 12, 16, 63, 64, 999, 0xFFFF)),
           "px6": rng.choice((0, 8, 12, 16, 63, 64, 999, 0xFFFF)),
           "pxc": rng.choice((8, 12, 999, 0xFFFFFFF0, 0x7FFFFFFF)),
           "pxy": rng.choice((8, 12, 999, 0xFFFFFFF0, 0x7FFFFFFF)),
           "rx": rng.choice((0, 8, 16, 0xFFFFFFF0)),
           "ry": rng.choice((0, 8, 16, 0xFFFFFFF0)),
           "rw": rng.choice((0, 16, 32, 64)),
           "rh": rng.choice((0, 16, 32, 64)),
           "members": rng.choice(((), (UNIT,), (NODE2, UNIT), (NODE2, NODE3),
                                  (NODE3, UNIT), (NODE2, NODE3, UNIT))),
           "flag": rng.choice((0, 1)),
           "room": ROOM}
    cfg.update(overrides)
    if "path" not in cfg:
        kind = _signed(cfg["type"])
        cfg["path"] = PATH if (kind == 2 or 3 < kind <= 5) else rng.choice((0, PATH))
    mu = machine.mu
    mu.mem_write(UNIT, pattern(UNIT_SIZE, seed))
    mu.mem_write(ROOM, pattern(ROOM_SIZE, seed))
    mu.mem_write(NODE2, pattern(NODE2_SIZE, seed))
    mu.mem_write(NODE3, pattern(NODE3_SIZE, seed))
    path = bytearray(pattern(PATH_SIZE, seed))
    struct.pack_into("<H", path, PATH_X, cfg["px2"] & 0xFFFF)
    struct.pack_into("<H", path, PATH_Y, cfg["px6"] & 0xFFFF)
    struct.pack_into("<I", path, PATH_SX, _u32(cfg["pxc"]))
    struct.pack_into("<I", path, PATH_SY, _u32(cfg["pxy"]))
    mu.mem_write(PATH, bytes(path))
    machine.w32(UNIT + UNIT_TYPE, _u32(cfg["type"]))
    machine.w32(UNIT + UNIT_PATH, cfg["path"])
    machine.w32(ROOM + ROOM_X, _u32(cfg["rx"]))
    machine.w32(ROOM + ROOM_Y, _u32(cfg["ry"]))
    machine.w32(ROOM + ROOM_W, _u32(cfg["rw"]))
    machine.w32(ROOM + ROOM_H, _u32(cfg["rh"]))
    members = cfg["members"]
    machine.w32(ROOM + ROOM_HEAD, members[0] if members else 0)
    machine.w32(ROOM + ROOM_AFTER_HEAD, NODE3)
    machine.w32(UNIT + LINK, 0)
    machine.w32(NODE2 + LINK, 0)
    machine.w32(NODE3 + LINK, 0)
    for index, node in enumerate(members):
        machine.w32(node + LINK, members[index + 1] if index + 1 < len(members) else 0)
    return dict(cfg)


def fatal_tail(code, claim):
    """The abort trio's log entries, one defect planted."""
    site = 0x64C01C if claim == "report_site_wrong" else REPORT_SITE
    text = 0 if claim == "report_text_wrong" else TEXT
    exit_code = 0 if claim == "fatal_exit_code_wrong" else MASK
    return [("address", code, site), ("report", text, site), ("exit", exit_code)]


def expected(cfg, claim, state):
    """Replay the copy call, the position reads, the gate, the walk and the
    answer, one defect planted. Returns (log, eax, exit_code): the eax on
    the return paths, the exit code on the fatal one (the internal-error
    code rides the address log entry)."""
    room = cfg["room"]
    log = [] if claim == "rect_copy_not_called" else [("rect", room)]
    kind = _signed(state[UNIT + UNIT_TYPE])
    if claim == "normal_types_special":
        special = True
    elif claim == "special_types_normal":
        special = False
    elif claim == "type_three_is_special":
        special = kind == 2 or kind == 3 or 3 < kind <= 5
    elif claim == "type_above_five_is_special":
        special = kind == 2 or 3 < kind <= 5 or kind > 5
    elif claim == "type_two_is_normal":
        special = kind in (4, 5)
    else:
        special = kind == 2 or 3 < kind <= 5
    if special:
        x, y = _u32(cfg["pxc"]), _u32(cfg["pxy"])
    elif state[UNIT + UNIT_PATH] == 0:
        if claim == "null_path_fatal":
            return log + fatal_tail(GATE_CODE, claim), None, MASK
        x = y = 0
    else:
        x, y = cfg["px2"] & 0xFFFF, cfg["px6"] & 0xFFFF
    if room == 0:
        if claim == "room_null_ignored":
            return log, 1, None
        code = MEMBER_CODE if claim == "gate_code_wrong" else GATE_CODE
        return log + fatal_tail(code, claim), None, MASK
    rx_u, ry_u = state[ROOM + ROOM_X], state[ROOM + ROOM_Y]
    rw_u, rh_u = state[ROOM + ROOM_W], state[ROOM + ROOM_H]
    code = MEMBER_CODE if claim == "gate_code_wrong" else GATE_CODE
    if claim == "unsigned_bounds":
        inside = (x >= rx_u and x < _u32(rx_u + rw_u)
                  and y >= ry_u and y < _u32(ry_u + rh_u))
        if not inside:
            return log + fatal_tail(code, claim), None, MASK
    else:
        rx, ry = _signed(rx_u), _signed(ry_u)
        x_hi = _signed(_u32(rx_u + rw_u))
        y_hi = _signed(_u32(ry_u + rh_u))
        xs, ys = _signed(x), _signed(y)
        if claim != "x_lower_loose" and xs < rx:
            return log + fatal_tail(code, claim), None, MASK
        if claim != "x_upper_loose" and xs >= x_hi:
            return log + fatal_tail(code, claim), None, MASK
        if claim != "y_bounds_loose" and ys < ry:
            return log + fatal_tail(code, claim), None, MASK
        if claim != "y_bounds_loose" and ys >= y_hi:
            return log + fatal_tail(code, claim), None, MASK
    head_at = ROOM + ROOM_AFTER_HEAD if claim == "list_head_offset_wrong" else ROOM + ROOM_HEAD
    node = state[head_at]
    found = False
    if claim != "member_second_missed":
        while node:
            if node == UNIT:
                found = True
                break
            node = state[node + LINK]
    if not found:
        return log, (0 if claim == "not_found_returns_zero" else 1), None
    if cfg["flag"] or claim == "member_head_flag0_fatal":
        if claim == "member_flag1_survives" and cfg["flag"]:
            return log, 0, None
        code = GATE_CODE if claim == "member_code_wrong" else MEMBER_CODE
        return log + fatal_tail(code, claim), None, MASK
    return log, 0, None


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    addresses = watched()
    before = {a: machine.r32(a) for a in addresses}
    path_before = bytes(machine.read(PATH, PATH_SIZE))
    ended, code, eax = "return", None, None
    try:
        eax = machine.call(FUNC, _u32(cfg["flag"]), limit=CALL_LIMIT,
                           regs={"edi": UNIT, "esi": _u32(cfg["room"])})
    except Fatal as err:
        ended, code = "exit", err.code
    if ended == "return":
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}")
    want_log, want_eax, want_code = expected(cfg, claim, before)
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
            raise CaseFailure(f"eax: got {_u32(eax):#x} want {want_eax:#x}")
    for address in addresses:
        if machine.r32(address) != before[address]:
            raise CaseFailure(f"word {address:08x}: the call changed it")
    if bytes(machine.read(PATH, PATH_SIZE)) != path_before:
        raise CaseFailure("the path record changed")
    return cfg


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("normal_type_absent", {"type": 3, "path": PATH, "px2": 8, "px6": 12,
                            "pxc": 999, "pxy": 999, "rx": 0, "ry": 0, "rw": 64, "rh": 64,
                            "members": (), "flag": 0}),
    ("member_head_query", {"type": 0, "path": PATH, "px2": 8, "px6": 12,
                           "rx": 0, "ry": 0, "rw": 64, "rh": 64,
                           "members": (UNIT,), "flag": 0}),
    ("member_second_query", {"type": 0, "path": PATH, "px2": 8, "px6": 12,
                             "rx": 0, "ry": 0, "rw": 64, "rh": 64,
                             "members": (NODE2, UNIT), "flag": 0}),
    ("member_head_strict", {"type": 0, "path": PATH, "px2": 8, "px6": 12,
                            "rx": 0, "ry": 0, "rw": 64, "rh": 64,
                            "members": (UNIT,), "flag": 1}),
    ("null_path_at_origin", {"type": 0, "path": 0, "rx": 0, "ry": 0, "rw": 64, "rh": 64,
                             "members": (), "flag": 0}),
    ("type_two_static", {"type": 2, "path": PATH, "px2": 999, "px6": 999,
                         "pxc": 8, "pxy": 12, "rx": 0, "ry": 0, "rw": 64, "rh": 64,
                         "members": (), "flag": 0}),
    ("type_six_path", {"type": 6, "path": PATH, "px2": 8, "px6": 12,
                       "pxc": 999, "pxy": 999, "rx": 0, "ry": 0, "rw": 64, "rh": 64,
                       "members": (), "flag": 0}),
    ("x_below_rect", {"type": 0, "path": PATH, "px2": 8, "px6": 12,
                      "rx": 16, "ry": 0, "rw": 64, "rh": 64, "members": (), "flag": 0}),
    ("x_at_upper_edge", {"type": 0, "path": PATH, "px2": 16, "px6": 12,
                         "rx": 0, "ry": 0, "rw": 16, "rh": 64, "members": (), "flag": 0}),
    ("y_below_rect", {"type": 0, "path": PATH, "px2": 8, "px6": 8,
                      "rx": 0, "ry": 16, "rw": 64, "rh": 64, "members": (), "flag": 0}),
    ("room_null", {"room": 0, "type": 0, "path": 0, "members": (), "flag": 0}),
    ("negative_rect_origin", {"type": 2, "path": PATH, "px2": 999, "px6": 999,
                              "pxc": 0xFFFFFFF0, "pxy": 8, "rx": 0xFFFFFFF0, "ry": 0,
                              "rw": 32, "rh": 64, "members": (), "flag": 0}),
)

CLAIMS = ("rect_copy_not_called", "not_found_returns_zero", "member_head_flag0_fatal",
          "member_second_missed", "list_head_offset_wrong", "member_flag1_survives",
          "member_code_wrong", "fatal_exit_code_wrong", "report_text_wrong",
          "report_site_wrong", "null_path_fatal", "special_types_normal",
          "type_two_is_normal", "normal_types_special", "type_three_is_special",
          "type_above_five_is_special", "x_lower_loose", "x_upper_loose",
          "y_bounds_loose", "room_null_ignored", "unsigned_bounds", "gate_code_wrong")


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
        cfg = build(machine, rig, 620_460 + index * 83, **over)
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
    print(f"ok: {made} cases for FUN_0064bf60 unit_room_member_check")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, rig, 620_460 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {620_460 + probe * 83})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, rig, 620_460 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0064bf60.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()