# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's channel join at FUN_004411e0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python chat_channel_join.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004411e0

    004411e0  MOV EAX,[0x0077b09c]           ; the Battle.net interface record ...
    004411e5  MOV EAX,dword ptr [EAX + 0x1c] ; ... and its JOINCHANNEL entry, run with the name in ECX
    004411e8  PUSH 0x0                       ; EDX zeroed and one stack word ...
    004411ea  XOR EDX,EDX
    004411ec  CALL EAX
    004411ee  CALL 0x0043f8c0                ; then chatdlg_close_all, with nothing to pass it
    004411f3  MOV ECX,dword ptr [0x0077b074] ; four buttons raised by that helper, EDX zeroed each ...
    004411f9  XOR EDX,EDX
    004411fb  CALL 0x005009a0
    00441200  MOV ECX,dword ptr [0x0077b070]
    00441206  XOR EDX,EDX
    00441208  CALL 0x005009a0
    0044120d  MOV ECX,dword ptr [0x0077b078]
    00441213  XOR EDX,EDX
    00441215  CALL 0x005009a0
    0044121a  MOV ECX,dword ptr [0x0077b07c]
    00441220  XOR EDX,EDX
    00441222  CALL 0x005009a0
    00441227  MOV dword ptr [0x0077bbe4],0x0 ; ... and that one word of the screen zeroed
    00441231  RET                            ; a bare RET, whatever the pair holds

(`Disasm 004411E0..00441250` and `DumpBytes 0072FA90..0072FAD0` at four bytes a record, read on
2026-12-22: that record's entries begin at 0x72faa0 and JOINCHANNEL (0x51aca0) sits at 0x72fabc, so
+0x1c is its slot, with GETCHANNELLIST (0x51ac50) one entry later; bnclient.md:197 reads that request
and chatdlg.md:343 this function. `XrefsTo 004411e0` lists four sites, 0x441285 in FUN_00441240 (OK),
0x441310 in FUN_004412a0, 0x4413c4 in FUN_00441320 (the channel list) and 0x442618 in FUN_004423b0.
The three callees are hooked, so what they do with their own registers is outside this claim.)

The claim is that this joins the channel named in ECX through that entry — EDX zeroed and one stack
word of 0, which the callee pops — then runs `chatdlg_close_all`, raises the four buttons in the order
0x77b074, 0x77b070, 0x77b078 and 0x77b07c with EDX zeroed each time whatever those words hold, and
zeroes 0x77bbe4. Nothing else is written and the bare `RET` leaves `ESP` +4 past this call's entry.
Observables: every recorded call in order with its arguments, the seven registers at exit (EAX that
callees' answer, ECX the last button word it read and EDX zero), `ESP`, that one word left at zero,
the interface pointer, its record and the four button words left as they were planted. Fixed cases pass a name or a
null one, buttons that are set and ones that are not, and a record whose neighbour entry holds another
of its own hooked addresses. `--mutation-check` plants one defect at a time in the model:
`slot_offset_off_by_four`, `join_edx_not_zeroed`, `join_stack_word_wrong`, `join_called_twice`,
`name_not_passed_on`, `close_all_skipped`, `first_button_skipped`, `last_button_duplicated`,
`button_order_rotated`, `button_edx_not_zeroed`, `cleared_global_not_written`,
`wrong_global_cleared`, `edx_left_nonzero`, `ecx_clobbered_by_the_interface`,
`answer_not_returned`, `stack_word_left_behind`, `entry_window_unmodelled` and
`button_global_changed`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x4411E0                            # ECX the channel name and nothing else passed to it
INTERFACE_GLOBAL = 0x77B09C                # the Battle.net interface record
SLOT_OFFSET = 0x1C                         # its JOINCHANNEL entry; vtable 0x72FAA0 + 0x1c is that one
NEIGHBOUR_OFFSET = 0x18                    # the entry before it, which a wrong offset would take
CLOSE_ALL = 0x43F8C0                       # chatdlg_close_all, called with nothing to pass it
RAISE_BUTTON = 0x5009A0                    # the button helper those four words go to
SLOT_TARGET = 0x4F9710                     # hooked addresses standing in for two entries of the record
NEIGHBOUR_TARGET = 0x4F9750                # the one at +0x18, so a wrong slot offset is observable
BUTTON_GLOBALS = (0x77B074, 0x77B070, 0x77B078, 0x77B07C)   # the order they are raised in
CLEARED_GLOBAL = 0x77BBE4                  # the one word it zeroes instead of any of those
CALL_ANSWER = 0x1                          # what each hooked callee answers in EAX
INTERFACE_SIZE = 0x80                      # one block holds the record and the pattern around it
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                    # this call's own return word, no argument above it
ESP_AFTER_RET = ENTRY_ESP + 4              # its bare RET lifts that word and nothing else
STACK_DEPTH = 0x18                         # a window around the entry: two words of callee frames below
JOIN_RETURN = 0x4411EE                     # where that first CALL returns to; its pushed word outlives it
LAST_RAISE_RETURN = 0x441227               # the last helper's return address, the final value at ENTRY_ESP-4
CALL_LIMIT = 2000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & 0xFFFFFFFF


def dword(value):
    return mask(value).to_bytes(4, "little")


def put(image, offset, value):
    """One word at that offset of a planted image."""
    image[offset:offset + 4] = value


def incoming_of(case):
    """The registers its caller leaves behind: ECX the name and nothing this function reads."""
    seed = case["seed"]
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + seed), "ecx": mask(case["name"]),
            "edx": mask(0x55000000 + seed), "esi": mask(0x60000000 + seed), "edi": mask(0x12000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def button_word(case, index, mutation=None):
    """The button word that raise takes; each mutant skips, repeats or bends one of them."""
    if mutation == "first_button_skipped" and index == 0:
        return None
    if mutation == "last_button_duplicated" and index == 3:
        return mask(case["buttons"][2])
    order = list(BUTTON_GLOBALS)
    if mutation == "button_order_rotated":
        order = [BUTTON_GLOBALS[1], BUTTON_GLOBALS[2], BUTTON_GLOBALS[3], BUTTON_GLOBALS[0]]
    return mask(case["buttons"][order.index(BUTTON_GLOBALS[index])])


def calls_of(case, mutation=None):
    """Every call game.exe makes, in the order it makes them."""
    records = []
    joins = 2 if mutation == "join_called_twice" else 1
    for _ in range(joins):
        name = case["name"] if mutation != "name_not_passed_on" else mask(case["interface"])
        edx = 0 if mutation != "join_edx_not_zeroed" else mask(0xBEEF0000 + case["seed"])
        word = 0 if mutation != "join_stack_word_wrong" else 1
        label = "neighbour" if mutation == "slot_offset_off_by_four" else "join"
        records.append((label, mask(name), mask(edx), mask(word)))
    if mutation != "close_all_skipped":
        records.append(("close",))
    for index in range(4):
        button = button_word(case, index, mutation)
        if button is None:
            continue
        edx = 0 if mutation != "button_edx_not_zeroed" else mask(0xF00D0000 + index)
        records.append(("raise", button, mask(edx)))
    return records


def expected_window(case, mutation=None):
    """The window around this call's entry: its pattern, its return word and the two callee words."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    if mutation == "entry_window_unmodelled":
        return bytes(image)
    put(image, STACK_DEPTH - 8, dword(JOIN_RETURN))              # each CALL pushes a word; none is erased
    put(image, STACK_DEPTH - 4, dword(LAST_RAISE_RETURN))
    put(image, STACK_DEPTH, dword(emu.RET_MAGIC))                # this call's own return word ...
    return bytes(image)


MUTATIONS = ("slot_offset_off_by_four", "join_edx_not_zeroed", "join_stack_word_wrong",
             "join_called_twice", "name_not_passed_on", "close_all_skipped", "first_button_skipped",
             "last_button_duplicated", "button_order_rotated", "button_edx_not_zeroed",
             "cleared_global_not_written", "wrong_global_cleared", "edx_left_nonzero",
             "ecx_clobbered_by_the_interface", "answer_not_returned", "stack_word_left_behind",
             "entry_window_unmodelled", "button_global_changed")


class Rig:
    """One emulator with the four callees hooked; each case plants its own record and words."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        for address, label in ((SLOT_TARGET, "join"), (NEIGHBOUR_TARGET, "neighbour")):
            self.machine.hook(address, lambda machine, label=label: self.on_entry(machine, label), 1)
        self.machine.hook(CLOSE_ALL, lambda machine: self.on_close(machine), 0)
        self.machine.hook(RAISE_BUTTON, lambda machine: self.on_raise(machine), 0)

    def on_entry(self, machine, label):
        """Either entry of the record: the name in ECX, EDX and one stack word of its own."""
        mu = machine.mu
        self.calls.append((label, mask(mu.reg_read(CONSTANTS["ecx"])), mask(mu.reg_read(CONSTANTS["edx"])),
                           mask(machine.arg(0))))
        return CALL_ANSWER

    def on_close(self, machine):
        self.calls.append(("close",))
        return CALL_ANSWER

    def on_raise(self, machine):
        mu = machine.mu
        self.calls.append(("raise", mask(mu.reg_read(CONSTANTS["ecx"])), mask(mu.reg_read(CONSTANTS["edx"]))))
        return CALL_ANSWER

    def plant(self, case):
        """That interface record with its two entries, those four button words and this window."""
        machine = self.machine
        image = bytearray(pattern(INTERFACE_SIZE, mask(case["seed"])))
        put(image, SLOT_OFFSET, dword(mask(case["slot_target"])))
        put(image, NEIGHBOUR_OFFSET, dword(mask(case["neighbour"])))
        machine.mu.mem_write(case["interface"], bytes(image))
        machine.w32(INTERFACE_GLOBAL, mask(case["interface"]))
        for index, address in enumerate(BUTTON_GLOBALS):
            machine.w32(address, mask(case["buttons"][index]))
        machine.w32(CLEARED_GLOBAL, mask(case["cleared_before"]))
        machine.w32(0x77BBE8, mask(case["neighbour_global_before"]))
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(2 * STACK_DEPTH, mask(case["seed"])))
        self.calls = []

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, regs={name: incoming[name] for name in REGISTERS})
        return {"calls": list(self.calls),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "interface": bytes(mu.mem_read(case["interface"], INTERFACE_SIZE)),
                "interface_global": mask(int.from_bytes(mu.mem_read(INTERFACE_GLOBAL, 4), "little")),
                "buttons": [mask(int.from_bytes(mu.mem_read(address, 4), "little"))
                            for address in BUTTON_GLOBALS],
                "cleared": mask(int.from_bytes(mu.mem_read(CLEARED_GLOBAL, 4), "little")),
                "neighbour_global": mask(int.from_bytes(mu.mem_read(0x77BBE8, 4), "little")),
                "window": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def case_of(seed, name=None, buttons=None):
    """One join: that name, those four button words and a record whose entries are hooked addresses."""
    interface = emu.HEAP + 0x400000 + (mask(seed) % 128) * INTERFACE_SIZE
    names = emu.HEAP + 0x900000 + (mask(seed) % 32) * 0x40
    given = [names + index * 4 for index in range(4)] if buttons is None else list(buttons)
    return {"seed": mask(seed), "name": mask(names if name is None else name), "interface": interface,
            "slot_target": SLOT_TARGET, "neighbour": NEIGHBOUR_TARGET, "buttons": given,
            "cleared_before": mask(0xD00D0000 + mask(seed)), "neighbour_global_before": mask(0xE00D0000 + seed)}


def fixed_cases():
    """A name or a null one, buttons set and unset, and the neighbour entry a wrong offset takes."""
    return (case_of(1),
            case_of(2, name=0),
            case_of(3, buttons=(0, 0, 0, 0)),
            case_of(4, buttons=(emu.HEAP + 0x980000, 0, emu.HEAP + 0x981000, 0)))


def random_case(rng):
    """Any name and any four button words, nulls among them."""
    names = emu.HEAP + 0x900000
    return case_of(rng.getrandbits(24),
                   name=rng.choice((names + rng.randrange(32) * 4, 0)),
                   buttons=[rng.choice((0, names + rng.randrange(32) * 4)) for _ in range(4)])


def describe_case(case):
    """One line naming the case's own inputs."""
    return f"name={'null' if not case['name'] else 'set'} set_buttons={sum(bool(b) for b in case['buttons'])}"


def registers_of(case, mutation=None):
    """The registers it leaves: that answer over EAX, the last button word and EDX zero."""
    outgoing = {name: incoming_of(case)[name] for name in REGISTERS}
    outgoing["eax"] = CALL_ANSWER
    if mutation == "answer_not_returned":
        outgoing["eax"] = 0
    outgoing["ecx"] = mask(case["buttons"][3])                    # the word of that last raise
    outgoing["edx"] = mask(0xBEEF0000 + case["seed"]) if mutation == "edx_left_nonzero" else 0
    if mutation == "ecx_clobbered_by_the_interface":
        outgoing["ecx"] = mask(case["interface"])                 # what the entry load left instead
    return outgoing


def expected(case, mutation=None):
    """Every observable that case should leave."""
    planted = bytearray(pattern(INTERFACE_SIZE, mask(case["seed"])))
    put(planted, SLOT_OFFSET, dword(mask(case["slot_target"])))
    put(planted, NEIGHBOUR_OFFSET, dword(mask(case["neighbour"])))
    buttons = [mask(word) for word in case["buttons"]]
    if mutation == "button_global_changed":                     # one expected word differs from the plant
        buttons[0] = mask(buttons[0] ^ 0x1)
    if mutation == "wrong_global_cleared":                      # that other word zeroed, this one kept
        return {"calls": calls_of(case, mutation), "registers": registers_of(case, mutation),
                "interface": bytes(planted), "interface_global": mask(case["interface"]),
                "buttons": buttons,
                "cleared": case["cleared_before"], "neighbour_global": 0,
                "window": expected_window(case, mutation),
                "esp": ESP_AFTER_RET}
    cleared = case["cleared_before"] if mutation == "cleared_global_not_written" else 0
    return {"calls": calls_of(case, mutation), "registers": registers_of(case, mutation),
            "interface": bytes(planted), "interface_global": mask(case["interface"]),
            "buttons": buttons, "cleared": cleared,
            "neighbour_global": case["neighbour_global_before"], "window": expected_window(case, mutation),
            "esp": ENTRY_ESP + 8 if mutation == "stack_word_left_behind" else ESP_AFTER_RET}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expected(case, mutation)
        where = f"case {number} FUN_{FUNC:08x} {describe_case(case)}"
        if got["calls"] != want["calls"]:
            return f"{where} calls: got={got['calls']} want={want['calls']}"
        for name, expected_word in want["registers"].items():
            if got["registers"][name] != expected_word:
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        if got["interface"] != want["interface"]:
            return f"{where} the interface record changed under that call"
        if got["interface_global"] != want["interface_global"]:
            return (f"{where} 0x{INTERFACE_GLOBAL:06x}: got={got['interface_global']:#x} "
                    f"want={want['interface_global']:#x}")
        if got["buttons"] != want["buttons"]:
            return (f"{where} button words changed under that call: "
                    f"got={got['buttons']} want={want['buttons']}")
        if got["cleared"] != want["cleared"]:
            return f"{where} 0x{CLEARED_GLOBAL:06x}: got={got['cleared']:#x} want={want['cleared']:#x}"
        if got["neighbour_global"] != want["neighbour_global"]:
            return (f"{where} 0x77bbe8: got={got['neighbour_global']:#x} "
                    f"want={mask(want['neighbour_global']):#x}")
        if got["window"] != want["window"]:
            found, wanted = got["window"], want["window"]
            position = next((offset for offset in range(len(wanted)) if found[offset] != wanted[offset]), 0)
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={wanted[position]:#02x}")
        if got["esp"] != want["esp"]:
            return f"{where} esp: got={got['esp']:#x} want={want['esp']:#x}"
    return None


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

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} chat_channel_join "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()