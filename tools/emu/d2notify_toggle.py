# SPDX-License-Identifier: GPL-3.0-or-later
r"""chatdlg_d2notify_toggle against game.exe (FUN_0043e780).

    cd tools/emu && .venv/bin/python d2notify_toggle.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0043e780

FUN_0043e780 is the chat screen's `/d2notify` typed-line command. XrefsTo on
2026-12-19 lists its one call site: chatdlg_typed_line (FUN_004423b0) at
0x4423f4, which passes a command word from the image in EBX and the typed line
in EAX; the image holds "/d2notify" at 0x6d56c0 (read from game.exe that day).

Reading of 0x43e780..0x43e858 (Ghidra headless, 2026-12-19):

- A strlen walk measures EBX (the command) into ESI.
- chatdlg_prefix_compare (FUN_0043e6e0: EAX the prefix = EBX, one stack word
  the original EAX = the line) answers; non-zero returns 0.
- The byte at line[command length] must be a space or the string end NUL,
  else 0.
- The identical prefix compare runs a second time (same two registers and the
  same pushed word); only this time a non-zero answer skips the toggle and
  still returns 1.
- Otherwise DAT_0077bd54 := (its old value == 0): a frame buffer at EBP-0x300
  of 0x200 bytes is zero-filled (STOSD x 0x80), the "disabled." text at
  0x6d5474 (0xd dwords = its 51 bytes) or the "enabled." text at 0x6d54a8
  (0xc dwords + a word + a byte = its 50-byte string plus NUL, measured from
  the image: "Player entering/leaving notifications are enabled./disabled.")
  is copied to EBP-0x100, and utf8_to_units (FUN_00526320: ECX dst, EDX src,
  one stack size 0x200, ret 4) converts it into the zero-filled buffer. When
  DAT_0077bd8c (the chat box pointer global) is non-null, the text list add
  FUN_004fc9b0 receives that pointer in ECX, the converted buffer in EDX and
  three pushed words read back as (3, 0, 1); returns 1.

## Oracle

Each of the three callees is hooked: nothing but the function under test runs.
The prefix compare is answered from a per-case script — the real callee is
deterministic and would answer both calls identically, so scripting one
non-zero answer per call position is what checks that each answer's control
flow is honoured; the two recorded calls also prove they receive the same
arguments. The units hook records its src/dst/size words, requires the whole
0x200-byte dst window to still read as zeros at that moment (a frame region
poisoned once before the first case), captures the src text, and writes a
pre-drawn 16-byte payload there; the model then requires the add hook's text
buffer to be exactly that payload, so a moved store between hook and add is
caught. The expected flag value, message and events are computed from the case
inputs before the call and not read back from memory afterwards; after the run
the EIP must sit on RET_MAGIC, ESP back at the entry stack top, DAT_0077bd54
at the predicted value and the event list compared in order. Seven fixed cases
cover both gate ends (space and NUL) plus a non-space rejection, a first-answer
mismatch, a non-zero second answer, both toggle directions with a live box, an
absent box pointer and an empty command; random cases re-roll the command
length, gate byte, answers, flag and payload. Nine planted defects -
`first_answer_ignored`, `gate_any_byte_accepted`, `gate_nul_rejected`,
`second_answer_ignored`, `flag_left_untouched`, `flag_always_one`,
`message_texts_swapped`, `box_null_still_adds` and `units_size_halved` - each
diverge on a fixed case (the self-check proves it) and are caught at the
default count and at `--count 1`.

The name below is the one the tracing agent chose.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43E780            # chatdlg_d2notify_toggle: EAX line, EBX command, RET
PREFIX = 0x43E6E0          # chatdlg_prefix_compare: EAX prefix, stack line, ret 4
UNITS = 0x526320           # utf8_to_units: ECX dst, EDX src, one stack size, ret 4
ADD = 0x4FC9B0             # text list add: ECX the list, EDX the text, ret 0xc
FLAG = 0x77BD54            # DAT_0077bd54: the join/leave notices flag
BOXG = 0x77BD8C            # DAT_0077bd8c: the chat box pointer global
MSG_ENABLED = 0x6D54A8     # "Player entering/leaving notifications are enabled."
MSG_DISABLED = 0x6D5474    # "Player entering/leaving notifications are disabled."

BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000
FRAME_EBP = BASE_SP - 8        # the entry PUSH EBP lands here, and EBP points at it
SRC = FRAME_EBP - 0x100        # where the function copies the chosen message text
DST = FRAME_EBP - 0x300        # the zero-filled conversion buffer

SPACE = 0x20
NUL = 0x00
PAYLOAD_N = 16
DEFAULT_PAYLOAD = bytes([0x5A, 0xA5, 0x3C, 0xCF, 0x9B, 0x4E, 0x7D, 0x18,
                         0xF0, 0x12, 0xAB, 0xCD, 0x34, 0x56, 0x78, 0x9A])

MASK = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


CLAIMS = ("first_answer_ignored", "gate_any_byte_accepted", "gate_nul_rejected",
          "second_answer_ignored", "flag_left_untouched", "flag_always_one",
          "message_texts_swapped", "box_null_still_adds", "units_size_halved")


def message_for(final_flag, msgs):
    return msgs["enabled"] if final_flag == 1 else msgs["disabled"]


CMD = "/d2notify"

FIXED = [
    ("prefix_mismatch_stops",
     dict(answers=[1, -3], cmd=CMD, line="/d2notify off", flag0=7, box=True),
     "a non-zero first answer returns 0 although the gate byte would pass"),
    ("gate_byte_rejects",
     dict(answers=[0, 0], cmd=CMD, line="/d2notify!", flag0=3, box=True),
     "a byte other than a space or NUL after the command returns 0"),
    ("line_ends_at_command",
     dict(answers=[0, 0], cmd=CMD, line=CMD, flag0=0, box=True),
     "a line that ends with the command passes the gate and turns notices on"),
    ("second_answer_nonzero",
     dict(answers=[0, -1], cmd=CMD, line="/d2notify x", flag0=5, box=True),
     "a non-zero second answer returns 1 without toggling or adding"),
    ("notice_flag_off",
     dict(answers=[0, 0], cmd=CMD, line="/d2notify y", flag0=1, box=True),
     "a set flag becomes 0 and the disabled text is the one converted"),
    ("box_missing_no_add",
     dict(answers=[0, 0], cmd=CMD, line="/d2notify z", flag0=0x2A9C, box=False),
     "with no box pointer the flag still toggles to 0 but nothing is added"),
    ("empty_command_gate_first_byte",
     dict(answers=[0, 0], cmd="", line=" x", flag0=4, box=True),
     "an empty command reads the gate at the line's first byte; a space passes"),
]


def plan(spec, claim, msgs):
    """The event list and the predicted (eax, final flag, message) for one spec."""
    s1, s2 = spec["answers"]
    f0 = spec["flag0"] & MASK
    events = [("prefix", spec["cmd_ptr"], spec["line_ptr"])]

    first_ok = True if claim == "first_answer_ignored" else s1 == 0
    if claim == "gate_any_byte_accepted":
        gate_ok = True
    elif claim == "gate_nul_rejected":
        gate_ok = spec["gate"] == SPACE
    else:
        gate_ok = spec["gate"] in (SPACE, NUL)
    if not first_ok or not gate_ok:
        return events, dict(eax=0, flag=f0, msg=None)

    events.append(("prefix", spec["cmd_ptr"], spec["line_ptr"]))
    second_ok = True if claim == "second_answer_ignored" else s2 == 0
    if not second_ok:
        return events, dict(eax=1, flag=f0, msg=None)

    final_flag = 1 if f0 == 0 else 0
    if claim == "flag_left_untouched":
        final_flag = f0
    elif claim == "flag_always_one":
        final_flag = 1
    msg = message_for(final_flag, msgs)
    if claim == "message_texts_swapped":
        msg = message_for(1 - final_flag, msgs)

    events.append(("units", SRC, DST, 0x100 if claim == "units_size_halved" else 0x200))
    if spec["box_ptr"] != 0 or claim == "box_null_still_adds":
        events.append(("add", spec["box_ptr"], DST, 3, 0, 1))
    return events, dict(eax=1, flag=final_flag, msg=msg)


class Recorder:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answers = []
        self.payload = DEFAULT_PAYLOAD
        self.message_seen = None
        self.units_zero_ok = None
        self.add_text_seen = None
        self.returns = iter([])
        machine.hook(PREFIX, self.on_prefix, 1)
        machine.hook(UNITS, self.on_units, 1)
        machine.hook(ADD, self.on_add, 3)

    def on_prefix(self, e):
        self.events.append(("prefix", e.mu.reg_read(UC_X86_REG_EAX), e.arg(0)))
        return self.answers.pop(0)

    def on_units(self, e):
        src = e.mu.reg_read(UC_X86_REG_EDX)
        dst = e.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("units", src, dst, e.arg(0)))
        self.units_zero_ok = self.machine.read(dst, 0x200) == b"\0" * 0x200
        self.message_seen = self.machine.cstr(src)
        self.machine.mu.mem_write(dst, self.payload)
        return next(self.returns, 0x5DECE667)

    def on_add(self, e):
        self.events.append(("add", e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX),
                            e.arg(0), e.arg(1), e.arg(2)))
        self.add_text_seen = bytes(self.machine.read(e.mu.reg_read(UC_X86_REG_EDX), PAYLOAD_N))
        return next(self.returns, 0x7C3B12AA)


def random_case(rng):
    n = rng.randrange(0, 9)
    alphabet = "abz01/"
    cmd = "".join(rng.choice(alphabet) for _ in range(n))
    gate = rng.choices([SPACE, SPACE, SPACE, NUL, ord("!"), ord("z")],
                       weights=[4, 3, 3, 2, 2, 2])[0]
    tail = "".join(rng.choice("XY 7") for _ in range(rng.randrange(0, 6)))
    s1 = rng.choices([0, 0, 0, -1, 1], weights=[5, 2, 1, 1, 1])[0]
    s2 = rng.choices([0, 0, 0, 0, -1, 1, 3], weights=[4, 3, 2, 2, 1, 1, 1])[0]
    flag0 = 0 if rng.random() < 0.5 else rng.randrange(1, 0x10000)
    payload = bytes(rng.randrange(256) for _ in range(PAYLOAD_N))
    return dict(cmd=cmd, line=cmd + chr(gate) + tail, answers=[s1, s2],
                flag0=flag0, box=rng.random() < 0.8, payload=payload, gate=gate)


def check(machine, recorder, spec, msgs, claim=None):
    cmd_ptr = machine.put(spec["cmd"].encode("ascii"))
    line_ptr = machine.put(spec["line"].encode("ascii"))
    box_ptr = machine.alloc(0x20) if spec["box"] else 0
    spec["cmd_ptr"], spec["line_ptr"], spec["box_ptr"] = cmd_ptr, line_ptr, box_ptr
    if "gate" not in spec:
        # a line that ends with the command reads the NUL that put() pads into memory
        idx = len(spec["cmd"])
        spec["gate"] = ord(spec["line"][idx]) if idx < len(spec["line"]) else NUL
    spec.setdefault("payload", DEFAULT_PAYLOAD)

    machine.w32(FLAG, spec["flag0"])
    machine.w32(BOXG, box_ptr)
    recorder.events.clear()
    recorder.answers = list(spec["answers"])
    recorder.payload = spec["payload"]
    recorder.message_seen = None
    recorder.units_zero_ok = None
    recorder.add_text_seen = None
    recorder.returns = iter([0x1F3A55C1, 0x6B82D4E9, 0x4713AA08])

    want_events, want = plan(spec, claim, msgs)
    machine.call(FUNC, regs={"eax": line_ptr, "ebx": cmd_ptr}, limit=50_000)

    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("the function did not return to the harness")
    got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if got_esp != BASE_SP:
        diffs.append(f"stack pointer after return: got {got_esp:#010x}, want {BASE_SP:#010x}")
    got_flag = machine.r32(FLAG)
    if got_flag != want["flag"]:
        diffs.append(f"DAT_0077bd54: got {got_flag:#010x}, model says {want['flag']:#010x}")

    got = [tuple(event) for event in recorder.events]
    if len(got) != len(want_events):
        diffs.append(f"events: got {got}, model says {want_events}")
    else:
        for index, (g, w) in enumerate(zip(got, want_events, strict=True)):
            if g != w:
                diffs.append(f"event {index}: got {g}, model says {w}")

    if want["msg"] is not None:
        if recorder.units_zero_ok is not True:
            diffs.append("the 0x200-byte conversion buffer was not all zeros at the units call")
        if recorder.message_seen != want["msg"]:
            diffs.append(f"converted text: got {recorder.message_seen!r}, model says {want['msg']!r}")
    if any(event[0] == "add" for event in want_events):
        if recorder.add_text_seen != spec["payload"]:
            diffs.append("the added text buffer does not hold the payload the units hook wrote")

    got_eax = machine.mu.reg_read(UC_X86_REG_EAX) & MASK
    if got_eax != want["eax"]:
        diffs.append(f"EAX: got {got_eax:#010x}, model says {want['eax']:#010x}")
    if diffs:
        raise CaseFailure(f"{claim or 'model'}: " + "; ".join(diffs))


def run_case(rig, msgs, spec, label, claim=None):
    try:
        check(rig.machine, rig, spec, msgs, claim=claim)
    except (CaseFailure, SystemExit) as e:
        return f"case ({label}): {e}"
    return None


def image_string(machine, addr):
    raw = machine.read(addr, 64)
    return raw.split(b"\0")[0].decode("latin-1")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0x43E780)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    msgs = {"enabled": image_string(machine, MSG_ENABLED),
            "disabled": image_string(machine, MSG_DISABLED)}
    for key, tail in (("enabled", "enabled."), ("disabled", "disabled.")):
        if not msgs[key].endswith(tail):
            raise SystemExit(f"image text at {MSG_ENABLED:#x}/{MSG_DISABLED:#x} is unexpected: {msgs[key]!r}")

    # poison the frame region once so the zero-fill check bites from the first case on
    addr = BASE_SP - 0x340
    marker = 0xA5A5_0000
    while addr < BASE_SP - 8:
        machine.w32(addr, marker)
        marker += 0x0101_0101
        addr += 4

    recorder = Recorder(machine)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                label = f"random cmd={spec['cmd']!r} gate={spec['gate']:#02x} answers={spec['answers']} flag0={spec['flag0']:#x}"
            failed = run_case(recorder, msgs, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    total = max(args.count, len(FIXED))
    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} calls of FUN_{FUNC:08x} chatdlg_d2notify_toggle")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()