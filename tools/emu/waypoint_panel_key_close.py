# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049cec0 (a message on the waypoint panel asks to travel and shuts it) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python waypoint_panel_key_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049cec0

`FUN_0049cec0` (0x49cec0..0x49cf40, 131 bytes) takes one stack argument, a message record, and returns with `ret 4`.
menu.md:52-58 puts UI id 0x14 on the waypoint panel, so these are that panel's rows.

    if (record[0x4] == 0x102 && record[0x8] == 9) || (record[0x4] == 0x104 && record[0x8] == 0x73):
        goto untouched                                   ; no field moves, nothing sent, no notify
    if DAT_0x7bf085 == 0:                                 ; the panel has not asked to travel yet
        player = FUN_00463dd0()                           ; client_player; a null result ends it here
        target = FUN_00463dd0()                           ; called a second time, same function
        room   = FUN_00620bb0(target)                     ; the unit's room; must be non-zero
        if room != 0:
            FUN_004786a0(CL = 0x49, EDX = DAT_0x7bf07d, push 0)   ; act1-end.md "C->S 0x49"
            DAT_0x7bf085 = 1
    FUN_00455f20(0x14, 1, 1)                              ; UI id from menu.md, action 1, one stack dword
    record[0x18] = 1; record[0x1c] = 0; FUN_00420290(record)

The send block is `FUN_0049cf50`'s body instruction for instruction (0x49cf50..0x49cf87), and that function is the
waypoint panel's close: the case-0x14 branch at 0x455d16 installs this same five-record table and then calls it.

Two message numbers leave the record untouched, each with one wParam (9 on 0x102, 0x73 on 0x104). d2win-messages.md
notes that its numbers are Windows' WM_ and VK_ values by their documented numbers; this oracle asserts those two
pairs and leaves any wider reading of the numbering to the docs.

```sh
cd tools/emu
.venv/bin/python waypoint_panel_key_close.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x49CEC0

CLIENT_PLAYER = 0x463DD0      # returns the player unit or 0, and takes no argument (depth 0)
UNIT_ROOM = 0x620BB0          # ECX not read, the pushed pointer is its argument (ret 4, depth 1)
PACKET_SEND = 0x4786A0        # CL a command byte, EDX an object id, one stack dword (depth 1)
UI_TOGGLE = 0x455F20          # ECX an id, EDX an action, one stack dword (depth 1)
NOTIFY = 0x420290             # receives the record pointer (depth 1)

ENTERED = 0x7BF085            # the panel's "has asked to travel" flag; read at entry, set on the send path
WAYPOINT_OBJECT = 0x7BF07D    # the object id the send carries in EDX
TAB_WPARAM = 9                # wParam of the pair that leaves the record untouched
SYS_KEY_WPARAM = 0x73         # likewise for message 0x104

MESSAGE_TAB = 0x102           # the two numbers that leave the record untouched
MESSAGE_SYS = 0x104
TRAVEL_PACKET = 0x49          # act1-end.md: {u8 command, u32 object id, u16 level id, u16 pad}
PACKET_LEVEL = 0              # the dword this path pushes; act1-end.md's field table calls it the level id
WAYPOINT_UI = 0x14            # menu.md:52-58; UI 0x14 is the waypoint panel
SHUT_ACTION = 1               # FUN_00455f20's EDX on this path
STACK_ARG = 1                 # the dword it pushes for that call

PLAYER_ONE = 0x500000         # stand-ins for the two client_player results, to tell the calls apart
PLAYER_TWO = 0x501234
ROOM_POINTER = 0x600000

MESSAGE_FIELD = 0x4           # the record's message number
WPARAM_FIELD = 0x8            # its wParam
FIELD_FLAG = 0x18             # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C           # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16          # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                 # watched record size
SENTINEL = 0xCAFE_BABE        # what each watched word holds before the call


class CaseFailure(Exception):
    pass


def wants_early_exit(message, wparam, mutation=None):
    """True when this message leaves the record alone."""
    if mutation == "filter_drops_wparam":
        return message in (MESSAGE_TAB, MESSAGE_SYS)
    return (message == MESSAGE_TAB and wparam == TAB_WPARAM) or (message == MESSAGE_SYS and wparam == SYS_KEY_WPARAM)


def want(message, wparam, entered, player_ok, room_ok, obj_id, mutation=None):
    """Which calls run, what the travel flag ends up at and what the record holds."""
    if wants_early_exit(message, wparam, mutation=mutation):
        return {"trace": (), "entered_after": entered, "flag": SENTINEL, "result": SENTINEL}

    gate = True if mutation == "gate_dropped" else not entered
    have_player = True if mutation == "player_check_dropped" else player_ok
    second_lookup = not (mutation == "second_lookup_skipped")
    have_room = True if mutation == "room_check_dropped" else room_ok

    trace = []
    sent = False
    if gate:
        trace.append(("client_player",))
        if have_player:
            if second_lookup:
                trace.append(("client_player",))
            target = PLAYER_TWO if second_lookup else PLAYER_ONE
            trace.append(("unit_room", target))
            if have_room:
                code = TRAVEL_PACKET + 1 if mutation == "packet_code_off" else TRAVEL_PACKET
                value = entered if mutation == "packet_value_is_flag" else obj_id
                trace.append(("packet", code, value, PACKET_LEVEL))
                sent = True

    if not (mutation == "panel_dropped"):
        action = SHUT_ACTION if mutation != "panel_action_zero" else 0
        trace.append(("panel", WAYPOINT_UI, action, STACK_ARG))
        if not (mutation == "notify_dropped"):
            trace.append(("notify", OFFSET_IN_BLOCK))

    return {"trace": tuple(trace), "entered_after": 1 if sent else entered,
            "flag": SENTINEL if mutation == "handled_write_dropped" else 1,
            "result": 1 if mutation == "result_stored_one" else 0}


def check_case(exe, message, wparam, entered, player_ok, room_ok, obj_id, mutation=None):
    machine = emu.Emu(exe)
    trace = []
    state = {"calls": 0}

    def on_client_player(e):
        state["calls"] += 1
        trace.append(("client_player",))
        if not player_ok:
            return 0
        return PLAYER_ONE if state["calls"] == 1 else PLAYER_TWO

    def on_unit_room(e):
        trace.append(("unit_room", e.arg(0)))
        return ROOM_POINTER if room_ok else 0

    def on_packet(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        trace.append(("packet", ecx & 0xFF, edx, e.arg(0)))
        return 0

    def on_panel(e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        trace.append(("panel", ecx, edx, e.arg(0)))
        return 0

    def on_notify(e):
        trace.append(("notify", e.arg(0) - block))
        return 0

    machine.w32(ENTERED, entered & 0xFF)
    machine.w32(WAYPOINT_OBJECT, obj_id)
    block = machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
    rec = block + OFFSET_IN_BLOCK
    machine.mu.mem_write(block, SENTINEL.to_bytes(4, "little") * ((OFFSET_IN_BLOCK + REC_SIZE) // 4))
    machine.mu.mem_write(rec + MESSAGE_FIELD, message.to_bytes(4, "little"))
    machine.mu.mem_write(rec + WPARAM_FIELD, wparam.to_bytes(4, "little"))
    for address, handler, depth in ((CLIENT_PLAYER, on_client_player, 0), (UNIT_ROOM, on_unit_room, 1),
                                    (PACKET_SEND, on_packet, 1), (UI_TOGGLE, on_panel, 1),
                                    (NOTIFY, on_notify, 1)):
        machine.hook(address, handler, depth)

    label = f"msg {message:#x} wParam {wparam:#x} entered {entered} player {player_ok} room {room_ok} id {obj_id:#x}"
    try:
        machine.call(FUNC, rec, limit=400)
    except emu.UcError as err:
        raise CaseFailure(f"{label}: faulted: {err}") from None
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: did not return")

    got = {"trace": tuple(trace), "entered_after": machine.r32(ENTERED),
           "flag": machine.r32(rec + FIELD_FLAG), "result": machine.r32(rec + FIELD_RESULT)}
    expected = want(message, wparam, entered, player_ok, room_ok, obj_id, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {expected[field]!r}" for field in expected if got[field] != expected[field]]
    if problems:
        raise CaseFailure(f"{label}: " + "; ".join(problems))


def build_sweep(count):
    """A first slice to run plainly, then the wider product the mutants have to fail on."""
    messages = (MESSAGE_TAB, MESSAGE_SYS, 0x201)
    wparams = (TAB_WPARAM, SYS_KEY_WPARAM, 5)
    states = [(entered, player_ok, room_ok) for entered in (0, 1) for player_ok in (True, False)
              for room_ok in (True, False)]
    obj_ids = (0x4A2E, 0x9F31)
    cases = [(message, wparam, entered, player_ok, room_ok, obj_id)
             for message in messages for wparam in wparams for entered, player_ok, room_ok in states
             for obj_id in obj_ids]
    return cases[:count], cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=16)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    cases, sweep = build_sweep(args.count)
    for case in cases:
        check_case(exe, *case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} waypoint_panel_key_close")

    if args.mutation_check:
        mutants = [
            ("mutant takes the two numbers as any message", "filter_drops_wparam"),
            ("mutant ignores the travel flag", "gate_dropped"),
            ("mutant walks on with a null player", "player_check_dropped"),
            ("mutant asks for the room of one result only", "second_lookup_skipped"),
            ("mutant sends with no room", "room_check_dropped"),
            ("mutant sends under a different command byte", "packet_code_off"),
            ("mutant sends the flag instead of the object id", "packet_value_is_flag"),
            ("mutant shuts the panel with action 0", "panel_action_zero"),
            ("mutant drops the panel call", "panel_dropped"),
            ("mutant leaves the handled flag at its sentinel", "handled_write_dropped"),
            ("mutant stores 1 in the result field", "result_stored_one"),
            ("mutant drops the notify call", "notify_dropped"),
        ]
        for label, mutation in mutants:
            hit = False
            for case in sweep:
                try:
                    check_case(exe, *case, mutation=mutation)
                except CaseFailure as err:
                    print(f"{label}: caught - {err}")
                    hit = True
                    break
            if not hit:
                raise SystemExit(f"{label} was not caught on any of the {len(sweep)} sweep cases")
        print("mutants ok")


if __name__ == "__main__":
    main()