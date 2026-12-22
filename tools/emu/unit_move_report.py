# SPDX-License-Identifier: GPL-3.0-or-later
"""The unit move report of game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python unit_move_report.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_00480ef0

FUN_00480ef0 is what collision.md's command-7 row calls with a record
(``FUN_00480ef0(unit, a, b, result)``): fastcall ECX the unit, EDX x, and two
stack words (y and the result flag), `RET 0x8`. It compares the reported
point against the unit's current path position — types 2/4/5 read the path
struct's +0xc/+0x10 words directly, other types go through path_get_x /
path_get_y (0 when the path word is null) — and sets a moved flag when an
absolute delta goes past 1. A type-1 unit first asks FUN_0046c140 (its
+0x4 record with 2), a zero answer stopping it; without the moved flag the
stop call FUN_00648750(path, 0) runs and its answer comes back. Past that:
a player that is not the local one (FUN_00463de0) with a nonzero result
sends client_position_correction (0x4804e0: the unit in ECX, x in EDX, y/2/0/0
on the stack) and returns its answer; everyone else ends at the path
recompute 0x480c10 with {x, y, an unwritten word, a tag (1 for the monster's
own recompute), 100, 15} — mode 1, except a remote player whose result flag
is zero, which uses 0x17.

The oracle hooks the seven callees with scripted per-case values, builds the
unit and path blocks per case and presets the type word. It checks the call
trace with arguments (registers included), the record words handed to the
recompute, the returned EAX on each path and the preserved EBX/ESI/EDI plus
the ESP the `RET 0x8` leaves. `--mutation-check` plants model defects and
requires each to be caught. Checks game.exe only; collision.md records that
d2d has no ported counterpart of this ending.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x480EF0
GET_X = 0x6488C0              # path_get_x: the path in, ret 4
GET_Y = 0x648900              # path_get_y: same
STOP = 0x648750               # (path, flag) stop, ret 8
GATE = 0x46C140               # fastcall (unit+0x4 record, 2), plain RET
LOCAL_PLAYER = 0x463DE0       # client_player_bn, no arguments
SEND_MOVE = 0x4804E0          # client_position_correction: unit ECX, x EDX, ret 0x10
RECOMPUTE = 0x480C10          # (mode, unit, &record, 0), ret 8
REC_DUMMY = 0xD00D1234        # the word at unit +0x4 the gate is handed
TAG_MONSTER = 1
MODE_REMOTE_NO_RESULT = 0x17
MASK = 0xFFFFFFFF
EBX_KEEP = 0x5A5A5A5A
ESI_KEEP = 0xA5A5A5A5
EDI_KEEP = 0xD0D0D0D0


def model(case, mutation=None):
    """(call trace with the record words inline, EAX); the mutation is a defect."""
    m = mutation
    t, x, y = case["t"], case["x"], case["y"]
    threshold = 2 if m == "moved_boundary_off" else 1
    if case["direct"]:
        path_x, path_y = case["px"], case["py"]
    elif case["path_null"]:
        path_x = path_y = 0
    else:
        path_x, path_y = case["gx"], case["gy"]
    flag = int(abs(x - path_x) > threshold or abs(y - path_y) > threshold)
    trace = []
    if not case["direct"] and not case["path_null"]:
        trace.append(("get_x", (case["path_ptr"],)))
        trace.append(("get_y", (case["path_ptr"],)))
    gate_hit = case["gate"] != 0 or m == "gate_ignored"
    if t == 1 and not gate_hit:
        trace.append(("gate", (REC_DUMMY, 2)))
        trace.append(("stop", (case["path_ptr"], 1 if m == "stop_flag_wrong" else 0)))
        return trace, case["stop_ret"]
    if t == 1:
        trace.append(("gate", (REC_DUMMY, 2)))
    if flag == 0:
        trace.append(("stop", (case["path_ptr"], 1 if m == "stop_flag_wrong" else 0)))
        return trace, case["stop_ret"]
    tag = TAG_MONSTER if t == 1 and m != "tag_not_set" else 0
    mode = 1
    if t == 0:
        trace.append(("local_player", ()))
        lp_here = case["lp_self"] and m != "remote_result_ignored"
        if not lp_here and case["result"]:
            trace.append(("send_move", (case["unit_ptr"], x & MASK, y & MASK, 2, 0, 0)))
            return trace, case["send_ret"]
        if not lp_here:
            mode = MODE_REMOTE_NO_RESULT if not case["result"] else 1
    if m == "recompute_mode_wrong":
        mode = 1
    rec = emu.STACK + emu.STACK_SIZE - 0x1000 - 0x34   # the record on the stack frame
    trace.append(("recompute", (mode, case["unit_ptr"], rec, 0)))
    words = ((y & MASK, x & MASK) if m == "rec_order_swapped"
             else (x & MASK, y & MASK)) + (0, tag, 0x64, 0xF)
    trace.append(("rec_words", tuple(words)))
    return trace, case["recompute_ret"]


MUTATIONS = (
    "moved_boundary_off",
    "gate_ignored",
    "remote_result_ignored",
    "recompute_mode_wrong",
    "stop_flag_wrong",
    "tag_not_set",
    "rec_order_swapped",
)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.script = {}
        for addr, nstack in ((GET_X, 1), (GET_Y, 1), (STOP, 2), (GATE, 0),
                             (LOCAL_PLAYER, 0), (SEND_MOVE, 4), (RECOMPUTE, 2)):
            self.machine.hook(addr, getattr(self, f"_on_{addr:08x}"), nstack)

    def _on_006488c0(self, e):
        self.trace.append(("get_x", (e.arg(0),)))
        return self.script["gx"]

    def _on_00648900(self, e):
        self.trace.append(("get_y", (e.arg(0),)))
        return self.script["gy"]

    def _on_00648750(self, e):
        self.trace.append(("stop", (e.arg(0), e.arg(1))))
        return self.script["stop_ret"]

    def _on_0046c140(self, e):
        self.trace.append(("gate", (e.mu.reg_read(UC_X86_REG_ECX),
                                    e.mu.reg_read(UC_X86_REG_EDX))))
        return self.script["gate"]

    def _on_00463de0(self, e):
        self.trace.append(("local_player", ()))
        return self.script["lp_value"]

    def _on_004804e0(self, e):
        self.trace.append(("send_move", (e.mu.reg_read(UC_X86_REG_ECX),
                                         e.mu.reg_read(UC_X86_REG_EDX),
                                         e.arg(0), e.arg(1), e.arg(2), e.arg(3))))
        return self.script["send_ret"]

    def _on_00480c10(self, e):
        rec = e.arg(0)
        words = tuple(self.machine.r32(rec + 4 * i) for i in range(6))
        self.trace.append(("recompute", (e.mu.reg_read(UC_X86_REG_ECX),
                                         e.mu.reg_read(UC_X86_REG_EDX), rec, e.arg(1))))
        self.trace.append(("rec_words", words))
        return self.script["recompute_ret"]


def build_blocks(machine):
    unit = machine.alloc(0x60)
    path = machine.alloc(0x30)
    machine.w32(unit + 4, REC_DUMMY)
    return unit, path


def fixed_cases(machine):
    unit, path = build_blocks(machine)
    return [
        dict(t=3, x=5, y=5, gx=5, gy=5, path_null=False, direct=False, unit_ptr=unit,
             path_ptr=path, px=0, py=0, gate=0, lp_self=False, result=0,
             stop_ret=0x11, send_ret=0x22, recompute_ret=0x33),           # still: the stop
        dict(t=5, x=0x103, y=0x200, gx=0, gy=0, path_null=False, direct=True, unit_ptr=unit,
             path_ptr=path, px=0x100, py=0x200, gate=0, lp_self=False, result=0,
             stop_ret=0x11, send_ret=0x22, recompute_ret=0x34),           # direct moved: recompute
        dict(t=1, x=100, y=200, gx=0, gy=0, path_null=False, direct=False, unit_ptr=unit,
             path_ptr=path, px=0, py=0, gate=0, lp_self=False, result=0,
             stop_ret=0x15, send_ret=0x26, recompute_ret=0x37),           # monster, gate zero: the stop
        dict(t=1, x=100, y=200, gx=0, gy=0, path_null=False, direct=False, unit_ptr=unit,
             path_ptr=path, px=0, py=0, gate=5, lp_self=False, result=0,
             stop_ret=0x15, send_ret=0x26, recompute_ret=0x38),           # monster through: tagged recompute
        dict(t=0, x=9, y=9, gx=7, gy=9, path_null=False, direct=False, unit_ptr=unit,
             path_ptr=path, px=0, py=0, gate=0, lp_self=True, result=3,
             stop_ret=0x11, send_ret=0x22, recompute_ret=0x39),           # local player moved: recompute
        dict(t=0, x=9, y=9, gx=7, gy=9, path_null=False, direct=False, unit_ptr=unit,
             path_ptr=path, px=0, py=0, gate=0, lp_self=False, result=3,
             stop_ret=0x11, send_ret=0x24, recompute_ret=0x3a),           # remote with result: the send
        dict(t=0, x=9, y=9, gx=7, gy=9, path_null=False, direct=False, unit_ptr=unit,
             path_ptr=path, px=0, py=0, gate=0, lp_self=False, result=0,
             stop_ret=0x11, send_ret=0x24, recompute_ret=0x3b),           # remote without result: mode 0x17
        dict(t=3, x=3, y=5, gx=1, gy=5, path_null=False, direct=False, unit_ptr=unit,
             path_ptr=path, px=0, py=0, gate=0, lp_self=False, result=0,
             stop_ret=0x11, send_ret=0x22, recompute_ret=0x3c),           # delta 2: moved past the line
        dict(t=3, x=1, y=1, gx=0, gy=0, path_null=True, direct=False, unit_ptr=unit,
             path_ptr=0, px=0, py=0, gate=0, lp_self=False, result=0,
             stop_ret=0x17, send_ret=0x22, recompute_ret=0x3d),           # null path: no getter calls
    ]


def random_case(rng, machine):
    t = rng.choice((0, 1, 2, 3, 4, 5, 6, 7))
    direct = t in (2, 4, 5)
    unit, path = build_blocks(machine) if rng.random() < 0.9 else build_blocks(machine)
    path_null = not direct and rng.random() < 0.15
    gx = rng.randrange(-4, 8)
    gy = rng.randrange(-4, 8)
    x = gx + rng.choice((0, 0, 1, -1, 2, -2, rng.randrange(-8, 9)))
    y = gy + rng.choice((0, 0, 1, -1, 2, -2, rng.randrange(-8, 9)))
    return dict(t=t, x=x, y=y, gx=gx, gy=gy, path_null=path_null, direct=direct,
                unit_ptr=unit, path_ptr=(0 if path_null else path),
                px=rng.randrange(-4, 200), py=rng.randrange(-4, 200),
                gate=rng.choice((0,) * 3 + (rng.randrange(1, 8),)),
                lp_self=rng.random() < 0.5, result=rng.choice((0,) + tuple(range(1, 9))),
                stop_ret=rng.randrange(1, 0x1_0000), send_ret=rng.randrange(1, 0x1_0000),
                recompute_ret=rng.randrange(1, 0x1_0000))


def describe(case):
    return (f"t={case['t']} x={case['x']:#x} y={case['y']:#x} "
            f"direct={case['direct']} null={case['path_null']} gate={case['gate']:#x} "
            f"lp={case['lp_self']} result={case['result']:#x}")


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    cases = fixed_cases(rig.machine)
    for _ in range(count):
        cases.append(random_case(rng, rig.machine))
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases):
        t, x, y = case["t"], case["x"], case["y"]
        rig.machine.mu.mem_write(base - 0x160, b"\0" * 0x160)   # the frame stays deterministic
        rig.machine.w32(case["unit_ptr"], t & MASK)
        if not case["direct"]:
            rig.machine.w32(case["unit_ptr"] + 0x2C, case["path_ptr"])
        else:
            rig.machine.w32(case["unit_ptr"] + 0x2C, case["path_ptr"])
            rig.machine.w32(case["path_ptr"] + 0xC, case["px"])
            rig.machine.w32(case["path_ptr"] + 0x10, case["py"])
        if not case["direct"] and not case["path_null"]:
            rig.script = dict(gx=case["gx"], gy=case["gy"])
        rig.script.update(stop_ret=case["stop_ret"], send_ret=case["send_ret"],
                          recompute_ret=case["recompute_ret"], gate=case["gate"],
                          lp_value=(case["unit_ptr"] if case["lp_self"] else 0xD1D1D1D1))
        rig.trace = []
        got_ret = rig.machine.call(FUNC, y & MASK, case["result"], ecx=case["unit_ptr"],
                                   edx=x & MASK, limit=100_000,
                                   regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})
        want_trace, want_ret = model(case, mutation)
        desc = f"case {number} {describe(case)}"
        if rig.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            return f"{desc}: the call did not return"
        if list(rig.trace) != list(want_trace):
            return f"{desc}: calls {list(rig.trace)!r}, model says {list(want_trace)!r}"[:400]
        if got_ret != want_ret:
            return f"{desc}: EAX {got_ret:#x}, model says {want_ret:#x}"
        for reg, name, keep in ((UC_X86_REG_EBX, "ebx", EBX_KEEP),
                                (UC_X86_REG_ESI, "esi", ESI_KEEP),
                                (UC_X86_REG_EDI, "edi", EDI_KEEP)):
            got = rig.machine.mu.reg_read(reg) & MASK
            if got != keep:
                return f"{desc}: the call left {name} at {got:#x}, want {keep:#x}"
        sp = rig.machine.mu.reg_read(UC_X86_REG_ESP)
        if sp != base:
            return f"{desc}: ESP {sp:#x}, the RET 0x8 wants {base:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {9 + args.count} cases of the unit move report")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()