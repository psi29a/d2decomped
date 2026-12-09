# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00492770 (on an expansion game a message refreshes the weapon switch, then is handled) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python expansion_weapon_switch_message.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00492770

`FUN_00492770` (0x492770..0x4927b3) takes one stack argument, a message record, and returns with `ret 4`:

    if is_expansion() == 0:                      ; DAT_007a04f4, the expansion word skill_tips.py sets to 1
        return                                  ; no body at all: the record keeps its sentinels
    if record[0xc] & 0x40000000:                 ; bit 30 of lParam; controls.md reads it as the held key's repeat bit
        goto handled
    if ui_flag_get(5) != 0:                      ; index 5, the chat edit box (net-packets.md:757)
        goto handled
    FUN_0048a730()                               ; weapon-switch.md: refreshes the set in use and the hands' items
handled:
    record[0x18] = 1; record[0x1c] = 0
    FUN_00420290(record)                         ; marks the message handled and hands it on

The two tests stand between the expansion gate and the refresh, and each one leaves the marking intact: a repeat bit
or an open chat box skips only `FUN_0048a730`. The record's fields are read as the other handlers of this family do
(+0x18 handled, +0x1c the result; d2win-messages.md "The message record").

`ui_flag_get` (`FUN_00453a90`, client-frontier.md) returns the dword at `DAT_007a27c0[index]` with no bounds check.
No call site reaches this function (measured 2026-12-09: the whole disassembly holds no `call` to it); three absolute
pointers to it sit in .data at 0x70f8d4, 0x70f9c8 and 0x70fa2c, each after a code word of 0x57 among the handler lists
menu.md describes for the stash and Cube panels (0x489ce0 stash hover clear, 0x48a3e0 cube close request).

```sh
cd tools/emu
.venv/bin/python expansion_weapon_switch_message.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x492770

EXPANSION_WORD = 0x7A04F4     # is_expansion (FUN_0044dcc0) returns this dword; skill_tips.py sets it to 1
UI_FLAGS_BASE = 0x7A27C0      # ui_flag_get's table; index 5 is the chat edit box
CHAT_FLAG = 5

REPEAT_BIT = 0x40000000       # bit 30 of record +0xc (lParam)
LPARAM_FIELD = 0xC            # the word the repeat test reads

WEAPON_SWITCH = 0x48A730      # argumentless; weapon-switch.md gives it no name row yet
NOTIFY = 0x420290             # receives the record pointer

FIELD_FLAG = 0x18             # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C           # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16          # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                 # watched record size
SENTINEL = 0xBAD_F00D         # what each watched word holds before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.hook(WEAPON_SWITCH, self.on_weapon_switch, 0)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_weapon_switch(self, e):
        self.trace.append(("weapon_switch",))
        return 0

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def run(self, expansion, lparam, chat_flag):
        mu = self.machine.mu
        self.trace = []
        fill = SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4)
        mu.mem_write(self.block, fill)
        mu.mem_write(self.rec + LPARAM_FIELD, struct.pack("<I", lparam & 0xFFFFFFFF))
        self.machine.w32(EXPANSION_WORD, expansion & 0xFFFFFFFF)
        self.machine.w32(UI_FLAGS_BASE + CHAT_FLAG * 4, chat_flag & 0xFFFFFFFF)
        try:
            self.machine.call(FUNC, self.rec, limit=600)
        except emu.UcError as err:
            raise CaseFailure(f"expansion {expansion} lParam {lparam:#x} chat {chat_flag}: faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"expansion {expansion} lParam {lparam:#x} chat {chat_flag}: did not return "
                              f"(EIP {mu.reg_read(UC_X86_REG_EIP):#x})")
        return {
            "trace": tuple(self.trace),
            "flag": self.machine.r32(self.rec + FIELD_FLAG),
            "result": self.machine.r32(self.rec + FIELD_RESULT),
        }


def expected(expansion, lparam, chat_flag, mutation=None):
    """Marked handled on each expansion run; the refresh needs a clear repeat bit and a shut chat box."""
    if not expansion and mutation != "gate_dropped":
        return {"trace": (), "flag": SENTINEL, "result": SENTINEL}

    repeat_set = (lparam & REPEAT_BIT) != 0
    refresh_out = (not repeat_set and chat_flag == 0) or mutation in ("repeat_bit_ignored", "chat_test_dropped")
    trace = () if mutation == "weapon_switch_dropped" or not refresh_out else (("weapon_switch",),)
    flags = 1 if mutation != "handled_write_dropped" else SENTINEL
    result = 0 if mutation != "result_stored_one" else 1
    if mutation != "notify_dropped":
        trace += (("notify", OFFSET_IN_BLOCK),)
    return {"trace": tuple(trace), "flag": flags, "result": result}


def check_case(rig, expansion, lparam, chat_flag, mutation=None):
    got = rig.run(expansion, lparam, chat_flag)
    want = expected(expansion, lparam, chat_flag, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"expansion {expansion} lParam {lparam:#x} chat {chat_flag}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=16)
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
    words = [REPEAT_BIT, REPEAT_BIT | 0x20]          # the repeat bit set, and one clear of it
    flags = [0, 1]                                   # a shut and an open chat edit box
    combos = [(expansion, lparam, flag) for expansion in (1, 0) for lparam in words for flag in flags]
    cases = combos * max(1, args.count // len(combos))
    for expansion, lparam, flag in cases:
        check_case(rig, expansion, lparam, flag)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} expansion_weapon_switch_message")

    if args.mutation_check:
        mutants = [
            ("runs the body with the expansion word at 0", "gate_dropped", 0, REPEAT_BIT, 0),
            ("ignores the repeat bit", "repeat_bit_ignored", 1, REPEAT_BIT | 0x20, 0),
            ("refreshes with the chat box open", "chat_test_dropped", 1, 0, 1),
            ("drops the weapon switch call", "weapon_switch_dropped", 1, 0, 0),
            ("leaves the handled flag at its sentinel", "handled_write_dropped", 1, 0, 0),
            ("stores 1 in the result field", "result_stored_one", 1, 0, 0),
            ("drops the notify call", "notify_dropped", 1, REPEAT_BIT | 0x20, 1),
        ]
        for name, mutation, expansion, lparam, flag in mutants:
            try:
                check_case(rig, expansion, lparam, flag, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught with expansion {expansion}, lParam "
                                 f"{lparam:#x}, chat {flag}")
        print("mutants ok")


if __name__ == "__main__":
    main()