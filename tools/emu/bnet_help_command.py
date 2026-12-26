# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0047C100 (bnet_help_command) in stock game.exe 1.14d.

    cd tools/emu && D2_MPQ_DIR=/path/to/game-data .venv/bin/python -u bnet_help_command.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: 0047c100

The Battle.net parser calls it with EAX the typed line and EBX a command
word ("/help" at 0x6d7334, "/?" at 0x6d7330; call sites 0x47c838 and
0x47c84c). It is the chat-commands.md:158 "/help /?" entry. Against
FUN_0047B3B0 (chat_prefix_compare, verified by tools/emu/chat_helpers.py) it
takes the line only when the command matches and the next byte of the line
is a space or the NUL; otherwise it answers 0. It then tokenizes the whole
line on spaces with the CRT strtok: exactly one token runs the command —
FUN_0044B7B0 (the Battle.net state getter, unnamed; cited by address) and,
when its answer is nonzero, the object's vtable slot +0x14 as a thiscall on
the line — while two or more tokens, or no token at all, print the usage
line "<BattleNet>: Correct usage is: <command>" through a stack record
(byte +1 = 4, byte +8 = 3, text at +0x1a) given to FUN_0049F490 (also
unnamed; cited by address). Both paths answer 1.

The oracle runs the mapped function with the CRT minimally initialised
(heap, per-thread data, ioinit, setargv/setenvp, cinit — the crt_init
subset that needs no MPQs) so the real strtok and sprintf execute; the
three callees above are hooked and their arguments logged. The model
re-derives the match rule, the token rule and the record from the
disassembly (capstone, 2026-12-25). `--mutation-check` plants one defect
per run; every mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x47C100
PREFIX_COMPARE = 0x47B3B0     # runs for real (verified by chat_helpers.py)
STR_TOK = 0x68264F            # the CRT's strtok; runs for real
SPRINTF = 0x6823FD            # the CRT's sprintf; runs for real
BNET_STATE = 0x44B7B0         # the Battle.net state getter
VIRTUAL_SLOT = 0x4A1510       # a spare in-image address standing in for [obj+0x14]
DISPLAY = 0x49F490            # the chat-line display entry
USAGE_FORMAT = 0x6D72CC       # "<BattleNet>: Correct usage is: %s"
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000

MUTATIONS = (
    "prefix_result_ignored", "boundary_gate_dropped", "token_rule_inverted",
    "case_sensitive_compare", "usage_text_omits_command",
    "record_kind_dropped", "virtual_on_null_object",
)


def signed_byte(value):
    """A byte as MOVSX sees it."""
    return value - 256 if value >= 128 else value


def upper(value):
    """The CRT's toupper in the C locale on a sign-extended byte: only a..z change."""
    return value - 32 if ord("a") <= value <= ord("z") else value


USAGE_FORMAT_TEXT = None


def load_format(exe_bytes):
    """Read the usage format string from the executable image."""
    global USAGE_FORMAT_TEXT
    start = USAGE_FORMAT - 0x400000
    end = exe_bytes.index(b"\0", start)
    USAGE_FORMAT_TEXT = exe_bytes[start:end].decode("latin-1")


class Rig:
    """One mapped image with the CRT minimally initialised and the three callees hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.bnet_answer = 0
        self.line_pointer = 0
        machine.hook(0x408A60, emu.Emu.fatal, 0)
        machine.hook(0x681B00, lambda e: (e.w32(e.arg(0), 2), 0)[1], 0)
        machine.hook(0x681BAF, lambda e: (e.w32(e.arg(0), 6), 0)[1], 0)
        machine.call(0x68C7D1, 1, limit=200000)         # __heap_init
        machine.call(0x688FBB, limit=200000)            # __mtinit
        if machine.call(0x68AD0C, limit=400000) & 0x80000000:
            raise SystemExit("__ioinit failed")
        machine.w32(0x994C8C, machine.w_GetCommandLineA()[0])
        machine.w32(0x96D6B8, machine.call(0x68C641, limit=200000))
        if machine.call(0x68C588, limit=200000) & 0x80000000:
            raise SystemExit("__setargv failed")
        if machine.call(0x68C30B, limit=200000) & 0x80000000:
            raise SystemExit("__setenvp failed")
        if machine.call(0x681C95, 1, limit=400000) != 0:
            raise SystemExit("__cinit failed")
        machine.hook(BNET_STATE, self.bnet_state, 0)
        machine.hook(VIRTUAL_SLOT, self.virtual_call, 0)
        machine.hook(DISPLAY, self.display, 0)

    def bnet_state(self, current):
        """Record the getter call and answer with the case's object pointer."""
        self.events.append(("bnet_state",))
        return self.bnet_answer

    def virtual_call(self, current):
        """Record the vtable slot +0x14 thiscall; its argument must be the line."""
        ecx = current.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("virtual", ecx == self.line_pointer))
        return 0

    def display(self, current):
        """Snapshot the usage record: the kind and language bytes and the text at +0x1a."""
        ecx = current.mu.reg_read(UC_X86_REG_ECX)
        kind = current.read(ecx + 1, 1)[0]
        language = current.read(ecx + 8, 1)[0]
        self.events.append(("usage", kind, language, current.cstr(ecx + 0x1A)))
        return 0

    def run(self, case):
        """Call the function; require normal return and its plain RET cleanup."""
        line = case["line"]
        self.line_pointer = self.machine.put(line)
        command = self.machine.put(case["cmd"])
        self.bnet_answer = 0
        if case["obj"]:
            block = self.machine.alloc(0x20)
            self.machine.w32(block + 0x14, VIRTUAL_SLOT)
            self.bnet_answer = block
        self.events.clear()
        result = self.machine.call(ADDR, regs={"eax": self.line_pointer, "ebx": command},
                                   limit=200000)
        mu = self.machine.mu
        assert mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC, "did not return"
        assert mu.reg_read(UC_X86_REG_ESP) == SP_INIT, "wrong RET cleanup"
        return result & 0xFFFFFFFF, list(self.events)


def model(case, mutation=None):
    """Independent reimplementation of the disassembled algorithm."""
    line, cmd = case["line"], case["cmd"]
    events = []
    if len(line) < len(cmd):
        result = -1
    else:
        result = 0
        for mine, theirs in zip(line, cmd):
            left, right = upper(signed_byte(mine)), upper(signed_byte(theirs))
            if mutation == "case_sensitive_compare":
                left, right = mine, theirs
            difference = left - right
            if difference:
                result = 1 if difference > 0 else -1
                break
    if mutation != "prefix_result_ignored" and result != 0:
        return 0, events
    boundary = line[len(cmd)] if len(line) > len(cmd) else 0   # the NUL put() writes past the text
    if mutation != "boundary_gate_dropped" and boundary not in (0x20, 0):
        return 0, events
    tokens = [token for token in line.split(b" ") if token]
    action = len(tokens) == 1
    if mutation == "token_rule_inverted":
        action = len(tokens) != 1
    if action:
        events.append(("bnet_state",))
        if case["obj"] or mutation == "virtual_on_null_object":
            events.append(("virtual", True))
        return 1, events
    text = USAGE_FORMAT_TEXT
    if mutation == "usage_text_omits_command":
        text = text.replace("%s", "")
    else:
        text = text[:text.index("%s")] + cmd.decode("latin-1") + text[text.index("%s") + 2:]
    kind = 0 if mutation == "record_kind_dropped" else 4
    events.append(("usage", kind, 3, text))
    return 1, events


def fixed_cases():
    """Cases whose inputs alone kill every mutant; always run, even at --count 1."""
    return [
        {"cmd": b"/help", "line": b"/help!", "obj": 0},   # boundary byte gate -> 0
        {"cmd": b"/help", "line": b"/hel", "obj": 0},     # line shorter -> -1 -> 0
        {"cmd": b"/help", "line": b"/help", "obj": 0},    # one token, no object
        {"cmd": b"/help", "line": b"/help x", "obj": 1},  # two tokens -> usage record
        {"cmd": b"/?", "line": b"/? y z", "obj": 1},      # three tokens -> usage record
        {"cmd": b"/help", "line": b"/HELP", "obj": 1},    # case-blind match, action
        {"cmd": b"", "line": b" ", "obj": 1},             # empty command, no token -> usage
        {"cmd": b"/?", "line": b"/?", "obj": 1},          # the other command word
    ]


def random_case(rng):
    """A command word and a line varied around it: case flips, extra tokens, near misses."""
    commands = [b"/help", b"/?", b"", b"/w"]
    if rng.random() < 0.15:
        cmd = bytes(rng.choice(b"aZ/*? \\") for _ in range(rng.randrange(6)))
    else:
        cmd = rng.choice(commands)
    line = bytearray(cmd)
    if rng.random() < 0.4 and len(line):
        line = bytearray(upper(byte) & 0xFF if rng.random() < 0.5 else byte for byte in line)
    if rng.random() < 0.7:
        line += bytes([rng.choice(b" !?x\\")])
    if rng.random() < 0.5:
        line += b" " + rng.choice([b"x", b"y z", b"", b"\xff"])
    return {"cmd": cmd, "line": bytes(line), "obj": rng.choice((0, 1))}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got_result, got_events = rig.run(case)
        want_result, want_events = model(case, mutation)
        if got_result != want_result:
            return (f"case {number} FUN_{ADDR:08x} inputs={case!r}: "
                    f"got={got_result:#x} want={want_result:#x}")
        if got_events != want_events:
            return (f"case {number} FUN_{ADDR:08x} inputs={case!r}: "
                    f"events got={got_events!r} want={want_events!r}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    exe_bytes = exe.read_bytes()
    if hashlib.sha256(exe_bytes).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    load_format(exe_bytes)
    rig = Rig(emu.Emu(str(exe)))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for "
          f"FUN_{ADDR:08x} bnet_help_command")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()