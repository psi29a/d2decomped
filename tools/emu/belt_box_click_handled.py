# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00499d10 (a click in the inventory area takes an item out of the belt slot under it) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python belt_box_click_handled.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00499d10

`FUN_00499d10` (0x499d10..0x499ddd) takes one stack argument, a message record, and returns with `ret 4`. Every callee is
stubbed here, so what this measures is the order of its ten calls and which exits leave the record unmarked:

    if FUN_0044da30() != 0 or FUN_00463df0() != 0:      ; two one-instruction gates (record[+0x18] = 0)
        record[0x18] = 0; return                       ; and no notify at all
    y = record[0xe] word, stashed over the argument slot; x = record[0xc] word
    player = FUN_00463dd0()                            ; client_player, kept in EBX for two calls further down
    if FUN_00498dc0(record) == 0:                      ; d2common-items.md reads the answer as "on a belt slot"
        record[0x18] = 0; DAT_0x7bef94 = 0; return      ; panel_hover_reset zeroes that word too (frontier-ring.md:96)
    record[0x18] = 1; record[0x1c] = 0
    state = FUN_00468830()                             ; the cursor state, DAT_0x7a6af0 (names.tsv:835)
    if state == 6: FUN_00453ec0()                      ; argumentless; it reads that same word itself
    else:
        state = FUN_00468830()                         ; read a second time
        if state == 8: FUN_00478680(CL=0x4c, EDX=-1)
    box = FUN_004987e0(ECX=y, one stack dword y)       ; the belt box under the point (names.tsv:835)
    if box < 0:                                        ; signed, so -1 means "no box here"
        record[0x18] = 0; return                       ; un-marked again, and no notify
    index = (record[+0x8] >> 2) & 1                    ; one bit of the record's dword at +0x8
    FUN_00498a90(EAX=index, ECX=player[0x60], EDX=player)   ; unit-sounds.md: takes an item from the belt
    FUN_00420290(record)                               ; the notify, and this is its only path

Three of the four exits leave the record unmarked and send nothing on, so a mutant that marks handled unconditionally is
caught before any state matters.

```sh
cd tools/emu
.venv/bin/python belt_box_click_handled.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x499D10

IN_GAME_GATE = 0x44DA30          # returns DAT_0x7a0620; non-zero sends the record out unmarked
LEVEL_GATE = 0x463DF0            # DAT_0x7a6a70 and [that + 0x10]; the key handler at 0x4689d0 runs this pair too
CLIENT_PLAYER = 0x463DD0        # names.tsv row for this address

SLOT_TEST = 0x498DC0             # ECX the record; d2common-items.md reads the answer as "on a belt slot"
CURSOR_STATE = 0x468830          # returns DAT_0x7a6af0, the cursor state (names.tsv:835)
STATE_SIX_ACTION = 0x453EC0      # argumentless
CONFIG_WRITE = 0x478680          # CL a code, EDX a value
BOX_LOOKUP = 0x4987E0            # ECX y plus one stack dword y; names.tsv:835 calls it the belt box under the point
BELT_TAKE = 0x498A90             # EAX an index, ECX player[0x60], EDX the player (unit-sounds.md)
NOTIFY = 0x420290                # receives the record pointer

HOVER_WORD = 0x7BEF94            # cleared when the click misses a belt slot
PLAYER = 0x500000               # a stand-in player object in the emulator's heap
SLOT_OFFSET = 0x60               # what the caller reads out of it for BELT_TAKE's ECX

Y_FIELD = 0xE                 # the record's y word, what BOX_LOOKUP is handed
STATE_SIX = 6
STATE_EIGHT = 8
CONFIG_CODE = 0x4C
CONFIG_VALUE = 0xFFFFFFFF

FIELD_FLAG = 0x18                # record + 0x18, handled
FIELD_RESULT = 0x1C              # record + 0x1c, the result
INDEX_FIELD = 0x8                # the dword whose bit 2 selects BELT_TAKE's index

OFFSET_IN_BLOCK = 16             # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                    # watched record size
SENTINEL = 0xFACE_CAFE           # what each watched word holds before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.gate_in_game = 0
        self.gate_level = 0
        self.on_slot = True
        self.state = STATE_SIX
        self.box = 3
        self.state_reads = 0
        self.trace = []
        self.machine.w32(PLAYER + SLOT_OFFSET, PLAYER + SLOT_OFFSET)
        for address, handler, depth in ((IN_GAME_GATE, self.on_gate_in_game, 0), (LEVEL_GATE, self.on_gate_level, 0),
                                        (CLIENT_PLAYER, self.on_client_player, 0), (SLOT_TEST, self.on_slot_test, 0),
                                        (CURSOR_STATE, self.on_cursor_state, 0), (STATE_SIX_ACTION, self.on_state_six, 0),
                                        (CONFIG_WRITE, self.on_config_write, 0), (BOX_LOOKUP, self.on_box_lookup, 1),
                                        (BELT_TAKE, self.on_belt_take, 1), (NOTIFY, self.on_notify, 1)):
            self.machine.hook(address, handler, depth)

    def on_gate_in_game(self, e):
        return self.gate_in_game & 0xFFFFFFFF

    def on_gate_level(self, e):
        return self.gate_level & 0xFFFFFFFF

    def on_client_player(self, e):
        self.trace.append(("player",))
        return PLAYER

    def on_slot_test(self, e):
        self.trace.append(("slot_test",))
        return int(self.on_slot)

    def on_cursor_state(self, e):
        self.state_reads += 1
        self.trace.append(("state", self.state_reads))
        return self.state & 0xFFFFFFFF

    def on_state_six(self, e):
        self.trace.append(("state_six",))
        return 0

    def on_config_write(self, e):
        code = e.mu.reg_read(UC_X86_REG_ECX) & 0xFF
        value = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        self.trace.append(("config_write", code, value))
        return 0

    def on_box_lookup(self, e):
        self.trace.append(("box_lookup", e.arg(0)))
        return self.box & 0xFFFFFFFF

    def on_belt_take(self, e):
        index = e.mu.reg_read(UC_X86_REG_EAX)
        slot = e.mu.reg_read(UC_X86_REG_ECX)
        self.trace.append(("belt_take", index, slot - PLAYER if slot else slot))
        return 0

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def run(self, gate_in_game, gate_level, on_slot, state, box, y, index_word):
        machine = self.machine
        mu = machine.mu
        (self.gate_in_game, self.gate_level, self.on_slot,
         self.state, self.box) = gate_in_game, gate_level, on_slot, state, box
        self.state_reads = 0
        self.trace = []
        fill = SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4)
        mu.mem_write(self.block, fill)
        self.machine.w32(HOVER_WORD, SENTINEL)       # reset per case so a miss's zero shows up
        mu.mem_write(self.rec + INDEX_FIELD, index_word.to_bytes(4, "little"))   # the record's own dword at +0x8
        mu.mem_write(self.rec + Y_FIELD, y.to_bytes(2, "little", signed=False))  # x stays at its sentinel
        try:
            machine.call(FUNC, self.rec, limit=600)
        except emu.UcError as err:
            raise CaseFailure(f"gate ({gate_in_game}, {gate_level}) state {state} box {box}: faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"gate ({gate_in_game}, {gate_level}) state {state} box {box}: did not return")
        return {"trace": tuple(self.trace), "flag": machine.r32(self.rec + FIELD_FLAG),
                "result": machine.r32(self.rec + FIELD_RESULT), "hover_word": machine.r32(HOVER_WORD)}


def expected(case, mutation=None):
    """gate_in_game, gate_level, on_slot, state, box, y, index_word -> the calls and the three watched words."""
    gate_in_game, gate_level, on_slot, state, box, y, index_word = case

    if (gate_in_game or gate_level) and mutation != "gates_dropped":
        return {"trace": (), "flag": 0, "result": SENTINEL, "hover_word": SENTINEL}   # 0x499dd5 clears +0x18

    trace = [("player",), ("slot_test",)]
    if not on_slot:
        hover = SENTINEL if mutation == "hover_cleared" else 0
        return {"trace": tuple(trace), "flag": 0, "result": SENTINEL, "hover_word": hover}

    marked_flag = 1 if mutation != "handled_write_dropped" else SENTINEL
    marked_result = 1 if mutation == "result_stored_one" else 0

    if state == STATE_SIX:
        trace += [("state", 1), ("state_six",)] if mutation != "state_six_dropped" else [("state", 1)]
    else:
        trace.append(("state", 1))
        if mutation != "second_read_skipped":
            trace.append(("state", 2))
        if state == STATE_EIGHT and mutation != "config_write_dropped":
            trace.append(("config_write", CONFIG_CODE, CONFIG_VALUE & 0xFFFFFFFF))

    trace.append(("box_lookup", y))
    if box < 0 and mutation != "sign_check_dropped":
        # This exit writes only +0x18 = 0; the result field keeps what the hit path stored earlier.
        return {"trace": tuple(trace), "flag": 0, "result": marked_result, "hover_word": SENTINEL}

    index = (index_word >> 2) & 1
    if mutation != "belt_take_dropped":
        trace.append(("belt_take", index, SLOT_OFFSET))
    if mutation != "notify_dropped":
        trace.append(("notify", OFFSET_IN_BLOCK))
    return {"trace": tuple(trace), "flag": marked_flag, "result": marked_result, "hover_word": SENTINEL}


def check_case(rig, case, mutation=None, want_case=None):
    gate_in_game, gate_level, on_slot, state, box, y, index_word = case
    got = rig.run(gate_in_game, gate_level, on_slot, state, box, y, index_word)
    want = expected(want_case if want_case is not None else case, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"gate ({gate_in_game}, {gate_level}) state {state} box {box} y {y}: " + "; ".join(problems))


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
    # Both gates clear, the slot test both ways, three cursor states and a box that does and does not exist, with two
    # index words so the bit the caller shifts out is exercised twice.
    sweep = [(0, 0, on_slot, state, box, point, word) for on_slot in (True, False)
             for state in (STATE_SIX, STATE_EIGHT, 0) for box in (3, -1) for point in (77, 259) for word in (0x4, 0x8)]
    sweep += [(1, 0, True, STATE_SIX, 3, 77, 0x4), (0, 1, False, STATE_EIGHT, -1, 5, 0x8)]
    # The sweep is fixed: every gate, boundary point and screen size runs at any --count.
    cases = [sweep[i % len(sweep)] for i in range(max(args.count, len(sweep)))]

    for case in cases:
        check_case(rig, case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} belt_box_click_handled")

    if args.mutation_check:
        mutants = [
            ("mutant ignores the two gates", "gates_dropped"),
            ("mutant inverts the belt slot test", "slot_test_inverted"),
            ("mutant leaves the hover word alone on a miss", "hover_cleared"),
            ("mutant skips the second cursor state read", "second_read_skipped"),
            ("mutant drops the state 6 action", "state_six_dropped"),
            ("mutant drops the config write", "config_write_dropped"),
            ("mutant ignores the box lookup's sign", "sign_check_dropped"),
            ("mutant drops the belt take", "belt_take_dropped"),
            ("mutant leaves the handled flag at its sentinel", "handled_write_dropped"),
            ("mutant stores 1 in the result field", "result_stored_one"),
            ("mutant drops the notify call", "notify_dropped"),
        ]
        for label, mutation in mutants:
            if mutation == "slot_test_inverted":
                hit = False
                for case in sweep:
                    flipped = (case[0], case[1], not case[2], *case[3:])
                    try:
                        check_case(rig, flipped, mutation=mutation, want_case=case)
                    except CaseFailure as err:
                        print(f"{label}: caught - {err}")
                        hit = True
                        break
                if not hit:
                    raise SystemExit(f"{label} was not caught")
                continue
            hit = False
            for case in sweep:
                try:
                    check_case(rig, case, mutation=mutation)
                except CaseFailure as err:
                    print(f"{label}: caught - {err}")
                    hit = True
                    break
            if not hit:
                raise SystemExit(f"{label} was not caught on any of the {len(sweep)} sweep cases")
        print("mutants ok")


if __name__ == "__main__":
    main()