# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0052c410 (joined_act_corpse_sync) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python joined_act_corpse_sync.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052c410

FUN_0052c410 (0x52c410..0x52c4f9, thiscall ECX = an owner W whose list head sits at
W+0x88 and whose nodes link through +0x4a8; EDX = a pointer T that the walk skips;
plain RET). net-join.md "Start act" places it in the JOIN 6 path: it runs when a
client's load completes, before the first world updates.

The body, seen in the disassembly of 0x52c410..0x52c4f9 (DumpBytes on 2026-12-14):

    1. u_self = client_player_unit(T, 0)   [0x537860, RET 8]; a zero result reports
       line 0x5a1 through FUN_00408090 / FUN_00408a60 and hands -1 to the fatal
       FUN_00681e09 (the real process would exit; this oracle stops the run there)
    2. for each node of the W+0x88 chain: a node equal to T is skipped before any
       call; otherwise u = client_player_unit(node, 0), and a null u skips the body
       too. With a live u it calls FUN_0053c940 (the S->C 0x5b builder, net-join.md)
       twice — once with (T, u, node), once with (node, u_self, T) — then reads
       [u+0x60]: a corpse-list root. When the root is present, the tagged head of
       FUN_0063d570 and each entry's id from FUN_0063d630 are walked with
       FUN_0063d610; an entry whose id differs from -1 reads [u+0xc] null-safely
       (FUN_00451f50) and sends scmd 0x8e (FUN_0053dfb0, RET 8) with EDX that value,
       the entry id on the stack and the byte 1.
    3. after the list ends: FUN_0053c940(T, u_self, T) once more, then FUN_0053fc70(W, T).

The oracle builds a synthetic W/node/unit/corpse structure and runs game.exe's own
code with every callee hooked as a recorder. The nstacks come from each callee's RET:
client_player_unit 8 -> 2, FUN_0053c940 4 -> 1, the corpse helpers 4 -> 1, safe-read
plain -> 0, scmd_send_8e 8 -> 2, FUN_0053fc70 0. The observables are the ordered event
list and the returned flag; a mutant plants one wrong rule in the model and must
disagree on a case. Checked directly by this script with --mutation-check.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

FUNC = 0x52C410
NAME = "joined_act_corpse_sync"
CPU = 0x537860            # client_player_unit(client, force): RET 8 -> hook pops two words
NOTIFY = 0x53C940         # FUN_0053c940: one stack word + ECX/EDX, RET 4
CHEAD = 0x63D570          # corpse list head behind the 0x1020304 tag; RET 4
CID = 0x63D630            # entry id at +4; RET 4
CNEXT = 0x63D610          # next entry at +0xc; RET 4
SREAD = 0x451F50          # null-safe [ECX+0xc], plain RET (its caller's two pushes feed scmd)
SCMD8E = 0x53DFB0         # scmd_send_8e: RET 8 -> hook pops two words
FINISH = 0x53FC70         # FUN_0053fc70, called without stack words
ASSERT = 0x408090         # assert_caller_address
REPORT = 0x408A60         # the error report
FATAL = 0x681E09          # the ExitProcess path; -1 in, and this oracle stops there

FINISH_MARKER = 0x11223344
ASSERT_MARKER = 0xCAFEBABE
LINE = 0x5A1
EMPTY_STRING = 0x6CC837


class StopCase(Exception):
    """Raised from the fatal hook so a stopped run still reports its events."""


def plan(case, mutation=None):
    """The events and final flag the real function should produce for this spec."""
    events = [("cpu", "T")]
    u_self = case["u_self"]
    if u_self is None:
        # a zero prologue unit sends the report/exit path; the model stops there too.
        events += [("assert", LINE), ("report", EMPTY_STRING, ASSERT_MARKER), ("fatal", -1 & 0xFFFFFFFF)]
        return {"ret": None, "events": events}

    for node in case["chain"]:
        if node == "T" and mutation != "self_node_not_skipped":
            continue                       # pointer-equal to T: skipped before any call
        events.append(("cpu", node))
        u = case["units"].get(node)
        if u is None:
            if mutation != "null_unit_body_not_skipped":
                continue                   # a null unit skips notify and corpse work
            events += [("notify", "T", None, node), ("notify", node, u_self, "T")]
            continue
        pair = [("notify", "T", u, node), ("notify", node, u_self, "T")]
        if mutation == "notify_order_swapped":
            pair.reverse()
        events += pair
        entries = case["corpses"].get(u)
        if entries is None:
            continue                       # [u+0x60] null: no chead call at all
        events.append(("chead", f"root_{u}"))
        for entry in entries:              # a linear list: head first, walk to the end
            value = entry["id"]
            events.append(("cid", entry["node"], value))
            if value != -1 or mutation == "send_scmd_on_minus_one":
                events += [("sread", u), ("scmd", "T", case["field_c"].get(u, 0), value, 1)]

    tail = [("notify", "T", u_self, "T"), ("finish", "W")]
    if mutation != "epilogue_missing":
        events += tail
    return {"ret": FINISH_MARKER, "events": events}


def fixed_cases():
    """Specs of the fake structures; each also drives at least one mutant to disagree."""
    walk = [{"node": "L0", "id": 7}, {"node": "L1", "id": -1}]
    return [
        # a two-node walk with corpses, the minus-one entry closing u0's list.
        {"u_self": "SELF", "chain": ["b0", "b2"],
         "units": {"b0": "u0", "b2": "u2"}, "corpses": {"u0": walk},
         "field_c": {"u0": 0x12345678}},
        # a node that is T itself: skipped before any call.
        {"u_self": "SELF", "chain": ["b0", "T", "b1"],
         "units": {"b0": "u0", "b1": "u1"}, "corpses": {}, "field_c": {}},
        # a minus-one entry first in the list: no scmd for it, the second still sends.
        {"u_self": "SELF", "chain": ["b0"],
         "units": {"b0": "u0"}, "corpses": {"u0": [{"node": "L0", "id": -1},
                                                   {"node": "L1", "id": 9}]},
         "field_c": {"u0": 42}},
        # a node whose unit is null: notify and corpse work are skipped for it.
        {"u_self": "SELF", "chain": ["b0", "b1"],
         "units": {"b0": None, "b1": "u1"}, "corpses": {"u1": [{"node": "L0", "id": 3}]},
         "field_c": {"u1": 5}},
        # the prologue unit is null: the report/exit path stops the run.
        {"u_self": None, "chain": ["b0"], "units": {"b0": "u0"}, "corpses": {}, "field_c": {}},
        # an empty list head: straight from the prologue to the epilogue pair.
        {"u_self": "SELF", "chain": [], "units": {}, "corpses": {}, "field_c": {}},
        # a root present whose tagged head is null: one chead call, no entries.
        {"u_self": "SELF", "chain": ["b0"],
         "units": {"b0": "u0"}, "corpses": {"u0": []}, "field_c": {"u0": 1}},
        # two units with roots; u0's list starts and ends around the minus-one marker.
        {"u_self": "SELF", "chain": ["b0", "b1"],
         "units": {"b0": "u0", "b1": "u1"},
         "corpses": {"u0": [{"node": "L0", "id": -1}, {"node": "L1", "id": 2}], "u1": []},
         "field_c": {"u0": 8, "u1": 9}},
        # a single-node chain.
        {"u_self": "SELF", "chain": ["b0"],
         "units": {"b0": "u0"}, "corpses": {"u0": []}, "field_c": {"u0": 6}},
    ]


def random_case(rng):
    chain = [f"b{i}" for i in range(rng.randrange(0, 3))]
    if rng.random() < 0.4 and chain:
        chain.insert(rng.randrange(len(chain)), "T")
    # "T" is never a units key: the walk skips it before any client_player_unit call.
    units = {node: (f"u{node[1:]}" if rng.random() < 0.7 else None) for node in chain if node != "T"}
    corpses = {}
    field_c = {}
    for u in sorted({v for v in units.values() if v is not None}):
        if u is None or rng.random() < 0.35:
            continue
        entries = [{"node": f"L{u[1:]}_{k}", "id": -1 if rng.random() < 0.3 else rng.randrange(0, 64)}
                   for k in range(rng.randrange(0, 3))]
        corpses[u] = entries
        field_c[u] = rng.randrange(0, 1 << 16)
    return {"u_self": "SELF" if rng.random() < 0.85 else None,
            "chain": chain, "units": units, "corpses": corpses, "field_c": field_c}


MUTATIONS = ("notify_order_swapped", "self_node_not_skipped", "send_scmd_on_minus_one",
             "null_unit_body_not_skipped", "epilogue_missing")


class Rig:
    """One emulator; each case builds its W, T, nodes, units and corpse stubs."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.lbl2addr = {}
        self.addr2lbl = {}
        self.events = []
        self.cpu_script = {}
        self.chead_script = {}
        self.cid_script = {}
        self.cnext_script = {}
        self.field_c = {}
        for addr, fn, nstack in ((CPU, self._cpu, 2), (NOTIFY, self._notify, 1),
                                  (CHEAD, self._chead, 1), (CID, self._cid, 1),
                                  (CNEXT, self._cnext, 1), (SREAD, self._sread, 0),
                                  (SCMD8E, self._scmd, 2), (FINISH, self._finish, 0),
                                  (ASSERT, self._assert_addr, 0), (REPORT, self._report, 0),
                                  (FATAL, self._fatal, 1)):
            self.machine.hook(addr, fn, nstack)

    def _label(self, value):
        return self.addr2lbl.get(value & 0xFFFFFFFF, value & 0xFFFFFFFF)

    def _cpu(self, e):
        label = self._label(e.arg(0))
        self.events.append(("cpu", label))
        return self.cpu_script.get(label, 0)

    def _notify(self, e):
        mu = e.mu
        ecx = self._label(mu.reg_read(emu.UC_X86_REG_ECX))
        edx = self._label(mu.reg_read(emu.UC_X86_REG_EDX))
        self.events.append(("notify", ecx, edx, self._label(e.arg(0))))
        return 0

    def _chead(self, e):
        self.events.append(("chead", self._label(e.arg(0))))
        return self.chead_script.get(e.arg(0) & 0xFFFFFFFF, 0)

    def _cid(self, e):
        label = self._label(e.arg(0))
        value = self.cid_script.get(label, -2)
        self.events.append(("cid", label, value))
        return value

    def _cnext(self, e):
        label = self._label(e.arg(0))
        nxt = self.cnext_script.get(label, 0)
        return nxt

    def _sread(self, e):
        label = self._label(e.mu.reg_read(emu.UC_X86_REG_ECX))
        self.events.append(("sread", label))
        return self.field_c.get(label, 0) & 0xFFFFFFFF

    def _scmd(self, e):
        value = e.mu.reg_read(emu.UC_X86_REG_EDX) & 0xFFFFFFFF
        self.events.append(("scmd", self._label(e.mu.reg_read(emu.UC_X86_REG_ECX)), value,
                            e.arg(0), e.arg(1) & 0xFF))
        return 0

    def _finish(self, e):
        self.events.append(("finish", self._label(e.mu.reg_read(emu.UC_X86_REG_ECX))))
        return FINISH_MARKER

    def _assert_addr(self, e):
        self.events.append(("assert", e.arg(0)))
        return ASSERT_MARKER

    def _report(self, e):
        self.events.append(("report", e.arg(0), e.arg(1)))
        return 0

    def _fatal(self, e):
        # the real process would exit here; the flag stops the comparison and the
        # events recorded after this marker are discarded (the run falls through).
        self.events.append(("fatal", e.arg(0)))
        self.stopped = True
        e.mu.emu_stop()
        return 0

    def run(self, case):
        m = self.machine
        self.events = []
        self.stopped = False
        self.cpu_script = {}
        self.chead_script = {}
        self.cid_script = {}
        self.cnext_script = {}
        self.field_c = {}
        w = m.alloc(0x100)
        t = m.alloc(0x4B0)
        self.lbl2addr = {"W": w, "T": t}
        self.addr2lbl = {w: "W", t: "T"}

        # a block per unit, its corpse root at +0x60; SELF only needs to map.
        for u in sorted({v for v in case["units"].values() if v is not None}):
            if u is not None and u != case["u_self"]:
                block = m.alloc(0x70)
                self.lbl2addr[u] = block
                self.addr2lbl[block] = u
        if case["u_self"] is not None:
            self.lbl2addr[case["u_self"]] = m.alloc(0x10)
            self.addr2lbl[self.lbl2addr[case["u_self"]]] = case["u_self"]

        # corpse roots and their entry nodes; chead/cid/cnext are keyed by those addresses.
        for u, entries in case["corpses"].items():
            root = m.alloc(8)
            block = self.lbl2addr.get(u)
            if block is None:
                block = m.alloc(0x70)
                self.lbl2addr[u] = block
                self.addr2lbl[block] = u
            m.w32(block + 0x60, root)
            self.lbl2addr[f"root_{u}"] = root
            self.addr2lbl[root] = f"root_{u}"
            for entry in entries:
                node = m.alloc(8)
                self.lbl2addr[entry["node"]] = node
                self.addr2lbl[node] = entry["node"]
            if entries:
                self.chead_script[root] = self.lbl2addr[entries[0]["node"]]
            for index, entry in enumerate(entries):
                self.cid_script[entry["node"]] = entry["id"]
                following = entries[index + 1]["node"] if index + 1 < len(entries) else None
                self.cnext_script[entry["node"]] = self.lbl2addr.get(following, 0)

        # the chain itself and its links through +0x4a8 (T in the chain reuses T's object).
        addresses = []
        for node in case["chain"]:
            if node == "T":
                addresses.append(t)
            else:
                block = m.alloc(0x4B0)
                self.lbl2addr[node] = block
                self.addr2lbl[block] = node
                addresses.append(block)
        for i, addr in enumerate(addresses):
            m.w32(addr + 0x4A8, addresses[i + 1] if i + 1 < len(addresses) else 0)
        m.w32(w + 0x88, addresses[0] if addresses else 0)

        # what client_player_unit hands back per label.
        for node, u in case["units"].items():
            self.cpu_script[node] = self.lbl2addr.get(u, 0) if u else 0
        if case["u_self"] is not None:
            self.cpu_script["T"] = self.lbl2addr[case["u_self"]]
        self.field_c = dict(case["field_c"])

        # (the per-case allocs and scripts above are the only state a run depends on)

        try:
            ret = m.call(FUNC, ecx=w, edx=t, limit=2_000_000) & 0xFFFFFFFF
        except StopCase:                      # not reached in this emulator; kept for safety
            ret = None
        events = list(self.events)
        if self.stopped:
            cut = next(i for i, ev in enumerate(events) if ev[0] == "fatal") + 1
            events = events[:cut]             # drop whatever the fall-through recorded after it
            ret = None
        return {"ret": ret, "events": events, "stopped": self.stopped,
                "eip": m.mu.reg_read(UC_X86_REG_EIP)}


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = plan(case, mutation)
        if not got["stopped"] and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
        if got["ret"] != expected["ret"]:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} ret: got={got['ret']!r} want={expected['ret']!r}"
        g, w = got["events"], expected["events"]
        if len(g) != len(w):
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} events length: got={len(g)} want={len(w)}"
        for index in range(len(w)):
            if g[index] != w[index]:
                return f"case {number} FUN_{FUNC:08x} inputs={case!r} event {index}: got={g[index]!r} want={w[index]!r}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()