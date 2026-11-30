# SPDX-License-Identifier: GPL-3.0-or-later
"""Run five game.exe 1.14d Src/ChatDlg.cpp helpers in the emulator on synthetic state.

    uv run python chatdlg_helpers.py --exe /path/to/Game.exe [--mutation-check]

Runs game.exe's own code for:
- FUN_0043e310 (EAX = colour, ECX = text, ret 0): calls FUN_0043e250(text,
  colour); on null returns without modifying queue; otherwise appends node to
  the DAT_0077bdac/DAT_0077bdb0 linked list (tail +0xc) under critical section
  0x77ae28.
- FUN_0043e5f0 and FUN_0043e610 (ECX = text, EDX = colour, ret 0): when
  DAT_0077bd8c != 0, call FUN_004fc9b0(DAT_0077bd8c, text, colour, 0, 1);
  always return 1.
- FUN_0043e630 (ECX = text, ret 0): when DAT_0077bd98 != 0, calls
  FUN_004fb6a0(DAT_0077bd98) then FUN_004fc9b0(DAT_0077bd98, text, 3, 0, 0);
  always returns 1.
- FUN_0043e660 (ret 0): reads edit-box text via FUN_004fdd90(DAT_0077bcf4);
  if non-null converts with FUN_00526f70(buf, txt, 0x1f) and enables
  DAT_0077bcec via FUN_004f96f0(DAT_0077bcec, len >= 1); if null passes 0.

Hooked, not claimed: FUN_0043e250, FUN_004fc9b0, FUN_004fb6a0, FUN_004fdd90,
FUN_00526f70, FUN_004f96f0. Their arguments and call order are recorded and
asserted. d2d is not compared.
"""
import argparse
import sys

import emu

if not __debug__:
    sys.exit("chatdlg_helpers.py requires assertions; do not use python -O")

QUEUE_HEAD = 0x77BDAC
QUEUE_TAIL = 0x77BDB0
CHAT_BOX = 0x77BD8C
CHANNEL_BOX = 0x77BD98
EDIT_BOX = 0x77BCF4
OK_BUTTON = 0x77BCEC
CALL_LIMIT = 100000


def check_queue_enqueue(engine):
    """FUN_0043e310: null node is a no-op; first node sets head/tail; second links tail+0xc."""
    node_ret = [0]
    calls = []
    engine.hook(0x43E250, lambda m: (calls.append(("alloc", m.arg(0), m.arg(1))), node_ret[0])[1], 2)

    node1 = engine.alloc(0x10)
    node2 = engine.alloc(0x10)
    engine.w32(node1 + 0x0C, 0xDEADBEEF)
    engine.w32(node2 + 0x0C, 0xCAFEBABE)

    cases = 0
    # 1. Allocator returns 0 -> queue stays empty.
    calls.clear()
    engine.w32(QUEUE_HEAD, 0)
    engine.w32(QUEUE_TAIL, 0)
    node_ret[0] = 0
    engine.call(0x43E310, ecx=0x20001000, regs={"eax": 4}, limit=CALL_LIMIT)
    assert (calls, engine.r32(QUEUE_HEAD), engine.r32(QUEUE_TAIL)) == ([("alloc", 0x20001000, 4)], 0, 0)
    cases += 1

    # 2. First node -> head = tail = node1.
    calls.clear()
    node_ret[0] = node1
    engine.call(0x43E310, ecx=0x20001000, regs={"eax": 4}, limit=CALL_LIMIT)
    assert (calls, engine.r32(QUEUE_HEAD), engine.r32(QUEUE_TAIL)) == ([("alloc", 0x20001000, 4)], node1, node1)
    cases += 1

    # 3. Second node -> head stays node1, node1+0xc = node2, tail = node2.
    calls.clear()
    node_ret[0] = node2
    engine.call(0x43E310, ecx=0x20002000, regs={"eax": 7}, limit=CALL_LIMIT)
    assert (calls, engine.r32(QUEUE_HEAD), engine.r32(QUEUE_TAIL), engine.r32(node1 + 0x0C)) == (
        [("alloc", 0x20002000, 7)],
        node1,
        node2,
        node2,
    )
    cases += 1
    return cases


def check_append_callbacks(engine):
    """FUN_0043e5f0 and FUN_0043e610: dispatch to FUN_004fc9b0 iff DAT_0077bd8c != 0, return 1."""
    calls = []
    engine.hook(
        0x4FC9B0,
        lambda m: (
            calls.append((
                "add",
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                m.arg(0),
                m.arg(1),
                m.arg(2),
            )),
            0,
        )[1],
        3,
    )

    cases = 0
    for addr in (0x43E5F0, 0x43E610):
        # Null chat box -> no call, returns 1.
        calls.clear()
        engine.w32(CHAT_BOX, 0)
        got = engine.call(addr, ecx=0x20001111, edx=5, limit=CALL_LIMIT)
        assert (got, calls) == (1, []), (hex(addr), got, calls)
        cases += 1

        # Non-null chat box -> calls FUN_004fc9b0(box, text, colour, 0, 1), returns 1.
        calls.clear()
        engine.w32(CHAT_BOX, 0x30001000)
        got = engine.call(addr, ecx=0x20001111, edx=5, limit=CALL_LIMIT)
        assert (got, calls) == (1, [("add", 0x30001000, 0x20001111, 5, 0, 1)]), (hex(addr), got, calls)
        cases += 1
    return cases


def check_channel_replace(engine):
    """FUN_0043e630: when DAT_0077bd98 != 0, clears via FUN_004fb6a0 then adds (3, 0, 0); returns 1."""
    calls = []
    engine.hook(0x4FB6A0, lambda m: (calls.append(("clear", m.mu.reg_read(emu.UC_X86_REG_ECX))), 0)[1], 0)
    engine.hook(
        0x4FC9B0,
        lambda m: (
            calls.append((
                "add",
                m.mu.reg_read(emu.UC_X86_REG_ECX),
                m.mu.reg_read(emu.UC_X86_REG_EDX),
                m.arg(0),
                m.arg(1),
                m.arg(2),
            )),
            0,
        )[1],
        3,
    )

    cases = 0
    calls.clear()
    engine.w32(CHANNEL_BOX, 0)
    got = engine.call(0x43E630, ecx=0x20002222, limit=CALL_LIMIT)
    assert (got, calls) == (1, [])
    cases += 1

    calls.clear()
    engine.w32(CHANNEL_BOX, 0x30002000)
    got = engine.call(0x43E630, ecx=0x20002222, limit=CALL_LIMIT)
    assert (got, calls) == (
        1,
        [("clear", 0x30002000), ("add", 0x30002000, 0x20002222, 3, 0, 0)],
    ), (got, calls)
    cases += 1
    return cases


def check_ok_button_enable(engine):
    """FUN_0043e660: enables DAT_0077bcec iff edit-box text is non-null and converts to len >= 1."""
    edit_txt = [0]
    conv_bytes = [b"\x00"]
    calls = []

    engine.hook(0x4FDD90, lambda m: (calls.append(("text", m.mu.reg_read(emu.UC_X86_REG_ECX))), edit_txt[0])[1], 0)

    def convert(machine):
        dst = machine.mu.reg_read(emu.UC_X86_REG_ECX)
        src = machine.mu.reg_read(emu.UC_X86_REG_EDX)
        limit = machine.arg(0)
        calls.append(("conv", src, limit))
        machine.mu.mem_write(dst, conv_bytes[0])
        return 0

    engine.hook(0x526F70, convert, 1)
    engine.hook(
        0x4F96F0,
        lambda m: (
            calls.append(("enable", m.mu.reg_read(emu.UC_X86_REG_ECX), m.mu.reg_read(emu.UC_X86_REG_EDX))),
            0,
        )[1],
        0,
    )

    engine.w32(EDIT_BOX, 0x30003000)
    engine.w32(OK_BUTTON, 0x30004000)

    cases = 0
    # 1. Null edit-box text -> enable(0), no conversion.
    calls.clear()
    edit_txt[0] = 0
    engine.call(0x43E660, limit=CALL_LIMIT)
    assert calls == [("text", 0x30003000), ("enable", 0x30004000, 0)], calls
    cases += 1

    # 2. Non-null text converting to empty string -> enable(0).
    calls.clear()
    edit_txt[0] = 0x20005000
    conv_bytes[0] = b"\x00"
    engine.call(0x43E660, limit=CALL_LIMIT)
    assert calls == [("text", 0x30003000), ("conv", 0x20005000, 0x1F), ("enable", 0x30004000, 0)], calls
    cases += 1

    # 3. Non-null text converting to non-empty string -> enable(1).
    calls.clear()
    conv_bytes[0] = b"hi\x00"
    engine.call(0x43E660, limit=CALL_LIMIT)
    assert calls == [("text", 0x30003000), ("conv", 0x20005000, 0x1F), ("enable", 0x30004000, 1)], calls
    cases += 1
    return cases


CHECKS = (
    ("FUN_0043e310", 0x43E310, check_queue_enqueue),
    ("FUN_0043e5f0/0043e610", 0x43E5F0, check_append_callbacks),
    ("FUN_0043e630", 0x43E630, check_channel_replace),
    ("FUN_0043e660", 0x43E660, check_ok_button_enable),
)

# One real defect per target: (address, original bytes, broken bytes).
MUTATIONS = {
    "FUN_0043e310": (
        (0x43E33F, b"\x0c", b"\x08"),
        (0x43E310, None, b"\xc3"),
    ),
    "FUN_0043e5f0/0043e610": (
        (0x43E5FF, b"\x01", b"\x00"),
        (0x43E61F, b"\x01", b"\x00"),
        (0x43E5F0, None, b"\x31\xc0\xc3"),
        (0x43E610, None, b"\x31\xc0\xc3"),
    ),
    "FUN_0043e630": (
        (0x43E64D, b"\x03", b"\x04"),
        (0x43E630, None, b"\x31\xc0\xc3"),
    ),
    "FUN_0043e660": (
        (0x43E679, b"\x1f", b"\x1e"),
        (0x43E6A1, b"\x01", b"\x00"),
        (0x43E660, None, b"\xc3"),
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
        print(f"ok: {total} cases over {len(CHECKS)} checks")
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
