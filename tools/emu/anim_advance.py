# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's animation advance at FUN_00500340 against a model of it.

Run: cd tools/emu && ./.venv/bin/python anim_advance.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00500340

    00500340  PUSH ESI                        ; one register kept and no stack word at all
    00500341  MOV ESI,ECX                     ; ECX the animation record
    00500343  CMP dword ptr [ESI],0x2         ; its kind word must be 2 ...
    00500346  JZ 0x00500364
    00500348  PUSH 0x5c                       ; ... or the internal error at line 0x5c
    0050034a  CALL 0x00408090                 ; which hands back its own call site
    0050034f  PUSH EAX
    00500350  PUSH 0x6cc837
    00500355  CALL 0x00408a60                 ; ... reported, and those three words the caller takes back
    0050035a  ADD ESP,0xc
    0050035d  PUSH -0x1
    0050035f  CALL 0x00681e09                 ; exit(-1)
    00500364  MOV EAX,dword ptr [ESI + 0x50]  ; the animation's state ...
    00500367  CMP EAX,0x3
    0050036a  JNZ 0x0050038a
    0050036c  MOV dword ptr [ESI + 0x50],0x4  ; ... 3 becomes 4 ...
    00500373  MOV dword ptr [ESI + 0x4c],0x0  ; ... with frame 0 ...
    0050037a  CALL dword ptr [0x006cc260]     ; ... and the tick now (GetTickCount, mcp-connect-wait.md:115)
    00500380  MOV dword ptr [ESI + 0x48],EAX
    00500383  MOV EAX,0x1                     ; and 1
    00500388  POP ESI
    00500389  RET
    0050038a  CMP EAX,0x2                     ; states 2 and 4 answer 0 ...
    0050038d  JZ 0x0050039b
    0050038f  CMP EAX,0x4
    00500392  JZ 0x0050039b
    00500394  MOV EAX,0x1                     ; ... and any other state answers 1 without a write
    00500399  POP ESI
    0050039a  RET
    0050039b  XOR EAX,EAX
    0050039d  POP ESI
    0050039e  RET

(`Disasm 00500340..005003E0`, `XrefsTo 00500340` and the error block of
runtime-support.md:10 read on 2026-12-22. Both call sites are in `FUN_00433bf0`, at
0x433c12 and 0x433c32, which is names.tsv:1741's "only caller". The three words of the
error block belong to the caller (`ADD ESP,0xc` at 0x50035a), so the block's two helpers
are hooked with no stack word; `CALL dword ptr [0x6cc260]` is an import slot, so that
stub is replaced the way bnet_poll.py does it rather than hooked over.)

The claim is that `FUN_00500340` takes the animation record in ECX with no stack word,
keeps ESI, and demands its kind word be 2: anything else runs the internal error at
line 0x5c with the text at 0x6cc837 and exits with -1. A state of 3 at `+0x50` becomes
4, puts frame 0 at `+0x4c` and the tick now at `+0x48`, and answers 1; states 2 and 4
answer 0; any other state answers 1 with nothing written. ECX and EDX leave as they
came in on every path, EAX with that answer or — where the run stops at the exit call —
with whatever the report answered, and ESI comes back as it came in. A null record is
outside this oracle: reading its kind word would touch the harness's unmapped zero.
Observables are every call in order with what it is given, the five dwords at `+0x0`,
`+0x44`, `+0x48`, `+0x4c` and `+0x50` (the kind word and the word below the tick are
planted so a stray store shows), the seven registers where the run stops, `ESP` on the
paths that return and the four bytes below the entry: ESI's saved slot. `--mutation-check`
plants one defect at a time in the model: `type_word_test_dropped`, `line_is_not_that`,
`report_text_is_another_string`, `exit_code_is_not_minus_one`, `tick_call_skipped`,
`frame_word_is_another_value`, `tick_lands_at_another_offset`,
`state_becomes_another_number`, `ready_state_is_another_number`, `state_two_not_tested`,
`state_four_not_tested`, `registers_not_restored`, `frame_word_missing` and
`return_word_popped_twice`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x500340                             # fastcall on the animation record, no stack word
KIND_WORD = 0                               # CMP dword ptr [ESI],0x2 at 0x500343
ANIMATION_KIND = 2                          # and the only kind it accepts
STATE_OFFSET = 0x50                         # the animation's state
FRAME_OFFSET = 0x4C                         # frame 0 goes here on the advance
TICK_OFFSET = 0x48                          # and the tick
NEAR_OFFSET = 0x44                          # nothing writes it, so a stray store shows there
MARKER = 0x1234_5678                        # planted at +0x48; the advance replaces it with the tick
READY_STATE = 3                             # the one state that advances
ADVANCED_STATE = 4                          # what it becomes
SLEEPING_STATES = (2, 4)                    # the two that answer 0 without a write
LINE = 0x5C                                 # PUSH 0x5c at 0x500348
TEXT = 0x6CC837                             # PUSH 0x6cc837 at 0x500350
SITE = 0x50034F                             # the word CALL 0x408090 pushes, and hands back
EXIT_CODE = -1                              # PUSH -0x1 at 0x50035d
LINE_SITE = 0x408090                        # hands back its own call site
REPORT = 0x408A60                           # (the text, the site), those three words the caller takes back
EXIT = 0x681E09                             # exit(code)
TICK_POINTER = 0x6CC260                     # GetTickCount's import slot
OBSERVED = (KIND_WORD, NEAR_OFFSET, TICK_OFFSET, FRAME_OFFSET, STATE_OFFSET)
STATES = (0, 1, 2, 3, 4, 5, 7, 0x8000_0000)
# One register kept below the entry and nothing else; call traffic goes further down.
STACK_DEPTH = 4
ARGUMENT_WORDS = 0
CALL_LIMIT = 40_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WINDOW_BASE = ENTRY_ESP - STACK_DEPTH
RECORDS = emu.HEAP + 0x3000_0000            # the fake animation records this oracle plants
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def mask(value):
    return value & 0xFFFF_FFFF


def pattern(size, seed):
    """Bytes with no zero in them, so a written byte shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def incoming_of(case):
    """The registers its caller leaves behind: ECX the animation record."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(case["record"]),
            "edx": mask(0x5D00_0000 + seed), "esi": mask(0x6000_0000 + seed),
            "edi": mask(0x1200_0000 + seed), "ebp": mask(0x7FFE_0000 + seed)}


def outcome_of(case, mutation=None):
    """What the kind word and the state say: the calls it makes and the words it leaves."""
    kind = mask(case["kind"])
    state = mask(case["state"])
    words = {KIND_WORD: kind, NEAR_OFFSET: mask(case["neighbour"]), TICK_OFFSET: MARKER,
             FRAME_OFFSET: mask(case["frame"]), STATE_OFFSET: state}
    if kind != ANIMATION_KIND and mutation != "type_word_test_dropped":
        line = 0x73 if mutation == "line_is_not_that" else LINE
        text = mask(0x6CC838) if mutation == "report_text_is_another_string" else TEXT
        code = 0 if mutation == "exit_code_is_not_minus_one" else EXIT_CODE
        calls = [("line", (mask(line),)), ("report", (text, SITE)), ("exit", (mask(code),))]
        return {"calls": calls, "words": words, "eax": mask(case["report_answer"]), "stopped": True}

    if state == (READY_STATE + 1 if mutation == "ready_state_is_another_number" else READY_STATE):
        calls = [] if mutation == "tick_call_skipped" else [("tick", ())]
        landing = NEAR_OFFSET if mutation == "tick_lands_at_another_offset" else TICK_OFFSET
        words[landing] = mask(case["tick"])
        words[FRAME_OFFSET] = 1 if mutation == "frame_word_is_another_value" else 0
        words[STATE_OFFSET] = 5 if mutation == "state_becomes_another_number" else ADVANCED_STATE
        return {"calls": calls, "words": words, "eax": 1, "stopped": False}

    asleep = tuple(number for number in SLEEPING_STATES
                   if (number != 2 or mutation != "state_two_not_tested") and
                      (number != 4 or mutation != "state_four_not_tested"))
    answer = 0 if state in asleep else 1
    return {"calls": [], "words": words, "eax": answer, "stopped": False}


def registers_of(case, outcome, mutation=None):
    """The seven registers where the run stops: the exit call, or the function's own RET."""
    incoming = dict(incoming_of(case))
    if mutation == "registers_not_restored":
        incoming["esi"] = mask(case["record"])      # what ESI holds between 0x500341 and the pops
    outgoing = dict(incoming)
    if outcome["stopped"]:
        outgoing["eax"] = mask(outcome["eax"])       # the report's answer, nothing overwrites it
        outgoing["esi"] = mask(case["record"])      # MOV ESI,ECX at 0x500341 has run by then
        return outgoing
    outgoing["esi"] = mask(incoming["esi"])          # POP ESI on every path that returns
    outgoing["eax"] = mask(outcome["eax"])
    return outgoing


def expected_window(case, mutation=None):
    """The four bytes below the entry: ESI's saved slot and nothing else."""
    image = bytearray(pattern(STACK_DEPTH, case["seed"]))
    if mutation != "frame_word_missing":
        image[0:4] = mask(incoming_of(case)["esi"]).to_bytes(4, "little")
    return bytes(image)


def fixed_cases():
    """A wrong kind word and each of the states that answers differently."""
    def case(number, kind, state):
        seed = mask(0x1F0 * number + 67)
        record = RECORDS + 0x40 * (number + 1)
        return {"seed": seed, "record": mask(record), "kind": mask(kind), "state": mask(state),
                "tick": mask(0x0C00_0000 + seed), "report_answer": mask(0x9000_0000 + seed),
                "frame": mask(0xC0FF_0000 + seed), "neighbour": mask(0xA5A5_0000 + seed)}

    return (case(0, 1, READY_STATE),                       # a kind that is not 2 runs the error
            case(1, ANIMATION_KIND, READY_STATE),          # state 3 advances
            case(2, ANIMATION_KIND, 2),                    # asleep
            case(3, ANIMATION_KIND, ADVANCED_STATE),       # already advanced
            case(4, ANIMATION_KIND, 5),                    # a state past both tests
            case(5, ANIMATION_KIND, 0),                    # and one before them
            case(6, ANIMATION_KIND, 0x8000_0000))          # a high bit set


def random_case(rng):
    """Any kind word, any state and both scripted answers."""
    seed = mask(rng.getrandbits(24))
    record = RECORDS + 4 * rng.randrange(0x100)
    return {"seed": seed, "record": mask(record), "kind": rng.choice((ANIMATION_KIND, ANIMATION_KIND, 0, 1, 3,
                                                                     rng.getrandbits(32))),
            "state": rng.choice((*STATES, rng.getrandbits(32))),
            "tick": rng.getrandbits(32), "report_answer": rng.getrandbits(32),
            "frame": rng.getrandbits(32), "neighbour": rng.getrandbits(32)}


class Rig:
    """One emulator with the four helpers hooked; this function's own writes are the memory ones."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.tick = 0
        self.report_answer = 0
        self.stopped_at = None
        machine = self.machine
        for address in (LINE_SITE, REPORT):
            machine.hook(address, lambda holder, name=address: self.on_error_call(holder, name), 0)
        machine.hook(EXIT, self.on_exit, 0)
        stub = int.from_bytes(machine.mu.mem_read(TICK_POINTER, 4), "little")
        machine.slots[stub] = ("GetTickCount", lambda holder: (self.on_tick(), 0))

    def on_error_call(self, machine, address):
        """The line it was given and the report's two words; the site back is this call's own."""
        if address == LINE_SITE:
            self.calls.append(("line", (mask(machine.arg(0)),)))
            return machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))    # the call site CALL pushed
        self.calls.append(("report", (mask(machine.arg(0)), mask(machine.arg(1)))))
        return self.report_answer

    def on_exit(self, machine):
        """It stops the run and takes a snapshot of the registers at that point."""
        self.calls.append(("exit", (mask(machine.arg(0)),)))
        self.stopped_at = {name: mask(machine.mu.reg_read(CONSTANTS[name])) for name in REGISTERS}
        machine.mu.emu_stop()

    def on_tick(self):
        """GetTickCount takes nothing and answers from the case."""
        self.calls.append(("tick", ()))
        return self.tick

    def plant(self, case):
        """A fresh frame under this call's entry and an animation record that says something."""
        machine = self.machine
        self.tick = mask(case["tick"])
        self.report_answer = mask(case["report_answer"])
        self.calls = []
        self.stopped_at = None
        machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))
        record = mask(case["record"])
        machine.w32(record + KIND_WORD, mask(case["kind"]))
        machine.w32(record + NEAR_OFFSET, mask(case["neighbour"]))
        machine.w32(record + TICK_OFFSET, MARKER)
        machine.w32(record + FRAME_OFFSET, mask(case["frame"]))
        machine.w32(record + STATE_OFFSET, mask(case["state"]))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi", "ebp")})
        record = mask(case["record"])
        words = {offset: mask(machine.r32(record + offset)) for offset in OBSERVED}
        stopped = self.stopped_at is not None
        return {"calls": list(self.calls), "stopped": stopped, "words": words,
                "registers": ({name: mask(machine.mu.reg_read(CONSTANTS[name])) for name in REGISTERS}
                              if not stopped else dict(self.stopped_at)),
                "esp": mask(machine.mu.reg_read(UC_X86_REG_ESP)),
                "window": bytes(machine.mu.mem_read(WINDOW_BASE, STACK_DEPTH))}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = outcome_of(case, mutation)
        where = (f"case {number} FUN_{FUNC:08x} record={case['record']:#x} kind={case['kind']} "
                 f"state={case['state']}")
        if got["calls"] != want["calls"]:
            return f"{where} calls: got={got['calls']} want={want['calls']}"
        for offset in OBSERVED:
            if got["words"][offset] != mask(want["words"][offset]):
                found, expected = got["words"][offset], mask(want["words"][offset])
                return (f"{where} [record+{offset:#x}]: got={found:#x} want={expected:#x}"
                        f" {'planted' if offset in (KIND_WORD, NEAR_OFFSET) else 'written'}")
        for name, expected_word in registers_of(case, want, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        if not want["stopped"]:
            want_esp = mask(ENTRY_ESP) if mutation == "return_word_popped_twice" else mask(ENTRY_ESP + 4)
            if got["esp"] != want_esp:
                return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
            want_window = expected_window(case, mutation)
            if got["window"] != want_window:
                found = got["window"]
                position = next(offset for offset in range(len(want_window))
                                if found[offset] != want_window[offset])
                return (f"{where} frame at 0x{WINDOW_BASE + position:x}: got={found[position]:#02x} "
                        f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("type_word_test_dropped", "line_is_not_that", "report_text_is_another_string",
             "exit_code_is_not_minus_one", "tick_call_skipped", "frame_word_is_another_value",
             "tick_lands_at_another_offset", "state_becomes_another_number", "ready_state_is_another_number",
             "state_two_not_tested", "state_four_not_tested", "registers_not_restored",
             "frame_word_missing", "return_word_popped_twice")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(arguments.seed)
    rig = Rig(str(exe))
    fixed = fixed_cases()
    cases = list(fixed)
    while len(cases) < arguments.count:
        cases.append(random_case(rng))
    difference = check(rig, cases)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} anim_advance ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()