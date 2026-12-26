# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00541470 (the event-block initialiser) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python event_block_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00541470

FUN_00541470 builds the game's event list (thiscall: ECX game, plain RET).
With [game + 0xb8] set it first calls events_free FUN_00541400; then it
allocates a 0xa20-byte block through FUN_0040b430 with the pool from
[game + 0x1c] in ECX and ".\\GAME\\Event.cpp" (0x6e0bb4), line 0x327 and a
zero flag on the stack, zeroes it with FUN_00681ef0, stores event_block_alloc's
answer (called with the game in EAX) at block +0xa1c and installs the block at
[game + 0xb8]; the answer is the node-block pointer. game-frontier.md "The
event lists" describes the 0xa20 layout this fills. council_event_order.py,
monsters.py and objgroups.py call it for real but only as setup — they assert
their own subsystems, never its contract, and start from a zeroed game so the
free-then-reinit branch never runs under any of them; this harness hooks all
four callees on planted memory and checks the whole sequence.

Mutants, each on the model side only: events_free expected not called with an
existing block; events_free expected called on a fresh game too; the alloc's
size expected 0xa1c; its source file expected .\\ENGINE\\Gfx.cpp; its line
expected 0x328; the pool expected read from [game + 0x18]; the memset's value
and length expected swapped; the node block expected stored at +0xa20; the
block expected installed at [game + 0xbc]. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x541470
EVENTS_FREE = 0x541400                 # frees an existing event block; thiscall, no stack arguments
ALLOC = 0x40B430                       # pool-checked alloc: ECX pool, EDX size, file/line/zero on the stack
MEMSET = 0x681EF0                      # its three pushes are cleaned by the caller's add esp, 0xc
BLOCK_ALLOC = 0x540BB0                 # event_block_alloc: the game in EAX, no stack arguments
FILE_G = 0x6E0BB4                      # ".\GAME\Event.cpp"
MISREAD_FILE_G = 0x6D6C1C              # ".\ENGINE\Gfx.cpp", the misread source file
LINE = 0x327
SIZE = 0xA20                           # the event block
SLACK = 0x20                           # planted past it so a +0xa20 store stays observable
NODE_OFF = 0xA1C                       # where the node-block pointer goes inside the block
GAME_SLOT = 0xB8                       # where the game installs it
POOL_OFF = 0x1C                        # the pool pointer read into ECX
NEIGHBOR_OFF = 0x18                    # the wrong offset the pool mutant reads

JUNK = 0xCC
GAME_SIZE = 0x200
M32 = 0xFFFFFFFF


class Rig:
    """The machine with all four callees hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.next_block = 0
        self.next_node = 0
        machine.hook(EVENTS_FREE, self.free_call, 0)
        machine.hook(ALLOC, self.alloc_call, 3)
        machine.hook(MEMSET, self.memset_call, 0)
        machine.hook(BLOCK_ALLOC, self.block_alloc_call, 0)

    def free_call(self, current):
        self.log.append(("free", current.mu.reg_read(emu.UC_X86_REG_ECX) & M32))
        return 0

    def alloc_call(self, current):
        pool = current.mu.reg_read(emu.UC_X86_REG_ECX) & M32
        size = current.mu.reg_read(emu.UC_X86_REG_EDX) & M32
        self.log.append(("alloc", pool, size, current.cstr(current.arg(0)),
                         current.arg(1), current.arg(2)))
        return self.next_block

    def memset_call(self, current):
        destination, value, length = current.arg(0), current.arg(1), current.arg(2)
        self.log.append(("memset", destination, value, length))
        current.mu.mem_write(destination, bytes([value & 0xFF]) * (length & M32))
        return destination

    def block_alloc_call(self, current):
        self.log.append(("block_alloc", current.mu.reg_read(emu.UC_X86_REG_EAX) & M32))
        return self.next_node


def plant(machine, case):
    """Plant the game, an optional old block and the junk-filled targets."""
    game = machine.alloc(GAME_SIZE, zero=False)
    pattern = bytes((0x10 + (index * 7) & 0xFF) for index in range(GAME_SIZE))
    machine.mu.mem_write(game, pattern)
    case["game"] = game
    if case["pool"] is None:
        case["pool"] = int.from_bytes(pattern[POOL_OFF:POOL_OFF + 4], "little")
    else:
        case["pool"] &= M32
    machine.w32(game + POOL_OFF, case["pool"])
    if case.get("neighbor") is not None:
        machine.w32(game + NEIGHBOR_OFF, case["neighbor"] & M32)
    case["old"] = None
    if case["has_old"]:
        old = machine.alloc(0x40, zero=False)
        machine.mu.mem_write(old, bytes([JUNK]) * 0x40)
        machine.w32(game + GAME_SLOT, old)
        case["old"] = (old, bytes(machine.read(old, 0x40)))
    else:
        machine.w32(game + GAME_SLOT, 0)
    block = machine.alloc(SIZE + SLACK, zero=False)
    machine.mu.mem_write(block, bytes([JUNK]) * (SIZE + SLACK))
    node = machine.alloc(0x30, zero=False)
    machine.mu.mem_write(node, bytes([JUNK]) * 0x30)
    case["block"], case["node"] = block, node
    case["before_game"] = bytes(machine.read(game, GAME_SIZE))


def model(case, claim):
    """What the function does under one model: entries, EAX, the game's and the block's bytes."""
    game, block, node = case["game"], case["block"], case["node"]
    entries = []
    if case["has_old"] or claim == "free_called_on_fresh":
        if not (case["has_old"] and claim == "free_branch_skipped"):
            entries.append(("free", game))
    pool = (int.from_bytes(case["before_game"][NEIGHBOR_OFF:NEIGHBOR_OFF + 4], "little")
            if claim == "pool_offset_wrong" else case["pool"])
    size = SIZE - 4 if claim == "alloc_size_off_by_four" else SIZE
    file_string = (case["machine_cstr"](MISREAD_FILE_G) if claim == "alloc_file_wrong"
                   else case["machine_cstr"](FILE_G))
    line = LINE + 1 if claim == "alloc_line_wrong" else LINE
    entries.append(("alloc", pool, size, file_string, line, 0))
    memset_entry = ("memset", block, 0, SIZE)
    if claim == "memset_args_swapped":
        memset_entry = ("memset", block, SIZE, 0)
    entries.extend((memset_entry, ("block_alloc", game)))

    want_game = bytearray(case["before_game"])
    slot = GAME_SLOT + 4 if claim == "store_target_wrong" else GAME_SLOT
    want_game[slot:slot + 4] = (block & M32).to_bytes(4, "little")
    # the real memset zeroes the block first; the node pointer then lands on it
    want_block = bytearray(b"\x00" * SIZE + bytes([JUNK]) * SLACK)
    node_offset = NODE_OFF + 4 if claim == "node_block_offset_wrong" else NODE_OFF
    want_block[node_offset:node_offset + 4] = (node & M32).to_bytes(4, "little")
    return entries, node & M32, bytes(want_game), bytes(want_block)


def compare_listed(got, want, label, problems):
    """Diff two ordered lists with one message per first difference."""
    if len(got) != len(want):
        problems.append(f"{len(got)} {label}, want {len(want)}")
    for index, (got_item, want_item) in enumerate(zip(got, want)):
        if got_item != want_item:
            problems.append(f"{label} {index}: {got_item}, want {want_item}")
            break


def verify(machine, case):
    """Run the real function on the planted game and diff it against the model."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig = case["rig"]
    plant(machine, case)
    claim = case.get("claim")
    want_entries, want_eax, want_game, want_block = model(case, claim)

    rig.log.clear()
    rig.next_block = case["block"]
    rig.next_node = case["node"]
    machine.call(FUNC, ecx=case["game"], limit=50_000)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through a plain RET")
    compare_listed(rig.log, want_entries, "calls", problems)
    got_eax = machine.mu.reg_read(emu.UC_X86_REG_EAX) & M32
    if got_eax != want_eax:
        problems.append(f"EAX {got_eax:#x}, want {want_eax:#x}")
    got_game = bytes(machine.read(case["game"], GAME_SIZE))
    if got_game != want_game:
        for index in range(GAME_SIZE):
            if got_game[index] != want_game[index]:
                problems.append(f"the game's byte at +{index:#x}: {got_game[index]:#x}, want {want_game[index]:#x}")
                break
    got_block = bytes(machine.read(case["block"], SIZE + SLACK))
    if got_block != want_block:
        for index in range(SIZE + SLACK):
            if got_block[index] != want_block[index]:
                problems.append(f"the block's byte at +{index:#x}: {got_block[index]:#x}, want {want_block[index]:#x}")
                break
    if case["old"] is not None:
        old, before = case["old"]
        if bytes(machine.read(old, 0x40)) != before:
            problems.append("the old block changed under the hooked events_free")
    return problems


def fixed_cases():
    def case(has_old, pool):
        return {"has_old": has_old, "pool": pool, "neighbor": None}

    return [
        case(False, None),                                    # a fresh game: no events_free call
        case(True, 0x5A5A_001C),                              # reinit over an old block; distinctive pool
        case(False, 0xDEAD_BEEF),                             # a fresh game with a planted pool
        case(True, 0),                                        # reinit with a null pool
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        has_old = rng.randrange(2) == 0
        pool = rng.choice((None, 0, rng.randrange(M32 + 1)))
        neighbor = rng.randrange(M32 + 1) if rng.randrange(4) else None
        cases.append({"has_old": has_old, "pool": pool, "neighbor": neighbor})
    return cases


CLAIMS = ("free_branch_skipped", "free_called_on_fresh", "alloc_size_off_by_four",
          "alloc_file_wrong", "alloc_line_wrong", "pool_offset_wrong",
          "memset_args_swapped", "node_block_offset_wrong", "store_target_wrong")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        case["rig"] = rig
        case["machine_cstr"] = lambda address: machine.cstr(address)
        problems = verify(machine, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} event_block_init")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                case["rig"] = rig
                case["claim"] = claim
                problems = verify(machine, case)
                del case["claim"]
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()