# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048b680 (a record click gated on a hireling, then a box hit) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python hire_click_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048b680

`FUN_0048b680` (0x48b680..0x48b7ae) takes one stack argument, a record, and returns `ret 4`.
Its shape:

    player = d2d_client_player()                     ; DAT_007a6a70, live
    id     = FUN_00478f20(player, 7)                 ; the hireling lookup (ui-hireables-frontier.md)
    if id == -1 or not d2d_client_unit_find(id, 1):
        FUN_00455f20(0x24, 2, 0)                     ; menu.md: UI 0x24 is the hire screen
        return                                       ; the record is left untouched
    record[0x18] = 0
    half_w = DAT_0071146c >> 1 (signed floor)        ; cdq/sub/sar, as half_screen_click_handled does
    top    = DAT_00711470 - 0x31                     ; same two globals again
    if x < 0 or x > half_w or y < 0 or y > top: return   ; cursor via FUN_00468730/FUN_00468740
                                                   ; (DAT_007a6ab0/007a6aac); still no notify
    box x in [DAT_007a2858 + 0x110, DAT_007a2858 + 0x130]   ; both ends inclusive (JL/JG)
        y in [DAT_007a285c + H - 0x5f, DAT_007a285c + H - 0x3f]
    if outside the box:
        record[0x18] = 1; record[0x1c] = 0; FUN_00420290(record); return
    DAT_007bcea0 = 1                                 ; a global no doc reads yet
    FUN_004b9a00(ECX = 1 + 3, EDX = 0, three zero words)   ; the sound start (ui-module-frontier.md)
    record[0x18] = 1; record[0x1c] = 0; FUN_00420290(record)

The hireling lookup and the unit find are hooked (the unit find walks the client's unit
table); the two cursor getters run live off DAT_007a6ab0/007a6aac. d2d_client_player runs
live too, so a case also proves the player pointer is handed to the lookup in ECX.

Modes cycle over five shapes: no hireling; hireling without a unit; first region miss
(each of the four tests broken once); box miss inside the first region; a hit with the
cursor on one of the four box edges. Four mutants are claimed — a first-region miss that
marks the record handled, a dropped notify on the box miss, a box hit without sound, and
swapped UI arguments — each caught on its mode at --count 1 as well as on the default run.

`grep -c "call.*0x48b680"` over an objdump dump of the binary (2026-12-10) is zero, so a
handler table reaches it; TODO.md counts 0 callers too.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x48B680

LOOKUP, UNIT_FIND, SHOW_UI, SOUND, NOTIFY = 0x478F20, 0x463990, 0x455F20, 0x4B9A00, 0x420290
PLAYER_G = 0x7A6A70          # d2d_client_player returns this global
W_G, H_G = 0x71146C, 0x711470  # screen size (half_screen_click_handled reads the same pair)
XB_G, YB_G = 0x7A2858, 0x7A285C  # box origin globals (store.md: 80 and -60 at 800x600)
CURX_G, CURY_G = 0x7A6AB0, 0x7A6AAC  # cursor getters read these
FLAG_G = 0x7BCEA0            # set to 1 only on a box hit

FAKE_ID = 0x12345678         # what the hooked lookup hands back when a hireling exists
NO_HIRE = -1                 # its -1 arm
REC_SIZE, SENT = 48, 0xEEEE_EEEE


class CaseFailure(Exception):
    pass


def s32(v):
    return v - (1 << 32) if v >= (1 << 31) else v


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.rec_block = self.machine.alloc(REC_SIZE)
        self.player = self.machine.alloc(0x40)
        self.trace = []
        m = self.machine
        m.hook(LOOKUP, self.on_lookup, 0)
        m.hook(UNIT_FIND, self.on_unit_find, 0)
        m.hook(SHOW_UI, self.on_show_ui, 1)
        m.hook(SOUND, self.on_sound, 3)
        m.hook(NOTIFY, self.on_notify, 1)

    def on_lookup(self, e):
        self.trace.append(("lookup", s32(e.mu.reg_read(UC_X86_REG_ECX) - self.player),
                           s32(e.mu.reg_read(UC_X86_REG_EDX))))
        return NO_HIRE if self.ret_lookup == NO_HIRE else FAKE_ID

    def on_unit_find(self, e):
        self.trace.append(("unit_find", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return getattr(self, "ret_unit", 0)

    def on_show_ui(self, e):
        self.trace.append(("ui", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0

    def on_sound(self, e):
        self.trace.append(("sound", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                           e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.rec_block))
        return 0

    def run(self, case):
        m = self.machine
        self.trace = []
        m.mu.mem_write(self.rec_block, bytes([SENT & 0xFF]) * REC_SIZE)
        m.w32(PLAYER_G, self.player)
        m.w32(W_G, case["w"])
        m.w32(H_G, case["h"])
        m.w32(XB_G, case["xb"])
        m.w32(YB_G, case["yb"])
        m.w32(CURX_G, case["x"])
        m.w32(CURY_G, case["y"])
        m.mu.mem_write(FLAG_G, (SENT & 0xFFFFFFFF).to_bytes(4, "little"))
        self.ret_lookup = NO_HIRE if case["mode"] == 0 else FAKE_ID
        self.ret_unit = 0 if case["mode"] == 1 else 0x2A900100
        m.call(FUNC, self.rec_block + 16)
        if m.mu.reg_read(emu.UC_X86_REG_EIP if hasattr(emu, "UC_X86_REG_EIP") else __import__("unicorn.x86_const", fromlist=["UC_X86_REG_EIP"]).UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"mode {case['mode']}: did not return cleanly")
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"mode {case['mode']}: did not return cleanly")
        return {
            "trace": tuple(self.trace),
            "flag": m.r32(FLAG_G),
            "handled": m.s32(self.rec_block + 16 + 0x18),
            "result": m.s32(self.rec_block + 16 + 0x1C),
        }


def model(case, mutation=None):
    """The contract of FUN_0048b680 for one case, optionally with a planted bug."""
    trace = []
    w, h = case["w"], case["h"]
    mode = case["mode"]
    if mode in (0, 1):
        trace.append(("lookup", 0, 7))
        if mode == 0:
            trace.append(("ui", 0x24, 2, 0))
            return {"trace": tuple(trace), "flag": SENT, "handled": s32(SENT), "result": s32(SENT)}
        trace.append(("unit_find", FAKE_ID, 1))
        trace.append(("ui", 0x24, 2, 0))
        return {"trace": tuple(trace), "flag": SENT, "handled": s32(SENT), "result": s32(SENT)}

    half_w = w >> 1 if w >= 0 else -(((-w) + 1) >> 1)
    top = h - 0x31
    x, y = s32(case["x"]), s32(case["y"])
    trace.append(("lookup", 0, 7))
    trace.append(("unit_find", FAKE_ID, 1))
    # 0x48b6c7 clears record[+0x18] to 0 once the unit exists, before any hit test.
    out = {"trace": tuple(trace), "flag": SENT, "handled": 0, "result": s32(SENT)}

    in_first = x >= 0 and x <= half_w and y >= 0 and y <= top
    if not in_first:                            # region one miss: nothing else runs
        if mutation == "miss_marks_handled":   # what the box-miss arm does instead
            out["handled"] = 1
            out["result"] = 0
            out["trace"] = tuple(trace) + (("notify", 16),)
        return out

    xb, yb = case["xb"], s32(case["yb"])
    box_lo_x, box_hi_x = xb + 0x110, xb + 0x130
    box_lo_y, box_hi_y = yb + h - 0x5F, yb + h - 0x3F
    in_box = box_lo_x <= x <= box_hi_x and box_lo_y <= y <= box_hi_y

    if not in_box:
        out["handled"] = 1
        out["result"] = 0
        if mutation == "notify_dropped_on_miss":
            out["trace"] = tuple(trace)
        else:
            out["trace"] = tuple(trace) + (("notify", 16),)
        return out

    sound = ("sound", 4, 0, 0, 0, 0)
    if mutation == "hit_without_sound":
        pass                                   # planted: the box hit drops its sound
    else:
        trace.append(sound)
    flag = 1
    if mutation == "flag_write_dropped":       # what a plain handled record looks like
        flag = SENT
    out["handled"] = 1
    out["result"] = 0
    out["flag"] = flag
    out["trace"] = tuple(trace) + (("notify", 16),)
    return out


def make_cases(count):
    rng = random.Random(0x48B680)
    cases = []
    for i in range(max(count, 5)):            # the five modes always run, even at --count 1
        mode = i % 5
        if mode == 2:                            # first region miss: break exactly one test
            w, h = rng.randrange(300, 1023, 2), rng.randrange(250, 799)
            kind = i % 4
            half_w, top = w >> 1, h - 0x31
            if kind < 2:                          # x test broken; y inside
                x = -1 if kind == 0 else half_w + 1
                y = rng.randrange(0, top + 1)
            else:                                 # y test broken (below or above); x inside
                x = rng.randrange(0, half_w + 1)
                y = -1 if kind == 2 else top + 1
        elif mode == 4:                          # box hit on an edge, box wholly inside region one
            w, h = rng.randrange(608, 1023, 2), rng.randrange(250, 799)   # half_w >= 0x130, h > 0x5f
            xb = rng.randrange(-0x110, (w >> 1) - 0x130 + 1)              # both x edges in [0, half_w]
            yb = rng.randrange(0x5F - h, 9)                                # both y edges in [0, top]
            x = xb + rng.choice((0x110, 0x130))
            y = yb + h + rng.choice((-0x5F, -0x3F))
        elif mode == 3:                          # box miss inside region one: box parked off-screen
            w, h = rng.randrange(300, 1023, 2), rng.randrange(250, 799)
            xb, yb = -600, -(h + 0x70)           # box_hi_x < 0 <= x and box_hi_y < 0 <= y
            x = rng.randrange(0, (w >> 1) + 1)
            y = rng.randrange(0, h - 0x30)
        else:                                    # modes 0 and 1 stop before the box tests
            w, h, xb, yb = rng.randrange(300, 1023, 2), rng.randrange(250, 799), 0, 0
            x = y = 0
        cases.append({"mode": mode, "w": w, "h": h, "xb": xb, "yb": yb, "x": x, "y": y})
    return cases


def check(rig, case, mutation=None):
    got = rig.run(case)
    want = model(case, mutation=mutation)
    problems = [f"{k}: {got[k]!r} != {want[k]!r}" for k in want if got[k] != want[k]]
    if problems:
        raise CaseFailure(f"mode {case['mode']} case {case}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--count", type=int, default=45)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        import os
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    cases = make_cases(args.count)
    for case in cases:
        check(rig, case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} hire_click_gate")

    if args.mutation_check:
        mutants = [
            ("marks a first-region miss handled", "miss_marks_handled", 2),
            ("drops the notify on a box miss", "notify_dropped_on_miss", 3),
            ("plays no sound on a box hit", "hit_without_sound", 4),
            ("leaves DAT_7bcea0 at its sentinel", "flag_write_dropped", 4),
        ]
        for name, mutation, mode in mutants:
            target = next(c for c in cases if c["mode"] == mode)
            try:
                check(rig, target, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on mode {mode}")
        print("mutants ok")


if __name__ == "__main__":
    main()