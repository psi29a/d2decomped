# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4f98e0 D2Win frame draw of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python d2win_frame_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f98e0

`FUN_004f98e0` (401 bytes, 0x4f98e0..0x4f9a72) takes no argument and gives
back what the last call it ran answered:

    004f98e0  PUSH EBP
    004f98e1  MOV EBP,ESP
    004f98e3  SUB ESP,0x50
    004f98e6  CALL 0x004f6070                 ; renderer_activate, then DAT_007c9340
    004f98eb  TEST EAX,EAX
    004f98ed  JNZ 0x004f9a6d                  ; set: nothing else runs
    004f98f3  PUSH ESI
    004f98f4  MOV ESI,dword ptr [0x007d55bc]  ; the first control
    004f9900  MOV EAX,dword ptr [ESI + 0x20]  ; its second callback
    004f9903  TEST EAX,EAX
    004f9905  JZ 0x004f990b
    004f9907  MOV ECX,ESI
    004f9909  CALL EAX
    004f990b  MOV ESI,dword ptr [ESI + 0x3c]  ; the next control
    004f990e  TEST ESI,ESI
    004f9910  JNZ 0x004f9900
    004f9912  CMP dword ptr [0x007d55d8],0x0  ; the window procedure
    004f9919  JNZ 0x004f9a6c                  ; set: out, past the trim
    004f991f  LEA EAX,[EBP + -0x4]
    004f9922  PUSH EAX
    004f9923  LEA ECX,[EBP + -0x8]
    004f9926  PUSH ECX
    004f9927  CALL 0x004f59b0                 ; renderer_buffer_size, RET 8
    004f992c  PUSH 0x0                        ; four words
    004f992e  PUSH 0x0
    004f9930  PUSH 0x0
    004f9932  PUSH 0x0
    004f9934  CALL 0x004f60f0                 ; renderer_begin_frame, RET 0x10
    004f9939  TEST EAX,EAX
    004f993b  JZ 0x004f9a67                   ; failed: the list trim, then out
    004f9941  PUSH 0x0
    004f9943  CALL 0x004f63b0                 ; renderer_clear, RET 4
    004f9948  MOV ESI,dword ptr [0x007d55b0]  ; the cel handle
    004f994e  TEST ESI,ESI
    004f9950  JZ 0x004f99df                   ; clear: the second walk
    004f9956  PUSH EDI
    004f9957  PUSH 0x48
    004f9959  LEA EDX,[EBP + -0x50]
    004f995c  PUSH 0x0
    004f995e  PUSH EDX
    004f995f  CALL 0x00681ef0                 ; memset(record, 0, 0x48)
    004f9964  ADD ESP,0xc
    004f9967  MOV dword ptr [EBP + -0x1c],ESI ; record + 0x34 = the handle
    004f996a  MOV dword ptr [EBP + -0x10],0x0 ; record + 0x40 = 0
    004f9971  MOV dword ptr [EBP + -0x50],0x0 ; record + 0 = 0
    004f9978  MOV EDI,0x100
    004f9980  XOR ESI,ESI
    004f9982  PUSH 0x0
    004f9984  PUSH 0x5
    004f9986  PUSH -0x1
    004f9988  PUSH EDI
    004f9989  PUSH ESI
    004f998a  LEA EAX,[EBP + -0x50]
    004f998d  PUSH EAX
    004f998e  CALL 0x004f6480                 ; the cel draw, RET 0x18
    004f9993  ADD dword ptr [EBP + -0x50],0x1 ; record + 0 counts up
    004f9997  ADD ESI,0x100
    004f999d  CMP ESI,0x400
    004f99a3  JL 0x004f9982                   ; four columns
    004f99a5  ADD EDI,0x100
    004f99ab  CMP EDI,0x300
    004f99b1  JL 0x004f9980                   ; two rows
    004f99b3  XOR ESI,ESI
    004f99b5  POP EDI
    004f99b6  MOV ECX,dword ptr [EBP + -0x4]  ; the buffer height
    004f99b9  PUSH 0x0
    004f99bb  PUSH 0x5
    004f99bd  PUSH -0x1
    004f99bf  ADD ECX,-0x1
    004f99c2  PUSH ECX
    004f99c3  PUSH ESI
    004f99c4  LEA EDX,[EBP + -0x50]
    004f99c7  PUSH EDX
    004f99c8  CALL 0x004f6480
    004f99cd  ADD dword ptr [EBP + -0x50],0x1
    004f99d1  ADD ESI,0x100
    004f99d7  CMP ESI,0x400
    004f99dd  JL 0x004f99b6                   ; the same four columns, one row
    004f99df  MOV ESI,dword ptr [0x007d55bc]
    004f99f0  MOV EAX,dword ptr [ESI + 0x1c]  ; its first callback
    004f99f7  MOV ECX,dword ptr [0x006ce274]  ; the constant 8
    004f99fd  TEST dword ptr [ESI + 0x8],ECX
    004f9a00  JNZ 0x004f9a06                  ; bit 3 set: not here
    004f9a02  MOV ECX,ESI
    004f9a04  CALL EAX
    004f9a06  MOV ESI,dword ptr [ESI + 0x3c]
    004f9a0d  CALL 0x004f9870
    004f9a12  CMP dword ptr [0x007d55e8],0x0
    004f9a19  JZ 0x004f9a30
    004f9a1b  MOV EDX,dword ptr [EBP + -0x4]
    004f9a1e  MOV EAX,dword ptr [EBP + -0x8]
    004f9a21  PUSH 0x7f
    004f9a23  PUSH 0x0
    004f9a25  PUSH EDX
    004f9a26  PUSH EAX
    004f9a27  PUSH 0x0
    004f9a29  PUSH 0x0
    004f9a2b  CALL 0x004f6340                 ; renderer_rect_alpha, RET 0x18
    004f9a30  MOV ESI,dword ptr [0x007d55bc]
    004f9a40  MOV EAX,dword ptr [ESI + 0x1c]
    004f9a4d  TEST dword ptr [ESI + 0x8],ECX
    004f9a50  JZ 0x004f9a56                   ; bit 3 clear: not here
    004f9a52  MOV ECX,ESI
    004f9a54  CALL EAX
    004f9a56  MOV ESI,dword ptr [ESI + 0x3c]
    004f9a5d  CALL 0x004f97e0                 ; the cursor draw
    004f9a62  CALL 0x004f6190                 ; renderer_present
    004f9a67  CALL 0x004f9290                 ; d2win_list_trim
    004f9a6c  POP ESI
    004f9a6d  MOV ESP,EBP
    004f9a6f  POP EBP
    004f9a70  RET

names.tsv gives `FUN_004f59b0` as `renderer_buffer_size` (its two out words
through ECX and EDX), `FUN_004f60f0` as `renderer_begin_frame`, `FUN_004f63b0`
as `renderer_clear`, `FUN_004f6340` as `renderer_rect_alpha`, `FUN_004f6190`
as `renderer_present` and `FUN_004f9290` as `d2win_list_trim`; d2win-messages.md
reads `DAT_007d55bc` as the first control, linked through +0x3c with its
flags at +8, and frontier-ring.md:53 gives `DAT_007d55d8` the window procedure
`FUN_00451b30` that `set_7d55d8` stores; src-frame-draw.md reads the 0x48-byte
buffer as a cel descriptor with the frame word at +0, the handle at +0x34 and
0 at +0x40, drawn by `FUN_004f6480` with `-1`, `5` and `0`. So the function
activates the renderer, runs one callback over the control list, and with a
window procedure installed stops there; otherwise it asks for the buffer size,
begins the frame, clears, draws the `DAT_007d55b0` handle twelve times (the
descriptor's +0 counting 0 to 11) at four columns of 0x100 in two rows of
0x100 and then one row at the buffer height less 1, runs the controls' +0x1c
callback twice (the ones without bit 3 of +8, then the ones with it), calls
`FUN_004f9870`, fades the whole buffer when `DAT_007d55e8` is set, draws the
cursor, presents and trims the list.

## The oracle

Every callee is hooked with its own stack word count and the four globals are
written before each run, so the control list, the window procedure, the cel
handle and the fade flag each take both arms. The two control callbacks live at
stub addresses the model points the nodes at, and the buffer size hook writes
its two words through the pointers it is given. The observables are the ordered
calls with their words, the descriptor words each cel draw sees and the value
the function hands back. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX

import emu

FUNC = 0x4F98E0
NAME = "d2win_frame_draw"
GUARD = 0x4F6070                                    # renderer_activate + DAT_007c9340
SIZE = 0x4F59B0                                     # renderer_buffer_size, RET 8
BEGIN = 0x4F60F0                                    # renderer_begin_frame, RET 0x10
CLEAR = 0x4F63B0                                    # renderer_clear, RET 4
MEMSET = 0x681EF0                                   # the CRT memset
CEL = 0x4F6480                                      # the cel descriptor draw, RET 0x18
ALPHA = 0x4F6340                                    # renderer_rect_alpha, RET 0x18
HELPER = 0x4F9870
CURSOR = 0x4F97E0                                   # the cursor draw
PRESENT = 0x4F6190                                  # renderer_present
TRIM = 0x4F9290                                     # d2win_list_trim
CONTROLS = 0x7D55BC                                 # the first control
HANDLE = 0x7D55B0                                   # the cel handle
WINDOW = 0x7D55D8                                   # the window procedure
FADE = 0x7D55E8
MASK = 8                                            # the constant at 0x6ce274
NODE_SIZE = 0x40
OFF_FLAGS = 0x8
OFF_CALLBACK = 0x1C
OFF_SECOND = 0x20
OFF_NEXT = 0x3C
RECORD_SIZE = 0x48
DESCRIPTOR_FRAME = 0x0
DESCRIPTOR_HANDLE = 0x34
DESCRIPTOR_LAST = 0x40
COLUMNS = 4                                         # ESI up to 0x400 by 0x100
ROWS = 2                                            # EDI up to 0x300 by 0x100
STEP = 0x100
PUSHED = 0xFFFFFFFF                                 # the draw's fourth word
HANDLE_VALUE = 0x77971C                             # a frontend handle
VPRE = emu.STUB + 0x8000                            # the control's +0x20 slot
VCTL = emu.STUB + 0x8010                            # the control's +0x1c slot
VPRE_ANSWER = 0x11111111
VCTL_ANSWER = 0x22222222
CALL_LIMIT = 200000
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def _u32(value):
    return value & 0xFFFFFFFF


def _ecx(e):
    return _u32(e.mu.reg_read(UC_X86_REG_ECX))


class CaseFailure(Exception):
    """One case that does not match the model."""


class Rig:
    """One emulator for many runs; the helpers are the oracle's and the body
    runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.answers = {}

    def install(self):
        m = self.machine
        m.hook(GUARD, self.guard, 0)
        m.hook(SIZE, self.size, 2)
        m.hook(BEGIN, self.begin, 4)
        m.hook(CLEAR, self.clear, 1)
        m.hook(MEMSET, self.memset, 0)
        m.hook(CEL, self.cel, 6)
        m.hook(ALPHA, self.alpha, 6)
        m.hook(HELPER, self.helper, 0)
        m.hook(CURSOR, self.cursor, 0)
        m.hook(PRESENT, self.present, 0)
        m.hook(TRIM, self.trim, 0)
        m.hook(VPRE, self.second, 0)
        m.hook(VCTL, self.callback, 0)

    def guard(self, e):
        self.trace.append(("guard",))
        return self.answers["guard"]

    def size(self, e):
        width, height = self.answers["size"]
        e.w32(e.arg(0), width)
        e.w32(e.arg(1), height)
        self.trace.append(("size", width, height))
        return self.answers["size_answer"]

    def begin(self, e):
        self.trace.append(("begin", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return self.answers["begin"]

    def clear(self, e):
        self.trace.append(("clear", e.arg(0)))
        return self.answers["clear"]

    def memset(self, e):
        buffer, byte, count = e.arg(0), e.arg(1), e.arg(2)
        e.mu.mem_write(buffer, bytes([byte & 0xFF]) * count)
        self.trace.append(("memset", byte, count))
        return 0

    def cel(self, e):
        record = e.arg(0)
        self.trace.append(("cel", e.arg(1), e.arg(2), e.arg(3), e.arg(4), e.arg(5),
                           e.r32(record + DESCRIPTOR_FRAME),
                           e.r32(record + DESCRIPTOR_HANDLE),
                           e.r32(record + DESCRIPTOR_LAST)))
        return self.answers["cel"]

    def alpha(self, e):
        self.trace.append(("alpha", e.arg(0), e.arg(1), e.arg(2), e.arg(3),
                           e.arg(4), e.arg(5)))
        return self.answers["alpha"]

    def helper(self, e):
        self.trace.append(("helper",))
        return self.answers["helper"]

    def cursor(self, e):
        self.trace.append(("cursor",))
        return self.answers["cursor"]

    def present(self, e):
        self.trace.append(("present",))
        return self.answers["present"]

    def trim(self, e):
        self.trace.append(("trim",))
        return self.answers["trim"]

    def second(self, e):
        self.trace.append(("second", _ecx(e)))
        return VPRE_ANSWER

    def callback(self, e):
        self.trace.append(("callback", _ecx(e)))
        return VCTL_ANSWER

    def run(self, cfg):
        """The events and the value the run hands back."""
        machine = self.machine
        self.trace = []
        self.answers = {"guard": cfg["guard"], "size": cfg["size"], "begin": cfg["begin"],
                        "cel": cfg["cel"], "alpha": cfg["alpha"], "helper": cfg["helper"],
                        "cursor": cfg["cursor"], "present": cfg["present"],
                        "trim": cfg["trim"], "size_answer": cfg["size_answer"],
                        "clear": cfg["clear"]}
        machine.w32(CONTROLS, cfg["head"])
        machine.w32(HANDLE, cfg["handle"])
        machine.w32(WINDOW, cfg["window"])
        machine.w32(FADE, cfg["fade"])
        answer = machine.call(FUNC, limit=CALL_LIMIT)
        return {"events": tuple(self.trace), "answer": answer}


def make_node(machine, flags, second, callback):
    """One control: its flags, its two callbacks and no next."""
    addr = machine.alloc(NODE_SIZE)
    machine.w32(addr + OFF_FLAGS, flags)
    machine.w32(addr + OFF_SECOND, VPRE if second else 0)
    machine.w32(addr + OFF_CALLBACK, VCTL if callback else 0)
    machine.w32(addr + OFF_NEXT, 0)
    return {"addr": addr, "flags": flags, "second": second, "callback": callback}


def build(machine, seed, **overrides):
    """A case: the four globals, the control list and the answers."""
    rng = random.Random(seed)
    cfg = {"seed": seed}
    cfg.update(overrides)
    cfg.setdefault("guard", rng.choice([0, 0, 0, 1]))
    cfg.setdefault("window", rng.choice([0, 0, 0, 1]))
    cfg.setdefault("handle", rng.choice([0, 0, HANDLE_VALUE, HANDLE_VALUE + 1]))
    cfg.setdefault("fade", rng.choice([0, 0, 0, 1]))
    cfg.setdefault("begin", rng.choice([1, 1, 1, 0]))
    cfg.setdefault("size", (0x280 + rng.getrandbits(6), 0x1F0 + rng.getrandbits(6)))
    cfg.setdefault("cel", rng.getrandbits(31) | 0x40000000)
    cfg.setdefault("alpha", rng.getrandbits(31))
    cfg.setdefault("helper", rng.getrandbits(31))
    cfg.setdefault("cursor", rng.getrandbits(31))
    cfg.setdefault("present", rng.getrandbits(31))
    cfg.setdefault("trim", rng.getrandbits(31) | 0x40000000)
    cfg.setdefault("size_answer", rng.getrandbits(31))
    cfg.setdefault("clear", rng.getrandbits(31))
    specs = cfg.get("specs")
    if specs is None:
        specs = tuple((rng.getrandbits(4), rng.random() < 0.75, rng.random() < 0.75)
                      for _ in range(rng.randint(0, 4)))
    cfg["controls"] = [make_node(machine, flags, second, callback)
                       for flags, second, callback in specs]
    for index, node in enumerate(cfg["controls"][:-1]):
        machine.w32(node["addr"] + OFF_NEXT, cfg["controls"][index + 1]["addr"])
    cfg["head"] = cfg["controls"][0]["addr"] if cfg["controls"] else 0
    return cfg


def model(cfg, claim=None):
    """The events and the answer the run should leave; a claim plants one
    wrong rule the real code has to break."""
    events = []
    answer = _u32(cfg["guard"])
    events.append(("guard",))
    if answer and claim != "guard_ignored":
        return events, answer

    for node in cfg["controls"]:
        if claim == "list_walk_dropped":
            break
        if node["second"]:
            events.append(("second", node["addr"]))
            answer = VPRE_ANSWER
        else:
            answer = 0                       # EAX keeps the null slot the walk loaded
        if claim == "null_callback_called" and not node["second"]:
            events.append(("second", node["addr"]))

    window = _u32(cfg["window"])
    stopped = window != 0
    if claim == "window_check_inverted":
        stopped = window == 0
    if stopped and claim != "window_check_dropped":
        return events, answer

    width, height = cfg["size"]
    if claim == "size_words_swapped":
        width, height = height, width
    events.append(("size", width, height))
    events.append(("begin", 0, 0, 0, 0))
    if cfg["begin"] == 0 and claim != "begin_failed_ignored":
        events.append(("trim",))
        return events, cfg["trim"]

    if claim != "clear_dropped":
        events.append(("clear", 0))

    handle = _u32(cfg["handle"])
    if handle or claim == "cel_without_handle":
        if claim == "cel_handle_wrong":
            handle = _u32(handle + 1)
        events.append(("memset", 0, RECORD_SIZE))
        frame = 0
        rows = ROWS + 1 if claim == "cel_rows_wrong" else ROWS
        columns = COLUMNS - 1 if claim == "cel_columns_wrong" else COLUMNS
        for row in range(rows):
            for column in range(columns):
                events.append(("cel", column * STEP, row * STEP + STEP, PUSHED, 5, 0,
                               frame, handle, 0))
                frame += 1
        if claim == "cel_frame_reset":
            frame = 0
        if claim != "cel_bottom_row_dropped":
            y = height if claim == "cel_bottom_y_wrong" else _u32(height - 1)
            for column in range(columns):
                events.append(("cel", column * STEP, y, PUSHED, 5, 0, frame, handle, 0))
                frame += 1

    mask = 4 if claim == "mask_value_wrong" else MASK
    plain = [node for node in cfg["controls"]
             if node["callback"] and not node["flags"] & mask]
    flagged = [node for node in cfg["controls"] if node["callback"] and node["flags"] & mask]
    if claim == "list_walks_swapped":
        plain, flagged = flagged, plain
    if claim == "first_walk_dropped":
        plain = ()
    if claim == "second_walk_dropped":
        flagged = ()
    if claim == "first_walk_mask_dropped":
        plain = [node for node in cfg["controls"] if node["callback"]]
        flagged = ()
    for node in plain:
        events.append(("callback", node["addr"]))

    if claim != "helper_dropped":
        events.append(("helper",))
    fade = _u32(cfg["fade"])
    faded = fade != 0
    if claim == "fade_check_inverted":
        faded = fade == 0
    if faded and claim != "fade_dropped":
        words = (0, 0, width, height, 0, 0x7F)
        if claim == "fade_alpha_wrong":
            words = (*words[:5], 0x80)
        events.append(("alpha", *words))

    for node in flagged:
        events.append(("callback", node["addr"]))

    if claim != "cursor_dropped":
        events.append(("cursor",))
    if claim != "present_dropped":
        events.append(("present",))
    if claim != "trim_dropped":
        events.append(("trim",))

    answer = cfg["trim"]
    if claim == "answer_not_taken":
        answer = 0
    return events, answer


def verify(rig, cfg, machine, claim=None):
    events, answer = model(cfg, claim)
    got = rig.run(cfg)
    if got["events"] != tuple(events):
        at = next((i for i, (a, b) in enumerate(zip(got["events"], events, strict=False)) if a != b),
                  min(len(got["events"]), len(events)))
        raise CaseFailure(f"event {at} got {list(got['events'])[at] if at < len(got['events']) else None} "
                          f"want {list(events)[at] if at < len(events) else None}")
    if got["answer"] != answer:
        raise CaseFailure(f"answer got=0x{got['answer']:08x} want=0x{answer:08x}")


FIXED = (
    ("guard_set", dict(guard=1)),
    ("no_controls", dict(specs=())),
    ("window_set", dict(window=1, specs=((8, True, True),))),
    ("handle_clear", dict(handle=0)),
    ("fade_set", dict(fade=1, specs=((8, True, True), (0, True, True)))),
    ("begin_failed", dict(begin=0)),
    ("two_controls", dict(specs=((8, True, False), (0, False, True)))),
    ("small_buffer", dict(size=(0x201, 0x201), specs=((0, True, True),))),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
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
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("guard_ignored", "list_walk_dropped", "null_callback_called",
                  "window_check_dropped", "window_check_inverted", "size_words_swapped",
                  "begin_failed_ignored", "clear_dropped", "cel_without_handle",
                  "cel_handle_wrong", "cel_rows_wrong", "cel_columns_wrong",
                  "cel_frame_reset", "cel_bottom_row_dropped", "cel_bottom_y_wrong",
                  "mask_value_wrong", "first_walk_dropped", "second_walk_dropped",
                  "list_walks_swapped", "first_walk_mask_dropped",
                  "helper_dropped", "fade_dropped",
                  "fade_check_inverted", "fade_alpha_wrong", "cursor_dropped",
                  "present_dropped", "trim_dropped", "answer_not_taken")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()