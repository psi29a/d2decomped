#!/usr/bin/env python3
"""Battle.net connect step `FUN_0043bf60` under Unicorn, against game.exe.

The frontend screen loop drives the Battle.net connection with one call of this
function per frame (frontend-char-enter.md, bnet-login-screen.md). With no
argument and a plain result: with DAT_0077abf0 zero it returns 0 having touched
nothing; with the step flag DAT_0077ac0c already set it reports line 0x128 and
exits -1. Otherwise it sets DAT_0077ac0c and DAT_00779da4 to 1, zeroes the
connect-aborted global through sevt_connect_aborted_set (FUN_0042fa20), logs the
banner through OutputDebugStringA, closes the realm connection (FUN_00449ad0)
and calls the interface method at +0x10. A zero answer raises the
{code 0, text 0} bnet_message_box and returns its result; a nonzero one clears
DAT_0077ac08, raises the connecting box (FUN_00437550) and hands FUN_004fa590
the table 0x4374f0. With the cancel flag DAT_0077ac04 set it sets DAT_007795f4,
frees the popups (FUN_0042f880), calls +0x10 again and returns 0; without it the
message type from +0x4c gates: 0x66 takes the error entry (free the popups, the
method at +0x28 writes a {code, text} pair that goes to bnet_message_box when
its code is nonzero, otherwise the method at +0x68 decides the result); anything
else tears the screen down (FUN_0042f890), hands FUN_004fa590 0x43b850 and asks
sevt_connect_aborted_get (FUN_0042fa30) - a nonzero answer, or a second +0x4c
poll that no longer says 0x65, calls +0x10, returns to the title (FUN_004336c0)
and answers 0. A 0x65 second poll asks the method at +0x48 through its out
word: a nonzero word writes "Diablo II\\UseCmdLine" = 1 and "Diablo II\\Skip To
Open" = (DAT_007795ec == 3) through FUN_004150e0, closes the renderer
(FUN_004f9030), calls +0x10, clears the step flag, passes the pointer from +0x98
to BNGatewayAccess::SaveAndUnload (FUN_00517ed0) and terminates the process
through GetCurrentProcess/TerminateProcess; a zero word with a nonzero return
takes the error entry, and with a zero return raises the {code 0x12} box.

Run:
    cd tools/emu && .venv/bin/python bnet_connect_step.py --exe ../../../deps/bin/game.exe
    cd tools/emu && .venv/bin/python bnet_connect_step.py --exe ... --mutation-check
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESP

# gaps-runs: 0043bf60
FUNC = 0x43BF60
NAME = "bnet_connect_step"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
LIMIT = 200_000

OBJ_G = 0x77ABF0                # the interface object's pointer
BUSY_G = 0x77AC0C               # the step flag: one call in flight
ACK_G = 0x77AC08                # cleared when the connect starts
SEVT1_G = 0x779DA4              # set to 1 when the connect starts
F4_G = 0x7795F4                 # set to 1 on the cancel path
CANCEL_G = 0x77AC04             # read-only inside this function
STATE_G = 0x7795EC              # the game-type word; 3 forces Skip To Open

ACK_DEFAULT = 0x2A
SEVT1_DEFAULT = 0x5C
F4_DEFAULT = 0x7E

ASSERT = 0x408090               # assert_caller_address, line word on the stack
REPORT = 0x408A60               # the internal-error report
EXIT = 0x681E09                 # the CRT exit thunk, one stack word
ABORT_SET = 0x42FA20            # sevt_connect_aborted_set
ABORT_GET = 0x42FA30            # sevt_connect_aborted_get
OUTDBG_IAT = 0x6CC200           # OutputDebugStringA's import slot
GCP_IAT = 0x6CC13C              # GetCurrentProcess's import slot
TP_IAT = 0x6CC274               # TerminateProcess's import slot
CLOSE_REALM = 0x449AD0          # closes the realm connection
CONNECT_BOX = 0x437550          # the connecting box (frontend-mainmenus.md)
SCREEN_RUN = 0x4FA590           # one stack word: the screen table
FREE_POPUPS = 0x42F880          # JMP thunk to FUN_0042F3F0, the popup free
TEARDOWN_SCREEN = 0x42F890      # tears the last screen down
MESSAGE_BOX = 0x43B9F0          # bnet_message_box: ECX a {code, text} pair
REG_WRITE = 0x4150E0            # four stack words, ret 0x10
GFX_CLOSE = 0x4F9030            # sprite-cache reset and renderer close
SAVE_UNLOAD = 0x517ED0          # BNGatewayAccess::SaveAndUnload, one stack word
TITLE = 0x4336C0                # the title (bnet-login-screen.md)

STR_EMPTY = 0x6CC837            # the internal-error's empty-string global
RETADDR = 0x43BF87              # what the assert hook hands back as "the caller"
BANNER = "------------------\nConnect to Battle.net\n------------------\n"
TABLE_CONNECTING = 0x4374F0     # the table after the connecting box
TABLE_IDLE = 0x43B850           # the ret-4 routine that tests the abort flag

OBJ_SIZE = 0xC0                 # the synthesized object covers up to +0x98
MEMBER_OFFS = {"10": 0x10, "28": 0x28, "48": 0x48,
                "4c": 0x4C, "68": 0x68, "98": 0x98}


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


class Terminated(Exception):
    """FUN_00681e09 does not return."""


def u32(value):
    return value & M32


def poll_at(case, index):
    """The scripted +0x4c answer for the call number `index`."""
    polls = case.get("polls_4c") or []
    return u32(polls[index]) if index < len(polls) else 0


class Rig:
    """The emulated game with a synthesized interface object and every helper hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.s = {}
        machine = self.machine
        # The members live in free STUB slots; registering them before the
        # machine.hook calls below keeps every slot address distinct.
        base = emu.STUB + 16 * len(machine.slots)
        self.member_slots = {key: base + 16 * index for index, key in enumerate(MEMBER_OFFS)}
        for key, addr in self.member_slots.items():
            machine.slots[addr] = (f"obj_{key}", self.on_member(key))
        for iat, name in ((OUTDBG_IAT, "on_debug_string"), (GCP_IAT, "on_get_process"),
                          (TP_IAT, "on_terminate_process")):
            machine.slots[machine.r32(iat)] = (name, getattr(self, name))
        machine.hook(ASSERT, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 1)
        machine.hook(ABORT_SET, self.on_abort_set, 0)
        machine.hook(ABORT_GET, self.on_abort_get, 0)
        machine.hook(CLOSE_REALM, self.on_close_realm, 0)
        machine.hook(CONNECT_BOX, self.on_connecting_box, 0)
        machine.hook(SCREEN_RUN, self.on_screen_run, 1)
        machine.hook(FREE_POPUPS, self.on_free_popups, 0)
        machine.hook(TEARDOWN_SCREEN, self.on_teardown_screen, 0)
        machine.hook(MESSAGE_BOX, self.on_message_box, 0)
        machine.hook(REG_WRITE, self.on_reg_write, 4)
        machine.hook(GFX_CLOSE, self.on_gfx_close, 0)
        machine.hook(SAVE_UNLOAD, self.on_save_unload, 1)
        machine.hook(TITLE, self.on_title, 0)

    # ---- the synthesized object's members --------------------------------
    def on_member(self, key):
        def run(machine):
            case = self.s["case"]
            if key == "10":
                self.s["events"].append(("member_10",))
                return (u32(case.get("start_result", 1)), 0)
            if key == "4c":
                value = poll_at(case, self.s["poll_idx"])
                self.s["poll_idx"] += 1
                self.s["events"].append(("member_4c", value))
                return (value, 0)
            ecx = machine.mu.reg_read(UC_X86_REG_ECX)
            if key == "28":
                code = u32(case.get("err_code", 0))
                text = u32(case.get("err_text", 0))
                machine.w32(ecx, code)
                machine.w32(ecx + 4, text)
                self.s["events"].append(("member_28", code, text))
                return (0, 0)
            if key == "48":
                out = u32(case.get("evt_out", 0))
                answer = u32(case.get("evt_ret", 0))
                machine.w32(ecx, out)
                self.s["events"].append(("member_48", out, answer))
                return (answer, 0)
            if key == "68":
                value = u32(case.get("member68", 1))
                self.s["events"].append(("member_68", value))
                return (value, 0)
            value = u32(case.get("member98", 0x5A17))    # 98: a pointer to save
            self.s["events"].append(("member_98", value))
            return (value, 0)
        return run

    # ---- the import thunks -------------------------------------------------
    def on_debug_string(self, machine):
        self.s["events"].append(("debug_string", machine.cstr(machine.arg(0))))
        return (0, 1)

    def on_get_process(self, machine):
        self.s["events"].append(("get_process",))
        return (u32(self.s["case"].get("proc_handle", 0x2AE7)), 0)

    def on_terminate_process(self, machine):
        self.s["events"].append(("terminate_process", machine.arg(0), machine.arg(1)))
        return (0, 2)

    # ---- the helpers -------------------------------------------------------
    def on_assert(self, machine):
        self.s["events"].append(("assert", machine.arg(0)))
        # the real assert hands back its caller's return address
        return machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))

    def on_report(self, machine):
        self.s["events"].append(("report", (machine.arg(0), machine.arg(1))))
        return 0

    def on_exit(self, machine):
        self.s["events"].append(("exit", machine.arg(0)))
        raise Terminated()

    def on_abort_set(self, machine):
        self.s["events"].append(("connect_aborted_set",))
        return 0

    def on_abort_get(self, machine):
        value = u32(self.s["case"].get("abort_get", 0))
        self.s["events"].append(("connect_aborted_get", value))
        return value

    def on_close_realm(self, machine):
        self.s["events"].append(("close_realm_connection",))
        return 0

    def on_connecting_box(self, machine):
        self.s["events"].append(("connecting_box",))
        return 0

    def on_screen_run(self, machine):
        self.s["events"].append(("screen_run", machine.arg(0)))
        return 0

    def on_free_popups(self, machine):
        self.s["events"].append(("free_popups",))
        return 0

    def on_teardown_screen(self, machine):
        self.s["events"].append(("teardown_screen",))
        return 0

    def on_message_box(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        code = machine.r32(ecx)
        text = machine.r32(ecx + 4)
        self.s["events"].append(("message_box", code, text))
        return u32(self.s["case"].get("box_result", 0))

    def on_reg_write(self, machine):
        name = machine.cstr(machine.arg(0))
        key = machine.cstr(machine.arg(1))
        self.s["events"].append(("reg_write", name, key, machine.arg(2), u32(machine.arg(3))))
        return 1

    def on_gfx_close(self, machine):
        self.s["events"].append(("renderer_close",))
        return 1

    def on_save_unload(self, machine):
        self.s["events"].append(("save_and_unload", machine.arg(0)))
        return 0

    def on_title(self, machine):
        self.s["events"].append(("title_screen",))
        return 0

    # ---- one run ------------------------------------------------------------
    def run(self, case):
        machine = self.machine
        self.s = {"case": case, "events": [], "poll_idx": 0}
        if not case.get("no_object", False):
            obj = machine.alloc(OBJ_SIZE)
            for key, addr in self.member_slots.items():
                machine.w32(obj + MEMBER_OFFS[key], addr)
            machine.w32(OBJ_G, obj)
        else:
            machine.w32(OBJ_G, 0)
        machine.w32(BUSY_G, u32(case.get("busy", 0)))
        machine.w32(ACK_G, u32(case.get("ack", ACK_DEFAULT)))
        machine.w32(SEVT1_G, u32(case.get("sevt1", SEVT1_DEFAULT)))
        machine.w32(F4_G, u32(case.get("f4", F4_DEFAULT)))
        machine.w32(CANCEL_G, u32(case.get("cancel", 0)))
        machine.w32(STATE_G, u32(case.get("state", 1)))
        try:
            result = machine.call(FUNC, limit=LIMIT)
        except Terminated:
            result = None
        readback = {name: u32(machine.r32(addr)) for name, addr in
                    (("busy", BUSY_G), ("ack", ACK_G), ("sevt1", SEVT1_G),
                     ("f4", F4_G), ("cancel", CANCEL_G))}
        return {"result": result, "events": list(self.s["events"]), "globals": readback}


def error_entry(events, globals_state, case, mutation):
    """The shared error block at 0x43c13a: free the popups, ask +0x28 for a pair."""
    events.append(("free_popups",))
    code = u32(case.get("err_code", 0))
    text = u32(case.get("err_text", 0))
    events.append(("member_28", code, text))
    globals_state["busy"] = 0
    if code != 0:
        events.append(("message_box", code, text))
        return {"result": u32(case.get("box_result", 0)), "events": events, "globals": globals_state}
    value = u32(case.get("member68", 1))
    events.append(("member_68", value))
    result = value if mutation == "bool68_raw" else (1 if value != 0 else 0)
    return {"result": u32(result), "events": events, "globals": globals_state}


def parse(case, mutation):
    """The model: which helpers run in which order and what comes back."""
    events = []
    initial = {"busy": u32(case.get("busy", 0)), "ack": u32(case.get("ack", ACK_DEFAULT)),
               "sevt1": u32(case.get("sevt1", SEVT1_DEFAULT)), "f4": u32(case.get("f4", F4_DEFAULT)),
               "cancel": u32(case.get("cancel", 0))}

    if case.get("no_object", False):
        if initial["busy"] != 0 and mutation == "obj_busy_order":
            return {"result": None,
                    "events": [("assert", 0x128), ("report", (STR_EMPTY, RETADDR)),
                               ("exit", M32)],
                    "globals": dict(initial)}
        return {"result": 0, "events": [], "globals": initial}

    if initial["busy"] != 0:
        return {"result": None,
                "events": [("assert", 0x128), ("report", (STR_EMPTY, RETADDR)), ("exit", M32)],
                "globals": initial}

    g = dict(initial)
    g["busy"] = 1
    if mutation != "sevt1_not_set":
        g["sevt1"] = 1
    events += [("connect_aborted_set",), ("debug_string", BANNER)]
    events.append(("close_realm_connection",))
    events.append(("member_10",))

    start = u32(case.get("start_result", 1))
    if start == 0:
        g["busy"] = 0
        code, text = (1, 0) if mutation == "abort_box_code_one" else (0, 0)
        events.append(("message_box", code, text))
        return {"result": u32(case.get("box_result", 0)), "events": events, "globals": g}

    if mutation != "ack_not_cleared":
        g["ack"] = 0
    events += [("connecting_box",), ("screen_run", TABLE_CONNECTING)]

    if u32(case.get("cancel", 0)) != 0:
        if mutation != "f4_not_set":
            g["f4"] = 1
        events += [("free_popups",), ("member_10",)]
        g["busy"] = 0
        return {"result": 0, "events": events, "globals": g}

    first_poll = poll_at(case, 0)
    events.append(("member_4c", first_poll))
    if first_poll == 0x66:
        return error_entry(events, g, case, mutation)

    events += [("teardown_screen",), ("screen_run", TABLE_IDLE)]
    answer = u32(case.get("abort_get", 0))
    events.append(("connect_aborted_get", answer))
    go_title = (answer == 0) if mutation == "abort_get_gate_inverted" else answer != 0
    if not go_title and mutation != "skip_second_poll":
        second = poll_at(case, 1)
        events.append(("member_4c", second))
        go_title = second != 0x65
    if go_title:
        events.append(("member_10",))
        g["busy"] = 0
        events.append(("title_screen",))
        return {"result": 0, "events": events, "globals": g}

    out = u32(case.get("evt_out", 0))
    ret = u32(case.get("evt_ret", 0))
    events.append(("member_48", out, ret))
    if out != 0:
        state = u32(case.get("state", 1))
        flag = 1 if (state == 3 or mutation == "state_flag_always_one") else 0
        keys = ["UseCmdLine", "Skip To Open"]
        if mutation == "reg_keys_swapped":
            keys.reverse()
        events += [("reg_write", "Diablo II", keys[0], 0, 1),
                   ("reg_write", "Diablo II", keys[1], 0, flag)]
        events.append(("renderer_close",))
        events.append(("member_10",))
        g["busy"] = 0
        value = u32(case.get("member98", 0x5A17))
        events.append(("member_98", value))
        events.append(("save_and_unload", 0 if mutation == "save_unload_value_lost" else value))
        handle = u32(case.get("proc_handle", 0x2AE7))
        exit_code = 1 if mutation == "terminate_code_one" else 0
        events += [("get_process",), ("terminate_process", handle, exit_code)]
        return {"result": 0, "events": events, "globals": g}

    if ret != 0:
        return error_entry(events, g, case, mutation)
    g["busy"] = 0
    code = 0x11 if mutation == "error_box_code_0x11" else 0x12
    events.append(("message_box", code, 0))
    return {"result": u32(case.get("box_result", 0)), "events": events, "globals": g}


def compare(got, want):
    """The first difference between the run and the model, or None."""
    a = None if got["result"] is None else u32(got["result"])
    b = None if want["result"] is None else u32(want["result"])
    if a != b:
        return f"result: got={a!r} want={b!r}"
    if got["events"] != list(want["events"]):
        return f"events:\n  got ={got['events']}\n  want={list(want['events'])}"
    for name in ("busy", "ack", "sevt1", "f4", "cancel"):
        if got["globals"][name] != want["globals"][name]:
            return (f"global {name}: got={got['globals'][name]:#x} "
                    f"want={want['globals'][name]:#x}")
    return None


def fixed_cases():
    """One deterministic case per gate."""
    return [
        {"no_object": True},                                        # 0: no object, nothing touched
        {"no_object": True, "busy": 3},                             # 1: the object gate comes first
        {"busy": 1},                                                 # 2: a step already in flight
        {"start_result": 0, "box_result": 5},                        # 3: the aborted-connect box
        {"start_result": 0, "cancel": 1},                            # 4: the box runs before the cancel flag is read
        {"cancel": 1, "start_result": 1},                            # 5: the cancel path
        {"polls_4c": [0x66], "err_code": 7, "err_text": 0x1234,      # 6: the error pair to the box
         "box_result": 9},
        {"polls_4c": [0x66], "err_code": 0, "member68": 5},          # 7: the error pair empty, +0x68 decides
        {"polls_4c": [0x65], "abort_get": 2},                        # 8: the aborted get sends the title
        {"polls_4c": [0x65, 0x64]},                                  # 9: a changed message type sends the title
        {"polls_4c": [0x65, 0x65], "evt_out": 0,                     # 10: the code 0x12 box
         "box_result": 6},
        {"polls_4c": [0x65, 0x65], "evt_out": 0, "evt_ret": 3,       # 11: the event's error entry via +0x68
         "err_code": 0, "member68": 2},
        {"polls_4c": [0x65, 0x65], "evt_out": 0, "evt_ret": 3,       # 12: the event's error entry with a pair
         "err_code": 4, "err_text": 0xDEAD, "box_result": 8},
        {"polls_4c": [0x65, 0x65], "evt_out": 9, "state": 3,         # 13: the registry writes, state 3
         "member98": 0x5A17, "proc_handle": 0x2AE7},
        {"polls_4c": [0x65, 0x65], "evt_out": 9, "state": 1},        # 14: the registry writes, state not 3
    ]


def random_case(rng):
    """Randomised gates, flags and member answers around each branch."""
    if rng.random() < 0.06:
        case = {"no_object": True}
        if rng.random() < 0.5:
            case["busy"] = rng.randrange(1, 4)
        return case
    if rng.random() < 0.08:
        return {"busy": rng.randrange(1, 4)}
    case = {}
    case["start_result"] = rng.choice([0, rng.randrange(0, 5)])
    if rng.random() < 0.3:
        case["cancel"] = 1
    case["polls_4c"] = [rng.choice([0x64, 0x65, 0x66, 0x67, 0]) for _ in range(2)]
    if rng.random() < 0.35:
        case["abort_get"] = rng.randrange(1, 4)
    case["evt_out"] = rng.choice([0, rng.randrange(1, 8)])
    case["evt_ret"] = rng.randrange(0, 4)
    case["err_code"] = rng.choice([0, rng.randrange(1, 5)])
    case["err_text"] = rng.randrange(0x1000, 0x700000)
    case["member68"] = rng.choice([0, 1, rng.randrange(2, 300)])
    case["member98"] = rng.randrange(0, 0x100000)
    case["state"] = 3 if rng.random() < 0.4 else rng.randrange(0, 100)
    case["box_result"] = rng.randrange(0, 300)
    case["proc_handle"] = rng.randrange(0x100, 0x10000)
    if rng.random() < 0.3:
        case["ack"] = rng.randrange(1, 256)
    if rng.random() < 0.3:
        case["sevt1"] = rng.randrange(1, 256)
    if rng.random() < 0.3:
        case["f4"] = rng.randrange(1, 256)
    return case


def check(rig, seed, count, mutation=None):
    """The fixed cases and then the random ones; returns the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(count)]
    for index, case in enumerate(cases):
        got = rig.run(case)
        want_model = parse(case, mutation)
        difference = compare(got, want_model)
        if difference:
            return f"case {index} {case!r} {difference}"
    return None


MUTATIONS = [
    "obj_busy_order",           # the object gate checked after the step flag
    "abort_box_code_one",       # the aborted-connect box's code 0 -> 1
    "error_box_code_0x11",      # the empty-event box's code 0x12 -> 0x11
    "f4_not_set",               # the cancel path forgets DAT_007795f4 = 1
    "ack_not_cleared",          # the connect start forgets to clear DAT_0077ac08
    "sevt1_not_set",            # the connect start forgets DAT_00779da4 = 1
    "skip_second_poll",         # the second +0x4c poll never happens
    "abort_get_gate_inverted",  # a nonzero abort answer is treated as zero
    "state_flag_always_one",    # Skip To Open is written 1 whatever DAT_007795ec says
    "reg_keys_swapped",         # the two registry keys exchange places
    "save_unload_value_lost",   # SaveAndUnload receives 0 instead of the +0x98 pointer
    "bool68_raw",               # the +0x68 answer is returned without bool-izing it
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True)
    parser.add_argument("--seed", type=int, default=20261221)
    parser.add_argument("--count", type=int, default=80)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()

    exe = Path(options.exe).resolve()
    require(exe.name.lower() == "game.exe", "--exe must name game.exe")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    require(digest == SHA256, f"sha256 {digest} != {SHA256}")

    rig = Rig(exe)
    note = check(rig, options.seed, options.count)
    require(note is None, f"FAIL {note}")
    print(f"ok: {len(fixed_cases()) + options.count} cases for FUN_0043bf60 ({NAME})")

    if options.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            note = check(rig, options.seed, options.count, mutation)
            require(note is not None, f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_0043bf60.{mutation}: {note}")
            caught += 1
        print(f"ok: {caught} mutations caught for FUN_0043bf60")


if __name__ == "__main__":
    main()