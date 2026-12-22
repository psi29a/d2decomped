# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's inventory-mode-1 message FUN_0048a630 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python inv_mode_normal_msg.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 0048a630

    0048a630  PUSH EBP
    0048a631  MOV EBP,ESP
    0048a633  SUB ESP,0x28
    0048a636  MOV dword ptr [0x007bcbf0],0x1    ; the inventory mode word becomes 1
    0048a640  CALL 0x00463dd0                   ; `MOV EAX,[0x7a6a70]; RET`: that client player
    0048a645  MOV EAX,dword ptr [EAX + 0x60]    ; its item word ...
    0048a648  PUSH EAX
    0048a649  CALL 0x0063c1e0                   ; ... through the magic-checked getter (RET 0x4)
    0048a64e  MOV ECX,EAX
    0048a650  CALL 0x00468070                   ; four words of its own, then a bare RET
    0048a655  LEA ECX,[EBP + -0x28]             ; a packet on this function's frame ...
    0048a658  MOV byte ptr [EBP + -0x28],0x5a   ; the C->S message id ...
    0048a65c  MOV byte ptr [EBP + -0x26],0x1    ; ... a mode of 1 two bytes up ...
    0048a660  MOV dword ptr [EBP + -0x25],0x0   ; ... and a zero word over its third byte and beyond
    0048a667  MOV byte ptr [EBP + -0x27],0xe
    0048a66b  CALL 0x0049eb10                   ; ECX that packet; no word, a bare RET
    0048a670  MOV ESP,EBP
    0048a672  POP EBP
    0048a673  RET

(`Disasm 0048A630..0048A680`, read on 2026-12-21; the next function starts at 0x48a680. The three
first callees run for real here: `FUN_00463dd0` is two instructions off 0x7a6a70, `FUN_0063c1e0`
answers `[item+0x20]` when its word's first dword reads 0x1020304 and 0 otherwise with its `RET 0x4`,
and `FUN_00468070` writes 0x7a6abc, 0x7a6adc, 0x7a6ae0 and 0x7a6af0 before its bare `RET`. Only
`FUN_0049eb10` is hooked: it fills 0x99 dwords of its own frame and reads on from ECX+8; its size in
game-functions.tsv says 2154 bytes and every `RET` inside that range is bare, so it takes no word.
`XrefsTo 0048a630` lists two callers, `FUN_004b2650` at 0x4b28d3 and `FUN_004b4380` at 0x4b4577.)

The claim is the mode word, that chain of lookups into the packet's four words and what
`FUN_00468070` writes with the getter's answer. The page at 0 is mapped so a null client player reads
as zeros instead of faulting. Observables: the window around the mode word, the window holding the
player's word beside those four writes, the packet's own four words, the frame words below them that
the calls left, the stack above the entry `ESP`, seven registers and `ESP`. Fixed cases walk a live
client player with its item, one whose item word is null, one whose item fails the magic test and one
with no client player at all. `--mutation-check` plants one defect at a time in the model:
`mode_word_not_written`, `mode_word_other_value`, `item_word_one_offset_up`,
`item_word_one_offset_down`, `null_player_stops_the_chain`, `magic_test_skipped`,
`getter_answer_is_the_item_pointer`, `globals_not_written`, `state_word_five_wrong`,
`zeroed_word_left_alone`, `flag_word_inverted`, `first_byte_wrong`, `second_byte_wrong`,
`third_byte_wrong`, `fourth_word_not_zeroed`, `packet_pointer_is_the_frame_base`,
`packet_call_skipped`, `callee_frame_word_missing`, `ebp_not_restored` and `esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const, UC_PROT_ALL
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x48A630                          # no argument at all; a bare RET
PLAYER_WORD = 0x7A6A70                   # what FUN_00463dd0 answers
ITEM_OFF = 0x60                          # the player's item word
STATE_WORD = 0x7A6ABC                    # the four words FUN_00468070 writes with that answer
FIVE_WORD = 0x7A6ADC
ZEROED_WORD = 0x7A6AE0
FLAG_WORD = 0x7A6AF0
PACKET_CALL = 0x49EB10                   # ECX a packet, no word
MODE_WORD = 0x7BCBF0                     # the inventory mode
MAGIC = 0x1020304                        # the getter's first dword test
ITEM_VALUE_OFF = 0x20                    # and what it answers from a block that passes it
PACKET_ID = 0x5A                         # the C->S message id
PACKET_MODE_BYTE = 0xE                   # that packet's mode byte, two bytes up
PACKET_MODE = 1
PLAYER = emu.HEAP + 0x50000              # the client player these cases plant
ITEM = emu.HEAP + 0x60000                # and its item
BLOCK_SIZE = 0xA0
MODE_WINDOW = 0x7BCB80                   # a window either side of the mode word ...
MODE_WINDOW_SIZE = 0xC0
GLOBAL_WINDOW = 0x7A6A40                 # ... and one around the player's word beside those four
GLOBAL_WINDOW_SIZE = 0xD0
PACKET_OFF = 0x2C                        # EBP - 0x28, and EBP is the entry ESP less its PUSH
PACKET_SIZE = 0x28
STACK_DEPTH = 0x40                       # deep enough for every word this function pushes below it
CALLEE_EBP_OFF = 0x38                   # what that getter leaves of its own frame below the entry
GETTER_RETURN_OFF = 0x34                # ESP: its caller's EBP, then its return address ...
ARG_SLOT_OFF = 0x30                     # ... and where this function's last call pushes over them
PACKET_ANSWER = 0x1E7A110C               # what the hooked packet call hands back
GETTER_RETURNS_TO = 0x48A64E             # the two return addresses those frame words end up holding
PACKET_RETURNS_TO = 0x48A670
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the harness's return word; this function takes none
ESP_AFTER_RET = SP_INIT                  # a bare RET puts it back where it was
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read as the game reads it."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def incoming_of(case):
    """The registers a caller leaves behind; this function saves EBP only."""
    low = case["seed"] & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x43000000 + low,
            "edx": 0x55000000 + low, "esi": 0x67000000 + low, "edi": 0x79000000 + low,
            "ebp": 0x7FFE0000 + low}


def player_bytes(case):
    """The planted client player: pattern everywhere but its item word."""
    body = bytearray(pattern(BLOCK_SIZE, mask(case["seed"] + PLAYER)))
    if case["player"]:
        body[ITEM_OFF: ITEM_OFF + 4] = dword(ITEM if case["item"] else 0)
    return bytes(body)


def item_bytes(case):
    """The planted item: pattern everywhere but the magic test's dword and the word behind it."""
    body = bytearray(pattern(BLOCK_SIZE, mask(case["seed"] + ITEM)))
    body[0:4] = dword(MAGIC if case["magic"] else 0x1020305)
    body[ITEM_VALUE_OFF: ITEM_VALUE_OFF + 4] = dword(case["value"])
    return bytes(body)


def item_word_of(case, mutation=None):
    """The word that getter is called with: the player's own item field."""
    if not case["player"]:
        return 0
    shift = {"item_word_one_offset_up": 4, "item_word_one_offset_down": -4}.get(mutation, 0)
    offset = ITEM_OFF + shift
    body = player_bytes(case)
    assert len(body[offset: offset + 4]) == 4
    return int.from_bytes(body[offset: offset + 4], "little")


def getter_answer_of(case, mutation=None):
    """What that getter answers: the item's word behind its magic, and nothing without one."""
    if mutation == "null_player_stops_the_chain" and not case["player"]:
        return case["value"]                              # a model that reads no null player at all
    seen = item_word_of(case, mutation)
    if not seen:
        return 0
    block = item_bytes(case)
    first = int.from_bytes(block[0:4], "little")
    value = int.from_bytes(block[ITEM_VALUE_OFF: ITEM_VALUE_OFF + 4], "little")
    if mutation == "getter_answer_is_the_item_pointer":
        return seen
    return value if (first == MAGIC or mutation == "magic_test_skipped") else 0


def mode_image(case, mutation=None):
    """The window around the inventory mode word after this function's store."""
    image = bytearray(pattern(MODE_WINDOW_SIZE, mask(case["seed"] + MODE_WINDOW)))
    if mutation != "mode_word_not_written":
        value = 2 if mutation == "mode_word_other_value" else PACKET_MODE
        slot = MODE_WORD - MODE_WINDOW
        image[slot: slot + 4] = dword(value)
    return bytes(image)


def global_image(case, mutation=None):
    """The window holding the player's word beside `FUN_00468070`'s four writes."""
    image = bytearray(pattern(GLOBAL_WINDOW_SIZE, mask(case["seed"] + GLOBAL_WINDOW)))

    def put(address, value):
        offset = address - GLOBAL_WINDOW
        image[offset: offset + 4] = dword(value)

    if case["player"]:
        put(PLAYER_WORD, mask(PLAYER))                     # the word that getter reads
    else:
        put(PLAYER_WORD, 0)
    answer = getter_answer_of(case, mutation)
    if mutation == "globals_not_written":                  # that call runs whatever the chain gives
        return bytes(image)
    put(STATE_WORD, answer)                                # ... and then its four writes
    put(FIVE_WORD, 4 if mutation == "state_word_five_wrong" else 5)
    if mutation != "zeroed_word_left_alone":
        put(ZEROED_WORD, 0)
    flag = (1 if answer else 4) if mutation == "flag_word_inverted" else (4 if answer else 1)
    put(FLAG_WORD, flag)
    return bytes(image)


def packet_pointer_of(case, mutation=None):
    """Where the packet is: this function's own frame word block, unless a defect says otherwise."""
    if mutation == "packet_pointer_is_the_frame_base":
        return ENTRY_ESP - 4                               # its saved EBP slot rather than the SUB
    return mask(ENTRY_ESP - PACKET_OFF)


def stack_pattern(seed):
    """The bytes planted either side of the entry `ESP`, which the frame lives inside."""
    return pattern(STACK_DEPTH, mask(seed))


def packet_image(case, mutation=None):
    """The packet's own four words: the message id, its mode byte and zero word."""
    image = bytearray(stack_pattern(case["seed"])[STACK_DEPTH - PACKET_OFF:
                                                  STACK_DEPTH - PACKET_OFF + PACKET_SIZE])
    if mutation == "packet_call_skipped":                 # nothing built at all
        return bytes(image)
    first = {"first_byte_wrong": PACKET_ID + 1, "third_byte_wrong": PACKET_MODE}.get(mutation,
                                                                                     PACKET_ID)
    second = 0xF if mutation == "second_byte_wrong" else PACKET_MODE_BYTE
    image[0] = first                                     # the id, its mode byte and then ...
    image[1] = second
    image[2] = PACKET_MODE
    if mutation != "fourth_word_not_zeroed":
        image[3:7] = b"\x00\x00\x00\x00"                # ... that zero word over the third byte on
    return bytes(image)


def below_window(case, mutation=None):
    """The frame words below the packet: that getter's own frame and the two calls' return addresses,
    the last one over them."""
    stack = bytearray(stack_pattern(case["seed"])[:STACK_DEPTH - PACKET_OFF])
    if mutation != "packet_call_skipped":
        for offset, value in ((CALLEE_EBP_OFF, ENTRY_ESP - 4),      # its caller's EBP, which this
                              (GETTER_RETURN_OFF, GETTER_RETURNS_TO),   # function had already set ...
                              (ARG_SLOT_OFF, PACKET_RETURNS_TO)):       # ... then the last call's own
            if mutation == "callee_frame_word_missing" and offset == CALLEE_EBP_OFF:
                continue                                        # a model that omits that word
            slot = STACK_DEPTH - offset
            stack[slot: slot + 4] = dword(value)
    return bytes(stack)


def above_window(case):
    """The stack above the entry `ESP`: the harness's return word, this function taking none."""
    above = bytearray(stack_pattern(case["seed"]))
    above[0:4] = emu.RET_MAGIC.to_bytes(4, "little")
    return bytes(above)


def registers_of(case, mutation=None):
    """The registers it leaves: EBP out of its own frame and ECX the packet's address."""
    incoming = incoming_of(case)
    outgoing = dict(incoming)
    outgoing["eax"] = PACKET_ANSWER                       # what the hooked call handed back
    outgoing["ecx"] = (packet_pointer_of(case, mutation) if mutation != "packet_call_skipped"
                       else incoming["ecx"])
    if mutation == "ebp_not_restored":
        outgoing["ebp"] = ENTRY_ESP - 4
    return {name: outgoing[name] for name in REGISTERS}


def model(case, mutation=None):
    """The observables for that case."""
    events = () if mutation == "packet_call_skipped" else (("packet", (packet_pointer_of(case,
                                                                                     mutation),)),)
    return {"mode": mode_image(case, mutation), "globals": global_image(case, mutation),
            "packet": packet_image(case, mutation), "below": below_window(case, mutation),
            "above": above_window(case), "events": events, "registers": registers_of(case, mutation),
            "esp": mask(ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0))}


MUTATIONS = ("mode_word_not_written", "mode_word_other_value", "item_word_one_offset_up",
             "item_word_one_offset_down", "null_player_stops_the_chain", "magic_test_skipped",
             "getter_answer_is_the_item_pointer", "globals_not_written", "state_word_five_wrong",
             "zeroed_word_left_alone", "flag_word_inverted", "first_byte_wrong", "second_byte_wrong",
             "third_byte_wrong", "fourth_word_not_zeroed", "packet_pointer_is_the_frame_base",
             "packet_call_skipped", "callee_frame_word_missing", "ebp_not_restored",
             "esp_off_by_four")


class Rig:
    """One emulator; the packet call hooked and every block replanted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        machine.mu.mem_map(0, 0x1000, UC_PROT_ALL)         # a null player's words read as zeros
        machine.hook(PACKET_CALL, lambda current: self.on_packet(current), 0)

    def on_packet(self, machine):
        """The packet it was handed."""
        mu = machine.mu
        self.events += (("packet", (mask(mu.reg_read(x86_const.UC_X86_REG_ECX)),)),)
        return PACKET_ANSWER

    def plant(self, case):
        """Plant the two blocks, both windows and both stack windows for that case."""
        mu = self.machine.mu
        seed = mask(case["seed"])
        mu.mem_write(MODE_WINDOW, pattern(MODE_WINDOW_SIZE, mask(seed + MODE_WINDOW)))
        mu.mem_write(GLOBAL_WINDOW, pattern(GLOBAL_WINDOW_SIZE, mask(seed + GLOBAL_WINDOW)))
        self.machine.w32(PLAYER_WORD, case["player"])      # inside that window: the word FUN_00463dd0
        mu.mem_write(PLAYER, player_bytes(case))           # answers with, and that block's own words
        mu.mem_write(ITEM, item_bytes(case))
        mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_DEPTH, seed))

    def run(self, case):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.plant(case)
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, regs={name: mask(incoming[name]) for name in REGISTERS})
        return {"mode": bytes(mu.mem_read(MODE_WINDOW, MODE_WINDOW_SIZE)),
                "globals": bytes(mu.mem_read(GLOBAL_WINDOW, GLOBAL_WINDOW_SIZE)),
                "packet": bytes(mu.mem_read(ENTRY_ESP - PACKET_OFF, PACKET_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH - PACKET_OFF)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_DEPTH)),
                "events": self.events,
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "events":
        return f"got={found!r} want={want!r}"
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "the registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
            if position >= 0 else f"length got={len(found)} want={len(want)}")


def case_of(seed, player=True, item=True, magic=True, value=0x1234):
    """A client player with an item behind it, or whatever of that is missing."""
    return {"seed": seed, "player": PLAYER if player else 0, "item": item, "magic": magic,
            "value": mask(value)}


def fixed_cases():
    """A live player and its item, its item word null, an item that fails the magic test and no
    player at all."""
    return (case_of(1), case_of(2, item=False), case_of(3, magic=False), case_of(4, player=False))


def random_case(rng):
    """Any of those four missing, and any word behind a passing magic."""
    return case_of(rng.getrandbits(24), player=rng.random() > 0.12, item=rng.random() > 0.12,
                   magic=rng.random() > 0.15, value=rng.choice((0, 1, 0x1234, rng.getrandbits(32))))


def describe_case(case):
    """One line naming the case's own inputs."""
    return (f"player={'yes' if case['player'] else 'null'} item={case['item']} "
            f"magic={case['magic']} value={signed(case['value']):#x}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("mode", "globals", "packet", "below", "above", "events", "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {describe_case(case)} {key}: "
                        f"{describe(key, got[key], want[key])}")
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} inv_mode_normal_msg "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()