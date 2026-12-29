# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004413e0 (bnet_chat_realm) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnet_chat_realm.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004413e0

The battle.net client's chat ask, bn-poll.md:83 and bn-poll.md:91 both list it.
One stack word and a `RET 0x4`: the callee takes its own argument. Two call
sites, both inside FUN_00441500 (bnet_poll), measured with XrefsTo on
2026-12-26: 0x441611 pushes 1 on the MCP status 0x32 arm and 0x441896 pushes
the result of a test over the client word `+0x1ef` and the client byte `+0x22d`.

    004413e0  PUSH EBP ; MOV EBP,ESP
    004413e3  CMP dword ptr [EBP+0x8],0x0 ; JZ 0x441445
    004413e9  CALL 0x449b30 ; TEST EAX,EAX ; JNZ 0x44140c
      004413f2 MOV ECX,0x14e7 ; CALL 0x524a30 ; MOV EDX,0x43e6c0 ; MOV ECX,EAX
               CALL 0x440140 ; POP EBP ; RET 0x4
    0044140c  MOV ECX,0x2b0c ; MOV dword ptr [0x77bbe4],0x0 ; CALL 0x524a30
              MOV EDX,0x43daf0 ; MOV ECX,EAX ; CALL 0x43fb50
              MOV ECX,[0x77bc4c] ; TEST ECX,ECX ; JZ 0x4414ba
              XOR EDX,EDX ; CALL 0x4f9740 ; POP EBP ; RET 0x4
    00441445  CMP dword ptr [0x77bbe4],0x0 ; JNZ 0x44145c
              CMP dword ptr [0x77bd9c],0x0 ; JZ 0x44145c
              CALL 0x43f8c0
    0044145c  MOV EAX,[0x77bbd8] ; MOVZX EAX,word ptr [EAX+0x1ef] ; TEST AL,0x8
              JZ 0x441470 ; TEST AL,0x4 ; JNZ 0x441490
    00441470  MOV ECX,[0x77b070] ; MOV EDX,0x1 ; CALL 0x4f96f0
              MOV ECX,[0x77b078] ; MOV EDX,0x1 ; CALL 0x4f96f0
    00441490  MOV ECX,[0x77b07c] ; XOR EDX,EDX ; CMP dword ptr [0x77bd58],EDX
              SETZ DL ; CALL 0x4f96f0
              MOV ECX,[0x77bc4c] ; TEST ECX,ECX ; JZ 0x4414ba
              MOV EDX,0x1 ; CALL 0x4f9740
    004414ba  POP EBP ; RET 0x4

With the argument set the realm check FUN_00449b30 decides. Zero answers a
message box (FUN_00440140) over string 0x14e7 with the callback 0x43e6c0 and
leaves the state word DAT_0077bbe4 as it stands; a nonzero answer clears that
word, resolves string 0x2b0c and reopens the chat dialog (FUN_0043fb50) with
the callback 0x43daf0, then un-hides the control at DAT_0077bc4c when it is
set.

With the argument clear the state word gates the chat close (FUN_0043f8c0): it
runs only while DAT_0077bbe4 reads zero and DAT_0077bd9c reads nonzero. Then
the client record's flag word at +0x1ef is read. Bits 0x8 and 0x4 together
skip the first two enables (DAT_0077b070 and DAT_0077b078, both through
FUN_004f96f0 with 1); either bit alone or neither keeps them. The third enable
(DAT_0077b07c) runs on both sides of that test and takes the value
`DAT_0077bd58 == 0`. A control at DAT_0077bc4c is hidden last, with 1.

The oracle hooks the seven callees and plants the eight globals plus a client
record per case, then compares the call log with a model of the branches.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4413E0
NAME = "bnet_chat_realm"
CLIENT_RECORD = 0x77BBD8                        # the client record; +0x1ef is its flag word
FLAG_WORD = 0x1EF
CLIENT_BYTE = 0x22D                             # the caller's own test, not this function's
STATE = 0x77BBE4                                # the chat state word; the realm-up arm clears it
CHAT_PENDING = 0x77BD9C                         # the pending chat control; nonzero gates the close
TAB_ONE = 0x77B070                              # the first of the two tab buttons the flags skip
TAB_TWO = 0x77B078                              # the second of the two
TAB_THREE = 0x77B07C                            # the third; its value comes from CHAT_BUSY
CHAT_BUSY = 0x77BD58                            # zero enables TAB_THREE
CHAT_CONTROL = 0x77BC4C                         # the control both arms hide or un-hide
GLOBALS = (CLIENT_RECORD, STATE, CHAT_PENDING, TAB_ONE, TAB_TWO, TAB_THREE,
           CHAT_BUSY, CHAT_CONTROL)
REALM = 0x449B30                                # FUN_00449b30, the realm check
TEXT = 0x524A30                                 # FUN_00524a30, the string getter by id
MESSAGE_BOX = 0x440140                          # FUN_00440140, ECX text and EDX callback
CHAT_REOPEN = 0x43FB50                          # FUN_0043fb50, chatdlg_reopen
CHAT_CLOSE_ALL = 0x43F8C0                       # FUN_0043f8c0, chatdlg_close_all
CONTROL_ENABLE = 0x4F96F0                       # the enable/disable helper
CONTROL_SET_HIDDEN = 0x4F9740                   # FUN_004f9740, control_set_hidden
TEXT_REALM_DOWN = 0x14E7
TEXT_REALM_UP = 0x2B0C
CALLBACK_REALM_DOWN = 0x43E6C0
CALLBACK_REALM_UP = 0x43DAF0
TEXT_POINTER = 0x71000000                       # what the hooked string getter hands back
MASK = 0xFFFFFFFF
FILL_BYTE = 0xA5
SENTINEL = 0xDEADBEEF
CALL_LIMIT = 20000

MUTATIONS = ("argument_test_inverted", "realm_test_inverted",
             "realm_down_text_wrong", "realm_down_callback_dropped",
             "realm_down_state_cleared", "realm_up_state_kept",
             "realm_up_text_wrong", "realm_up_reopen_dropped",
             "realm_up_callback_wrong", "realm_up_hide_gated",
             "realm_up_hide_value_wrong", "close_gate_state_dropped",
             "close_gate_pending_dropped", "close_gate_pending_inverted",
             "close_gate_state_inverted", "flag_bit_widened",
             "flag_bit_narrowed", "flag_pair_test_inverted",
             "flag_pair_order", "first_enable_value_wrong",
             "first_enable_dropped", "second_enable_dropped",
             "third_enable_dropped", "third_enable_value_inverted",
             "third_enable_always_on", "final_hide_gated",
             "final_hide_value_wrong", "final_hide_control_wrong",
             "record_word_wrong")

mutation = None
GAME_EXE = None


class CaseFailure(Exception):
    pass


def fixed_specs():
    """The cases that pin each gate, both sides of each comparison."""
    return [
        # the argument set and the realm down: the message box over 0x14e7
        {"tag": "the realm is down", "arg": 1, "realm": 0, "state": 3,
         "pending": 0x555, "flags": 0, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 0},
        # the same with the state word already clear: the message box arm leaves it
        {"tag": "the realm is down with the state clear", "arg": 1, "realm": 0,
         "state": 0, "pending": 0, "flags": 0, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 0},
        # the argument set and the realm up: the reopen over 0x2b0c and the un-hide
        {"tag": "the realm is up", "arg": 1, "realm": 1, "state": 3,
         "pending": 0x555, "flags": 0, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 0},
        # the realm up with the control clear: the un-hide holds
        {"tag": "the realm is up with the control clear", "arg": 1, "realm": 1,
         "state": 0, "pending": 0, "flags": 0, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0, "busy": 0},
        # the argument set to anything nonzero: the same arm
        {"tag": "the argument is any nonzero word", "arg": SENTINEL, "realm": 1,
         "state": 1, "pending": 0x555, "flags": 0, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 0},
        # the argument clear, the state clear and the pending control set: the close runs
        {"tag": "the close with the state clear", "arg": 0, "realm": 1, "state": 0,
         "pending": 0x555, "flags": 0, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 0},
        # the state set: the close's first gate holds
        {"tag": "the close with the state set", "arg": 0, "realm": 1, "state": 3,
         "pending": 0x555, "flags": 0, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 0},
        # the pending control clear: the close's second gate holds
        {"tag": "the close with the pending control clear", "arg": 0, "realm": 1,
         "state": 0, "pending": 0, "flags": 0, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 0},
        # a dirty upper byte on the state word: the comparison is against zero
        {"tag": "the close with a dirty state word", "arg": 0, "realm": 1,
         "state": 0x10000, "pending": 0x555, "flags": 0, "tab1": 0xA1,
         "tab2": 0xA2, "tab3": 0xA3, "control": 0xA4, "busy": 0},
        # the flag word clear: both tab enables run
        {"tag": "the flags clear", "arg": 0, "realm": 1, "state": 0, "pending": 0,
         "flags": 0, "tab1": 0xA1, "tab2": 0xA2, "tab3": 0xA3, "control": 0xA4,
         "busy": 0},
        # bit 0x8 alone: the pair is not set, so both enables run
        {"tag": "bit 0x8 alone", "arg": 0, "realm": 1, "state": 0, "pending": 0,
         "flags": 0x8, "tab1": 0xA1, "tab2": 0xA2, "tab3": 0xA3, "control": 0xA4,
         "busy": 0},
        # bit 0x4 alone: the pair is not set either
        {"tag": "bit 0x4 alone", "arg": 0, "realm": 1, "state": 0, "pending": 0,
         "flags": 0x4, "tab1": 0xA1, "tab2": 0xA2, "tab3": 0xA3, "control": 0xA4,
         "busy": 0},
        # both bits: the pair is set and the two enables are skipped
        {"tag": "both flag bits", "arg": 0, "realm": 1, "state": 0, "pending": 0,
         "flags": 0xC, "tab1": 0xA1, "tab2": 0xA2, "tab3": 0xA3, "control": 0xA4,
         "busy": 0},
        # the flag word carries the two bits above bit 0x8: only the low nibble is read
        {"tag": "the flag word's upper bits", "arg": 0, "realm": 1, "state": 0,
         "pending": 0, "flags": 0xFF00, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 0},
        # the busy word set: the third enable takes 0
        {"tag": "the busy word set", "arg": 0, "realm": 1, "state": 0, "pending": 0,
         "flags": 0, "tab1": 0xA1, "tab2": 0xA2, "tab3": 0xA3, "control": 0xA4,
         "busy": 7},
        # the busy word clear: the third enable takes 1
        {"tag": "the busy word clear", "arg": 0, "realm": 1, "state": 0, "pending": 0,
         "flags": 0, "tab1": 0xA1, "tab2": 0xA2, "tab3": 0xA3, "control": 0xA4,
         "busy": 0},
        # the busy word with a dirty upper byte: the comparison is against zero
        {"tag": "the busy word dirty", "arg": 0, "realm": 1, "state": 0,
         "pending": 0, "flags": 0, "tab1": 0xA1, "tab2": 0xA2, "tab3": 0xA3,
         "control": 0xA4, "busy": 0x10000},
        # the control clear: the final hide holds
        {"tag": "the final hide with the control clear", "arg": 0, "realm": 1,
         "state": 0, "pending": 0, "flags": 0, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0, "busy": 0},
        # the whole zero-argument path at once
        {"tag": "the zero-argument path", "arg": 0, "realm": 0, "state": 0,
         "pending": 0x555, "flags": 0xC, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 7},
        # the flag bits set with the record word wrong: the pair is read out of the record
        {"tag": "the flag bits with the record word wrong", "arg": 0, "realm": 1,
         "state": 0, "pending": 0x555, "flags": 0xC, "tab1": 0xA1, "tab2": 0xA2,
         "tab3": 0xA3, "control": 0xA4, "busy": 7, "record_word": 0xC},
    ]


def random_spec(rng):
    """Random arguments, states and flag words around each comparison's edge."""
    return {
        "tag": "random",
        "arg": rng.choice([0, 0, 1, SENTINEL, rng.getrandbits(32)]),
        "realm": rng.randrange(2),
        "state": rng.choice([0, 0, 1, 3, 0x10000, rng.getrandbits(32)]),
        "pending": rng.choice([0, 0x555, rng.getrandbits(32)]),
        "flags": rng.choice([0, 4, 8, 0xC, 0xFF00, rng.getrandbits(16)]),
        "tab1": rng.choice([0, 0xA1, rng.getrandbits(32)]),
        "tab2": rng.choice([0, 0xA2, rng.getrandbits(32)]),
        "tab3": rng.choice([0, 0xA3, rng.getrandbits(32)]),
        "control": rng.choice([0, 0xA4, rng.getrandbits(32)]),
        "busy": rng.choice([0, 0, 7, 0x10000, rng.getrandbits(32)]),
    }


def planted(spec):
    """The globals as the case plants them, each as the exact dword the body reads.

    The state, pending and busy words are compared against zero, so a dirty upper
    byte would turn a planted zero into a nonzero word.
    """
    return ((CLIENT_RECORD, spec["record"]), (STATE, spec["state"]),
            (CHAT_PENDING, spec["pending"]), (TAB_ONE, spec["tab1"]),
            (TAB_TWO, spec["tab2"]), (TAB_THREE, spec["tab3"]),
            (CHAT_BUSY, spec["busy"]), (CHAT_CONTROL, spec["control"]))


def plant(machine, spec):
    for address, value in planted(spec):
        machine.w32(address, value & MASK)
    flags = spec["flags"] & 0xFFFF
    if mutation == "record_word_wrong":
        flags = (flags ^ 0xC) & 0xFFFF
    machine.mu.mem_write(spec["record"] + FLAG_WORD, flags.to_bytes(2, "little"))


def model(spec):
    """The calls the branches make, in order: the realm check, then the arm it picks."""
    calls = []
    if spec["arg"] & MASK:
        calls.append(("realm",))
        realm_down = not spec["realm"]
        if mutation == "argument_test_inverted":
            realm_down = bool(spec["realm"])
        elif mutation == "realm_test_inverted":
            realm_down = bool(spec["realm"])
        if realm_down:
            text = TEXT_REALM_DOWN
            if mutation == "realm_down_text_wrong":
                text = TEXT_REALM_UP
            calls.append(("text", text))
            if mutation != "realm_down_callback_dropped":
                calls.append(("message_box", text, CALLBACK_REALM_DOWN))
            if mutation == "realm_down_state_cleared":
                spec["state"] = 0
            return calls
        if mutation == "realm_up_state_kept":
            pass
        else:
            spec["state"] = 0
        text = TEXT_REALM_UP
        if mutation == "realm_up_text_wrong":
            text = TEXT_REALM_DOWN
        calls.append(("text", text))
        if mutation != "realm_up_reopen_dropped":
            callback = CALLBACK_REALM_UP
            if mutation == "realm_up_callback_wrong":
                callback = CALLBACK_REALM_DOWN
            calls.append(("reopen", text, callback))
        control = spec["control"] & MASK
        hide = bool(control)
        if mutation == "realm_up_hide_gated":
            hide = True
        if hide:
            value = 0
            if mutation == "realm_up_hide_value_wrong":
                value = 1
            calls.append(("hidden", control, value))
        return calls
    state = spec["state"] & MASK
    pending = spec["pending"] & MASK
    close = not state and bool(pending)
    if mutation == "close_gate_state_dropped":
        close = bool(pending)
    elif mutation == "close_gate_pending_dropped":
        close = not state
    elif mutation == "close_gate_pending_inverted":
        close = not state and not pending
    elif mutation == "close_gate_state_inverted":
        close = bool(state) and bool(pending)
    if close:
        calls.append(("close_all",))
    flags = spec["flags"] & 0xFFFF
    pair = bool(flags & 0x8) and bool(flags & 0x4)
    if mutation == "flag_bit_widened":
        pair = bool(flags & 0xC)
    elif mutation == "flag_bit_narrowed":
        pair = bool(flags & 0x8)
    elif mutation == "flag_pair_test_inverted":
        pair = not pair
    elif mutation == "flag_pair_order":
        pair = bool(flags & 0x4) and not bool(flags & 0x8)
    if not pair:
        first = spec["tab1"] & MASK
        second = spec["tab2"] & MASK
        if mutation != "first_enable_dropped":
            calls.append(("enable", first, 0 if mutation == "first_enable_value_wrong" else 1))
        if mutation != "second_enable_dropped":
            calls.append(("enable", second, 1))
    third = spec["tab3"] & MASK
    value = 1 if not (spec["busy"] & MASK) else 0
    if mutation == "third_enable_value_inverted":
        value = 0 if value else 1
    elif mutation == "third_enable_always_on":
        value = 1
    if mutation != "third_enable_dropped":
        calls.append(("enable", third, value))
    control = spec["control"] & MASK
    hide = bool(control)
    if mutation == "final_hide_gated":
        hide = True
    if hide:
        which = control
        if mutation == "final_hide_control_wrong":
            which = spec["tab1"] & MASK
        calls.append(("hidden", which, 0 if mutation == "final_hide_value_wrong" else 1))
    return calls


class Rig:
    """One emulator with the seven callees hooked and a client record per case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.spec = None
        self.seen_text = 0
        machine.hook(REALM, self.on_realm, 0)
        machine.hook(TEXT, self.on_text, 0)
        machine.hook(MESSAGE_BOX, self.on_message_box, 0)
        machine.hook(CHAT_REOPEN, self.on_reopen, 0)
        machine.hook(CHAT_CLOSE_ALL, self.on_close_all, 0)
        machine.hook(CONTROL_ENABLE, self.on_enable, 0)
        machine.hook(CONTROL_SET_HIDDEN, self.on_hidden, 0)

    def reset(self, spec):
        self.events = []
        self.spec = spec
        self.seen_text = 0

    def on_realm(self, machine):
        """The real callee answers nonzero while the realm connection is up."""
        self.events.append(("realm",))
        return self.spec["realm"] & MASK

    def on_text(self, machine):
        """The real callee hands back a string pointer; the id it resolved is the event."""
        self.seen_text = machine.mu.reg_read(UC_X86_REG_ECX) & MASK
        self.events.append(("text", self.seen_text))
        return TEXT_POINTER

    def on_message_box(self, machine):
        """The text argument is the pointer the getter returned, which stands for the id."""
        self.events.append(("message_box", self.seen_text,
                            machine.mu.reg_read(UC_X86_REG_EDX) & MASK))
        return 0

    def on_reopen(self, machine):
        self.events.append(("reopen", self.seen_text,
                            machine.mu.reg_read(UC_X86_REG_EDX) & MASK))
        return 1

    def on_close_all(self, machine):
        self.events.append(("close_all",))
        return 0

    def on_enable(self, machine):
        mu = machine.mu
        self.events.append(("enable", mu.reg_read(UC_X86_REG_ECX) & MASK,
                            mu.reg_read(UC_X86_REG_EDX) & MASK))
        return 0

    def on_hidden(self, machine):
        mu = machine.mu
        self.events.append(("hidden", mu.reg_read(UC_X86_REG_ECX) & MASK,
                            mu.reg_read(UC_X86_REG_EDX) & MASK))
        return 0


def check_one(machine, rig, spec):
    """Run one case and compare the call log, the planted words and the stack."""
    plant(machine, spec)
    rig.reset(spec)
    try:
        machine.call(FUNC, spec["arg"], limit=CALL_LIMIT)
    except Exception as err:  # noqa: BLE001 - any fault of the run is a difference
        raise CaseFailure(f"the run faulted at {machine.mu.reg_read(UC_X86_REG_EIP):#x} "
                          f"({err}); the model expected no fault") from None
    want = model(spec)
    diffs = []
    if rig.events != want:
        diffs.append(f"the calls were {rig.events}, the model wants {want}")
    mu = machine.mu
    for address, value in planted(spec):
        if address == CLIENT_RECORD:
            continue
        if machine.r32(address) != value & MASK:
            diffs.append(f"the word at {address:#x} left at {machine.r32(address):#x}, "
                         f"the model wants {value & MASK:#x}")
    if machine.r16(spec["record"] + FLAG_WORD) != spec["flags"] & 0xFFFF:
        diffs.append(f"the flag word left at {machine.r16(spec['record'] + FLAG_WORD):#x}, "
                     f"the model wants {spec['flags'] & 0xFFFF:#x}")
    # the body reads the flag word out of the record, so a wrong word steers the pair test
    if spec["arg"] & MASK and mutation == "record_word_wrong":
        flags = (spec["flags"] ^ 0xC) & 0xFFFF
        pair = bool(flags & 0x8) and bool(flags & 0x4)
        if not pair:
            diffs.append("the record word read as the wrong pair, so the tab enables should run")
    # the realm-up arm zeroes the state word, so the expected value is the model's own
    left = spec["state"] & MASK
    if spec["arg"] & MASK and spec["realm"] and mutation != "realm_up_state_kept":
        left = 0
    if machine.r32(STATE) != left:
        diffs.append(f"the state word left at {machine.r32(STATE):#x}, the model wants {left:#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        diffs.append(f"ESP left at {esp:#x}, the model wants "
                     f"{emu.STACK + emu.STACK_SIZE - 0x1000:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))
    return len(rig.events)


def check(machine, count):
    """Run the fixed specs and random padding up to count on one rig."""
    global mutation
    rig = Rig(machine)
    specs = []
    for spec in fixed_specs():
        spec = dict(spec)
        spec["record"] = machine.alloc(0x400)
        specs.append(spec)
    rng = random.Random(20261226)
    while len(specs) < count:
        spec = random_spec(rng)
        spec["record"] = machine.alloc(0x400)
        specs.append(spec)
    for spec in specs:
        check_one(machine, rig, spec)
    return len(specs)


def mutants(count):
    """Run the planted defects one at a time; each must be caught."""
    global mutation
    for name in MUTATIONS:
        mutation = name
        try:
            check(emu.Emu(str(GAME_EXE)), count)
        except CaseFailure as err:
            print(f"caught: {name} ({err})"[:190])
        else:
            raise SystemExit(f"NOT CAUGHT: {name}")
    mutation = None
    print("mutants ok")


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    count = max(args.count, len(fixed_specs()))
    global GAME_EXE
    GAME_EXE = exe
    print(f"ok: {check(emu.Emu(str(exe)), count)} cases for FUN_004413e0 {NAME}")
    if args.mutation_check:
        mutants(count)


if __name__ == "__main__":
    main()