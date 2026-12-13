# SPDX-License-Identifier: GPL-3.0-or-later
"""Gated per-client message send on local game.exe 1.14d, against a Python model.

Run: uv run python send_message_to_clients.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_0054aa40

FUN_0054aa40 (send_message_to_clients) takes ECX the connection struct and
EDX a packet buffer. It scans the sixteen bytes at buffer + 8 .. + 23 and,
when at least one of them is zero, walks the member list at [struct + 0x88]
through each node's +0x4a8 link and calls its callback for every node whose
dword at + 4 equals 4 — through FUN_0052ded0, left unhooked here with a fake
list and the IsBadCodePtr pointer-table entry aimed at a zeroing RET stub.
The only leaf hooked is the packet's own callback (0x54aa30); it records the
ECX node and EDX buffer each delivery gets, in order. A packet whose sixteen
bytes are all nonzero goes nowhere, and the function leaves the buffer bytes
unchanged. One of its six callers builds a 0x5a kill message on the stack
(combat.md); `--mutation-check` plants defects in the model and requires each
to be caught.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CORE, CALLBACK, IBCHECK_PTR = 0x54AA40, 0x54AA30, 0x6CC34C
FIELD = (8, 24)          # the sixteen scanned bytes: buffer + 8 .. + 23


def predict(field, types):
    """The node indexes delivered, given the field bytes and each node's type."""
    if any(b == 0 for b in field):
        return [i for i, type_ in enumerate(types) if type_ == 4]
    return []


MUTATIONS = {   # model defects the oracle must catch
    "gate_inverted": lambda f, t: [] if any(b == 0 for b in f) else [i for i, x in enumerate(t)],
    "always_send": lambda f, t: list(range(len(t))),
    "never_send": lambda f, t: [],
    "type_filter_off": lambda f, t: [] if not any(b == 0 for b in f) else list(range(len(t))),
}


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.seen = []                     # (ECX node, EDX buffer) per delivery
        trampoline = emu.STUB + 0xF000     # a fixed unused spot, cleaning its arg like IsBadCodePtr does: xor eax,eax; ret 4
        self.machine.mu.mem_write(trampoline, b"\x31\xC0\xC2\x04\x00")
        self.machine.w32(IBCHECK_PTR, trampoline)   # IsBadCodePtr answers "not bad"
        self.machine.hook(CALLBACK, self.callback, 0)

    def callback(self, machine):
        self.seen.append((machine.mu.reg_read(UC_X86_REG_ECX),
                          machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0                            # thiscall: nothing on the stack

    def run(self, field_bytes, types):
        """Builds struct + member list and a buffer carrying field_bytes; returns (nodes, buffer)."""
        machine = self.machine
        self.seen.clear()
        struct = machine.alloc(0x90)       # [struct + 0x88] is the one word read
        nodes = []
        for type_ in types:                # each node needs its +4 dword and +0x4a8 link
            node = machine.alloc(0x4b0)
            machine.w32(node + 4, type_)
            nodes.append(node)
        for head, nxt in zip(nodes, nodes[1:]):
            machine.w32(head + 0x4A8, nxt)
        if nodes:
            machine.w32(struct + 0x88, nodes[0])
        buffer = machine.alloc(0x20)       # zeroed: the function must not rewrite it
        machine.mu.mem_write(buffer + FIELD[0], bytes(field_bytes))
        before = machine.read(buffer, 0x20)
        machine.call(CORE, ecx=struct, edx=buffer, limit=5_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{CORE:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{CORE:08x} left the stack where it should not be")
        if machine.read(buffer, 0x20) != before:
            raise SystemExit("the function wrote into the packet buffer")
        return nodes, buffer


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and the model; returns the first difference or None."""
    rng = random.Random(seed)
    count = max(count, len(FIXED_CASES))
    for number in range(count):
        if number < len(FIXED_CASES):
            field, types = FIXED_CASES[number]
        else:
            field = bytearray(rng.randrange(1, 256) for _ in range(FIELD[1] - FIELD[0]))
            if rng.random() < 0.5:          # otherwise force exactly one zero in the field
                field[rng.randrange(len(field))] = 0
            types = [rng.choice((4, 1)) for _ in range(rng.randrange(0, 3))]
        nodes, buffer = rig.run(bytes(field), types)
        want = [(nodes[i], buffer) for i in MUTATIONS.get(mutation, predict)(bytes(field), types)]
        if list(rig.seen) != want:
            return (f"case {number} FUN_{CORE:08x}: delivered {[hex(a) for a, _ in rig.seen]} "
                    f"!= expected {[hex(a) for a, _ in want]}")
    return None


FIXED_CASES = [   # (field bytes at +8..+23, node types): the deliveries each must make
    ((b"\xFF\xFF\xFF\xFF" * 4), [4, 2, 4]),      # a zero-free field: nothing goes out
    ((b"\x00\x11\x22\x33") + b"\xFF\xFF\xFF\xFF" * 3, [4, 2, 4]),   # one zero early: both type-4 nodes get it
    ((bytes([0] * 16)), []),                     # a null list head with a zero field: still nothing
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES))} calls of FUN_{CORE:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()