# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0049a460 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python party_row_text.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0049a460

`party_row_text` (the gap map's 150 bytes at 0x49a460, last instruction
RET at 0x49a4f3; ECX a row selector, and three stack words the caller pushes:
the row baseline in EBX, an own-party flag, and a lookup value - party.md:633
names this function the party member's life bar, d2d not drawing it):

    XOR EAX,EAX ; EDX := 0xbe                ; colour 0 and offset 0xbe by default
    ECX > 4 -> CALL FUN_00502ef0 (set_font, ECX 0), then answer            ; the
                                              ; selector past the table's five entries
    JMP [ECX*4 + DAT_0049a4f8]               ; a read-only table: entries at
        ; 0x49a4a5 (string 0x1036), 0x49a476 (the status pair), 0x49a4ac
        ; (string 0x1037), 0x49a4b3 (string 0x1038), 0x49a4ba (string 0x13ef)
    the status entry (selector 1):
        word [third] == 0xffff -> answer without drawing anything
        flag == 0              -> string 0x1035, colour 8, offset 0xaf   ; orange
        else                   -> string 0x1034, colour 2, offset 0x9b   ; green
    every entry then:
        PUSH caller's ESI; ESI := [DAT_007a2858] (the panel x); PUSH the
            colour; ESI += the offset                    ; left
        CALL FUN_00524a30 (ECX the string id, a bare-RET lookup: its answer
                           in EAX is the text pointer)   ; another claim's code
        EDX := [row baseline] - [DAT_007a285c] - 2       ; y
        PUSH the text; right := left + 0x35; PUSH right; ECX := left
        CALL FUN_004a7080 (centered_glyph_draw: ECX left, EDX the value it
                           keeps as colour, stack right/text/colour), which
                           pops its three words          ; another claim's code
        POP ESI ; POP EBP ; RET 0xc                      ; the answer is draw's

party.md:560-562 gives the colours ("green (2) for our party, orange (8) for
another party") and :633 names this function the life bar. Its only caller per
XrefsTo on 2026-12-24 is FUN_0049c270 at 0x49c38b: ECX = [record+0x18], the
stack words are the row baseline (which steps by 0x26 per row), a flag that is
1 when the record's party equals its own and 0 otherwise, and a lookup answer
compared against word 0xffff. FUN_00524a30 resolves TBL strings
(tbl-strings.md:192); FUN_00502ef0 is `set_font` (tcpip-menu.md);
FUN_004a7080 is `centered_glyph_draw` (client-frontier.md, blocked with three
stack words in blocking_top20.py).

Hook rationale: both callees belong to other claims - the lookup logs the id
it receives and answers a scripted pointer whose low word carries the id, the
draw logs ECX, EDX and its three stack words and answers a scripted value,
which becomes this function's answer; set_font logs its id and answers a
scripted value too. The two panel globals are planted in .data per case. The
status entry is the only one whose behaviour branches on the stack words, so
fixed cases cover it with both flags, the 0xffff guard by word and by a dword
whose halves differ, every table entry once, and a selector past the table;
random cases vary all five planted values. Every mutant is caught by a fixed
case, so `--count 1` proves the same as the full run. The mutants:
status_flag_inverted, status_ids_swapped, guard_full_word, plain_colour_one,
right_off_by_one, y_loses_two, left_without_base, set_font_id_one,
ret_ignores_draw_answer, table_entry_shifted.

Re-check: Ghidra headless `Disasm 0x49a460 0x49a510`, `XrefsTo 0x49a460`,
`Disasm 0x49c270 0x49c3d0`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, \
    UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x49A460                  # party_row_text
TABLE = 0x49A4F8                 # the read-only selector table's words
STR_LOOKUP = 0x524A30            # TBL string by id, bare RET
SET_FONT = 0x502EF0              # set_font, bare RET
DRAW = 0x4A7080                  # centered_glyph_draw, pops three words
G_BASE_X = 0x7A2858              # the panel x global it adds its offsets to
G_BASE_Y = 0x7A285C              # the panel y global (negative) it subtracts
STATUS_IDS = (0x1035, 0x1034)    # orange (flag 0), green (else)
PLAIN_COLOUR, PLAIN_OFFSET = 0, 0xBE
STATUS_OFFSETS = (0xAF, 0x9B)    # orange, green
RIGHT_STEP = 0x35
Y_SLACK = 2
CALL_LIMIT = 20000

MUTATIONS = ("status_flag_inverted", "status_ids_swapped", "guard_full_word",
             "plain_colour_one", "right_off_by_one", "y_loses_two",
             "left_without_base", "set_font_id_one", "ret_ignores_draw_answer",
             "table_entry_shifted")

OBSERVABLES = ("events", "ret")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    selector = case["selector"] & MASK
    base_x = case["base_x"] & MASK
    base_y = case["base_y"] & MASK
    if selector > 4:
        events = [("font", (1 if mutation == "set_font_id_one" else 0,))]
        return {"events": tuple(events),
                "ret": case["font_ret"] & MASK}

    # the read-only table's entries: a plain string id or the status pair
    real = ["plain0", "status", "plain1", "plain2", "plain3"]
    ids = {"plain0": 0x1036, "plain1": 0x1037, "plain2": 0x1038,
           "plain3": 0x13EF}
    table = real if mutation != "table_entry_shifted" else \
        [real[(entry + 1) % 5] for entry in range(5)]
    slot = table[selector]

    string_id = None
    colour = 0
    offset = PLAIN_OFFSET
    if slot == "status":
        third = case["third"] & MASK
        guard = (third == 0xFFFF) if mutation == "guard_full_word" \
            else (third & 0xFFFF) == 0xFFFF
        if not guard:
            flag = s32(case["flag"])
            orange = (flag == 0) != (mutation == "status_flag_inverted")
            pair = STATUS_IDS[::-1] if mutation == "status_ids_swapped" \
                else STATUS_IDS
            string_id = pair[0 if orange else 1]
            colour = 8 if orange else 2
            offset = STATUS_OFFSETS[0 if orange else 1]
    else:
        string_id = ids[slot]
        colour = 1 if mutation == "plain_colour_one" else PLAIN_COLOUR

    events = []
    ret = 0
    if string_id is not None:
        left = (base_x if mutation != "left_without_base" else 0) + offset
        right = left + (RIGHT_STEP - 1
                        if mutation == "right_off_by_one" else RIGHT_STEP)
        y = ((case["row"] - base_y - (0 if mutation == "y_loses_two"
                                      else Y_SLACK)) & MASK)
        text = case["text_base"] | string_id
        colour_arg = colour
        events.append(("str", (string_id,)))
        events.append(("draw", (left & MASK, y, right & MASK, text & MASK,
                                colour_arg & MASK)))
        ret = 0 if mutation == "ret_ignores_draw_answer" \
            else case["draw_ret"] & MASK
    return {"events": tuple(events), "ret": ret}


def plan(base, selector, row, flag, third, base_x, base_y, text_base,
         draw_ret, font_ret):
    """Plant one shape and return the case."""
    return {"record": base, "selector": selector, "row": row & MASK,
            "flag": flag & MASK, "third": third & MASK,
            "base_x": base_x & MASK, "base_y": base_y & MASK,
            "text_base": text_base & MASK, "draw_ret": draw_ret & MASK,
            "font_ret": font_ret & MASK}


def fixed_cases(base):
    """The covering configurations; see the module docstring."""
    return [
        plan(base, 1, 0x260, 0, 7, 0x190, 0xFFFFFFC4, 0x7000_0000, 5, 3),
        plan(base, 1, 0x286, 1, 7, 0x190, 0xFFFFFFC4, 0x7000_0000, 0x99, 3),
        plan(base, 1, 0x2AC, 0, 0xFFFF, 0x190, 0xFFFFFFC4, 0x7000_0000, 5, 3),
        plan(base, 1, 0x2D2, 1, 0x1234_FFFF, 0x190, 0xFFFFFFC4,
             0x7000_0000, 5, 3),               # the guard by word only
        plan(base, 0, 0x2F8, 0, 3, 0x190, 0xFFFFFFC4, 0x7000_0000, 1, 3),
        plan(base, 2, 0x31E, 1, 9, 0x190, 0xFFFFFFC4, 0x7000_0000, 1, 3),
        plan(base, 3, 0x344, 0, 5, 0x190, 0xFFFFFFC4, 0x7000_0000, 1, 3),
        plan(base, 4, 0x36A, 1, 7, 0x190, 0xFFFFFFC4, 0x7000_0000, 1, 3),
        plan(base, 6, 0x390, 0, 7, 0x190, 0xFFFFFFC4, 0x7000_0000, 5, 0x2B),
        plan(base, 0xFFFFFFFF, 0x3B6, 1, 3, 0x190, 0xFFFFFFC4,
             0x7000_0000, 5, 0x2C),            # a selector past the table
    ]


def random_case(rng, base):
    """A random shape within the bounds the fixed cases cover."""
    selector = rng.choice([0, 1, 1, 2, 3, 4, 5, 6, rng.getrandbits(32)])
    third = rng.choice([0xFFFF, rng.randrange(0x1_0000),
                        (rng.getrandbits(16) << 16) | 0xFFFF])
    return plan(base, selector, rng.getrandbits(32), rng.getrandbits(32),
                third, rng.getrandbits(32), rng.getrandbits(32),
                0x7000_0000, rng.getrandbits(32), rng.getrandbits(32))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case plants its words. The TBL lookup answers a
    scripted pointer carrying the id, the draw logs its registers and stack
    and answers a scripted value, set_font logs its id and answers a scripted
    value; all three are another claims' code."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.script = {}
        machine = self.machine
        machine.hook(STR_LOOKUP, self.on_str, 0)
        machine.hook(SET_FONT, self.on_font, 0)
        machine.hook(DRAW, self.on_draw, 3)
        self.base = machine.alloc(0x100) & MASK

    def on_str(self, c):
        """The TBL lookup: log the id and answer a pointer whose low word is
        it, so the draw log shows which string went where."""
        string_id = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        self.events.append(("str", (string_id,)))
        return (self.script["text_base"] | string_id) & MASK

    def on_font(self, c):
        """set_font: log its id; answer the script."""
        self.events.append(("font", (c.mu.reg_read(UC_X86_REG_ECX) & MASK,)))
        return self.script["font_ret"]

    def on_draw(self, c):
        """centered_glyph_draw: log ECX, EDX and its three stack words;
        answer the script."""
        self.events.append(("draw", (
            c.mu.reg_read(UC_X86_REG_ECX) & MASK,
            c.mu.reg_read(UC_X86_REG_EDX) & MASK,
            c.arg(0) & MASK, c.arg(1) & MASK, c.arg(2) & MASK)))
        return self.script["draw_ret"]

    def setup(self, case):
        """Plant the two panel globals and remember this case's script."""
        machine = self.machine
        self.events = []
        self.script = case
        machine.w32(G_BASE_X, case["base_x"])
        machine.w32(G_BASE_Y, case["base_y"])

    def run(self, case):
        """Call FUN_0049a460 with the selector in ECX and the three stack
        words the caller pushes; report how it ended."""
        machine = self.machine
        eax = machine.call(FUNC, case["row"], case["flag"], case["third"],
                           ecx=case["selector"], limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return {"events": tuple(self.events), "ended": "return",
                "ret": eax & MASK}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} party_row_text")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()