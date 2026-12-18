# SPDX-License-Identifier: GPL-3.0-or-later
r"""composite_release against game.exe (FUN_005041b0).

    cd tools/emu && .venv/bin/python composite_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005041b0

FUN_005041b0 tears a composite's loaded state down (the D2Comp.cpp object the
composite_* rows of names.tsv describe). It takes two stack words, the composite
and an unlink flag, with `RET 8`; the incoming ECX is pushed at entry and not
used afterwards.

- A null composite takes the fatal path: d2d_assert_caller_address(0x877), the
  report pair, then FUN_00681e09(-1).
- Otherwise holder = [comp+0xb8] (the COF list holder; a null one is fatal at
  line 0x87b through the same trio). Each node of the chain at [holder] - an
  8-byte pair {cache-entry pointer, next} built by composite_cof_get - gets
  cof_cache_release(node[0], flag 1) and then the debug free FUN_0040b3c0 on
  the node itself with ".\\Src\\D2Comp.cpp" line 0x883; `next` is read before
  both. The walk ends at a null next, [holder] is zeroed, and the holder block
  itself goes through the same debug free at line 0x889. +0xb8 keeps pointing at
  the freed holder (nothing zeroes it here).
- When [comp+0xbc] holds a file handle, CloseFile (FUN_004faae0) runs on it and
  the field is zeroed; with the unlink flag non-zero, composite_unlink_free
  (FUN_00504100, fastcall ECX) takes the composite last.

Callers (XrefsTo, measured 2026-12-18): FUN_00438ea0 (two sites), FUN_00439210,
screen_state_teardown FUN_0043a650 (flag 1, its row documents the call),
FUN_0043fc20, FUN_004493e0, FUN_004495a0 and comp_list_free FUN_00505100 (node,
0 per its own row).

## Oracle

The stand-ins record each hook call: the assert helper returns the real return
address (its `MOV EAX,[ESP]; RET` shape) so the report pair carries
(0x6cc837, 0x5041c6) as on both fatal paths; the fatal exit records its -1 and
then diverts execution to RET_MAGIC, because a stand-in that merely returns
would fall back into the null-list check and loop forever. The model replays the
disassembly over a dict world laid out at the same addresses the real graph
gets (the holder field, node chain markers and file handle all shared), so every
recorded event is compared as an exact tuple; it also predicts the two field
writes, checks the other watched words keep their seeded values, and verifies ESP
after the `RET 8` plus the kept ESI. Five fixed cases cover a two-node chain with
a file and unlink, a single node without either, an empty holder that still
closes the file, the null composite and the null list field; random cases re-roll
the same five inputs. Nine planted defects - `flag_zeroed_on_release`,
`node_line_id_shifted`, `frees_holder_first`, `holder_head_not_cleared`,
`closes_null_file_too`, `file_field_not_zeroed`, `unlink_on_zero_flag`,
`fatal_line_ids_swapped` and `holder_free_dropped` - each diverge on a fixed
case (the self-check proves it) and are caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5041B0            # composite_release: comp and the unlink flag on the stack, RET 8
COMP_SIZE = 0x140          # everything this function can touch inside the composite
HOLDER_OFF = 0xB8          # comp + 0xb8: the COF list holder
FILE_OFF = 0xBC            # comp + 0xbc: an open file handle, closed when non-null
COF_RELEASE = 0x503410     # cof_cache_release: ESI the entry, stack flag, RET 4
SMEM_FREE = 0x40B3C0       # the debug free: ECX block, EDX file, line and a word on the stack
CLOSE_FILE = 0x4FAAE0      # CloseFile(HSFILE), fastcall-style ECX
UNLINK_FREE = 0x504100     # composite_unlink_free, fastcall ECX, plain RET
ASSERT_CALL = 0x408090     # hands back its [ESP]: the caller's return address
REPORT = 0x408A60          # the diagnostic pair (file name and call site)
FATAL_EXIT = 0x681E09      # FUN_00681e09; the stand-in diverts to RET_MAGIC
FILE_STR = 0x6DCC20        # ".\\Src\\D2Comp.cpp"
EMPTY_FILE_ARG = 0x6CC837  # the empty file name the report pair carries
RET_SITE = 0x5041C6        # the assert helper's answer: both fatal paths call it from here
LINE_NODE = 0x883          # D2Comp.cpp line of each freed node
LINE_HOLDER = 0x889        # the holder block's own line
FATAL_COMP_NULL = 0x877    # null composite
FATAL_LIST_NULL = 0x87B    # null list holder field
ENTRIES = (0xFACE0001, 0xFACE0002, 0xFACE0003, 0xFACE0004)   # cache-entry markers
HANDLE_MARK = 0x48A2E      # the fake file handle's value at +0xbc
FILL = 0xEE                # the pattern the untouched composite fields keep
ESI_KEEP = 0xE51E51E5
LIMIT_INSTR = 2000

NEG1 = 0xFFFFFFFF          # what -1 looks like once recorded through a word


class CaseFailure(Exception):
    pass


CLAIMS = ("flag_zeroed_on_release", "node_line_id_shifted", "frees_holder_first",
          "holder_head_not_cleared", "closes_null_file_too", "file_field_not_zeroed",
          "unlink_on_zero_flag", "fatal_line_ids_swapped", "holder_free_dropped")

# The specs: comp 0 takes the first fatal path; list_null leaves +0xb8 at zero for
# the second; nodes lists cache-entry markers (0 to 3); file adds a handle word at
# +0xbc; flag is the unlink argument.
FIXED = [
    ("two_nodes_file_and_unlink",
     dict(comp=1, nodes=(0, 1), file=1, flag=1),
     "a two-node chain closes the file and unlinks with the flag set"),
    ("one_node_no_file_no_unlink",
     dict(comp=1, nodes=(2,), file=0, flag=0),
     "a single node without a file or unlink flag frees only the chain"),
    ("empty_holder_closes_file",
     dict(comp=1, nodes=(), file=1, flag=1),
     "an empty holder skips the walk yet still closes and unlinks"),
    ("null_composite_flagged",
     dict(comp=0, nodes=(), file=0, flag=1),
     "the null composite asserts line 0x877 and exits"),
    ("null_list_field_unflagged",
     dict(comp=1, list_null=1, nodes=(), file=0, flag=0),
     "a null holder field asserts line 0x87b whatever the flag"),
]


def release_walk(get, comp, spec, claim=None):
    """The faithful transcription of 0x5041b0..0x504266 over one word store.

    Returns (events, writes): events lists each hook call in order; writes maps
    the two field roles ("holder_head", "file_field") to whether the tail must
    have zeroed them."""
    if comp == 0:
        line = FATAL_COMP_NULL if claim != "fatal_line_ids_swapped" else FATAL_LIST_NULL
        return ([("assert", line), ("report", EMPTY_FILE_ARG, RET_SITE),
                 ("exit", NEG1)], {})
    holder = get(comp + HOLDER_OFF)
    if holder == 0:
        line = FATAL_LIST_NULL if claim != "fatal_line_ids_swapped" else FATAL_COMP_NULL
        return ([("assert", line), ("report", EMPTY_FILE_ARG, RET_SITE),
                 ("exit", NEG1)], {})

    events = []
    writes = {}

    def free_event(block, line):
        events.append(("free", block, FILE_STR, line, 0))

    holder_line = LINE_HOLDER if claim != "holder_free_dropped" else None
    first = claim == "frees_holder_first"
    if first and holder_line is not None:
        free_event(holder, holder_line)
    node = get(holder)
    while node != 0:
        entry = get(node)
        nxt = get(node + 4)
        flag = 1 if claim != "flag_zeroed_on_release" else 0
        events.append(("release", entry, flag))
        free_event(node, LINE_NODE if claim != "node_line_id_shifted" else LINE_NODE + 1)
        node = nxt
    if not first and holder_line is not None:
        free_event(holder, holder_line)

    writes["holder_head"] = claim != "holder_head_not_cleared"
    handle = get(comp + FILE_OFF)
    if handle != 0 or claim == "closes_null_file_too":
        events.append(("close", handle))
        writes["file_field"] = claim != "file_field_not_zeroed"
    if spec["flag"] != 0 or claim == "unlink_on_zero_flag":
        events.append(("unlink", comp))
    return (events, writes)


def _self_check():
    """Each claim must diverge from the baseline walk on a fixed case."""
    caught = set()
    for _name, spec, _label in FIXED:
        words, comp = build_fake(spec, layout(None, spec))
        base = release_walk(words.__getitem__, comp, spec)
        for claim in CLAIMS:
            if release_walk(words.__getitem__, comp, spec, claim=claim) != base:
                caught.add(claim)
    return caught


def build_fake(spec, world):
    """A dict world at the addresses layout() gave the real graph: holder field,
    node chain and file handle with their exact pointer values. Returns (words,
    comp); words maps each address the walk can read."""
    words = {}
    comp = world["comp"]
    if comp == 0:
        return words, 0
    words[comp + HOLDER_OFF] = 0 if spec.get("list_null") else world["holder"]
    for index, (node, marker) in enumerate(world["nodes"]):
        words[node] = marker
        words[node + 4] = world["nodes"][index + 1][0] if index + 1 < len(world["nodes"]) else 0
    if not spec.get("list_null"):
        words[world["holder"]] = world["nodes"][0][0] if world["nodes"] else 0
    words[comp + FILE_OFF] = HANDLE_MARK if spec["file"] else 0
    return words, comp


def layout(machine, spec):
    """The real graph for one spec: allocates the composite, holder and node blocks
    with the values the dict world then shares. Returns a world dict with comp/holder
    addresses (0 where the spec has none), the (address, marker) node pairs and the
    watched addresses."""
    watched = []
    if not machine:
        # the self-check needs addresses only; hand out deterministic stand-ins
        base = 0x30000000
        comp = base + 0x10 if spec["comp"] else 0
        holder = base + 0x40
        nodes = [(base + 0x100 + 8 * i, ENTRIES[m]) for i, m in enumerate(spec["nodes"])]
        return {"comp": comp, "holder": holder if spec["comp"] else 0,
                "nodes": nodes if spec["comp"] else [], "watched": []}
    if spec["comp"]:
        comp = machine.alloc(COMP_SIZE, zero=False)
        machine.mu.mem_write(comp, bytes([FILL]) * COMP_SIZE)
        watched.extend(range(comp, comp + COMP_SIZE, 4))
    else:
        comp = 0
    holder = 0
    nodes = []
    if spec["comp"] and not spec.get("list_null"):
        holder = machine.alloc(8, zero=True)
        for marker in spec["nodes"]:
            node = machine.alloc(8, zero=True)
            machine.w32(node, ENTRIES[marker])
            nodes.append((node, ENTRIES[marker]))
        if nodes:
            machine.w32(holder, nodes[0][0])
        for index, (node, _marker) in enumerate(nodes):
            machine.w32(node + 4, nodes[index + 1][0] if index + 1 < len(nodes) else 0)
        watched.extend(range(holder, holder + 8, 4))
        for node, _marker in nodes:
            watched.extend(range(node, node + 8, 4))
    if comp:
        machine.w32(comp + HOLDER_OFF, holder)
        handle = HANDLE_MARK if spec["file"] else 0
        machine.w32(comp + FILE_OFF, handle)
    return {"comp": comp, "holder": holder, "nodes": nodes, "watched": watched}


_missing = [c for c in CLAIMS if c not in _self_check()]
if _missing:
    raise AssertionError(f"the fixed cases do not catch {_missing}")


def random_case(rng):
    spec = {"comp": 0 if rng.random() < 0.1 else 1,
            "list_null": False, "nodes": (), "file": 0, "flag": rng.choice((0, 1))}
    if spec["comp"] == 0:
        return spec
    if rng.random() < 0.1:
        spec["list_null"] = True
        return spec
    count = rng.randrange(4)                     # 0 to 3 nodes
    spec["nodes"] = tuple(rng.choice(range(len(ENTRIES))) for _ in range(count))
    if rng.random() < 0.5:
        spec["file"] = 1
    return spec


class Recorder:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(ASSERT_CALL, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_fatal, 1)
        machine.hook(COF_RELEASE, self.on_release, 1)
        machine.hook(SMEM_FREE, self.on_free, 2)
        machine.hook(CLOSE_FILE, self.on_close, 0)
        machine.hook(UNLINK_FREE, self.on_unlink, 0)

    def on_assert(self, e):
        # the real helper hands back its [ESP], so this call site stays in EAX
        site = e.r32(e.mu.reg_read(UC_X86_REG_ESP))
        self.events.append(("assert", e.arg(0)))
        return site

    def on_report(self, e):
        self.events.append(("report", e.arg(0), e.arg(1)))
        return 0

    def on_fatal(self, e):
        self.events.append(("exit", e.arg(0) & NEG1))
        # divert: the real exit never returns and a plain return would loop
        e.w32(e.mu.reg_read(UC_X86_REG_ESP), emu.RET_MAGIC)
        return 0xF00DBEEF

    def on_release(self, e):
        self.events.append(("release", e.mu.reg_read(UC_X86_REG_ESI), e.arg(0)))
        return 0x1A2B                              # an answer nobody reads at 0x504203

    def on_free(self, e):
        self.events.append(("free", e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 1                                   # the debug free's real answer

    def on_close(self, e):
        self.events.append(("close", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_unlink(self, e):
        self.events.append(("unlink", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0


def check(machine, recorder, spec, claim=None, esp_after=True):
    world = layout(machine, spec)
    words, comp = build_fake(spec, world)
    want_events, writes = release_walk(words.__getitem__, comp, spec, claim=claim)
    snapshot = {addr: machine.r32(addr) for addr in world["watched"]}

    recorder.events.clear()
    machine.call(FUNC, world["comp"], spec["flag"], limit=LIMIT_INSTR,
                 regs={"esi": ESI_KEEP})

    diffs = []
    got = [tuple(event) for event in recorder.events]
    if len(got) != len(want_events):
        diffs.append(f"events: got {got}, model says {want_events}")
    else:
        for index, (g, w) in enumerate(zip(got, want_events)):
            if g != w:
                diffs.append(f"event {index}: got {g}, model says {w}")

    for addr in world["watched"]:
        before = snapshot[addr]
        after = machine.r32(addr)
        role = "holder_head" if addr == world["holder"] else (
            "file_field" if world["comp"] and addr == world["comp"] + FILE_OFF else None)
        if role is not None and role in writes:
            want = 0 if writes[role] else before
            if after != want:
                diffs.append(f"word {addr:#x} ({role}): got {after:#010x}, "
                             f"model says {'zeroes it' if writes[role] else 'leaves the seed'}")
        elif after != before:
            diffs.append(f"word {addr:#x}: got {after:#010x}, want the seeded {before:#010x}")

    if esp_after:
        base_sp = emu.STACK + emu.STACK_SIZE - 0x1000
        got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if got_esp != base_sp:
            diffs.append(f"stack pointer after return: got {got_esp:#010x}, want {base_sp:#010x}")
        got_esi = machine.mu.reg_read(UC_X86_REG_ESI) & 0xFFFFFFFF
        if got_esi != ESI_KEEP:
            diffs.append(f"ESI not kept: got {got_esi:#010x}, want {ESI_KEEP:#010x}")
    if diffs:
        raise CaseFailure(f"{claim or 'model'}: " + "; ".join(diffs))


def run_case(rig, spec, label, claim=None):
    esp_after = not (spec["comp"] == 0 or spec.get("list_null"))
    try:
        check(rig.machine, rig, spec, claim=claim, esp_after=esp_after)
    except CaseFailure as e:
        return f"case ({label}): {e}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261218)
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
    recorder = Recorder(machine)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                label = (f"random comp={spec['comp']} list_null={spec['list_null']} "
                         f"nodes={spec['nodes']} file={spec['file']} flag={spec['flag']}")
            failed = run_case(recorder, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    total = max(args.count, len(FIXED))
    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} calls of FUN_{FUNC:08x} composite_release")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()