# SPDX-License-Identifier: GPL-3.0-or-later
r"""chat_emit_line against game.exe (FUN_00447b00).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u chat_emit_line.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00447b00

FUN_00447b00 (comcallback.md "The functions": "(EDX name part, stack text and
the name part's colour, ESI the text's colour; ret 8): both widened (0x240)
and passed through FUN_00446a90; the name part gets its colour code before and
the text's after (FUN_00447940, FUN_00447870), the text appended, and the line
added to the chat box (FUN_0043e610)") assembles one chat line on its frame.
Callers: FUN_004481b0 (chat_format_sender_line) and FUN_004481f0.

Flow from the disassembly (0x447b00..0x447b9e):

- Two 0x480-byte frame buffers are zeroed; narrow_to_wide FUN_00526f20 widens
  the EDX name part into the first and the first stack word (the text) into
  the second, each with the count 0x240 on the stack (`RET 4`).
- The post-processing helper FUN_00446a90 runs on each buffer, one stack word
  each (`RET 0x4` measured at its epilogue). At the first call ECX still
  carries the second buffer's address: nothing between the two widen calls
  writes it and the stub hook leaves registers alone.
- The name part gets its colour code before it (FUN_00447940, ECX the buffer,
  EDX the second stack word) and the text's code after it (FUN_00447870, ECX
  the same buffer, EDX ESI): both fastcalls with no stack words.
- wcs_cat FUN_00526700 appends the text buffer to the line (ECX the
  destination, EDX the source), then the chat box takes the assembled line and
  the text colour again (FUN_0043e610, `RET` only); its answer is the final
  EAX - the function has no other exit.

Nothing here dereferences the arguments in game.exe's own code - every pointer
is handed to a hooked callee - so the observables are the call trace with each
site's registers and stack words, the final EAX, ESP and EIP. The frame sits
at a fixed place (call() fixes the stack), so both buffer addresses are model
constants. Ten mutants - `widen_count_wrong`, `name_text_swapped`,
`post_first_skipped`, `post_buffers_swapped`, `colour_codes_swapped`,
`code_before_colour_zeroed`, `concat_args_swapped`, `concat_skipped`,
`chat_add_colour_wrong` and `chat_add_skipped` - each diverge on a fixed case
(the self-check proves it) and are caught at the default count and at
`--count 1`. Checks game.exe only: d2d has no counterpart of this formatter
yet.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x447B00                  # chat_emit_line: EDX + ESI + two stack words, RET 8
WIDEN = 0x526F20                 # narrow_to_wide: ECX dst, EDX src, count on the stack, ret 4
POST = 0x446A90                  # the post-processing helper: one stack word, ret 4
CODE_BEFORE = 0x447940           # puts the colour code before the string, ECX/EDX fastcall
CODE_AFTER = 0x447870            # the colour code after, ECX/EDX fastcall
CONCAT = 0x526700                # wcs_cat: ECX dst, EDX src, plain RET
CHAT_ADD = 0x43E610              # the chat box takes the line, ECX the text, EDX the colour

WIDE_COUNT = 0x240               # the count word both widen calls push
CHAT_ANSWER = 1                  # FUN_0043e610 answers 1 (chatdlg.md); it is the final EAX

MASK = 0xFFFFFFFF

# call() writes RET_MAGIC below the two stack words; PUSH EBP then leaves EBP
# twelve bytes lower, so the zeroed buffers sit at fixed frame offsets.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4 - 8          # the return word above the two arguments
BUF_LINE = BASE - 4 - 0x480 - 0xC        # [EBP - 0x480]: the name part, later the line
BUF_TEXT = BASE - 4 - 0x900 - 0xC        # [EBP - 0x900]: the text part


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks every callee; each hook records its registers and stack words."""

    def __init__(self, machine):
        self.events = []
        machine.hook(WIDEN, self.widen, 1)
        machine.hook(POST, self.post, 1)
        machine.hook(CODE_BEFORE, self.code_before, 0)
        machine.hook(CODE_AFTER, self.code_after, 0)
        machine.hook(CONCAT, self.concat, 0)
        machine.hook(CHAT_ADD, self.chat_add, 0)

    def widen(self, machine):
        self.events.append(("widen", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return 0

    def post(self, machine):
        self.events.append(("post", machine.mu.reg_read(UC_X86_REG_ECX), machine.arg(0)))
        return 0

    def code_before(self, machine):
        self.events.append(("code_before", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def code_after(self, machine):
        self.events.append(("code_after", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def concat(self, machine):
        self.events.append(("concat", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return BUF_LINE                       # wcs_cat keeps the destination in EAX

    def chat_add(self, machine):
        self.events.append(("chat_add", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return CHAT_ANSWER


def parse(case, mutation=None):
    """The event list and the final EAX; every case runs the full sequence."""
    name = case["name_ptr"] & MASK
    text = case["text_ptr"] & MASK
    name_colour = case["name_colour"] & MASK
    text_colour = case["text_colour"] & MASK
    events = []
    first_src, second_src = (name, text)
    if mutation == "name_text_swapped":
        first_src, second_src = second_src, first_src
    count = 0x120 if mutation == "widen_count_wrong" else WIDE_COUNT
    events.append(("widen", BUF_LINE, first_src, count))
    events.append(("widen", BUF_TEXT, second_src, count))
    post_buffers = (BUF_LINE, BUF_TEXT)
    if mutation == "post_buffers_swapped":
        post_buffers = (BUF_TEXT, BUF_LINE)
    if mutation != "post_first_skipped":
        events.append(("post", BUF_TEXT, post_buffers[0]))
    events.append(("post", BUF_TEXT, post_buffers[1]))
    before_colour, after_colour = name_colour, text_colour
    if mutation == "colour_codes_swapped":
        before_colour, after_colour = after_colour, before_colour
    if mutation == "code_before_colour_zeroed":
        before_colour = 0
    events.append(("code_before", BUF_LINE, before_colour))
    events.append(("code_after", BUF_LINE, after_colour))
    concat_pair = (BUF_LINE, BUF_TEXT)
    if mutation != "concat_skipped":
        if mutation == "concat_args_swapped":
            concat_pair = (BUF_TEXT, BUF_LINE)
        events.append(("concat", *concat_pair))
    add_colour = name_colour if mutation == "chat_add_colour_wrong" else text_colour
    if mutation != "chat_add_skipped":
        events.append(("chat_add", BUF_LINE, add_colour))
    return events, CHAT_ANSWER


def fixed_cases():
    """Distinct pointers and colours, the null and high-bit edges, and both
    colours equal (only a swap mutant can notice that one)."""
    return [
        {"name_ptr": 0x400A0, "text_ptr": 0x400B0, "name_colour": 3, "text_colour": 5},
        {"name_ptr": 0, "text_ptr": MASK, "name_colour": 0, "text_colour": 0},
        {"name_ptr": 0x80000000, "text_ptr": 0xC0FFEE, "name_colour": 0xFF, "text_colour": 0x100},
        {"name_ptr": 0x400C0, "text_ptr": 0x400D0, "name_colour": 7, "text_colour": 7},
    ]


def random_case(rng):
    pool = [0, 1, 0x7F, 0x80, 0xFF, rng.getrandbits(32)]
    return {
        "name_ptr": rng.choice(pool + [rng.getrandbits(16) << 16]),
        "text_ptr": rng.choice(pool + [rng.getrandbits(16) | 0x1000000]),
        "name_colour": rng.choice(pool),
        "text_colour": rng.choice(pool),
    }


def describe(case):
    return (f"name={case['name_ptr'] & MASK:#x} text={case['text_ptr'] & MASK:#x} "
            f"colours=({case['name_colour'] & MASK},{case['text_colour'] & MASK})")


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    rig.events = []
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want = parse(case, mutation)
    # The two STOSD.REP loops alone run 2 * 0x120 stores; the budget has to
    # cover them plus every hooked call's trampoline.
    eax = machine.call(FUNC, case["text_ptr"], case["name_colour"],
                       edx=case["name_ptr"], regs={"ESI": case["text_colour"]}, limit=100000)
    if rig.events != want[0]:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want[0]}")
    if eax != want[1]:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want[1]:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != ENTRY_SP + 4 + 8:
        raise CaseFailure(f"{label}: ESP {sp:#x}, RET 8 wants {ENTRY_SP + 12:#x}")


CLAIMS = (
    "widen_count_wrong",
    "name_text_swapped",
    "post_first_skipped",
    "post_buffers_swapped",
    "colour_codes_swapped",
    "code_before_colour_zeroed",
    "concat_args_swapped",
    "concat_skipped",
    "chat_add_colour_wrong",
    "chat_add_skipped",
)


def main():
    parser = argparse.ArgumentParser(description="the formatted chat line emitter")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} chat_emit_line")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()