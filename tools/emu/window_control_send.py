# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00451d10 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python window_control_send.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00451d10

`FUN_00451d10` (0x451d10..0x451d95, 136 bytes, `RET 8`, the callee cleaning
its two stack words), the window-control message sender named
`window_control_send` (unnamed-frontier.md):

    PUSH EBP ; MOV EBP,ESP
    TEST ECX,ECX ; JNZ dispatch
      PUSH 0x131                     ; the line of the null-control assert
      CALL 0x00408090                ; the assert callee, hook below
      PUSH EAX ; PUSH 0x6cc837 ; CALL 0x00408a60   ; the diagnostic, hook below
      ADD ESP,0xc ; PUSH -0x1 ; CALL 0x00681e09    ; exit(-1), hook below
    dispatch: CMP EDX,0x3 ; JA out    ; kinds past 3 do nothing
      JMP dword ptr [EDX*0x4 + 0x451d98]   ; the jump table, read through the
                                           ; Emu loader on 2026-12-16:
                                           ; [0x451d42, 0x451d62, 0x451d74, 0x451d86]
    kind 0: MOV EAX,[EBP + 0x8] ; CMP EAX,0x111 ; JNZ send_g
      PUSH 0x135 ; JMP the assert block above       ; WM_COMMAND asserts
    send_g: PUSH [EBP + 0xc] ; PUSH EAX ; PUSH ECX ; CALL 0x00420cd0 ; out
    kind 1: PUSH [EBP + 0xc] ; PUSH [EBP + 0x8] ; PUSH ECX ; CALL 0x00420c70 ; out
    kind 2: same shape, CALL 0x00420cb0
    kind 3: same shape, CALL 0x00420c90
    out: POP EBP ; RET 0x8

Each of the four helpers (0x420c70..0x420cd0, 32 bytes each) saves ESI, loads
ESI = its first stack word (the control), pushes the data word, the message
word and a tag, calls `FUN_00420ab0` (the handler-table sender documented in
source-module.md: ESI = the window, three stack words tag, code, handler) and
returns its EAX. The tags: kind 0 0x534d5347 ("GSMS"), kind 1 0x534d5348
("HSMS"), kind 2 0x534d534a ("JSMS"), kind 3 0x534d5349 ("ISMS") — the same
tag-per-kind table net-join.md records for `FUN_00506cf0`.

So the inputs are ECX (the control), EDX (the kind), the stack message and
data words; the answer is the helper's EAX. A null control raises the internal
error at line 0x131; kind 0 with message 0x111 (WM_COMMAND) raises line 0x135
instead of sending; kinds past 3 send nothing and leave EAX as they found it.
XrefsTo 0x451d10 on 2026-12-16 lists the two calls in `FUN_00451e10`
(0x451e51) and `FUN_00451eb0` (0x451ef6).

The four callees and the assert trio are hooked (`machine.hook`; the sender
pops its three words with `RET 0xc`, so nstack 3; the trio takes no stack
words, nstack 0). The sender hook records the tag, the message, the data and
the control (in ESI) and hands back 0x2a; the assert hook records the pushed
line and hands back the address its CALL left (0x451d21, as
`tools/emu/account_list_entry_add.py` reads it); the diagnostic hook records
the report string and that answer; the exit hook records the code and raises
`Exited`. The observables of a case are those events in order, `EAX` and the
return. The fixed cases put a null control, each kind, WM_COMMAND under kind 0
and under the other kinds, kinds past 3 and a passed-in EAX. `--mutation-check`
plants one defect at a time in the model.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

FUNC = 0x451D10
SEND = 0x420AB0                                # FUN_00420ab0, three stack words
ASSERT = 0x408090                              # FUN_00408090, the internal error
FATAL = 0x408A60                               # FUN_00408a60, the diagnostic
EXIT = 0x681E09                                # FUN_00681e09, exit(-1)
REPORT_TEXT = 0x6CC837                         # the report string
ASSERT_RETURN = 0x451D21                       # the address the CALL at
                                               # 0x451d1c left, handed back
NULL_LINE = 0x131                              # the null control's line
WM_COMMAND_LINE = 0x135                        # kind 0 with WM_COMMAND
WM_COMMAND = 0x111
TAG_GSMS = 0x534D5347
TAG_HSMS = 0x534D5348
TAG_JSMS = 0x534D534A
TAG_ISMS = 0x534D5349
SEND_RETURN = 0x2A                             # what the sender hook hands back
EAX_IN = 0x55                                  # the EAX the case passes in
CALL_LIMIT = 100000
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
EXIT_CODE = 0xFFFFFFFF


class Exited(Exception):
    """The exit callee does not return: the case ends where the real one does."""


class Rig:
    """One emulator; each case calls the function with the control, the kind,
    the message and the data words."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(SEND, self.on_send, 3)
        self.machine.hook(ASSERT, self.on_assert, 0)
        self.machine.hook(FATAL, self.on_fatal, 0)
        self.machine.hook(EXIT, self.on_exit, 0)
        self.events = None

    def on_send(self, e):
        window = e.mu.reg_read(UC_X86_REG_ESI)
        self.events.append(("send", e.arg(0), e.arg(1), e.arg(2), window))
        return SEND_RETURN

    def on_assert(self, e):
        self.events.append(("assert", e.arg(0)))
        return e.r32(e.mu.reg_read(UC_X86_REG_ESP))

    def on_fatal(self, e):
        self.events.append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def on_exit(self, e):
        self.events.append(("exit", e.arg(0)))
        raise Exited()

    def run(self, case):
        """(control, kind, message, data): call FUN_00451d10 and return the
        events, the answer and whether it returned."""
        control, kind, message, data = case
        self.events = []
        returned = True
        try:
            answer = self.machine.call(FUNC, message, data, ecx=control,
                                       edx=kind, regs={"eax": EAX_IN},
                                       limit=CALL_LIMIT, require_return=True)
        except Exited:
            returned = False
        return {"returned": returned, "events": list(self.events),
                "eax": None if not returned else answer}


def fatal_events(line, mutation):
    answer = 0 if mutation == "fatal_answer_zero" else ASSERT_RETURN
    code = 0 if mutation == "exit_code_zero" else EXIT_CODE
    return [("assert", line), ("fatal", REPORT_TEXT, answer), ("exit", code)]


def send_events(tag, message, data, control, mutation):
    code = message if mutation != "send_message_handler_swapped" else data
    handler = data if mutation != "send_message_handler_swapped" else message
    if mutation == "send_handler_zero":
        handler = 0
    window = 0 if mutation == "send_window_zero" else control
    return [("send", tag, code, handler, window)]


def model(case, mutation=None):
    """What the disassembly says the case does, with one defect planted."""
    control, kind, message, data = case
    if control == 0:
        line = WM_COMMAND_LINE if mutation == "null_line_wm_command" else NULL_LINE
        return {"returned": mutation == "returned_on_exit",
                "events": fatal_events(line, mutation), "eax": None}
    tags = {0: TAG_GSMS, 1: TAG_HSMS, 2: TAG_JSMS, 3: TAG_ISMS}
    if mutation == "hsms_isms_swapped":
        tags[1], tags[3] = tags[3], tags[1]
    if mutation == "gsms_tag_zero":
        tags[0] = 0
    if message == WM_COMMAND and (kind == 0 or mutation == "wm_command_all_kinds"):
        if kind == 0 and mutation == "wm_command_sends":
            events = send_events(tags[0], message, data, control, mutation)
        else:
            return {"returned": mutation == "returned_on_exit",
                    "events": fatal_events(WM_COMMAND_LINE, mutation),
                    "eax": None}
    elif kind in tags:
        events = send_events(tags[kind], message, data, control, mutation)
    elif mutation == "noop_sends_tag_zero":
        events = send_events(0, message, data, control, mutation)
    else:
        events = []
    if events:
        eax = EAX_IN if mutation == "send_eax_passthrough" else SEND_RETURN
    else:
        eax = 1 if mutation == "noop_eax_one" else EAX_IN
    return {"returned": True, "events": events, "eax": eax}


MUTATIONS = (
    "null_line_wm_command",
    "wm_command_sends",
    "wm_command_all_kinds",
    "hsms_isms_swapped",
    "gsms_tag_zero",
    "send_handler_zero",
    "send_window_zero",
    "send_message_handler_swapped",
    "noop_eax_one",
    "noop_sends_tag_zero",
    "exit_code_zero",
    "fatal_answer_zero",
    "returned_on_exit",
    "send_eax_passthrough",
)

OBSERVABLES = ("returned", "events", "eax")


def fixed_cases(rig):
    """The twelve hand-picked cases; the null control and WM_COMMAND under
    kind 0 come first, then one per kind, then the kinds past 3."""
    return [
        (0, 0, 0x100, 0x200),          # the null control, line 0x131
        (0, 2, 0x111, 0x300),          # the null control wins over the kind
        (0x1234, 0, 0x100, 0x200),     # kind 0 sends GSMS
        (0x1234, 0, 0x111, 0x200),     # kind 0 with WM_COMMAND asserts 0x135
        (0x1234, 1, 0x111, 0x200),     # WM_COMMAND under kind 1 sends
        (0xABCD, 1, 0x201, 0),         # kind 1 sends HSMS
        (0xABCD, 2, 0x102, 0x77),      # kind 2 sends JSMS
        (0x99, 3, 0x105, 0x88),        # kind 3 sends ISMS
        (0x99, 4, 0x100, 0x99),        # kind 4 sends nothing
        (0x99, 0xFFFFFFFF, 0, 0),      # the unsigned compare refuses it
        (0x5555, 0, 0, 0x5555),        # message 0 still sends
        (0x77, 3, 0x111, 0x111),       # WM_COMMAND data under kind 3 sends
    ]


def random_case(rng, rig):
    control = rng.choice([0, 0x1234, 0xABCD, 0x99, 0x5555, 0x77, 0x2A, 0x100])
    kind = rng.choice([0, 1, 2, 3, 4, 5, 6, 0x7FFFFFFF, 0x80000000,
                       0xFFFFFFFF, 3])
    message = rng.choice([0, 0x100, 0x101, 0x102, 0x105, 0x110, 0x111, 0x112,
                          0x200, 0x20A])
    data = rng.randrange(0, 0x10000)
    return (control, kind, message, data)


def describe(key, got, want):
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"event[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} window_control_send")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()