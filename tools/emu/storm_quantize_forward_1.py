#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041e360 (storm_quantize_forward_1) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python storm_quantize_forward_1.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0041e360

FUN_0041e360 is the 0x40-mask entry of the SOURCE/SCOMP.CPP compressor
dispatcher's {mask, function} table at 0x6cfe9c (source-scomp-compress-dispatch.md),
the first of two quantize-word-stream forwarders; its sibling FUN_0041e3c0 has
the same shape with the count word set to 2. It takes ECX = destination, EDX = a
capacity cell read and written back in place, and four stack words (source word
pointer, bound item p3, an out pointer, a method-bit selector) and answers nothing:
the result lands through the EDX cell. Its body first reloads the out-pointer word
into EAX, saves ECX/EDX aside, then calls FUN_0041da30 (storm_bits_widths) with
EDX = the selector word, ECX = the address of the out-pointer stack slot and
EAX = that slot's current value: widths stores one width byte into the low byte of
the slot and a second width dword through the pointer the slot held. The function
then reloads the slot word — its low byte is now the first width, its upper bytes
still belong to the old pointer — and calls FUN_0041da60 (quantize_word_stream)
with EAX = the saved destination, five stack words (capacity read from *EDX, the
source word, p3, the count 1, that reloaded slot word as the shift byte), and stores
the return value back into *EDX before popping its saved registers and RET 0x10.

The oracle hooks both callees: the widths hook records the selector and both output
operands and performs the two writes itself from a scripted pair; the quantize hook
records the five stack words plus EAX and returns a scripted value. Fixed cases and
random cases each predict the width pair, the reloaded shift word (old pointer's
upper bytes with the new low byte), the capacity seen at the call — which for the
aliased fixed case is the width dword, because widths wrote through that same cell
before the read — and the final cell contents. Each planted defect diverges on one
of them; ESP must return to where the call began, the destination buffer stays as
it was, EAX leaves carrying the result and the saved ESI/EDI come back. Checks
game.exe only: d2d has no counterpart (quantize-word-stream.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_EIP
from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41E360
WIDTHS = 0x41DA30                         # storm_bits_widths, no stack arguments
QUANTIZE = 0x41DA60                       # quantize_word_stream, five stack words
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
W_REGION = 512                            # the out pointer's target region; wide enough that
                                          # stepping by 4 from a 16-aligned base reaches any low byte
DEST_SIZE = 0x100
ESI_IN, EDI_IN = 0x1A2B3C4D, 0x5E6F7C8D   # sentinels the wrapper must give back
M32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def widths_pair(level):
    """The real selector rule: 3 -> (6, 8); 1 or 2 -> (4, 6); anything else (0 included) -> (5, 7)."""
    return (6, 8) if level == 3 else (4, 6) if level in (1, 2) else (5, 7)


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class World:
    """One machine plus what the two hooks saw; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.width_calls = []             # (selector, ecx out address, eax out pointer)
        self.quant_calls = []             # (capacity, source, p3, n, shift word, dest EAX)
        self.next_widths = None           # the scripted (byte, dword) pair for this run
        self.next_answer = None           # the scripted quantize return value
        machine.hook(WIDTHS, self._widths, 0)
        machine.hook(QUANTIZE, self._quantize, 5)

    def _widths(self, e):
        selector = e.mu.reg_read(UC_X86_REG_EDX)
        out_byte_addr = e.mu.reg_read(UC_X86_REG_ECX)
        out_dword_ptr = e.mu.reg_read(UC_X86_REG_EAX)
        self.width_calls.append((selector, out_byte_addr, out_dword_ptr))
        byte, dword = self.next_widths
        e.mu.mem_write(out_byte_addr, bytes([byte]))   # the slot's low byte
        e.w32(out_dword_ptr, dword)                    # through the pointer the slot held
        return 0

    def _quantize(self, e):
        args = [e.arg(i) for i in range(5)]
        self.quant_calls.append(tuple(args) + (e.mu.reg_read(UC_X86_REG_EAX),))
        return self.next_answer            # the stub pops the five stack words


def pick_x(wbase, selector, want_eq):
    """An address inside the out-pointer region whose low byte is the first width.

    The region comes back 16-aligned; stepping by one byte reaches any low byte
    value (the width bytes include odd ones); `want_eq` picks the one equal to the
    width byte (the case where the stale slot word would look the same), otherwise
    one that differs. X stays a plain address: widths' writes go through it with
    mem_write, which does not care about alignment.
    """
    byte = widths_pair(selector)[0]
    for step in range(0, W_REGION - 4):
        addr = wbase + step
        if ((addr & 0xFF) == byte) == want_eq:
            return addr
    raise CaseFailure(f"no X offset found for selector {selector:#x}")


def predict(case, mutation=None):
    """What the call must leave behind, from the case alone."""
    selector = case["selector"]
    byte, dword = widths_pair(selector)
    if mutation == "widths_level_three_uses_two":
        byte, dword = (4, 6) if selector == 3 else (byte, dword)
    if mutation in ("shift_stale_word", "widths_byte_out_dropped"):
        shift_word = case["x"] & M32                      # the stale pointer, left as it was
    else:
        shift_word = (case["x"] & ~0xFF) | byte           # old pointer's upper bytes, new low byte
    if mutation == "count_two":
        n = 2
    else:
        n = 1
    if mutation == "capacity_from_pointer":
        cap_at_call = case["_cell"] & M32              # the pointer itself, no dereference
    elif case["alias"]:
        # widths wrote the second width through this same cell before the read
        cap_at_call = case["_cap0"] if mutation == "capacity_read_before_widths" else dword
    else:
        cap_at_call = case["_cap0"]
    if case["alias"]:
        w_after, cell_final = (case["answer"]
                               if mutation != "result_not_stored" else case["_cap0"]), None
    else:
        w_after = case["w0"] if mutation == "dword_out_ignored" else dword
        cell_final = case["answer"] if mutation != "result_not_stored" else case["_cap0"]
    want_selector = (case["p3"] & M32) if mutation == "selector_from_p3_word" else selector
    return {
        "widths": (want_selector, case["x"] & M32),       # selector, dword-out pointer
        "quantize": (cap_at_call, case["src"], case["p3"] & M32, n, shift_word, case["dest"]),
        "w_after": w_after,
        "cell_final": cell_final,
    }


def observe(world, case):
    """The facts the model is scored against."""
    machine = world.machine
    return {
        "width_calls": [tuple(c) for c in world.width_calls],
        "quant_calls": [tuple(c) for c in world.quant_calls],
        "w_after": machine.r32(case["x"]),
        "cell_after": machine.r32(case["_cell"]),
        "dest": bytes(machine.mu.mem_read(case["dest"], DEST_SIZE)),
        "eax": machine.mu.reg_read(UC_X86_REG_EAX),
        "esi": machine.mu.reg_read(UC_X86_REG_ESI),
        "edi": machine.mu.reg_read(UC_X86_REG_EDI),
        "eip_at_ret": machine.mu.reg_read(UC_X86_REG_EIP),
        "esp": machine.mu.reg_read(UC_X86_REG_ESP),
    }


def check_case(world, case, mutation=None):
    want = predict(case, mutation)
    got = observe(world, case)
    diffs = []
    if len(got["width_calls"]) != 1:
        diffs.append(f"widths calls: {len(got['width_calls'])}, model says 1")
    else:
        call = got["width_calls"][0]
        if call[0] != want["widths"][0]:
            diffs.append(f"widths selector: got {call[0]:#x}, model says {want['widths'][0]:#x}")
        if not (emu.STACK <= call[1] < emu.STACK + emu.STACK_SIZE):
            diffs.append("widths byte-out address is off the emulated stack")
        if call[2] != want["widths"][1]:
            diffs.append(f"widths dword-out pointer {call[2]:#x} != slot value {want['widths'][1]:#x}")
    if len(got["quant_calls"]) != 1:
        diffs.append(f"quantize calls: {len(got['quant_calls'])}, model says 1")
    else:
        call, names = got["quant_calls"][0], ("capacity", "source", "p3", "n", "shift word", "dest EAX")
        for i in range(6):
            if call[i] != want["quantize"][i]:
                diffs.append(f"quantize arg {names[i]}: got {call[i]:#x}, model says {want['quantize'][i]:#x}")
    w_after = want["w_after"]
    if got["w_after"] != w_after:
        diffs.append(f"*W after: got {got['w_after']:#x}, model says {w_after:#x}")
    if want["cell_final"] is not None and got["cell_after"] != want["cell_final"]:
        diffs.append(f"*cell after: got {got['cell_after']:#x}, model says {want['cell_final']:#x}")
    if got["dest"] != bytes(pattern(DEST_SIZE, case["_seed"])):
        diffs.append("destination buffer changed")
    if got["eax"] != case["answer"]:
        diffs.append(f"EAX out {got['eax']:#x} != the result {case['answer']:#x}")
    if got["esi"] != ESI_IN or got["edi"] != EDI_IN:
        diffs.append(f"saved registers not restored: esi {got['esi']:#x}, edi {got['edi']:#x}")
    if got["eip_at_ret"] != emu.RET_MAGIC:
        diffs.append(f"EIP {got['eip_at_ret']:#010x} is not the return magic")
    if got["esp"] != STACK_BASE:
        diffs.append(f"ESP {got['esp']:#x} != the entry stack {STACK_BASE:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


MUTATIONS = [
    ("shift_stale_word", "the shift word is the stale pointer, not the reloaded slot"),
    ("widths_level_three_uses_two", "selector 3 gets the (4, 6) pair"),
    ("selector_from_p3_word", "widths is fed the p3 stack word instead of the selector word"),
    ("capacity_from_pointer", "quantize receives the cell pointer instead of *cell"),
    ("count_two", "the count word goes out as 2 instead of 1"),
    ("result_not_stored", "the return value does not land back into *cell"),
    ("capacity_read_before_widths", "the capacity is read before widths wrote through an aliased pointer"),
    ("dword_out_ignored", "the second width does not reach the out pointer's target"),
]


def fixed_cases():
    """Each case names the bend it pins; each mutant diverges on one of them."""
    return [
        {"tag": "plain", "selector": 1, "p3": 0x2100, "_cap0": 0x1234, "answer": 0x5A00,
         "alias": False, "x_eq_byte": False},
        {"tag": "aliased out pointer", "selector": 3, "p3": 0x77, "_cap0": 0x99, "answer": 0x400,
         "alias": True, "x_eq_byte": False},
        {"tag": "default pair", "selector": 0, "p3": 0x1000, "_cap0": 7, "answer": 2,
         "alias": False, "x_eq_byte": False},
        {"tag": "large selector", "selector": 0xFFFFFFFF, "p3": 1, "_cap0": 0x20, "answer": 0x9C,
         "alias": False, "x_eq_byte": False},
        {"tag": "stale word matches the width byte", "selector": 2, "p3": 4, "_cap0": 0x5150,
         "answer": 0x100, "alias": False, "x_eq_byte": True},
    ]


def random_case(rng):
    selector = rng.choice([0, 1, 2, 3, 4, rng.getrandbits(8), rng.getrandbits(32)])
    cap0 = rng.randint(1, 0x7FFFFF) | 1
    answer = rng.randint(2, 0x100000)
    while answer == cap0:
        answer = rng.randint(2, 0x100000)
    p3 = rng.choice([rng.getrandbits(32), -rng.randint(1, 0x10000), rng.randint(0, 48)])
    return {"tag": "random", "selector": selector, "p3": p3, "_cap0": cap0, "answer": answer,
            "alias": False, "x_eq_byte": False}


def build_blocks(machine, case, seed):
    """The heap layout a case runs on; fills the private fields the model reads."""
    dest = machine.alloc(DEST_SIZE)
    machine.mu.mem_write(dest, pattern(DEST_SIZE, seed))
    src = machine.alloc(0x40)
    machine.mu.mem_write(src, bytes((((i * 13 + seed) & 0xFF) | 0x80) for i in range(0x40)))
    cell = machine.alloc(8)
    case["dest"], case["src"], case["_cell"] = dest, src, cell
    wbase = machine.alloc(W_REGION)
    if case["alias"]:
        x = cell                           # widths writes the second width into this same cell
    else:
        x = pick_x(wbase, case["selector"], case["x_eq_byte"])
    case["x"] = x
    w0 = 0xC0DEBEEF ^ (seed & 0xFFFF)      # a value no width pair equals
    machine.w32(x, w0)
    case["w0"] = machine.r32(x)
    machine.w32(cell, case["_cap0"])
    return {"dest": dest, "src": src, "cell": cell, "x": x}


def run_case(machine, world, case):
    """One call against the machine; the observations stay in the world."""
    world.width_calls.clear()
    world.quant_calls.clear()
    byte, dword = widths_pair(case["selector"])
    world.next_widths = (byte, dword)
    world.next_answer = case["answer"]
    machine.call(FUNC, case["src"], case["p3"], case["x"], case["selector"],
                 ecx=case["dest"], edx=case["_cell"], limit=200,
                 regs={"esi": ESI_IN, "edi": EDI_IN})


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        seed = 0x1000 * (case_index + 1)
        case["_seed"] = seed
        build_blocks(machine, case, seed)
        try:
            run_case(machine, world, case)
            check_case(world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_0041e360 storm_quantize_forward_1")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            seed = 0x1000 * (case_index + 1)
            case["_seed"] = seed
            build_blocks(machine, case, seed)
            try:
                run_case(machine, world, case)
                check_case(world, case, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()