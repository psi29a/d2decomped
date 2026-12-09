# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00489ce0 (stash screen handled, then the hover state dropped) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python stash_screen_hover_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00489ce0

`FUN_00489ce0` (0x489ce0..0x489d61) takes one stack argument, a message record, and returns with `ret 4`:

    if DAT_007bcbf0 == 0xc:                      ; menu.md: panel state 0xc is the stash
        record[0x18] = 1; record[0x1c] = 0
        FUN_00420290(record)                     ; marks the message handled and hands it on
        if ui_flag_get(5) == 0:                  ; UI flag 5 is the chat edit box open (net-packets.md)
            FUN_00455f20(0x19, 1, 0)             ; thiscall: ECX a UI id < 0x26, EDX an action, one stack dword
            FUN_00478600(0x4f, 0x12, 0, 0)       ; the C->S 0x4f send with sub-action 0x12, two stack dwords
        six dwords at 0x721e3c..0x721e50 := 0xffffffff
        DAT_007bcbe4, DAT_007bcbe8, DAT_007bcbf4, DAT_007bcbf8 := 0

The two conditions stack: the panel state selects the stash, and a clear chat flag decides whether the panel
routine, the packet, the highlight box and the hovered-item globals move. The `jne` at 0x489d0c jumps to
the epilogue, so with the box open the record is still marked handled and nothing else changes.

`or eax, -1` at 0x489d26 feeds those six dwords, so whatever `FUN_00478600` returns the highlight is left at
-1; panel-mode-state-reset.md records the same idiom for another handler. The hovered-item globals are the pair
char-panel.md reads when it describes an item under the cursor (`0x7bcbf4`, `0x7bcbe4`).

```sh
cd tools/emu
.venv/bin/python stash_screen_hover_clear.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x489CE0

PANEL_MODE = 0x7BCBF0           # the panel-mode global (menu.md: 0xc is the stash)
STASH_MODE = 0xC
UI_FLAGS_BASE = 0x7A27C0        # ui_flag_get's table; index 5 is the chat edit box open
CHAT_FLAG_INDEX = 5

NOTIFY = 0x420290               # receives the record pointer, then the flag is read
UI_PANEL = 0x455F20             # thiscall: ECX a UI id, EDX an action, one stack dword (ret 0x4)
STASH_UI_ID = 0x19              # the stash panel routine's own UI id, as menu.md records it
PACKET_SEND = 0x478600          # CL an opcode, EDX a sub-action, two stack dwords (ret 0x8 here)
SEND_OPCODE = 0x4F
SEND_SUBACTION = 0x12

HIGHLIGHT_BASE = 0x721E3C       # six dwords to 0xffffffff; char-panel.md: the hover highlight box
HIGHLIGHT_COUNT = 6             # through 0x721e50 inclusive
HOVERED = (0x7BCBE4, 0x7BCBE8, 0x7BCBF4, 0x7BCBF8)   # hovered-item state cleared to 0

FIELD_FLAG = 0x18               # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C             # record + 0x1c set here
OFFSET_IN_BLOCK = 16            # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                   # watched record size
SENTINEL = 0xEDEA_DBEF          # what each watched word holds before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.hook(NOTIFY, self.on_notify, 1)
        self.machine.hook(UI_PANEL, self.on_ui_panel, 1)
        self.machine.hook(PACKET_SEND, self.on_packet_send, 2)

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def on_ui_panel(self, e):
        mu = e.mu
        self.trace.append(("ui_panel", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 1

    def on_packet_send(self, e):
        mu = e.mu
        cl = mu.reg_read(UC_X86_REG_ECX) & 0xFF
        self.trace.append(("send", cl, mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 0

    def run(self, mode, chat_flag):
        mu = self.machine.mu
        self.trace = []
        fill = SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4)
        mu.mem_write(self.block, fill)
        for addr in [HIGHLIGHT_BASE + i * 4 for i in range(HIGHLIGHT_COUNT)] + list(HOVERED):
            mu.mem_write(addr, SENTINEL.to_bytes(4, "little"))
        mu.mem_write(PANEL_MODE, (mode & 0xFFFFFFFF).to_bytes(4, "little"))
        index = CHAT_FLAG_INDEX * 4
        mu.mem_write(UI_FLAGS_BASE + index, (chat_flag & 0xFFFFFFFF).to_bytes(4, "little"))
        try:
            self.machine.call(FUNC, self.rec, limit=600)
        except emu.UcError as err:
            raise CaseFailure(f"mode {mode:#x} chat {chat_flag}: faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"mode {mode:#x} chat {chat_flag}: did not return "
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


def expected(mode, chat_flag, mutation=None):
    """Handled plus the hover drop on this mode; the sends and the panel call only with a closed chat box."""
    inside = mode == STASH_MODE or (mutation == "gate_widened" and mode == 0xD)

    if not inside:
        return {"trace": (), "flag": SENTINEL, "result": SENTINEL,
                "highlights": (SENTINEL,) * HIGHLIGHT_COUNT, "hovered": (SENTINEL,) * len(HOVERED)}

    flag = 1 if mutation != "handled_write_dropped" else SENTINEL
    result = 0 if mutation != "result_stored_one" else 1

    highlights = (SENTINEL,) * HIGHLIGHT_COUNT
    hovered = (SENTINEL,) * len(HOVERED)
    trace = []
    if mutation != "notify_dropped":
        trace.append(("notify", OFFSET_IN_BLOCK))
    if not chat_flag:                       # 0x489d0c jumps past everything below when the box is open
        if mutation != "ui_panel_edx_zeroed":
            trace.append(("ui_panel", STASH_UI_ID, 1, 0))
        if mutation != "send_dropped":
            trace.append(("send", SEND_OPCODE, SEND_SUBACTION, 0, 0))
        highlights = (-1 & 0xFFFFFFFF,) * HIGHLIGHT_COUNT
        hovered = (0,) * len(HOVERED)
        if mutation == "highlights_left":
            highlights = (SENTINEL,) * HIGHLIGHT_COUNT
        if mutation == "hovered_left":
            hovered = (SENTINEL,) * len(HOVERED)

    return {"trace": tuple(trace), "flag": flag, "result": result, "highlights": highlights, "hovered": hovered}


def check_case(rig, mode, chat_flag, mutation=None):
    got = rig.run(mode, chat_flag)
    want = expected(mode, chat_flag, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"mode {mode:#x} chat {chat_flag}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=24)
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
    pairs = [(STASH_MODE, 0), (STASH_MODE, 1), (0xA, 0), (0xD, 1), (0xE, 0)]
    cases = pairs * max(1, args.count // len(pairs))
    for mode, chat_flag in cases:
        check_case(rig, mode, chat_flag)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} stash_screen_hover_clear")

    if args.mutation_check:
        mutants = [
            ("lets panel mode 0xd through the gate", "gate_widened", 0xD, 1),
            ("leaves the handled flag at its sentinel", "handled_write_dropped", STASH_MODE, 0),
            ("stores 1 in the result field", "result_stored_one", STASH_MODE, 0),
            ("drops the notify call", "notify_dropped", STASH_MODE, 0),
            ("passes action 0 to the panel routine", "ui_panel_edx_zeroed", STASH_MODE, 0),
            ("drops the packet send", "send_dropped", STASH_MODE, 0),
            ("leaves the highlight box untouched", "highlights_left", STASH_MODE, 0),
            ("leaves the hovered-item globals untouched", "hovered_left", STASH_MODE, 0),
        ]
        for name, mutation, mode, chat_flag in mutants:
            try:
                check_case(rig, mode, chat_flag, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on mode {mode:#x} chat {chat_flag}")
        print("mutants ok")


if __name__ == "__main__":
    main()