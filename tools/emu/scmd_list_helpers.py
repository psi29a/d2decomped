# SPDX-License-Identifier: GPL-3.0-or-later
"""Run six game.exe 1.14d SOURCE/SCMD.CPP TSList helpers in Unicorn.

    uv run python scmd_list_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_006c4040 (ECX = link, stack0 = linkoffset, ret 4): TSLink next-link
  address; if link->next < 0 returns ~link->next (decoded terminator), else
  if linkoffset < 0 derives linkoffset = link - link->prev->next and returns
  link->next + linkoffset.
- FUN_006c4160 (ECX = list, stack0 = node, ret 4): returns node when non-null,
  else list + 4 (the embedded terminator link).
- FUN_006c4230 (ECX = list, stack0 = node, ret 4): takes link = node or
  list + 4; returns link->next when (int)link->next > 0, else 0.
- FUN_006c4290 (ECX = list, stack0 = node, ret 4): takes link = node or
  list + 4; when link->prev != 0, unlinks it (decoding ~next for the
  terminator) and zeroes link->prev and link->next.
- FUN_006c4380 (ECX = list, stack0 = node, ret 4): returns *(node + 4) when
  node != 0, else *(list + 8), without masking the terminator bit.
- FUN_006c43f0 (ECX = list, ret 0): unlinks every node while (int)*(list + 8)
  > 0, zeroing each node's prev/next and restoring the empty terminator loop.

All six functions have zero callees; nothing is hooked. d2d is not compared.
"""
import argparse
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EIP

if not __debug__:
    sys.exit("scmd_list_helpers.py requires assertions; do not use python -O")

CALL_LIMIT = 200000
MASK32 = 0xFFFFFFFF


def call_native(engine, addr, *args, **kwargs):
    """Run one native function and require it to reach emu.RET_MAGIC."""
    got = engine.call(addr, *args, limit=CALL_LIMIT, **kwargs)
    eip = engine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise RuntimeError(f"call {addr:#x} stopped at {eip:#x} before RET_MAGIC")
    return got


def make_list(engine, nodes=(), link_offset=0):
    """Build a TSList (+0 link_offset, +4 term.prev, +8 term.next) with linked nodes."""
    lst = engine.alloc(0x10)
    term = lst + 4
    inv_term = (~term) & MASK32
    engine.w32(lst + 0x00, link_offset & MASK32)
    if not nodes:
        engine.w32(term + 0x00, term)
        engine.w32(term + 0x04, inv_term)
        return lst, term, inv_term

    engine.w32(term + 0x00, nodes[-1] + link_offset)
    engine.w32(term + 0x04, nodes[0])
    for idx, node in enumerate(nodes):
        link = node + link_offset
        prev_link = term if idx == 0 else nodes[idx - 1] + link_offset
        next_val = inv_term if idx == len(nodes) - 1 else nodes[idx + 1]
        engine.w32(link + 0x00, prev_link)
        engine.w32(link + 0x04, next_val)
    return lst, term, inv_term


def check_next_link(engine):
    """FUN_006c4040: decodes ~term on negative next, else adds explicit or derived linkoffset."""
    cases = 0
    node0 = engine.alloc(0x40)
    node1 = engine.alloc(0x40)
    _, term, _ = make_list(engine, (node0, node1), link_offset=0)

    # 1. Explicit linkoffset == 0 and > 0.
    assert call_native(engine, 0x6C4040, 0, ecx=node0) == node1
    assert call_native(engine, 0x6C4040, 0x10, ecx=node0) == node1 + 0x10
    cases += 2

    # 2. Negative next (~term): returns decoded terminator regardless of linkoffset.
    assert call_native(engine, 0x6C4040, 0, ecx=node1) == term
    assert call_native(engine, 0x6C4040, (-1) & MASK32, ecx=node1) == term
    cases += 2

    # 3. Negative linkoffset (-1) derives offset from link - prev->next (both 0 and 0x10),
    # while explicit linkoffset == 0 on a non-zero-offset list still uses 0.
    assert call_native(engine, 0x6C4040, (-1) & MASK32, ecx=node0) == node1
    node2 = engine.alloc(0x40)
    node3 = engine.alloc(0x40)
    make_list(engine, (node2, node3), link_offset=0x10)
    assert call_native(engine, 0x6C4040, (-1) & MASK32, ecx=node2 + 0x10) == node3 + 0x10
    assert call_native(engine, 0x6C4040, 0, ecx=node2 + 0x10) == node3
    cases += 3

    return cases


def check_link_or_term(engine):
    """FUN_006c4160: returns node when non-null, else list + 4."""
    cases = 0
    lst = engine.alloc(0x10)
    node = engine.alloc(0x40)

    assert call_native(engine, 0x6C4160, 0, ecx=lst) == lst + 4
    assert call_native(engine, 0x6C4160, node, ecx=lst) == node
    cases += 2
    return cases


def check_next_node(engine):
    """FUN_006c4230: next node for link (or list+4 when null), 0 when next <= 0."""
    cases = 0
    lst_empty, _, _ = make_list(engine, ())
    assert call_native(engine, 0x6C4230, 0, ecx=lst_empty) == 0
    cases += 1

    node0 = engine.alloc(0x40)
    node1 = engine.alloc(0x40)
    lst, _, _ = make_list(engine, (node0, node1))
    assert call_native(engine, 0x6C4230, 0, ecx=lst) == node0
    assert call_native(engine, 0x6C4230, node0, ecx=lst) == node1
    assert call_native(engine, 0x6C4230, node1, ecx=lst) == 0
    cases += 3

    # Unlinked node with next == 0 also returns 0.
    unlinked = engine.alloc(0x40)
    engine.w32(unlinked + 0x00, 0)
    engine.w32(unlinked + 0x04, 0)
    assert call_native(engine, 0x6C4230, unlinked, ecx=lst) == 0
    cases += 1
    return cases


def check_unlink_node(engine):
    """FUN_006c4290: unlinks node (or terminator when null) and zeroes its prev/next."""
    cases = 0

    # 1. Unlinked node (prev == 0): no-op.
    unlinked = engine.alloc(0x40)
    engine.w32(unlinked + 0x00, 0)
    engine.w32(unlinked + 0x04, 0x12345678)
    lst0, _, _ = make_list(engine, ())
    call_native(engine, 0x6C4290, unlinked, ecx=lst0)
    assert engine.r32(unlinked + 0x04) == 0x12345678
    cases += 1

    # 2. Unlink middle node from 3-node list.
    node0 = engine.alloc(0x40)
    node1 = engine.alloc(0x40)
    node2 = engine.alloc(0x40)
    lst, term, inv_term = make_list(engine, (node0, node1, node2))
    call_native(engine, 0x6C4290, node1, ecx=lst)
    assert engine.r32(node1 + 0x00) == 0 and engine.r32(node1 + 0x04) == 0
    assert engine.r32(node0 + 0x04) == node2 and engine.r32(node2 + 0x00) == node0
    cases += 1

    # 3. Unlink tail node (next == ~term): terminator prev updates to node0.
    call_native(engine, 0x6C4290, node2, ecx=lst)
    assert engine.r32(node2 + 0x00) == 0 and engine.r32(node2 + 0x04) == 0
    assert engine.r32(node0 + 0x04) == inv_term and engine.r32(term + 0x00) == node0
    cases += 1

    # 4. Null argument unlinks the empty list's terminator (list + 4), zeroing it.
    lst_empty, term_empty, _ = make_list(engine, ())
    call_native(engine, 0x6C4290, 0, ecx=lst_empty)
    assert engine.r32(term_empty + 0x00) == 0 and engine.r32(term_empty + 0x04) == 0
    cases += 1
    return cases


def check_raw_next(engine):
    """FUN_006c4380: returns *(node + 4) when node != 0, else *(list + 8), raw."""
    cases = 0
    lst_empty, _, inv_empty = make_list(engine, ())
    assert call_native(engine, 0x6C4380, 0, ecx=lst_empty) == inv_empty
    cases += 1

    node0 = engine.alloc(0x40)
    node1 = engine.alloc(0x40)
    lst, _, inv_term = make_list(engine, (node0, node1))
    assert call_native(engine, 0x6C4380, 0, ecx=lst) == node0
    assert call_native(engine, 0x6C4380, node0, ecx=lst) == node1
    assert call_native(engine, 0x6C4380, node1, ecx=lst) == inv_term
    cases += 3
    return cases


def check_unlink_all(engine):
    """FUN_006c43f0: unlinks every node without freeing, restoring empty terminator."""
    cases = 0

    # 1. Empty list stays empty.
    lst_empty, term_empty, inv_empty = make_list(engine, ())
    call_native(engine, 0x6C43F0, ecx=lst_empty)
    assert engine.r32(term_empty + 0x00) == term_empty
    assert engine.r32(term_empty + 0x04) == inv_empty
    cases += 1

    # 2. Single-node list.
    single = engine.alloc(0x40)
    lst1, term1, inv1 = make_list(engine, (single,))
    call_native(engine, 0x6C43F0, ecx=lst1)
    assert engine.r32(single + 0x00) == 0 and engine.r32(single + 0x04) == 0
    assert engine.r32(term1 + 0x00) == term1 and engine.r32(term1 + 0x04) == inv1
    cases += 1

    # 3. Three-node list.
    nodes = [engine.alloc(0x40) for _ in range(3)]
    lst3, term3, inv3 = make_list(engine, nodes)
    call_native(engine, 0x6C43F0, ecx=lst3)
    for node in nodes:
        assert engine.r32(node + 0x00) == 0 and engine.r32(node + 0x04) == 0
    assert engine.r32(term3 + 0x00) == term3 and engine.r32(term3 + 0x04) == inv3
    cases += 1
    return cases


CHECKS = (
    ("FUN_006c4040", 0x6C4040, check_next_link),
    ("FUN_006c4160", 0x6C4160, check_link_or_term),
    ("FUN_006c4230", 0x6C4230, check_next_node),
    ("FUN_006c4290", 0x6C4290, check_unlink_node),
    ("FUN_006c4380", 0x6C4380, check_raw_next),
    ("FUN_006c43f0", 0x6C43F0, check_unlink_all),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_006c4040": (
        (0x6C4048, b"\x7d", b"\x7c"),
        (0x6C4055, b"\x7d", b"\x7f"),
        (0x6C4040, None, b"\x33\xc0\xc2\x04\x00"),
    ),
    "FUN_006c4160": (
        (0x6C416C, b"\x04", b"\x08"),
        (0x6C4160, None, b"\x33\xc0\xc2\x04\x00"),
    ),
    "FUN_006c4230": (
        (0x6C423C, b"\x04", b"\x08"),
        (0x6C4245, b"\x9e", b"\x9f"),
        (0x6C4230, None, b"\x33\xc0\xc2\x04\x00"),
    ),
    "FUN_006c4290": (
        (0x6C429C, b"\x04", b"\x00"),
        (0x6C42C2, b"\x00", b"\x01"),
        (0x6C4290, None, b"\xc2\x04\x00"),
    ),
    "FUN_006c4380": (
        (0x6C438C, b"\x04", b"\x00"),
        (0x6C4393, b"\x08", b"\x04"),
        (0x6C4380, None, b"\x33\xc0\xc2\x04\x00"),
    ),
    "FUN_006c43f0": (
        (0x6C441D, b"\x00", b"\x01"),
        (0x6C4428, b"\xeb\xc8", b"\x90\x90"),
        (0x6C43F0, None, b"\xc3"),
    ),
}


def run_check(executable, check, patches=()):
    """Run one check in a fresh emulator after applying byte patches; return its case count."""
    engine = emu.Emu(exe=executable)
    for address, _, broken in patches:
        engine.mu.mem_write(address, broken)
        engine.mu.ctl_remove_cache(address, address + len(broken))
    return check(engine)


def main():
    """Run every check, or with --mutation-check require each patched target to fail."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", required=True, help="local game.exe 1.14d")
    parser.add_argument("--mutation-check", action="store_true", help="require every patched target to fail")
    options = parser.parse_args()
    if not options.mutation_check:
        total = 0
        for name, _, check in CHECKS:
            cases = run_check(options.exe, check)
            total += cases
            print(f"ok: {name}: {cases} cases")
        print(f"ok: {total} cases over {len(CHECKS)} functions")
        return
    caught = 0
    pristine = emu.Emu(exe=options.exe)
    for name, _, check in CHECKS:
        run_check(options.exe, check)
        for address, original, _ in MUTATIONS[name]:
            assert original is None or pristine.read(address, len(original)) == original, hex(address)
        for patch in MUTATIONS[name]:
            try:
                run_check(options.exe, check, (patch,))
            except AssertionError:
                caught += 1
                print(f"mutation {name} @{patch[0]:x}: caught")
            except RuntimeError as fault:
                raise SystemExit(f"mutation {name} @{patch[0]:x}: emulator fault, not a check failure: {fault}") from None
            except SystemExit as stop:
                if str(stop).startswith("emu:"):
                    raise SystemExit(f"mutation {name} @{patch[0]:x}: emulator fault, not a check failure: {stop}") from None
                caught += 1
                print(f"mutation {name} @{patch[0]:x}: caught")
            else:
                raise SystemExit(f"mutation {name} @{patch[0]:x}: NOT caught")
    print(f"ok: {caught} target mutations caught")


if __name__ == "__main__":
    main()
