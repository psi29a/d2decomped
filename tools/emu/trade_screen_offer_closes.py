# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004897a0 (a trade-screen message handled, then the close request sent) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python trade_screen_offer_closes.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004897a0

`FUN_004897a0` (0x4897a0..0x4897d7) takes one stack argument, a message record, and returns with `ret 4`:

    if DAT_007bcbf0 == 0xb:                     ; net-packets.md/menu.md read this value as the trade screen
        record[0x18] = 1; record[0x1c] = 0
        FUN_00420290(record)                    ; marks the message handled and hands it on
        if ui_flag_get(5) == 0:                 ; UI flag 5 is the chat edit box open (net-packets.md)
            FUN_004b8cb0()                      ; sends C->S 0x4f close, net-packets.md "The trade close wait"

So there are two conditions and two callees. The first selects the panel mode; the second decides whether the
trade close actually goes out, and it is read after the notify rather than before it — an open chat box keeps
this handler from closing the window even though the record was already marked handled.

`FUN_004b8cb0` is argumentless and needs the packet layer, so the oracle replaces it with a stand-in that only
records the call; its own behaviour is covered by `tools/emu/trade_close.py`. The flag word belongs to
`ui_flag_get` (`FUN_00453a90`, one load at `[ECX*4 + 0x7a27c0]`), which is left running and fed the index 5
word directly.

`grep -n "call.*0x4897a0"` over an `objdump -d` dump of the binary (one pass, 2026-12-09) lists no direct call
site. Fixed cases pair panel mode 0xb with chat-flag 0 and 1 against refusals on 0xa, 0xc and 0xe; five mutants
are checked — another mode let through the gate, the handled write dropped, the result stored as 1 instead of 0,
the notify call dropped, and the flag test dropped so the close goes out with the box open. Each is caught at
--count 1 as well as on the default run.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4897A0

PANEL_MODE = 0x7BCBF0           # the panel-mode global (net-packets.md: the trade screen)
TRADE_MODE = 0xB                # the only mode that runs the body
UI_FLAGS_BASE = 0x7A27C0        # ui_flag_get's table; index 5 is the chat edit box open
CHAT_FLAG_INDEX = 5
NOTIFY = 0x420290               # receives the record pointer, then the flag is read
TRADE_CLOSE = 0x4B8CB0          # argumentless: sends the C->S close request

FIELD_FLAG = 0x18               # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C             # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16            # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                   # watched record size
SENTINEL = 0xEEEE_EEEE          # what both fields hold before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.hook(NOTIFY, self.on_notify, 1)
        self.machine.hook(TRADE_CLOSE, self.on_trade_close, 0)

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def on_trade_close(self, e):
        self.trace.append(("trade_close",))
        return 0

    def run(self, mode, chat_flag):
        mu = self.machine.mu
        self.trace = []
        mu.mem_write(self.block, bytes([SENTINEL & 0xFF]) * (OFFSET_IN_BLOCK + REC_SIZE))
        mu.mem_write(PANEL_MODE, (mode & 0xFFFFFFFF).to_bytes(4, "little"))
        index = CHAT_FLAG_INDEX * 4
        mu.mem_write(UI_FLAGS_BASE + index, (chat_flag & 0xFFFFFFFF).to_bytes(4, "little"))
        try:
            self.machine.call(FUNC, self.rec, limit=2000)
        except emu.UcError as err:
            raise CaseFailure(f"mode {mode:#x} chat {chat_flag}: faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"mode {mode:#x} chat {chat_flag}: did not return "
                              f"(EIP {mu.reg_read(UC_X86_REG_EIP):#x})")
        return {
            "trace": tuple(self.trace),
            "flag": self.machine.r32(self.rec + FIELD_FLAG),
            "result": self.machine.r32(self.rec + FIELD_RESULT),
        }


def expected(mode, chat_flag, mutation=None):
    """One notify plus the two field writes on this mode; the close only with a closed chat box."""
    if mode != TRADE_MODE and not (mutation == "gate_widened" and mode == 0xC):
        return {"trace": (), "flag": SENTINEL, "result": SENTINEL}

    flag, result = 1, 0
    if mutation == "handled_write_dropped":
        flag = SENTINEL
    elif mutation == "result_stored_one":                 # what panel_key_nonrepeat_action does instead
        result = 1

    trace = () if mutation == "notify_dropped" else (("notify", OFFSET_IN_BLOCK),)
    close_out = chat_flag == 0 or mutation == "flag_test_dropped"
    if close_out and mutation != "notify_dropped":
        trace = trace + (("trade_close",),)
    return {"trace": trace, "flag": flag, "result": result}


def check_case(rig, mode, chat_flag, mutation=None):
    got = rig.run(mode, chat_flag)
    want = expected(mode, chat_flag, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"mode {mode:#x} chat {chat_flag}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=25)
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
    pairs = [(TRADE_MODE, 0), (TRADE_MODE, 1), (0xA, 0), (0xC, 1), (0xE, 0)]
    cases = pairs * max(1, args.count // len(pairs))
    for mode, chat_flag in cases:
        check_case(rig, mode, chat_flag)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} trade_screen_offer_closes")

    if args.mutation_check:
        mutants = [
            ("lets panel mode 0xc through the gate", "gate_widened", 0xC, 0),
            ("leaves the handled flag at its sentinel", "handled_write_dropped", TRADE_MODE, 0),
            ("stores 1 in the result field", "result_stored_one", TRADE_MODE, 0),
            ("drops the notify call", "notify_dropped", TRADE_MODE, 1),
            ("sends the close with the chat box open", "flag_test_dropped", TRADE_MODE, 1),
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