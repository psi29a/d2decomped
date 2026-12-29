# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's client slot store at FUN_0052c110 against a model of it.

Run: cd tools/emu && ./.venv/bin/python client_slot_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0052c110

    0052c110  PUSH EBP                       ; its own frame, a value at [EBP+8] and a slot at [EBP+0xc]
    0052c111  MOV EBP,ESP
    0052c113  PUSH 0x882d18                  ; the section ...
    0052c118  CALL dword ptr [0x006cc218]    ; ... taken (EnterCriticalSection, which pops it)
    0052c11e  MOVZX EAX,word ptr [EBP + 0xc] ; the slot, as a word: the argument's top half is dropped
    0052c122  CMP dword ptr [EAX*0x4 + 0x882d34],-0x1
    0052c12a  JNZ 0x0052c145                 ; anything but -1 and this slot is taken
    0052c12c  MOV ECX,dword ptr [EBP + 0x8]  ; the value, into that slot ...
    0052c12f  PUSH 0x882d18                  ; ... then the same section let go of
    0052c134  MOV dword ptr [EAX*0x4 + 0x882d34],ECX
    0052c13b  CALL dword ptr [0x006cc214]    ; LeaveCriticalSection, which pops it
    0052c141  POP EBP
    0052c142  RET 0x8
    0052c145  PUSH 0x18a                     ; the internal error at line 0x18a ...
    0052c14a  CALL 0x00408090                ; ... which hands back its own call site ...
    0052c14f  PUSH EAX
    0052c150  PUSH 0x6cc837
    0052c155  CALL 0x00408a60                ; ... the diagnostic, then ...
    0052c15a  ADD ESP,0xc
    0052c15d  PUSH -0x1
    0052c15f  CALL 0x00681e09                ; ... the fatal exit; game.exe never comes back

(`Disasm 0052C110..0052C230` read on 2026-12-22; the section at `0x882d18` is
taken and let go of through the import slots `0x6cc218` and `0x6cc214`, whose
names come from pefile in chat-queue-drain.md:34. `XrefsTo 0052c110` gives two
sites, 0x530b8d in `FUN_00530930` and 0x530df3 in `FUN_00530bf0`, each pushing a
value and then a slot. names.tsv:2136 has this row and its "Slot id = the value
unless it is -1 (reserved)" says neither which word is which nor what happens
otherwise.)

The claim is that `FUN_0052c110` takes the value at [EBP+8] and a slot at
[EBP+0xc], enters the section at 0x882d18, reads the dword at 0x882d34 + slot*4
where that slot is the *word* of the second argument, writes the value there when
the dword reads -1, lets the same section go of and returns; a dword that is not
-1 runs the internal error at line 0x18a instead, and that run ends at
`FUN_00681e09` with the section still taken. Observables are both import calls in
order with the section each is pushed, which slot word moved and no other, every
register at the end (ECX the value only when the store ran, EBP left on this frame
when it did not, and EAX carrying what our stand-ins answer because neither import's
value is read), `ESP`, the table's whole 256 dwords, the caller's two words above
the entry and the frame's words below it. `--mutation-check` plants one defect at a
time in the model: `index_not_truncated`, `store_one_slot_low`, `free_value_wrong`,
`store_when_busy`, `leave_not_called`, `enter_argument_wrong`, `error_line_wrong`,
`busy_path_leaves_the_section`, `ecx_clobbered_by_the_lock`,
`frame_word_missing`, `section_word_not_modelled` and `exit_code_wrong`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x52C110                            # a value at [EBP+8], a slot word at [EBP+0xc]
ENTER_IMPORT = 0x6CC218                    # the EnterCriticalSection import slot
LEAVE_IMPORT = 0x6CC214                    # the LeaveCriticalSection import slot
SECTION = 0x882D18                         # the section both calls are pushed with
TABLE = 0x882D34                           # the dwords this function reads and writes
SLOTS = 256                                # how many of them it plants and checks
FREE_WORD = 0xFFFF_FFFF                    # the -1 that says a slot is free
ADDRESS_CALL = 0x408090                    # hands back its own call site; its line word is data
DIAGNOSTIC = 0x408A60                      # the text address and that site
FATAL_EXIT = 0x681E09                      # exit(-1), which does not return
CALL_SITE = 0x52C14F                       # what FUN_00408090 hands back here
LINE = 0x18A                               # the line word of the internal error
TEXT = 0x6CC837                            # the text address both pushes carry
ENTER_ANSWER = 0                            # what our stand-ins answer; this function reads
LEAVE_ANSWER = 0                            # neither of them
DIAGNOSTIC_ANSWER = 0                      # what the diagnostic leaves in EAX, which nothing reads
EXIT_CODE = 0xFFFF_FFFF                    # the -1 the fatal exit is called with
LEAVE_RETURN = 0x52C141                   # the word that six-byte CALL leaves at 0x52c13b
EXIT_RETURN = 0x52C164                     # where its own CALL leaves that goes; never run here
BUSY_WORD = 0xC0DE_0F07                    # a dword that is neither free nor zero
STACK_DEPTH = 0xC                          # the frame's words below this call's entry
ARGUMENT_WORDS = 2                         # the value and the slot, both of them
CALL_LIMIT = 20_000
# Its own return word sits below both arguments, so the entry ESP is that much further down.
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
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
    """The registers its caller leaves behind; it reads neither of them."""
    seed = case["seed"]
    return {"eax": mask(0x0F00_CE00 + seed), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(0x3100_0000 + seed),
            "edx": mask(0x5500_0000 + seed), "esi": mask(0x6000_0000 + seed), "edi": mask(0x1200_0000 + seed),
            "ebp": mask(0x7FFE_0000 + seed)}


def written_index_of(case, mutation=None):
    """The planted word a store lands on; the truncation mutant sends it outside the table."""
    if mutation == "index_not_truncated":                              # its top half kept
        return case["slot"]
    index = case["slot"] & 0xFFFF
    return index - 1 if mutation == "store_one_slot_low" else index


def free_of(case, mutation=None):
    """The dword that says a slot is free."""
    return BUSY_WORD if mutation == "free_value_wrong" else FREE_WORD


def table_before(case):
    """Every planted dword: the case's own slot and the rest of them busy-looking."""
    words = [BUSY_WORD + index * 0x11 for index in range(SLOTS)]
    words[case["index"]] = mask(case["table"])
    return words


def store_runs_of(case, mutation=None):
    """Whether the value lands: only on a slot whose dword reads -1."""
    before = table_before(case)[case["index"]]
    if mutation == "store_when_busy":                                 # every case stores
        return True
    return before == free_of(case, mutation)


def helper_calls_of(case, mutation=None):
    """The import calls in order, and the internal error when the slot is taken."""
    calls = [("enter", (SECTION if mutation != "enter_argument_wrong" else SECTION + 4,))]
    if store_runs_of(case, mutation):
        if mutation != "leave_not_called":                             # the section let go of
            calls.append(("leave", (SECTION,)))
        return calls
    line = LINE + 1 if mutation == "error_line_wrong" else LINE
    busy_leaves = mutation == "busy_path_leaves_the_section"           # a claim no call makes
    error = [("address", (CALL_SITE, mask(line))), ("diagnostic", (TEXT, CALL_SITE)),
             ("exit", (mask(0 if mutation == "exit_code_wrong" else EXIT_CODE),))]
    return calls + error + ([("leave", (SECTION,))] if busy_leaves else [])


def registers_of(case, mutation=None):
    """Its registers: ECX the value once it stored, and this frame's EBP when it did not."""
    outgoing = dict(incoming_of(case))
    outgoing["eax"] = mask(LEAVE_ANSWER if store_runs_of(case, mutation) else DIAGNOSTIC_ANSWER)
    if store_runs_of(case, mutation):
        outgoing["ecx"] = case["value"]
        if mutation == "ecx_clobbered_by_the_lock":                    # the call taking it claimed
            outgoing["ecx"] = 0
    else:
        outgoing["ebp"] = mask(ENTRY_ESP - 4)                           # PUSH EBP, never popped back
    return outgoing


def expected_window(case, mutation=None):
    """The frame below the entry: its pattern with what this call leaves in it."""
    image = bytearray(pattern(STACK_DEPTH, case["seed"]))
    saved = 0 if mutation == "frame_word_missing" else incoming_of(case)["ebp"]
    image[STACK_DEPTH - 4:STACK_DEPTH] = mask(saved).to_bytes(4, "little")   # PUSH EBP over it
    def word(value):
        return mask(value).to_bytes(4, "little")
    if store_runs_of(case, mutation):
        below = SECTION                                                # the section pushed to leave
        if mutation == "section_word_not_modelled":
            below = 0
        image[STACK_DEPTH - 8:STACK_DEPTH - 4] = word(below)
        image[0:4] = word(LEAVE_RETURN)                                # that CALL's own return word
    else:                                                               # PUSH -1 lands there instead
        image[STACK_DEPTH - 8:STACK_DEPTH - 4] = word(EXIT_CODE if mutation != "exit_code_wrong" else 0)
        image[0:4] = word(EXIT_RETURN)
    return bytes(image)


def fixed_cases():
    """A free slot, a taken one, an index whose top half must be dropped and two edges."""
    def case(number, index, table, value, slot):
        seed = mask(0xB00 * number + 31)
        return {"seed": seed, "index": index, "table": mask(table), "value": mask(value), "slot": mask(slot)}

    return (case(0, 3, FREE_WORD, 0x0000_1234, 3),                     # a free slot, taken and stored
            case(1, 5, BUSY_WORD, 0x7777_7777, 5),                     # a taken slot: the error path
            case(2, 3, FREE_WORD, 0x00AB_CDEF, mask(0x0001_0003)),    # an index whose top half goes
            case(3, 0, FREE_WORD, 0, 0),                               # a value of zero itself
            case(4, 255, BUSY_WORD + 255 * 0x11, 0xABCD_EF01, 255))   # the last slot it plants


def random_case(rng):
    """Any planted slot, free or taken, with a value and sometimes bits above the word."""
    seed = mask(rng.getrandbits(24))
    index = rng.randrange(SLOTS)
    table = rng.choice((FREE_WORD, BUSY_WORD + index * 0x11, rng.getrandbits(32)))
    above = rng.choice((0, 0x1_0000, 0x8000_0000, rng.getrandbits(16) << 16))
    return {"seed": seed, "index": index, "table": mask(table), "value": mask(rng.getrandbits(32)),
            "slot": mask(index | above)}


class Rig:
    """One emulator with the section's two imports and the error path hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.exit_esp = 0
        stands = tuple(emu.STUB + 16 * (len(self.machine.slots) + index) for index in range(2))
        self.machine.slots[stands[0]] = ("EnterCriticalSection", lambda machine: self.on_enter(machine))
        self.machine.slots[stands[1]] = ("LeaveCriticalSection", lambda machine: self.on_leave(machine))
        self.machine.w32(ENTER_IMPORT, stands[0])
        self.machine.w32(LEAVE_IMPORT, stands[1])
        self.machine.hook(ADDRESS_CALL, lambda machine: self.on_address(machine), 0)
        self.machine.hook(DIAGNOSTIC, lambda machine: self.on_diagnostic(machine), 0)
        self.machine.hook(FATAL_EXIT, lambda machine: self.on_exit(machine), 1)

    def on_enter(self, machine):
        """EnterCriticalSection: the section it is pushed with; it pops that word."""
        self.calls.append(("enter", (machine.arg(0),)))
        return ENTER_ANSWER, 1

    def on_leave(self, machine):
        """LeaveCriticalSection: the same section again, and pops it too."""
        self.calls.append(("leave", (machine.arg(0),)))
        return LEAVE_ANSWER, 1

    def on_address(self, machine):
        """FUN_00408090: its own call site back; the line word beside it is not read."""
        entry = machine.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("address", (machine.r32(entry), machine.r32(entry + 4))))
        return machine.r32(entry)

    def on_diagnostic(self, machine):
        """FUN_00408a60: the text address and that site, which it does not read back."""
        self.calls.append(("diagnostic", tuple(machine.arg(index) for index in range(2))))
        return DIAGNOSTIC_ANSWER

    def on_exit(self, machine):
        """FUN_00681e09: exit(-1); game.exe never comes back from it."""
        self.exit_esp = mask(machine.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("exit", (machine.arg(0),)))
        raise FatalExit()

    def plant(self, case):
        """That table and a fresh window under this call's entry."""
        machine = self.machine
        for index, value in enumerate(table_before(case)):
            machine.w32(TABLE + 4 * index, mask(value))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, case["seed"]))

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        self.calls = []
        self.exit_esp = 0
        ended = "return"
        try:
            machine.call(FUNC, case["value"], case["slot"], limit=CALL_LIMIT,
                         regs={name: incoming[name] for name in REGISTERS})
        except FatalExit:
            ended = "exit"
        return {"calls": list(self.calls), "ended": ended,
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": (self.exit_esp if ended == "exit" else mask(mu.reg_read(UC_X86_REG_ESP))),
                "table": tuple(mask(int.from_bytes(mu.mem_read(TABLE + 4 * index, 4), "little"))
                               for index in range(SLOTS)),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH)),
                "arguments": (mask(int.from_bytes(mu.mem_read(ENTRY_ESP + 4, 4), "little")),
                              mask(int.from_bytes(mu.mem_read(ENTRY_ESP + 8, 4), "little")))}


class FatalExit(Exception):
    """Raised by the exit hook: this case ends where game.exe's would."""


def expected_table(case, mutation=None):
    """Every planted dword afterwards: only its own slot moves, and only on a free one."""
    words = table_before(case)
    if store_runs_of(case, mutation):
        index = written_index_of(case, mutation)
        if 0 <= index < SLOTS:                                         # a store outside it is unseen
            words[index] = case["value"] & 0xFFFF_FFFF
    return words


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        where = (f"case {number} FUN_{FUNC:08x} slot={case['slot']:#x} value={case['value']:#x} "
                 f"dword={case['table']:#x}")
        want_calls = helper_calls_of(case, mutation)
        if got["calls"] != want_calls:
            return f"{where} calls: got={got['calls']} want={want_calls}"
        for name, expected_word in registers_of(case, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        # at the exit its own CALL's return word is on top; a returned call leaves it past both args
        want_esp = ENTRY_ESP - 12 if got["ended"] == "exit" else mask(ENTRY_ESP + 4 * (ARGUMENT_WORDS + 1))
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        for index, planted in enumerate(expected_table(case, mutation)):
            if got["table"][index] != mask(planted):
                return (f"{where} table {index}: got={got['table'][index]:#x} "
                        f"want={mask(planted):#x}")
        want_window = expected_window(case, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
        if got["arguments"] != (mask(case["value"]), mask(case["slot"])):
            return f"{where} arguments: got={got['arguments']} want={(case['value'], case['slot'])}"
    return None


MUTATIONS = ("index_not_truncated", "store_one_slot_low", "free_value_wrong", "store_when_busy",
             "leave_not_called", "enter_argument_wrong", "error_line_wrong",
             "busy_path_leaves_the_section", "ecx_clobbered_by_the_lock", "frame_word_missing",
             "section_word_not_modelled", "exit_code_wrong")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} client_slot_set ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, cases, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()