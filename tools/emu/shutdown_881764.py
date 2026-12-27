# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's sound shutdown at FUN_00514060 against a model of it.

Run: cd tools/emu && ./.venv/bin/python shutdown_881764.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00514060

    00514060  PUSH ESI                       ; one register kept and no stack word at all
    00514061  XOR ESI,ESI                    ; ... ESI becomes the zero these tests compare against
    00514063  XOR ECX,ECX                    ; and the first callee's argument is 0
    00514065  MOV dword ptr [0x00881764],ESI ; the flag goes down before anything else runs
    0051406b  CALL 0x00515ce0                ; ... then the four subsystem calls, in this order
    00514070  CALL 0x005147b0
10→    00514075  CALL 0x00515120
    0051407a  CALL 0x00513af0
    0051407f  MOV EAX,dword ptr [0x00881748] ; the buffer object, when there is one
    00514084  CMP EAX,ESI
    00514086  JZ 0x00514096
    00514088  MOV ECX,dword ptr [EAX]        ; its vtable ...
    0051408a  MOV EDX,dword ptr [ECX + 0x8]  ; ... and the release at +8
20→    0051408d  PUSH EAX                       ; the object as one word, which the callee takes back
    0051408e  CALL EDX
    00514090  MOV dword ptr [0x00881748],ESI ; and the global goes down either way
30→    00514096  MOV EAX,dword ptr [0x00881768] ; the same for the device object at +0x68
    0051409b  CMP EAX,ESI
    0051409d  JZ 0x005140ad
    0051409f  MOV ECX,dword ptr [EAX]
    005140a1  MOV EDX,dword ptr [ECX + 0x8]
40→    005140a4  PUSH EAX
    005140a5  CALL EDX
    005140a7  MOV dword ptr [0x00881768],ESI
    005140ad  CMP dword ptr [0x0088177c],ESI ; ... and the lock's flag, once it was raised
    005140b3  JZ 0x005140c6
    005140b5  PUSH 0x88174c                  ; the lock itself, by address
50→    005140ba  CALL dword ptr [0x006cc1fc]    ; DeleteCriticalSection (through the import's slot)
    005140c0  MOV dword ptr [0x0088177c],ESI ; and its flag goes down
    005140c6  POP ESI                        ; the register comes back as it came in
    005140c7  RET                            ; ... and nothing else is popped

(`Disasm 00514060..005140D0` and `XrefsTo 00514060`, read on 2026-12-22. The word at
0x6cc1fc holds DeleteCriticalSection's slot in this exe; the harness reads that pointer out
of memory rather than naming an API behind it.)

The claim is that `FUN_00514060` takes no argument and pops no stack word: it puts 0 in
`DAT_00881764` before anything runs, calls `FUN_00515ce0`, `FUN_005147b0`, `FUN_00515120` and
`FUN_00513af0` with ECX 0, releases each of `DAT_00881748` and `DAT_00881768` through its
vtable's +8 with the object pushed as one word that callee takes back, clears both globals
whether or not a release ran, and deletes the lock at `0x88174c` through the import when
`DAT_0088177c` is nonzero, clearing that flag too. Nine call sites reach it by an
unconditional call: two in `FUN_00405c30` (0x405e4a and 0x405e79) and seven in the sound
init `FUN_005140d0`.

Observables are every call in order with what it is given (each of the four's ECX, EDX and
the flag as it stands then, each release's object and its pushed word, the lock's address),
the seven registers where it returns, `ESP` on the way out, the four globals afterwards and
three dwords beside them that nothing may touch. `--mutation-check` plants one defect at a
time in the model: `flag_is_not_cleared`, `flag_store_comes_last`, `ecx_argument_is_not_zero`,
`call_order_swapped`, `first_object_not_released`, `objects_released_in_the_other_order`,
`release_reads_the_other_vtable_word`, `released_objects_are_not_cleared`,
`lock_deletes_without_the_flag`, `lock_flag_is_not_cleared`, `delete_is_given_another_address`,
`releases_leave_their_word`, `esi_is_not_restored` and `eax_keeps_the_last_callee_answer`.

d2d has no counterpart of this function (no `shutdown_881764` in components/, apps/ or
tests/), so there is nothing to diff against it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x514060                             # no argument and one register kept
FLAG = 0x881764                             # MOV dword ptr [0x881764],ESI at 0x514065
BUFFER_OBJECT = 0x881748                    # DAT_00881748, released through its vtable +8
DEVICE_OBJECT = 0x881768                    # DAT_00881768, the same
LOCK_FLAG = 0x88177C                        # CMP dword ptr [0x88177c],ESI at 0x5140ad
LOCK = 0x88174C                             # PUSH 0x88174c at 0x5140b5
DELETE_SLOT_WORD = 0x6CC1FC                 # CALL dword ptr [0x6cc1fc]: the import's own slot
SUBSYSTEMS = (0x515CE0, 0x5147B0, 0x515120, 0x513AF0)      # the four calls at 0x51406b..0x51407a
RELEASE_WORD = 0x8                          # MOV EDX,[ECX+0x8] at 0x51408a and 0x5140a1
OTHER_VTABLE_WORD = 0xC                     # the word a wrong offset would read instead
ARGUMENT_WORDS = 0
RELEASE_WORDS = 1                           # the word each release pops with its object (RET 0x4)
STACK_DEPTH = 12                            # the saved ESI and the words the calls below it push
RELEASE_SITES = {"buffer": 0x514090, "device": 0x5140A7}   # after each CALL EDX
DELETE_SITE = 0x5140C0                      # after CALL dword ptr [0x6cc1fc]
SUBSYSTEM_SITE = 0x51407F                   # after the last of the four calls at ESP one word down
WITNESSES = (0x881744, 0x881780, 0x881784)  # dwords around the globals it writes
CALL_LIMIT = 60_000
OBJECTS = emu.HEAP + 0x2A00_0000            # the fake COM objects this oracle plants
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (ARGUMENT_WORDS + 1)
WINDOW_BASE = ENTRY_ESP - STACK_DEPTH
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
    """The registers its caller leaves behind; nothing in this body reads one of them."""
    seed = case["seed"]
    return {"eax": mask(0x4100_0000 + seed), "ebx": mask(0x2B00_0000 + seed), "ecx": mask(case["incoming_ecx"]),
            "edx": mask(0x3C00_0000 + seed), "esi": mask(0x6000_0000 + seed), "edi": mask(0x1200_0000 + seed),
            "ebp": mask(0x7FFE_0000 + seed)}


def subsystem_name(address):
    """Which of the four calls a hooked address is, so a call record names it."""
    return f"FUN_{address:08x}"


def expectation_of(case, releases, mutation=None):
    """The calls, the globals and the seven registers, from the reading the body runs."""
    state = dict(incoming_of(case))
    answers = case["answers"]
    calls = []
    flag = mask(case["flag"])
    seen_flag = flag if mutation == "flag_store_comes_last" else 0        # when the store lands
    state["ecx"] = mask(case["incoming_ecx"]) if mutation == "ecx_argument_is_not_zero" else 0
    argument = state["ecx"]                                                # XOR ECX,ECX at 0x514063

    order = list(SUBSYSTEMS)
    if mutation == "call_order_swapped":
        order[1], order[2] = order[2], order[1]
    for address in order:
        calls.append((subsystem_name(address), (argument, state["edx"], seen_flag)))
        state["eax"] = mask(answers[subsystem_name(address)])

    def release(name, object_word):
        """One object's release, which reloads EAX from its global either way."""
        state["eax"] = mask(object_word)                                   # MOV EAX,[global]
        if not object_word or (mutation == "first_object_not_released" and name == "buffer"):
            return
        vtable = mask(object_word + 0x100)
        state["ecx"] = vtable                                             # MOV ECX,[EAX] at 0x514088
        state["edx"] = mask(case["other_words"][name]) \
            if mutation == "release_reads_the_other_vtable_word" else mask(releases[name])
        calls.append((f"release_{name}", (vtable, object_word)))          # PUSH EAX; CALL EDX
        state["eax"] = mask(answers[f"release_{name}"])

    words = (("buffer", mask(case["buffer"])), ("device", mask(case["device"])))
    release(*words[0])
    if mutation == "objects_released_in_the_other_order":
        release(*words[1]), release(*words[0])
    else:
        release(*words[1])

    lock_flag = mask(case["lock_flag"])
    deleted = lock_flag != 0 or mutation == "lock_deletes_without_the_flag"
    if deleted:
        calls.append(("delete", (mask(0x881748) if mutation == "delete_is_given_another_address" else LOCK,)))
        state["eax"] = mask(answers["delete"])

    globals_after = {"flag": flag if mutation == "flag_is_not_cleared" else 0,
                     "buffer": 0, "device": 0,          # each goes down with the release that ran
                     "lock_flag": lock_flag if mutation == "lock_flag_is_not_cleared" or not deleted else 0}
    if mutation == "released_objects_are_not_cleared":
        globals_after["buffer"], globals_after["device"] = mask(case["buffer"]), mask(case["device"])
    if mutation == "esi_is_not_restored":
        state["esi"] = 0                                                 # the saved register dropped
    if mutation == "eax_keeps_the_last_callee_answer":
        state["eax"] = mask(answers[subsystem_name(SUBSYSTEMS[-1])])
    return {"calls": calls, "registers": state, "globals": globals_after}


def case_of(number, buffer=True, device=True, lock_flag=1):
    """One planted setup: two fake objects with their vtables and whatever the globals hold."""
    seed = mask(0x1F0 * number + 89)
    base = OBJECTS + 0x4000 * (number + 1)
    answers = {subsystem_name(address): mask(0x1000_0000 + 0x11 * index + seed)
               for index, address in enumerate(SUBSYSTEMS)}
    return {"seed": seed, "buffer": mask(base) if buffer else 0,
            "device": mask(base + 0x2000) if device else 0,
            "flag": mask(0xC0FF_0000 + seed), "lock_flag": mask(lock_flag),
            "incoming_ecx": mask(0x0BAD_0000 + seed), "answers": answers,
            "other_words": {"buffer": mask(base + 0x1C0), "device": mask(base + 0x1C4)},
            "witnesses": [mask(0xA5A5_0000 + seed * (index + 3)) for index in range(len(WITNESSES))]}


def fixed_cases():
    """Both objects with the lock up, one of each, and neither with the flag down or up."""
    return (case_of(0),                                    # both objects and the lock up
            case_of(1, device=False),                      # the buffer object only
            case_of(2, buffer=False),                      # the device object only
            case_of(3, buffer=False, device=False, lock_flag=0),   # nothing to release, no lock
            case_of(4, buffer=False, device=False),        # nothing to release, the lock up
            case_of(5))                                    # both again, with other words


def random_case(rng):
    """Any pair of objects and any lock flag."""
    seed = mask(rng.getrandbits(24))
    base = OBJECTS + 0x4000 * (1 + rng.randrange(32))
    return {"seed": seed, "buffer": rng.choice((0, mask(base))), "device": rng.choice((0, mask(base + 0x2000))),
            "flag": rng.getrandbits(32), "lock_flag": rng.choice((0, 1, mask(rng.getrandbits(32)))),
            "incoming_ecx": rng.getrandbits(32),
            "answers": {subsystem_name(address): rng.getrandbits(32) for address in SUBSYSTEMS},
            "other_words": {"buffer": mask(base + 0x1C0), "device": mask(base + 0x1C4)},
            "witnesses": [rng.getrandbits(32) for _ in WITNESSES]}


class Rig:
    """One emulator with the four subsystems, two release slots and the import hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.answers = {}
        machine = self.machine
        for address in SUBSYSTEMS:
            machine.hook(address, lambda holder, at=address: self.on_subsystem(holder, at), 0)
        self.releases = {"buffer": self.add_slot("release_buffer", "buffer"),
                         "device": self.add_slot("release_device", "device")}
        stub = mask(machine.r32(DELETE_SLOT_WORD))          # the import's slot, read from memory
        machine.slots[stub] = ("DeleteCriticalSection", lambda holder: self.on_delete(holder))

    def add_slot(self, name, which):
        """A stub slot of its own, which a fake vtable points at as its release."""
        address = emu.STUB + 16 * (len(self.machine.slots) + 1)
        self.machine.slots[address] = (name, lambda holder: self.on_release(holder, which))
        return address

    def on_subsystem(self, machine, address):
        """Its ECX and EDX, the flag as it stands then, and a scripted answer."""
        self.calls.append((subsystem_name(address),
                           (mask(machine.mu.reg_read(UC_X86_REG_ECX)),
                            mask(machine.mu.reg_read(UC_X86_REG_EDX)),
                            mask(machine.r32(FLAG)))))
        return mask(self.answers[subsystem_name(address)])

    def on_release(self, machine, which):
        """The object it was given and the word that came with it; it takes that word back."""
        self.calls.append((f"release_{which}", (mask(machine.mu.reg_read(UC_X86_REG_ECX)),
                                                mask(machine.arg(0)))))
        return (mask(self.answers[f"release_{which}"]), RELEASE_WORDS)

    def on_delete(self, machine):
        """The address it was given; the import pops that word."""
        self.calls.append(("delete", (mask(machine.arg(0)),)))
        return (mask(self.answers["delete"]), 1)


def plant(rig, case):
    """The globals as they were found, three witnesses and a fake vtable per object."""
    for address, value in ((FLAG, case["flag"]), (BUFFER_OBJECT, case["buffer"]), (DEVICE_OBJECT, case["device"]),
                           (LOCK_FLAG, case["lock_flag"])):
        rig.machine.w32(address, mask(value))
    for index, address in enumerate(WITNESSES):
        rig.machine.w32(address, mask(case["witnesses"][index]))
    rig.machine.mu.mem_write(WINDOW_BASE, pattern(STACK_DEPTH, case["seed"]))
    for name, object_word in (("buffer", case["buffer"]), ("device", case["device"])):
        if not mask(object_word):
            continue
        vtable = mask(object_word + 0x100)
        rig.machine.w32(object_word, vtable)                            # the object's own first word
        rig.machine.w32(vtable + RELEASE_WORD, mask(rig.releases[name]))  # the slot that answers it
        rig.machine.w32(vtable + OTHER_VTABLE_WORD, mask(case["other_words"][name]))


def expected_window(case, calls):
    """The twelve bytes below the entry: the saved ESI and the last call's own two words."""
    names = [name for name, _ in calls]
    found = pattern(STACK_DEPTH, case["seed"])
    if "delete" in names:
        blocks = [DELETE_SITE.to_bytes(4, "little"), mask(LOCK).to_bytes(4, "little")]
    else:
        which = next((name for name in ("device", "buffer") if f"release_{name}" in names), None)
        if which is None:
            blocks = [found[0:4], SUBSYSTEM_SITE.to_bytes(4, "little")]   # a call's own return site
        else:
            blocks = [RELEASE_SITES[which].to_bytes(4, "little"),
                      mask(case["device"] if which == "device" else case["buffer"]).to_bytes(4, "little")]
    return b"".join(blocks) + mask(incoming_of(case)["esi"]).to_bytes(4, "little")


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        rig.calls = []
        answers = dict(case["answers"])
        answers.update({f"release_{name}": mask(0x7700_0000 + case["seed"] + index)
                        for index, name in enumerate(("buffer", "device"))})
        answers["delete"] = mask(0x8800_0000 + case["seed"])
        rig.answers = answers
        plant(rig, case)
        incoming = incoming_of(case)

        rig.machine.call(FUNC, limit=CALL_LIMIT, ecx=incoming["ecx"], edx=incoming["edx"],
                         regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi", "ebp")})
        want = expectation_of(dict(case, answers=answers), rig.releases, mutation)
        where = (f"case {number} FUN_{FUNC:08x} buffer={mask(case['buffer']):#x} "
                 f"device={mask(case['device']):#x} lock_flag={mask(case['lock_flag']):#x}")

        if rig.calls != want["calls"]:
            return f"{where} calls: got={rig.calls} want={want['calls']}"

        outgoing = {name: mask(want["registers"][name]) for name in REGISTERS}
        found_registers = {name: mask(rig.machine.mu.reg_read(CONSTANTS[name])) for name in REGISTERS}
        for name in REGISTERS:
            if found_registers[name] != outgoing[name]:
                return (f"{where} {name.upper()}: got={found_registers[name]:#x} want={outgoing[name]:#x}")

        globals_now = {"flag": mask(rig.machine.r32(FLAG)), "buffer": mask(rig.machine.r32(BUFFER_OBJECT)),
                       "device": mask(rig.machine.r32(DEVICE_OBJECT)),
                       "lock_flag": mask(rig.machine.r32(LOCK_FLAG))}
        for name, expected in want["globals"].items():
            if globals_now[name] != mask(expected):
                return (f"{where} DAT_{name}: got={globals_now[name]:#x} want={mask(expected):#x}")
        for index, address in enumerate(WITNESSES):
            found = mask(rig.machine.r32(address))
            if found != mask(case["witnesses"][index]):
                return (f"{where} [0x{address:x}]: got={found:#x} "
                        f"want={mask(case['witnesses'][index]):#x} witness")

        released = bool(mask(case["buffer"])) or bool(mask(case["device"]))
        want_esp = ENTRY_ESP + 4 * (1 + ARGUMENT_WORDS)
        if mutation == "releases_leave_their_word" and released:
            want_esp += 8
        found_esp = mask(rig.machine.mu.reg_read(UC_X86_REG_ESP))
        if found_esp != mask(want_esp):
            return f"{where} esp: got={found_esp:#x} want={mask(want_esp):#x}"

        want_window = expected_window(case, rig.calls)                   # what each call left there
        found_window = bytes(rig.machine.mu.mem_read(WINDOW_BASE, STACK_DEPTH))
        if found_window != want_window:
            position = next(offset for offset in range(STACK_DEPTH) if found_window[offset] != want_window[offset])
            return (f"{where} frame at 0x{WINDOW_BASE + position:x}: got={found_window[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("flag_is_not_cleared", "flag_store_comes_last", "ecx_argument_is_not_zero",
             "call_order_swapped", "first_object_not_released", "objects_released_in_the_other_order",
             "release_reads_the_other_vtable_word", "released_objects_are_not_cleared",
             "lock_deletes_without_the_flag", "lock_flag_is_not_cleared", "delete_is_given_another_address",
             "releases_leave_their_word", "esi_is_not_restored", "eax_keeps_the_last_callee_answer")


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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} shutdown_881764 ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for name in MUTATIONS:
            difference = check(rig, cases, name)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {difference[:140]}")


if __name__ == "__main__":
    main()