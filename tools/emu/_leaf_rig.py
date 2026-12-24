# SPDX-License-Identifier: GPL-3.0-or-later
"""Run short leaf functions against independent register and store models."""
import argparse
import hashlib
import os
import random
from pathlib import Path

import capstone
import pefile
import unicorn as uc
from unicorn import x86_const as x

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK = 0xffffffff
STACK = 0x30000800
STOP = 0x31000000
REGS = (x.UC_X86_REG_EAX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
        x.UC_X86_REG_EBX, x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
EDGES = (0, 1, MASK, 2, 0x80000000, 0x7fffffff, 0xff, 0x100, 0xffff, 0x10000)


class Case:
    """Inputs and expected non-stack stores, in execution order."""

    def __init__(self, index, rng):
        self.i = index
        # Rotate independently of the models' small case cycles. A valid
        # pointer can have a zero low word, even when its peers do not.
        offsets = (0, 0x100, 0x24, 0x204)
        self.p = 0x20000000 + offsets[(index // 7) % 4]
        self.q = 0x21000000 + offsets[(index // 11 + 1) % 4]
        self.r = 0x22000000 + offsets[(index // 13 + 2) % 4]
        self.v = EDGES[index] if index < len(EDGES) else rng.getrandbits(32)
        self.w = rng.getrandbits(32)
        self.a, self.c, self.d = (rng.getrandbits(32) for _ in range(3))
        self.args = ()
        self.arg_widths = None
        self.inputs = []
        self.prefill = []
        self.stores = []

    def put(self, address, value, width=4, *, readable=True):
        """Seed memory. A stale field can exist without permitting a load."""
        target = self.inputs if readable else self.prefill
        target.append((address, width, value))

    def store(self, address, value, width=4):
        self.stores.append((address, width, value % (1 << (8 * width))))


def check(image, entry, length, cleanup, model, count, seed, mutations):
    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
    page = entry & ~4095
    cpu.mem_map(page, 8192)
    code = image.get_data(entry - image.OPTIONAL_HEADER.ImageBase, length)
    cpu.mem_write(entry, code)
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    decoder.detail = True
    instructions = list(decoder.disasm(code, entry))
    # A conditional write only exempts paths that execute it.
    aliases = {"ecx": 1, "cx": 1, "cl": 1, "ch": 1,
               "edx": 2, "dx": 2, "dl": 2, "dh": 2}
    clobbers = {}
    for ins in instructions:
        written = {ins.reg_name(reg) for reg in ins.regs_access()[1]}
        clobbers[ins.address] = {aliases[name] for name in written if name in aliases}
    untouched = set()
    remaining = set()
    for ins in instructions:
        if ins.group(capstone.CS_GRP_JUMP):
            remaining.add((ins.address, ins.address + ins.size))
            remaining.add((ins.address, ins.operands[0].imm))
    # After rejecting signed bytes below 32, no sign-extended byte
    # reaches 128. The second rejection edge cannot be exercised.
    if entry == 0x4435d0:
        remaining.remove((0x4435e5, 0x4435f0))
    cpu.mem_map(STOP, 4096)
    mapped = set()
    actual = []
    initialized = set()
    unread = set()

    visited = set()
    stack_writes = []
    previous = None

    def read(_, access, address, width, value, data):
        touched = range(address, address + width)
        unread.difference_update(touched)
        if not initialized.issuperset(touched):
            raise AssertionError(
                f"{entry:08x} case {index}: undeclared {width}-byte read at {address:#x}")

    # Most leaves either have no frame or save EBP. Two save index
    # registers instead. Keep the expected saves separate from heap writes.
    prologue = bytes(cpu.mem_read(entry, 1))
    if entry == 0x427420:
        pushes = (1, 2)  # ESI, EDI
    elif entry == 0x50ef80:
        pushes = (1,)  # ESI
    else:
        pushes = (3,) if prologue == b"\x55" else ()  # EBP

    def record(_, access, address, width, value, data):
        initialized.update(range(address, address + width))
        writes = stack_writes if STACK - 32 <= address < STACK else actual
        writes.append((address, width, value % (1 << (width * 8))))

    def trace(_, address, size, data):
        nonlocal previous
        untouched.difference_update(clobbers[address])
        remaining.discard((previous, address))
        previous = address
        visited.update(range(address, address + size))

    cpu.hook_add(uc.UC_HOOK_MEM_READ, read)
    cpu.hook_add(uc.UC_HOOK_MEM_WRITE, record)
    cpu.hook_add(uc.UC_HOOK_CODE, trace)
    rng = random.Random(seed)
    caught = set()
    required = {"flip result bit", "wrong stack cleanup"}
    # Direct dword getters must distinguish real input-dependent errors.
    # A zero-only sample, for example, cannot rule out a stuck-zero result.
    direct_load = length == 6 and code[0] == 0xa1 and code[-1] == 0xc3
    for index in range(count):
        case = Case(index, rng)
        if direct_load and case.v == 0:
            # A zero edge makes the byte-order variants indistinguishable,
            # which a single-case run would then leave uncaught.
            case.v = rng.getrandbits(32) | 1
        answer = model(case) & MASK
        saved = tuple(rng.getrandbits(32) for _ in range(4))
        for reg, value in zip(REGS, (case.a, case.c, case.d, *saved)):
            cpu.reg_write(reg, value & MASK)
        cpu.reg_write(x.UC_X86_REG_ESP, STACK)
        cpu.reg_write(x.UC_X86_REG_EFLAGS, 2)
        case.put(STACK, STOP)
        widths = (4,) * len(case.args) if case.arg_widths is None else case.arg_widths
        for slot, (value, width) in enumerate(zip(case.args, widths, strict=True), 1):
            # RET may discard a whole slot even if the body reads a byte
            # or skips it. Preserve all input bits for truncation checks.
            if width not in (0, 1, 2, 4):
                raise ValueError(f"invalid argument width {width}")
            address = STACK + 4 * slot
            if width < 4:
                case.put(address, value, readable=False)
            if width:
                case.put(address, value, width)
        for address, width, _ in case.prefill + case.inputs + case.stores:
            for base in {address & ~4095, (address + width - 1) & ~4095} - mapped:
                cpu.mem_map(base, 4096)
                mapped.add(base)
        for base in mapped:
            cpu.mem_write(base, bytes([index % 256]) * 4096)
        # Prefill is observable memory, but only a later store can make
        # these bytes valid for a subsequent load in this case.
        for address, width, value in case.prefill:
            cpu.mem_write(address, (value & MASK).to_bytes(4, 'little')[:width])
        initialized.clear()
        for address, width, value in case.inputs:
            initialized.update(range(address, address + width))
            cpu.mem_write(address, (value & MASK).to_bytes(4, 'little')[:width])
        unread.clear()
        unread.update(initialized)
        untouched.update((1, 2))
        stack_writes.clear()
        previous = None
        actual.clear()
        try:
            cpu.emu_start(entry, STOP, count=64)
        except uc.UcError as exc:
            ip = cpu.reg_read(x.UC_X86_REG_EIP)
            raise AssertionError(
                f"{entry:08x} seed {seed} case {index} at {ip:#x}: {exc}") from exc
        if unread:
            raise AssertionError(
                f"{entry:08x} seed {seed} case {index}: unread input bytes {sorted(unread)}")
        for i in untouched:
            if cpu.reg_read(REGS[i]) != ((case.a, case.c, case.d)[i] & MASK):
                raise AssertionError(f"{entry:08x} case {index}: changed {('eax', 'ecx', 'edx')[i]}")
        expected_stack = [(STACK - 4 * n, 4, saved[r]) for n, r in enumerate(pushes, 1)]
        if stack_writes != expected_stack:
            raise AssertionError(f"{entry:08x} case {index}: {stack_writes} != {expected_stack}")
        got = (cpu.reg_read(REGS[0]), actual, cpu.reg_read(x.UC_X86_REG_ESP),
               tuple(cpu.reg_read(reg) for reg in REGS[3:]), cpu.reg_read(x.UC_X86_REG_EIP))
        expected = (answer, case.stores, STACK + 4 + cleanup, saved, STOP)
        if got != expected:
            raise AssertionError(f"{entry:08x} case {index}: {got} != {expected}")
        if mutations:
            # Feed alternate predictions through the same tuple comparison.
            mutants = {
                "flip result bit": (answer ^ 1, *expected[1:]),
                "wrong stack cleanup": (answer, case.stores, expected[2] + 4, saved, STOP),
            }
            if direct_load:
                variants = {
                    "zero result": 0,
                    "incoming eax": case.a,
                    "low word only": case.v & 0xffff,
                    "reversed bytes": int.from_bytes(case.v.to_bytes(4, "little"), "big"),
                }
                for name, value in variants.items():
                    mutants[name] = (value, *expected[1:])
            for slot, (address, width, value) in enumerate(case.stores):
                # Include the trace length so a short path cannot satisfy
                # the controls for a longer path with the same prefix.
                label = f"{slot + 1}/{len(case.stores)}"
                missing = case.stores[:slot] + case.stores[slot + 1:]
                mutants[f"missing store {label}"] = (answer, missing, *expected[2:])
                bad = case.stores.copy()
                bad[slot] = (address, width, value ^ 1)
                mutants[f"wrong value {label}"] = (answer, bad, *expected[2:])
                if slot and case.stores[slot - 1] != case.stores[slot]:
                    swapped = case.stores.copy()
                    swapped[slot - 1], swapped[slot] = swapped[slot], swapped[slot - 1]
                    mutants[f"out of order {label}"] = (answer, swapped, *expected[2:])
            required.update(mutants)
            for name, prediction in mutants.items():
                if got != prediction:
                    caught.add(name)
    if visited != set(range(entry, entry + length)):
        raise AssertionError(f"{entry:08x}: incomplete instruction coverage")
    if remaining:
        missing = ", ".join(f"{src:#x}->{dst:#x}" for src, dst in sorted(remaining))
        raise AssertionError(f"{entry:08x}: uncovered branches {missing} (increase --count)")
    if mutations and required - caught:
        raise AssertionError(f"surviving mutations: {required - caught}")
    print(f"ok {entry:08x}: {count} cases, {length} bytes covered", sorted(caught))


def main(entry, length, cleanup, model):
    parser = argparse.ArgumentParser(description=model.__doc__)
    parser.add_argument("--exe", default=os.environ.get("D2_GAME_EXE"))
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if not args.exe or not 1 <= args.count <= 100000:
        parser.error("supply --exe or D2_GAME_EXE and a count from 1 to 100000")
    try:
        data = Path(args.exe).read_bytes()
    except OSError as exc:
        parser.error(f"cannot read game executable: {exc}")
    if hashlib.sha256(data).hexdigest() != SHA256:
        parser.error("expected game.exe 1.14d")
    check(pefile.PE(data=data, fast_load=True), entry, length, cleanup,
          model, args.count, args.seed, args.mutation_check)
