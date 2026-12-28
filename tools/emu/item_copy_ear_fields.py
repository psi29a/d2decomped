# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00567070 (item_copy_ear_fields) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python item_copy_ear_fields.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00567070

FUN_00567070 is a stdcall with one stack argument (a flag toggle) and RET 4; the
destination item record comes in ESI and the source record in EDI. The prologue's
PUSH ESI doubles as the argument to item_unit_type (FUN_0062b400), whose RET 4
consumes it, while the ESI register keeps the destination.

item_unit_type answers 0 when the record's word at +0 is not 4, and otherwise the
ItemTypes index from item_class_type (FUN_00628700, hooked here: it reads the
loaded Items table and asserts id 0x68d for an unknown class) applied to [ESI+4].

When the index is 7 the source name and level are copied to the destination and
the 0x8000 flag goes on or off with the stack argument (FUN_00628340, FUN_00628370,
FUN_006283a0, FUN_006283d0, FUN_006280d0; the name at item data +0x4a, the level
byte at +0x48, the flags at +0x18). With any other index the name is copied only
when the destination carries the ear flag 0x1000000 (FUN_006280a0). A destination
whose +0x14 is 0 skips the writes; a null ESI would end the run in the assert id
0x67d and is not exercised.

The oracle builds the two records, programs the class-type answer, calls the
function and compares the destination data block byte for byte, plus the hooked
item_class_type log. The return value is whatever the last callee left and the
caller ignores it, so it is not checked.

`--out ../../tests/trade_ear_cases.inc` writes what a traded item carries over: an ear's name, level and
hardcore flag, a personalized item's name, and neither for a plain one. tests/test_player_trade.cpp trades the
same items through d2d's rules. The function reads the giver for that flag, never the offered ear (the random cases
set the ear's own both ways); the fixture's ears carry their giver's, the only kind a game has: an ear is made with
its victim's flag (FUN_00558d90, 0x5590d1), and all in a game are hardcore or none is.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x567070               # item_copy_ear_fields itself
CLASS_TYPE = 0x628700         # item_class_type: hooked, logs [ESI+4], answers the programmed index
TYPE_WORD = 4                 # the record word an item unit carries
INDEX_GATE = 7                # the ItemTypes index that takes the full-copy path
EAR_FLAG = 0x1000000          # the ear flag in item data +0x18
TOGGLE_FLAG = 0x8000          # the flag the stack argument puts on or off
REC_BLOCK = 0x20
DATA_BLOCK = 0x80
LIMIT = 2000


class Rig:
    """One case: the class-type hook and its log."""

    def __init__(self, machine, answer):
        self.log = []
        self.answer = answer
        machine.hook(CLASS_TYPE, self.on_class_type, 1)

    def on_class_type(self, e):
        sp = e.mu.reg_read(UC_X86_REG_ESP)
        self.log.append(e.r32(sp + 4))
        return self.answer


def build_item(machine, name, cls, flags, word=TYPE_WORD, with_data=True, class_id=0):
    """One item record with its data block; returns (record, data address)."""
    record = machine.alloc(REC_BLOCK)
    machine.mu.mem_write(record, bytes(REC_BLOCK))
    machine.w32(record + 0x0, word)
    machine.w32(record + 0x4, class_id)
    data = 0
    if with_data:
        data = machine.alloc(DATA_BLOCK)
        machine.mu.mem_write(data, bytes(DATA_BLOCK))
        machine.w32(data + 0x18, flags)
        machine.mu.mem_write(data + 0x48, bytes([cls]))
        machine.mu.mem_write(data + 0x4a, name + b"\x00")
        machine.w32(record + 0x14, data)
    return record, data


def build_case(machine, case):
    """Lay out the destination and source records."""
    case["dest"], case["dest_data"] = build_item(
        machine, case["dest_name"], case["dest_class"], case["dest_flags"],
        word=case["word"], with_data=not case["no_data"], class_id=case["class_id"])
    case["src"], _ = build_item(machine, case["src_name"], case["src_class"], case.get("src_flags", 0))


def toggle(flags, arg):
    if arg:
        return flags | TOGGLE_FLAG
    return flags & ~TOGGLE_FLAG & 0xFFFFFFFF


def place(block, flags, cls, name):
    block[0x18:0x1C] = struct.pack("<I", flags)
    block[0x48] = cls
    block[0x4a:0x4a + len(name) + 1] = name + b"\x00"


def predict(case):
    """The expected (class-type log, destination data block), from inputs only."""
    word_ok = case["word"] == TYPE_WORD
    log = [case["class_id"]] if word_ok else []
    index = case["answer"] if word_ok else 0
    block = bytearray(DATA_BLOCK)
    place(block, case["dest_flags"], case["dest_class"], case["dest_name"])
    if word_ok and not case["no_data"]:
        if index == INDEX_GATE:
            place(block, toggle(case["dest_flags"], case["arg"]), case["src_class"], case["src_name"])
        elif case["dest_flags"] & EAR_FLAG:
            block[0x4a:0x4a + len(case["src_name"]) + 1] = case["src_name"] + b"\x00"
    return log, None if case["no_data"] else bytes(block)


def mutated_predict(name, case):
    """What a bent model would produce; each bend must diverge somewhere."""
    word_ok = case["word"] == TYPE_WORD
    if name == "class_type_called_when_word_ne4":
        word_ok = True
    log = [case["class_id"]] if word_ok else []
    index = case["answer"] if word_ok else 0
    block = bytearray(DATA_BLOCK)
    place(block, case["dest_flags"], case["dest_class"], case["dest_name"])
    if case["no_data"]:
        return log, None
    if name == "type_gate_always_path_a":
        index = INDEX_GATE
    if index == INDEX_GATE:
        flags = case["dest_flags"]
        if name == "toggle_flag_inverted":
            flags = toggle(flags, 0 if case["arg"] else 1)
        else:
            flags = toggle(flags, case["arg"])
        cls = case["dest_class"] if name == "class_not_copied" else case["src_class"]
        src = case["dest_name"] if name == "name_not_copied" else case["src_name"]
        place(block, flags, cls, src)
    elif (case["dest_flags"] & EAR_FLAG) or name == "ear_flag_ignored":
        if name != "name_not_copied":
            block[0x4a:0x4a + len(case["src_name"]) + 1] = case["src_name"] + b"\x00"
    return log, bytes(block)


MUTATIONS = {
    "name_not_copied": "the name copy does not happen",
    "class_not_copied": "the full-copy path leaves the destination class alone",
    "toggle_flag_inverted": "a nonzero stack argument clears the 0x8000 flag and zero sets it",
    "ear_flag_ignored": "the name is copied without the ear flag test",
    "type_gate_always_path_a": "the type index gate takes the full-copy path whatever the answer",
    "class_type_called_when_word_ne4": "item_class_type is consulted for a record whose type word is not 4",
}


def make_case(rng):
    names = [b"A", b"EAR", b"OLDNAME", b"Q1", b"ZZZZZZZZ"]
    return {
        "word": rng.choice([4, 4, 4, 2, 5]),
        "no_data": rng.choice([False, False, True]),
        "answer": rng.choice([7, 7, 3, 0, 0x20]),
        "arg": rng.choice([0, 1, 0xdeadbeef]),
        "class_id": rng.randrange(1 << 32),
        "dest_name": rng.choice(names),
        "dest_class": rng.choice([0, 1, 3, 7, 0xff]),
        "dest_flags": rng.choice([0, EAR_FLAG, 0x8000, EAR_FLAG | 0x8000, rng.randrange(1 << 32)]),
        "src_name": rng.choice(names),
        "src_class": rng.choice([0, 1, 2, 5, 0xff]),
        "src_flags": rng.choice([0, TOGGLE_FLAG]),
    }


FIXED_CASES = [
    # full-copy path: name, class and the flag toggle land
    {"word": 4, "no_data": False, "answer": 7, "arg": 1, "class_id": 0x1234,
     "dest_name": b"OLD", "dest_class": 0, "dest_flags": 0,
     "src_name": b"EAR1", "src_class": 5},
    # another index, ear flag set: name only
    {"word": 4, "no_data": False, "answer": 3, "arg": 0, "class_id": 0x2222,
     "dest_name": b"OLD", "dest_class": 9, "dest_flags": EAR_FLAG | 0x8000,
     "src_name": b"NEW", "src_class": 2},
    # another index, no ear flag: nothing changes
    {"word": 4, "no_data": False, "answer": 3, "arg": 1, "class_id": 0x3333,
     "dest_name": b"KEEP", "dest_class": 7, "dest_flags": 0,
     "src_name": b"COPY", "src_class": 1},
    # a record whose word is not 4: item_class_type is not consulted
    {"word": 2, "no_data": True, "answer": 7, "arg": 1, "class_id": 0x4444,
     "dest_name": b"OLD", "dest_class": 0, "dest_flags": 0,
     "src_name": b"EAR1", "src_class": 5},
    # a destination without data: the full-copy path skips the writes
    {"word": 4, "no_data": True, "answer": 7, "arg": 0, "class_id": 0x5555,
     "dest_name": b"OLD", "dest_class": 0, "dest_flags": 0,
     "src_name": b"EAR1", "src_class": 5},
    # the toggle clears an already-set 0x8000 flag
    {"word": 4, "no_data": False, "answer": 7, "arg": 0, "class_id": 0x6666,
     "dest_name": b"X", "dest_class": 3, "dest_flags": 0x8000,
     "src_name": b"Y", "src_class": 3},
]


def check_case(machine, case):
    build_case(machine, case)
    want_log, want_block = predict(case)
    rig = Rig(machine, case["answer"])
    machine.call(FUNC, case["arg"], regs={"esi": case["dest"], "edi": case["src"]}, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got_log = list(rig.log)
    if got_log != want_log:
        raise SystemExit(f"case {case}: class-type log {got_log}, the model says {want_log}")
    if want_block is not None:
        got_block = bytes(machine.mu.mem_read(case["dest_data"], DATA_BLOCK))
        if got_block != want_block:
            at = next(i for i in range(DATA_BLOCK) if got_block[i] != want_block[i])
            raise SystemExit(f"case {case}: destination data differs at +0x{at:x}: "
                             f"{got_block[at]:#04x}, the model says {want_block[at]:#04x}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    bent_log, bent_block = mutated_predict(name, case)
    rig = Rig(machine, case["answer"])
    machine.call(FUNC, case["arg"], regs={"esi": case["dest"], "edi": case["src"]}, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    got_log = list(rig.log)
    if got_log != bent_log:
        return f"the real run logged {got_log}, the bent model says {bent_log}"
    if bent_block is not None:
        got_block = bytes(machine.mu.mem_read(case["dest_data"], DATA_BLOCK))
        if got_block != bent_block:
            at = next(i for i in range(DATA_BLOCK) if got_block[i] != bent_block[i])
            return (f"the real data differs at +0x{at:x} ({got_block[at]:#04x}), "
                    f"the bent model says {bent_block[at]:#04x}")
    return None


def traded_cases():
    """(kind, name, level, hardcore): an ear (type 7), a personalized item (the 0x1000000 flag) and a plain one."""
    for hardcore in (0, 1):
        for name, level in ((b"Holder", 1), (b"A", 99), (b"FifteenLettersX", 42)):
            yield "ear", name, level, hardcore
            yield "personal", name, 0, hardcore
        yield "plain", b"", 0, hardcore


def write_fixture(machine, path):
    """Run the copy into a fresh item, as FUN_005670e0 does, and write what arrived."""
    lines = ["// SPDX-License-Identifier: GPL-3.0-or-later",
             "// Generated by tools/emu/item_copy_ear_fields.py from stock game.exe 1.14d:",
             "// kind, the item's name, level and own 0x8000 flag, hardcore giver; then the name, level and 0x8000 flag that arrive."]
    for kind, name, level, hardcore in traded_cases():
        case = {"word": TYPE_WORD, "no_data": False, "answer": INDEX_GATE if kind == "ear" else 0x20,
                "arg": 4 * hardcore, "class_id": 1, "dest_name": b"", "dest_class": 0,
                "dest_flags": EAR_FLAG if kind == "personal" else 0, "src_name": name, "src_class": level,
                "src_flags": TOGGLE_FLAG if kind == "ear" and hardcore else 0}
        check_case(machine, case)
        block = bytes(machine.mu.mem_read(case["dest_data"], DATA_BLOCK))
        got = block[0x4a:].split(b"\x00")[0].decode()
        flag = int(struct.unpack_from("<I", block, 0x18)[0] & TOGGLE_FLAG != 0)
        lines.append(f'{{ "{kind}", "{name.decode()}", {level}, {int(case["src_flags"] != 0)}, {hardcore}, "{got}", {block[0x48]}, {flag} }},')
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--out", type=Path, help="write the C++ fixture")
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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} item_copy_ear_fields")

    if args.out:
        write_fixture(machine, args.out)

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()