# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048a3e0 (a cube-screen message drops the hover state and asks to close) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python cube_screen_close_request.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048a3e0

`FUN_0048a3e0` (0x48a3e0..0x48a45c) takes one stack argument, a message record, and returns with `ret 4`:

    if DAT_007bcbf0 == 0xe:                      ; menu.md: the cube panel's mode
        record[0x18] = 1; record[0x1c] = 0
        FUN_00420290(record)                     ; marks the message handled and hands it on
        if ui_flag(1) == 0:                      ; index 1 is the inventory panel (net-packets.md:1063)
            six dwords at 0x721e3c..0x721e50 := 0xffffffff   ; via "or eax,-1"
            DAT_007bcbe4, DAT_007bcbe8, DAT_007bcbf4, DAT_007bcbf8 := 0
        if ui_flag(5) == 0:                      ; the chat edit box (net-packets.md:757)
            FUN_0048a050()                       ; the cube close: shuts UI 0x1a, C->S 0x4f {0x17}

The two conditions are independent: an open inventory keeps the highlight box but a clear chat flag still sends
the close request. `ui_flag_get` (`FUN_00453a90`) and `FUN_004538d0` read the same table at `DAT_007a27c0`, the
latter validating the index first; menu.md documents what `FUN_0048a050` does when the cube's close button is
released over it.

```sh
cd tools/emu
.venv/bin/python cube_screen_close_request.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x48A3E0

PANEL_MODE = 0x7BCBF0           # the panel-mode global (menu.md: 0xe is the cube)
CUBE_MODE = 0xE
UI_FLAGS_BASE = 0x7A27C0        # ui_flag_get's table; index 1 the inventory, index 5 the chat box

NOTIFY = 0x420290               # receives the record pointer, then the two flags are read in turn
UI_STATE = 0x4538D0             # same table, index checked first; stand-in returns what it would have loaded
CUBE_CLOSE = 0x48A050           # argumentless: shuts UI 0x1a and sends C->S 0x4f {0x17}

INVENTORY_FLAG = 1
CHAT_FLAG = 5

HIGHLIGHT_BASE = 0x721E3C       # six dwords to 0xffffffff; char-panel.md: the hover highlight box
HIGHLIGHT_COUNT = 6             # through 0x721e50 inclusive
HOVERED = (0x7BCBE4, 0x7BCBE8, 0x7BCBF4, 0x7BCBF8)   # cleared alongside the highlight

FIELD_FLAG = 0x18               # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C             # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16            # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                   # watched record size
SENTINEL = 0xFEED_FACE          # what each watched word holds before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.hook(NOTIFY, self.on_notify, 1)
        self.machine.hook(UI_STATE, self.on_ui_state, 0)
        self.machine.hook(CUBE_CLOSE, self.on_cube_close, 0)

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def on_ui_state(self, e):
        # What the real callee would have returned for this index; the caller branches on it.
        index = e.mu.reg_read(UC_X86_REG_ECX)
        value = self.machine.r32(UI_FLAGS_BASE + (index & 0xFFFFFFFF) * 4)
        self.trace.append(("ui_state", index))
        return value

    def on_cube_close(self, e):
        self.trace.append(("cube_close",))
        return 0

    def run(self, mode, inventory_flag, chat_flag):
        mu = self.machine.mu
        self.trace = []
        fill = SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4)
        mu.mem_write(self.block, fill)
        for addr in [HIGHLIGHT_BASE + i * 4 for i in range(HIGHLIGHT_COUNT)] + list(HOVERED):
            self.machine.w32(addr, SENTINEL)
        self.machine.w32(PANEL_MODE, mode & 0xFFFFFFFF)
        for index, value in ((INVENTORY_FLAG, inventory_flag), (CHAT_FLAG, chat_flag)):
            self.machine.w32(UI_FLAGS_BASE + index * 4, value & 0xFFFFFFFF)
        try:
            self.machine.call(FUNC, self.rec, limit=600)
        except emu.UcError as err:
            raise CaseFailure(f"mode {mode:#x} flags ({inventory_flag}, {chat_flag}): faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"mode {mode:#x} flags ({inventory_flag}, {chat_flag}): did not return "
                              f"(EIP {mu.reg_read(UC_X86_REG_EIP):#x})")
        highlights = tuple(self.machine.r32(HIGHLIGHT_BASE + i * 4) for i in range(HIGHLIGHT_COUNT))
        hovered = tuple(self.machine.r32(addr) for addr in HOVERED)
        return {
            "trace": tuple(self.trace),
            "flag": self.machine.r32(self.rec + FIELD_FLAG),
            "result": self.machine.r32(self.rec + FIELD_RESULT),
            "highlights": highlights,
            "hovered": hovered,
        }


def expected(mode, inventory_flag, chat_flag, mutation=None):
    """Handled on this mode; the hover drop needs a closed inventory and the close needs a shut chat box."""
    inside = mode == CUBE_MODE or (mutation == "gate_widened" and mode == 0xD)
    if not inside:
        return {"trace": (), "flag": SENTINEL, "result": SENTINEL,
                "highlights": (SENTINEL,) * HIGHLIGHT_COUNT, "hovered": (SENTINEL,) * len(HOVERED)}

    # The caller asks for UI state 1 on each accepted run, right after the notify.
    trace = [("ui_state", INVENTORY_FLAG)]
    if mutation != "notify_dropped":
        trace.insert(0, ("notify", OFFSET_IN_BLOCK))
    flags = 1 if mutation != "handled_write_dropped" else SENTINEL
    result = 0 if mutation != "result_stored_one" else 1

    drop_hover = inventory_flag == 0 or mutation == "inventory_test_inverted"
    close_out = chat_flag == 0 or mutation == "chat_test_dropped"
    if drop_hover:
        highlights = (-1 & 0xFFFFFFFF,) * HIGHLIGHT_COUNT
        hovered = (0,) * len(HOVERED)
        if mutation == "highlights_left":
            highlights = (SENTINEL,) * HIGHLIGHT_COUNT
        if mutation == "hovered_left":
            hovered = (SENTINEL,) * len(HOVERED)
    else:
        highlights = (SENTINEL,) * HIGHLIGHT_COUNT
        hovered = (SENTINEL,) * len(HOVERED)

    if close_out and mutation != "cube_close_dropped":
        trace.append(("cube_close",))

    return {"trace": tuple(trace), "flag": flags, "result": result, "highlights": highlights, "hovered": hovered}


def check_case(rig, mode, inventory_flag, chat_flag, mutation=None):
    got = rig.run(mode, inventory_flag, chat_flag)
    want = expected(mode, inventory_flag, chat_flag, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"mode {mode:#x} flags ({inventory_flag}, {chat_flag}): " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=28)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    triples = [(CUBE_MODE, 0, 0), (CUBE_MODE, 0, 1), (CUBE_MODE, 1, 0), (CUBE_MODE, 1, 1),
               (0xD, 0, 0), (0xF, 1, 1)]
    cases = triples * max(1, args.count // len(triples))
    for mode, inventory_flag, chat_flag in cases:
        check_case(rig, mode, inventory_flag, chat_flag)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} cube_screen_close_request")

    if args.mutation_check:
        mutants = [
            ("lets panel mode 0xd through the gate", "gate_widened", 0xD, 1, 1),
            ("leaves the handled flag at its sentinel", "handled_write_dropped", CUBE_MODE, 0, 0),
            ("stores 1 in the result field", "result_stored_one", CUBE_MODE, 0, 0),
            ("drops the notify call", "notify_dropped", CUBE_MODE, 0, 0),
            ("inverts the inventory flag test", "inventory_test_inverted", CUBE_MODE, 1, 1),
            ("sends the close with the chat box open", "chat_test_dropped", CUBE_MODE, 0, 1),
            ("drops the cube close call", "cube_close_dropped", CUBE_MODE, 0, 0),
            ("leaves the highlight box untouched", "highlights_left", CUBE_MODE, 0, 0),
            ("leaves the hovered globals untouched", "hovered_left", CUBE_MODE, 0, 0),
        ]
        for name, mutation, mode, inventory_flag, chat_flag in mutants:
            try:
                check_case(rig, mode, inventory_flag, chat_flag, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on mode {mode:#x} flags "
                                 f"({inventory_flag}, {chat_flag})")
        print("mutants ok")


if __name__ == "__main__":
    main()