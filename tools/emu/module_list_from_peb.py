# SPDX-License-Identifier: GPL-3.0-or-later
r"""module_list_from_peb against game.exe (FUN_00404e60).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u module_list_from_peb.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00404e60

FUN_00404e60 fills a caller list with the process's modules by walking the
PEB's loader list (docs/research/re/crash-report.md:150, the last of three
module sources). `__fastcall`, ECX the list, plain RET. Flow from the
disassembly (0x404e60..0x404f14):

- GetModuleHandleW through the import slot 0x6cc2dc - the PE import table
  names that slot (game-imports.tsv) - with the string at 0x6fff6c
  ("ntdll.dll", game-strings.tsv). A null result returns FALSE without
  touching the list.
- Then TEB fs:[0x18] -> +0x30 (the PEB) -> +0xc (Ldr), EDI = Ldr+0x14, the
  InMemoryOrderModuleList head; ESI walks it while ESI != EDI. Per node it
  forwards dword[ESI+0x10] as thiscall ECX, pushes the word at +0x1c (a
  length), the pointer at +0x20 (the name) and its own ECX parameter, and
  calls FUN_00404ab0 (RET 0xc; crash-report.md:157 "adds one module").
- A FALSE from the callback ends the walk like the sentinel does; both
  finish by returning TRUE. Only the null handle returns FALSE, and the
  code writes only AL of the result, so the final EAX keeps the upper bytes
  of the Ldr pointer when no callback ran, else of the last callback's
  answer.

The single call site is FUN_00402ee0 at 0x402f39 (E8 byte scan of .text on
2026-12-24). The oracle builds a fake TEB/PEB/Ldr chain in the mapped TEB
scratch and heap nodes per case, hooks FUN_00404ab0 and the GetModuleHandleW
import slot, and observes: the event trace (the handle request word and each
callback's arguments), the final EAX, kept EBX/ESI/EDI, ESP, and that no node
is written. Ten mutants - `gate_ignored`, `handle_arg_wrong`,
`first_node_skipped`, `tail_dropped`, `early_stop_ignored`,
`fail_returns_zero`, `length_from_dword`, `image_offset_wrong`,
`name_offset_wrong` and `list_arg_zero` - each diverge on a fixed case (the
self-check proves it) and are caught at the default count and at
`--count 1`. Checks game.exe only.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x404E60                 # module_list_from_peb: ECX the list, plain RET

CALLBACK = 0x404AB0             # thiscall, RET 0xc: adds one module
GHMW_SLOT_DATA = 0x6CC2DC       # its IAT slot; after Emu maps it, the stub addr
NTDLL_NAME = 0x6FFF6C           # "ntdll.dll" the handle request points at

TEB_PEB_OFF = 0x30              # fs:[0x18] -> TEB -> +0x30 the PEB
PEB_LDR_OFF = 0xC               # PEB -> +0xc the Ldr
LDR_LIST_OFF = 0x14             # Ldr -> +0x14 InMemoryOrderModuleList
TEB_SCRATCH = 0x3000            # fake PEB and Ldr live in the mapped TEB page
LDR_SCRATCH = 0x3100

FLINK_OFF = 0x0                 # the list node's own Flink
IMAGE_OFF = 0x10                # forwarded as thiscall ECX (the module image)
LENGTH_OFF = 0x1C               # a length, read as a word
NAME_OFF = 0x20                 # the name pointer
NODE_SIZE = 0x28                # covers +0x24, one past every field above

MASK = 0xFFFFFFFF
HANDLE_OK = 0x7CD0ABCD          # what GetModuleHandleW answers on success
FAIL_RET = 0x5A005A00           # a callback answer with AL = 0
NAME_FILL = 0x41                # bytes behind every fabricated name buffer

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

# call() with no stack arguments leaves the return word at BASE - 4; a plain
# RET ends four bytes above it.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4

CALL_LIMIT = 500                # the walk is a handful of steps at most


class CaseFailure(Exception):
    pass


def success_ret(index):
    """A callback answer with AL != 0 and distinct upper bytes per node."""
    return 0xBEE00000 | ((index + 1) << 8) | 1


def model(case, defect=None):
    """The events and the final EAX; a claim bends one part of the answer."""
    nodes = case["nodes"]
    fail_at = case.get("fail_at")
    events = [("handle", 0 if defect == "handle_arg_wrong" else NTDLL_NAME)]
    if case["gate"] == 0 and defect != "gate_ignored":
        return events, 0

    seen = list(range(len(nodes)))
    if defect == "first_node_skipped":
        seen = seen[1:]
    if defect == "tail_dropped":
        seen = seen[:-1]
    stop_at = None if fail_at is None or defect == "early_stop_ignored" \
        else fail_at

    # with no callback run, EAX still holds the Ldr pointer from the walk's
    # first reads; the code then writes only AL.
    upper = (emu.TEB + LDR_SCRATCH) & 0xFFFFFF00
    for index in seen:
        node = nodes[index]
        image = node["img_decoy"] if defect == "image_offset_wrong" \
            else node["img"]
        name = node["name_decoy"] if defect == "name_offset_wrong" \
            else node["name"]
        length = node["len_word"]
        if defect == "length_from_dword":
            length = (length | (node["high16"] << 16)) & MASK
        listed = 0 if defect == "list_arg_zero" else case["listed"]
        events.append(("add", image, listed, name, length))
        answer = FAIL_RET if index == stop_at else success_ret(index)
        upper = answer & 0xFFFFFF00
        if index == stop_at:
            break

    if defect == "fail_returns_zero" and stop_at is not None:
        return events, 0
    return events, (upper | 1) & MASK


def prepare(machine, case):
    """Every node gets a fabricated name buffer; returns nothing."""
    for spec in case["nodes"]:
        if not spec.get("name"):
            spec["name"] = machine.alloc(64)
            machine.mu.mem_write(spec["name"],
                                 bytes([NAME_FILL]) * 2 + b"\0" * 62)


def build(machine, case):
    """The fake TEB/PEB/Ldr chain and the heap nodes; returns the node list."""
    prepare(machine, case)
    peb = emu.TEB + TEB_SCRATCH
    ldr = emu.TEB + LDR_SCRATCH
    machine.w32(peb + PEB_LDR_OFF, ldr)
    machine.w32(emu.TEB + TEB_PEB_OFF, peb)
    sentinel = ldr + LDR_LIST_OFF

    nodes = case["nodes"]
    node_addrs = [machine.alloc(NODE_SIZE) for _ in nodes]
    for index, node in enumerate(nodes):
        block = node_addrs[index]
        nxt = node_addrs[index + 1] if index + 1 < len(nodes) else sentinel
        machine.w32(block + FLINK_OFF, nxt)
        machine.w32(block + IMAGE_OFF, node["img"])
        machine.w32(block + 0x18, node["img_decoy"])
        machine.mu.mem_write(block + LENGTH_OFF,
                             (node["len_word"] & 0xFFFF).to_bytes(2, "little"))
        machine.w32(block + 0x1E, node["high16"])
        machine.w32(block + NAME_OFF, node["name"])
        machine.w32(block + 0x24, node["name_decoy"])

    machine.w32(ldr + LDR_LIST_OFF, node_addrs[0] if node_addrs else sentinel)
    machine.w32(ldr + LDR_LIST_OFF + 4, ldr + LDR_LIST_OFF)
    return node_addrs


class Rig:
    """Hooks the module callback and the GetModuleHandleW import slot."""

    def __init__(self, machine):
        self.events = []
        self.gate = 0
        self.answers = []
        machine.hook(CALLBACK, self.callback, 3)
        slot = machine.r32(GHMW_SLOT_DATA)
        machine.slots[slot] = ("GetModuleHandleW", self.handle)

    def handle(self, machine):
        self.events.append(("handle", machine.arg(0) & MASK))
        return self.gate, 1

    def callback(self, machine):
        image = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("add", image & MASK, machine.arg(0) & MASK,
                            machine.arg(1) & MASK, machine.arg(2) & MASK))
        return self.answers.pop(0)


def node(rng, img):
    """One fabricated loader-list node with decoys beside every real field."""
    return {"img": img, "img_decoy": (rng.getrandbits(31) | 1),
            "len_word": rng.randrange(0, 24),
            "high16": rng.choice([0, rng.getrandbits(16)]),
            "name_decoy": (rng.getrandbits(31) | 1)}


def fixed_cases():
    """A null handle, an empty list, a full walk with a dirty length word, a
    middle failure and an immediate failure."""
    def chain(*imgs):
        return [node(random.Random(0xC0FFEE + img), img) for img in imgs]

    cases = [
        {"gate": 0, "listed": 0x2BADBEE0,
         "nodes": chain(0x7FF10000, 0x7FF20000)},
        {"gate": HANDLE_OK, "listed": 0x1A2B3C4D, "nodes": []},
        {"gate": HANDLE_OK, "listed": 0xDEADBEE0,
         "nodes": chain(0x7FF10000, 0x7FF20000, 0x7FF30000)},
        {"gate": HANDLE_OK, "listed": 0x0F0F0F00, "fail_at": 1,
         "nodes": chain(0x7FF10000, 0x7FF20000, 0x7FF30000, 0x7FF40000)},
        {"gate": HANDLE_OK, "listed": 0x77777770, "fail_at": 0,
         "nodes": chain(0x7FF10000)},
    ]
    cases[2]["nodes"][1]["high16"] = 0xBEEF       # a length word's neighbours
    return cases


def random_case(rng):
    count = rng.randrange(0, 6)
    case = {"gate": 0 if rng.random() < 0.2
            else HANDLE_OK + rng.getrandbits(8),
            "listed": rng.getrandbits(31) | 1,
            "nodes": [node(rng, rng.getrandbits(31) | 1) for _ in range(count)]}
    if case["nodes"] and rng.random() < 0.5:
        case["fail_at"] = rng.randrange(len(case["nodes"]))
    return case


def describe(case):
    shown = ",".join(str(spec["len_word"]) for spec in case["nodes"])
    return (f"gate={case['gate']:#x} nodes=[{shown}] "
            f"fail_at={case.get('fail_at')}")


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    node_addrs = build(machine, case)
    before = [machine.read(addr, NODE_SIZE) for addr in node_addrs]

    rig.events = []
    rig.gate = case["gate"]
    rig.answers = [FAIL_RET if index == case.get("fail_at")
                   else success_ret(index) for index in range(len(case["nodes"]))]
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax = model(case, mutation)

    eax = machine.call(FUNC, ecx=case["listed"], limit=CALL_LIMIT,
                       regs={"esi": ESI_KEEP, "edi": EDI_KEEP,
                             "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")
    for addr, snapshot in zip(node_addrs, before):
        if machine.read(addr, NODE_SIZE) != snapshot:
            raise CaseFailure(f"{label}: node {addr:#x} was written")
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, plain RET wants {EXIT_ESP:#x}")


CLAIMS = (
    "gate_ignored",
    "handle_arg_wrong",
    "first_node_skipped",
    "tail_dropped",
    "early_stop_ignored",
    "fail_returns_zero",
    "length_from_dword",
    "image_offset_wrong",
    "name_offset_wrong",
    "list_arg_zero",
)


def main():
    parser = argparse.ArgumentParser(description="the PEB loader-list module walk")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    wide = "ntdll.dll".encode("utf-16-le") + b"\0\0"
    if machine.read(NTDLL_NAME, len(wide)) != wide:
        raise SystemExit("the string at 0x6fff6c is not L\"ntdll.dll\"")
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} module_list_from_peb")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()