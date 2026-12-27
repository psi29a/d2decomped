# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00453b30 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python ui_roster_key_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00453b30

`ui_roster_key_draw` (the gap map's 120 bytes at 0x453b30, last instruction
the bare RET at 0x453ba7; no register or stack input):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x24   ; locals: [EBP-0x24] a wide buffer
                                            ; (12 words), [EBP-0xc] a byte one
    CALL 0x47a980                           ; the flag: (byte [0x712efc] >> 1) & 1
    TEST EAX,EAX ; JZ done                 ; not set: nothing happens
    CALL 0x463de0                           ; client_player_bno: [0x7a6a70], the
    TEST EAX,EAX ; JZ done                 ; client's own player unit; null: done
    MOV ECX,[EAX+0xc] ; CALL 0x479bb0       ; roster_find on the unit's +0xc id
                                            ; (a thunk into FUN_004792e0)
    TEST EAX,EAX ; JZ done                 ; no record: done
    PUSH ESI                                ; save the caller's ESI on this path
    MOV ECX,EAX ; CALL 0x479b80             ; roster_field_18: the record's +0x18,
                                            ; the S->C 0x65 sort key (party.md)
    PUSH 0x42f530 ; PUSH 0xc                ; vector_ctor_iterator (FUN_00403040,
    MOV ESI,EAX                            ; `RET 0x10`): with the record still in
    PUSH 0x2 ; LEA EAX,[EBP-0x24]          ; ECX, it calls its fourth argument
    PUSH EAX ; CALL 0x403040               ; (a `mov word [ecx],0; ret` at
                                            ; 0x42f530) on the wide buffer twelve
                                            ; times at stride 2 - zeroing it
    PUSH ESI                                ; wsprintfA([EBP-0xc], "%d" (the string
    LEA ECX,[EBP-0xc]                      ; at 0x6d57bc), the key) through the
    PUSH 0x6d57bc ; PUSH ECX               ; import at [0x6cc468]; EAX keeps the
    CALL dword ptr [0x6cc468]              ; key in ESI
    ADD ESP,0xc
    PUSH 0xc                                ; FUN_00526f20 (narrow_to_wide): the
    LEA EDX,[EBP-0xc]                       ; byte buffer into the wide one, up to
    LEA ECX,[EBP-0x24]                      ; 12 units (cursor-units.md)
    CALL 0x526f20
    PUSH 0x0 ; PUSH 0x4 ; PUSH 0x19         ; the draw step: FUN_00502320, ECX the
    MOV EDX,0x258                           ; wide text, EDX 600, stack (25, 4, 0)
    LEA ECX,[EBP-0x24]
    CALL 0x502320
 done: POP ESI (this path only) ; MOV ESP,EBP ; POP EBP ; RET

So when bit 1 of the flags word at 0x712efc is set and the client has a
roster record for its own player unit's +0xc id, it draws that record's +0x18
sort key as decimal text: "%d" of the signed dword (party.md:502 - the S->C
0x65 packet is "the player kill count in other projects"), widened and handed
to FUN_00502320 with (600, 25, 4, 0). The one caller is the game draw pass
FUN_00456ee0 at 0x4572c9 (XrefsTo on 2026-12-24; char-panel.md and act1-end.md
describe that function as the frame's draw). Its answer, when it draws, is
whatever FUN_00502320 returned; every early path answers 0.

The oracle hooks only roster_find's thunk (0x479bb0, nstack 0 - the real
scan of the roster list is another function's work) and the draw step
(FUN_00502320, nstack 3); everything else runs as game.exe's code: the flag
getter reads 0x712efc, client_player_bno reads 0x7a6a70, roster_field_18
reads the fake record's +0x18, vector_ctor_iterator zeroes the wide buffer
for real and wsprintfA (emu.py's built-in import) formats "%d" for real.
m.call fixes ESP at entry, so the frame addresses are constants: EBP =
STACK+STACK_SIZE-0x1004, the wide buffer at EBP-0x24 and the byte buffer at
EBP-0xc; the rig pre-zeroes the wide region so an early path's observable is
the zeros and not stack leftovers. The observables are the two hook logs (the
id roster_find was handed and the draw step's arguments), the 24 wide-buffer
bytes afterwards and the answer. Every mutant is caught by a fixed case, so
`--count 1` proves the same as the full run. The mutants: flag_bit_wrong,
player_null_ignored, find_null_ignored, id_offset_wrong, value_constant,
unsigned_format, draw_edx_zero, draw_args_swapped, success_answer_zero,
wide_not_written.

Re-check: Ghidra headless `Disasm 0x453b30 0x453bb0`, `XrefsTo 0x453b30`,
`Disasm 0x47a980 0x47a990` and `Disasm 0x403040 0x403070`.

`d2d` has no port of this drawing function found; the roster's own helpers
have oracles (tools/emu/roster_record_fill.py, roster_small.py).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x453B30                  # ui_roster_key_draw
FIND_THUNK = 0x479BB0            # roster_find's thunk, hooked here
DRAW_STEP = 0x502320             # the draw step, hooked here
FLAG_GLOBAL = 0x712EFC           # (byte >> 1) & 1 gates the whole drawing
PLAYER_GLOBAL = 0x7A6A70         # client_player_bno returns this
KEY_ID_OFFSET = 0xC              # the player unit's +0xc is the roster id
RECORD_KEY_OFFSET = 0x18         # the roster record's sort key
WIDE_UNITS = 12
EDX_SENTINEL = 0x1234ABCD        # not read by the function; must reach the hooks
CALL_LIMIT = 10000

# m.call fixes ESP at STACK+STACK_SIZE-0x1000 with the magic below it, so the
# frame of one call is always at the same addresses:
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4
FRAME_EBP = ENTRY_ESP - 4        # PUSH EBP ; MOV EBP,ESP
WIDE_ADDR = FRAME_EBP - 0x24     # the wide buffer's first word
NARROW_ADDR = FRAME_EBP - 0xC    # wsprintfA's byte buffer

MUTATIONS = ("flag_bit_wrong", "player_null_ignored", "find_null_ignored",
             "id_offset_wrong", "value_constant", "unsigned_format",
             "draw_edx_zero", "draw_args_swapped", "success_answer_zero",
             "wide_not_written")

OBSERVABLES = ("finds", "draws", "wide", "answer")


def pattern(size, seed):
    """A canary fill whose every byte differs from its neighbours'."""
    return bytes([(seed + 7 * index) & 0xFF for index in range(size)])


PLAYER_FILL = 0x6B               # the fake player unit's pre-fill
RECORD_FILL = 0x9E               # the fake roster record's pre-fill


class Rig:
    """One emulator; each case writes the two globals and two fake structures,
    calls the drawing function once and logs what the two hooked callees were
    handed. The wide buffer is pre-zeroed so an early path reads back zeros."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.finds = []
        self.draws = []
        self.scripted = {}
        m = self.machine
        m.hook(FIND_THUNK, self.on_find, 0)
        m.hook(DRAW_STEP, self.on_draw, 3)

    def on_find(self, c):
        """roster_find's thunk: ECX the id, EDX whatever came in; answers the
        scripted record."""
        self.finds.append((c.mu.reg_read(UC_X86_REG_ECX),
                           c.mu.reg_read(UC_X86_REG_EDX)))
        return self.scripted["find"]

    def on_draw(self, c):
        """The draw step: logs everything and answers the scripted value."""
        self.draws.append((c.mu.reg_read(UC_X86_REG_ECX),
                           c.mu.reg_read(UC_X86_REG_EDX),
                           *[c.arg(index) for index in range(3)]))
        return self.scripted["draw"]

    def setup(self, case):
        m = self.machine
        self.finds = []
        self.draws = []
        record = m.alloc(0x40)
        m.mu.mem_write(record, pattern(0x40, RECORD_FILL))
        m.w32(record + RECORD_KEY_OFFSET, case.get("value", 0))
        self.scripted["find"] = record if case.get("found", True) else 0
        self.scripted["draw"] = case.get("draw_ret", 0x77) & 0xFFFFFFFF
        m.w32(FLAG_GLOBAL, case.get("flags", 0))
        if case.get("player", True):
            player = m.alloc(0x20)
            m.mu.mem_write(player, pattern(0x20, PLAYER_FILL))
            m.w32(player + KEY_ID_OFFSET, case.get("id", 0))
            m.w32(PLAYER_GLOBAL, player)
        else:
            m.w32(PLAYER_GLOBAL, 0)
        m.mu.mem_write(WIDE_ADDR, bytes(2 * WIDE_UNITS))   # so an early path is
        #                                            zeros, not stack leftovers
        return record

    def run(self):
        m = self.machine
        answer = m.call(FUNC, edx=EDX_SENTINEL, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return answer

    def observe(self, answer):
        return {"finds": list(self.finds), "draws": list(self.draws),
                "wide": bytes(self.machine.read(WIDE_ADDR, 2 * WIDE_UNITS)),
                "answer": answer & 0xFFFFFFFF}


def signed32(value):
    """The low 32 bits as an x86 signed integer."""
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    flags = case.get("flags", 0) & 0xFFFFFFFF
    bit = 1 if mutation == "flag_bit_wrong" else 2
    has_player = case.get("player", True) or mutation == "player_null_ignored"
    found = case.get("found", True) or mutation == "find_null_ignored"
    draw_ret = case.get("draw_ret", 0x77) & 0xFFFFFFFF
    empty = {"finds": [], "draws": [], "wide": bytes(2 * WIDE_UNITS), "answer": 0}

    if (flags & bit) == 0 or not has_player:         # the flag and the unit gate
        return empty
    id_value = case.get("id", 0) & 0xFFFFFFFF
    if mutation == "id_offset_wrong":                # another offset reads the canary
        id_value = int.from_bytes(pattern(0x20, PLAYER_FILL)[8:12], "little")
    finds = [(id_value, EDX_SENTINEL)]

    if not found:                                    # no record: the find was last
        return {"finds": finds, **{k: v for k, v in empty.items() if k != "finds"}}

    raw = 4242 if mutation == "value_constant" else case.get("value", 0) & 0xFFFFFFFF
    text = str(raw) if mutation == "unsigned_format" else str(signed32(raw))
    wide_image = bytearray(2 * WIDE_UNITS)
    if mutation != "wide_not_written":
        for index, character in enumerate(text):
            wide_image[2 * index:2 * index + 2] = ord(character).to_bytes(2, "little")
    draws = [(WIDE_ADDR,
              0 if mutation == "draw_edx_zero" else 0x258,
              *((4, 0x19) if mutation == "draw_args_swapped" else (0x19, 4)),
              0)]
    answer = 0 if mutation == "success_answer_zero" else draw_ret
    return {"finds": finds, "draws": draws, "wide": bytes(wide_image),
            "answer": answer}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    cases = []
    cases.append({"flags": 2, "id": 0x31, "value": 42})                # the whole walk:
    #                                                          key 42 drawn, answer 0x77
    cases.append({"flags": 2, "id": 1, "value": -2147483648,           # the signed minimum: an
                  "draw_ret": 0})                                      # unsigned reading differs
    cases.append({"flags": 1, "id": 5, "value": 9})                    # bit 0 only: no draw
    cases.append({"flags": 2, "player": False, "value": 3})            # no player unit: nothing
    cases.append({"flags": 2, "id": 7, "value": 5, "found": False,     # no record: nothing after
                  "draw_ret": 0x11})                                   # the find
    cases.append({"flags": 2, "id": 0x22222222, "value": 7,            # a distinctive id: another
                  "draw_ret": 3})                                      # offset reads the canary
    cases.append({"flags": 2, "id": 0, "value": 0, "draw_ret": 0x99})  # the zero key: text "0"
    return cases


def random_case(rng):
    """A random flag word, player state, id and key value."""
    case = {"flags": rng.choice((rng.randrange(256), rng.randrange(256) | 2)),
            "player": rng.random() < 0.8,
            "id": rng.randrange(0, 4294967296),
            "value": rng.choice((rng.randrange(-50, 1000),
                                 rng.randrange(-2147483648, 2147483648))),
            "found": rng.random() < 0.8}
    if rng.random() < 0.5:
        case["draw_ret"] = rng.randrange(0, 4294967296)
    return case


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            answer = rig.run()
            got = rig.observe(answer)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} {brief(case)}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} ui_roster_key_draw")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()