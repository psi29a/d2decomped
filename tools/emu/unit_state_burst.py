# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00580860 (unit_state_burst) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_state_burst.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00580860

FUN_00580860 (`0x580860..0x5809bd`, stack arg1 a client record at [EBP+8] kept
in EDI, arg2 at [EBP+0xc] an "already sent" flag, ECX a client control block
saved at [EBP-4], EDX the unit, `RET 8`) pushes one unit's state out to the
client in a fixed order. Two callers: FUN_00537b50 (a room change's resync)
and FUN_0053a500 (its per-unit dispatch case).

What it does, in order:

1. `client_player_unit` (0x537860, the client record pushed with a 0 force
   flag) gives the client's own player unit into EBX.
2. With a unit present (EDX), bits of [unit+0xc8] pick a value for
   `unit_pkt_11_send` (0x548010, ECX the unit, EDX the client record): bit 16
   pushes 1; otherwise bit 11 with the unit distinct from that player pushes 0.
3. When [EBP+0xc] is 0 and bit 0 of [unit+0xc8] is set: FUN_00597890 (ECX the
   control block, EDX the unit, pushed client record then 0), then
   `scmd_0x47_unit` (0x53d370) and `scmd_0x48_unit` (0x53d3c0) with ECX the
   client record, EDX the unit (the second gets a pushed 0).
4. Bit 0 of [unit+0xc4] calls `unit_mode_send` (0x5484b0) with ECX the control
   block and EDX the unit, the client record pushed.
5. FUN_00571cd0 runs unconditionally (ECX the unit, EDX the client record).
6. Bits 10, 8 and 15 of [unit+0xc4] call 0x571740, `unit_overhead_send`
   (0x571620) and `unit_stop_send` (0x547f70), one fastcall each on the same
   registers.
7. `state_words_any` (0x639f20, pushed unit): a nonzero answer lets
   `unit_stats_send_both` (0x571580) fire with a pushed 0, ECX the unit and EDX
   the client record.
8. FUN_00625a20 on the pushed unit: a nonzero answer fires `unit_state_send_b2`
   (0x5715a0), fastcall on the same registers. Steps 7 and 8 test only the two
   answers, so they run for a null unit too.
9. The tail hands five codes to FUN_00625870, pushing callback 0x548520, the
   code, then EBX (the player) and ESI (the unit); the callee's own view puts
   arg1=unit, arg2=player, arg3=code, arg4=callback. Codes in order:
   0x43, 0x44, 0xc, 0, 2.

## The oracle

The function writes no memory: each callee is hooked at its entry and records
its registers and stack words, so the claim covers this function's own
selection — which sends fire for which unit flags, whether it uses bit 16 or
bit 11 of +0xc8 for the pkt-11 value, the identity compare against the player,
the "already sent" flag gate, the two predicate gates, and the tail codes.
Fixed cases cover each branch with known words; random cases re-roll the flag
words, the fixtures, the predicates' answers and the sent flag.

`--mutation-check` flips one formula per defect: `pkt11_value_inverted`,
`player_identity_check_dropped`, `sent_flag_ignored`, `mode_gate_from_c8`,
`stats_gate_inverted`, `tail_codes_reordered`.

d2d has no counterpart of this function (the client reads the world; sends are
the netplay code's; not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x580860            # the burst itself; stack client + sent flag, ECX a control block, EDX a unit, RET 8
CLIENT_PLAYER_GET = 0x537860   # returns the client's own player unit (pushed client record then force 0)
PKT11_SEND = 0x548010      # unit_pkt_11_send: pushed value, ECX the unit, EDX the client record
GETTER_597890 = 0x597890       # pushed client record then 0, ECX the control block, EDX the unit
SCMD47 = 0x53D370          # scmd_0x47_unit: ECX the client record, EDX the unit
SCMD48 = 0x53D3C0          # scmd_0x48_unit: same plus a pushed 0
MODE_SEND = 0x5484B0       # unit_mode_send: ECX the control block, EDX the unit, client record pushed
GETTER_571CD0 = 0x571CD0        # unconditional fastcall on (unit, client record)
GETTER_571740 = 0x571740        # bit 10 of +0xc4: the same fastcall
OVERHEAD_SEND = 0x571620   # unit_overhead_send: bit 8 of +0xc4, the same fastcall
STOP_SEND = 0x547F70       # unit_stop_send: bit 15 of +0xc4, the same fastcall
WORDS_ANY = 0x639F20       # state_words_any: pushed unit; a nonzero answer admits the next send
STATS_BOTH = 0x571580      # unit_stats_send_both: pushed 0, ECX the unit, EDX the client record
GETTER_625A20 = 0x625A20        # pushed unit; a nonzero answer admits unit_state_send_b2
STATE_B2 = 0x5715A0        # unit_state_send_b2: fastcall on (unit, client record)
DISPATCH = 0x625870         # the tail sender: arg1=unit, arg2=player, arg3=code, arg4=callback pushed first
CB = 0x548520              # the scmd_stat_update callback each dispatch carries
CODES = (0x43, 0x44, 0xC, 0, 2)   # the five codes it is called with, in order
C4_OFF = 0xC4              # flag word 1 (mode bit 0; bits 8/10/15 sends)
C8_OFF = 0xC8              # flag word 2 (pkt-11 bits 16/11; block bit 0)
FIXTURE_SIZE = 0xD8        # the two flag words sit inside it
DIRTY = 0xDEADBEEF         # what the rig fills fixtures with before a case sets its flags
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_00580860 on game.exe with each callee recorded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []           # one record per case
        self.player = 0            # what CLIENT_PLAYER_GET hands back this run
        self.words_any = 0         # and the answers of WORDS_ANY / GETTER_625A20
        self.getter_a2 = 0

    def install(self):
        m = self.machine

        def get_player(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("get_player", _u32(e.r32(esp + 4)), _u32(e.r32(esp + 8))))
            return self.player

        def pkt11(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("pkt11", _u32(e.r32(esp + 4)),
                                e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
            return 0

        def getter_597890(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("g597890", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                                _u32(e.r32(esp + 4)), _u32(e.r32(esp + 8))))
            return 0

        def scmd47(e):
            self.events.append(("scmd47", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
            return 0

        def scmd48(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("scmd48", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                                _u32(e.r32(esp + 4))))
            return 0

        def mode_send(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("mode", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                                _u32(e.r32(esp + 4))))
            return 0

        def fastcall_send(name):
            def hook(e):
                self.events.append((name, e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
                return 0
            return hook

        def words_any(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("words_any", _u32(e.r32(esp + 4))))
            return self.words_any

        def stats_both(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("stats_both", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX),
                                _u32(e.r32(esp + 4))))
            return 0

        def getter_a2(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("g625a20", _u32(e.r32(esp + 4))))
            return self.getter_a2

        def dispatch(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("dispatch", _u32(e.r32(esp + 4)), _u32(e.r32(esp + 8)),
                                _u32(e.r32(esp + 0xC)), _u32(e.r32(esp + 0x10))))
            return 0

        m.hook(CLIENT_PLAYER_GET, get_player, 2)
        m.hook(PKT11_SEND, pkt11, 1)
        m.hook(GETTER_597890, getter_597890, 2)
        m.hook(SCMD47, scmd47, 0)
        m.hook(SCMD48, scmd48, 1)
        m.hook(MODE_SEND, mode_send, 1)
        m.hook(GETTER_571CD0, fastcall_send("g571cd0"), 0)
        m.hook(GETTER_571740, fastcall_send("g571740"), 0)
        m.hook(OVERHEAD_SEND, fastcall_send("overhead"), 0)
        m.hook(STOP_SEND, fastcall_send("stop"), 0)
        m.hook(WORDS_ANY, words_any, 1)
        m.hook(STATS_BOTH, stats_both, 1)
        m.hook(GETTER_625A20, getter_a2, 1)
        m.hook(STATE_B2, fastcall_send("state_b2"), 0)
        m.hook(DISPATCH, dispatch, 4)

    def run_case(self, case):
        """Write the inputs, call the function and hand back its events."""
        m = self.machine
        self.events.clear()
        unit = case["unit"]                       # a fixture pointer from compare, or None
        if unit is not None:
            unit_view = m.view("unit", unit)
            unit_view.flags = case["flags_c4"]
            unit_view.flags_ex = case["flags_c8"]
        self.player = case["player"]              # what 0x537860 answers this run
        self.words_any = case["words_any"]
        self.getter_a2 = case["getter_a2"]
        m.call(FUNC, case["client"], case["sent_flag"], ecx=case["control"], edx=unit or 0, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return list(self.events)


def build_fixtures(m):
    """A client record, a control block and two distinct dirty units."""
    fixtures = []
    for _ in range(3):
        base = m.alloc(FIXTURE_SIZE)
        for off in range(0, FIXTURE_SIZE, 4):
            m.w32(base + off, DIRTY)
        fixtures.append(base)
    return {"client": fixtures[0], "control": fixtures[1], "self_unit": fixtures[2],
            "other_unit": m.alloc(FIXTURE_SIZE)}


def random_case(rng, f):
    kind = rng.choice(("self", "other", "null"))
    unit = {"self": f["self_unit"], "other": f["other_unit"], "null": None}[kind]
    if unit is None:
        player = rng.choice((f["self_unit"], f["other_unit"], 0))
    else:
        player = rng.choice((unit, f["other_unit"], 0))
    return {
        "unit": unit,
        "client": f["client"],
        "control": f["control"],
        "sent_flag": rng.choice((0, 1, rng.randint(2, 3))),
        "player": player,
        "flags_c4": rng.randrange(0x2_0000),        # bits 8/10/15 live in the low 16 bits
        "flags_c8": rng.choice((rng.randrange(0x2_0000), rng.randrange(0x1_FFFF))),
        "words_any": rng.choice((0, 1, 7, 0xFFFFFFE9)),
        "getter_a2": rng.choice((0, 1, 5)),
    }


def fixed_cases(f):
    self_unit, other_unit = f["self_unit"], f["other_unit"]
    return [
        {"unit": self_unit, "sent_flag": 0, "player": self_unit,                 # bit 16 sends value 1; block runs; predicates fire
         "flags_c4": 0x8500, "flags_c8": 0x1_0001, "words_any": 1, "getter_a2": 1},
        {"unit": self_unit, "sent_flag": 1, "player": other_unit,                 # bit 11 with a distinct player: value 0; bit 8, bit 10 and bit 15 each fire
         "flags_c4": 0x9_400, "flags_c8": 0x800, "words_any": 0, "getter_a2": 0},
        {"unit": self_unit, "sent_flag": 1, "player": self_unit,                  # unit equal to the player: no pkt-11
         "flags_c4": 0x1_0000, "flags_c8": 0x900, "words_any": 7, "getter_a2": 3},
        {"unit": other_unit, "sent_flag": 0, "player": self_unit,                 # a second client record and control block value
         "flags_c4": 0, "flags_c8": 1, "words_any": 0xFFFFFFFE, "getter_a2": 0},
        {"unit": None, "sent_flag": 1, "player": other_unit,                      # null unit: the unconditional calls and the tail only
         "flags_c4": 0xF7FF, "flags_c8": 0xFFFF, "words_any": 0xFFFFFFFE, "getter_a2": 3},
        {"unit": self_unit, "sent_flag": 1, "player": self_unit,                   # already sent: the +0xc8 block stays silent
         "flags_c4": 0, "flags_c8": 1, "words_any": 0, "getter_a2": 0},
        {"unit": self_unit, "sent_flag": 0, "player": other_unit,                  # +0xc4 bit 0 sends mode while +0xc8 bit 0 is clear
         "flags_c4": 1, "flags_c8": 0, "words_any": 0, "getter_a2": 0},
    ]


def model(case, mutation=None):
    """The expected event list for one case."""
    client, control = case["client"], case["control"]
    unit = case["unit"]
    ux = unit if unit is not None else 0          # the pushed unit word: 0 when null
    player = case["player"]
    events = [("get_player", client, 0)]

    if unit is not None:
        c4, c8 = _u32(case["flags_c4"]), _u32(case["flags_c8"])
        value = None
        if c8 & (1 << 16):
            value = 1
        elif (c8 >> 11) & 1 and (unit != player or mutation == "player_identity_check_dropped"):
            value = 0
        if value is not None:
            events.append(("pkt11", value ^ 1 if mutation == "pkt11_value_inverted" else value, ux, client))

    block_ok = _u32(case["flags_c8"]) & 1 if unit is not None else False
    if unit is not None and block_ok and (mutation == "sent_flag_ignored" or case["sent_flag"] == 0):
        events.append(("g597890", control, ux, client, 0))
        events.append(("scmd47", client, ux))
        events.append(("scmd48", client, ux, 0))

    if unit is not None:
        c4 = _u32(case["flags_c4"])
        mode_bit = (_u32(case["flags_c8"]) & 1) if mutation == "mode_gate_from_c8" else (c4 & 1)
        if mode_bit:
            events.append(("mode", control, ux, client))

    events.append(("g571cd0", ux, client))

    if unit is not None:
        c4 = _u32(case["flags_c4"])
        for bit, name in ((10, "g571740"), (8, "overhead"), (15, "stop")):
            if (c4 >> bit) & 1:
                events.append((name, ux, client))

    words_answer = _u32(case["words_any"])
    if mutation == "stats_gate_inverted":
        words_answer = int(not words_answer)
    events.append(("words_any", ux))
    if words_answer:
        events.append(("stats_both", ux, client, 0))

    events.append(("g625a20", ux))
    if case["getter_a2"]:
        events.append(("state_b2", ux, client))

    codes = list(CODES)
    if mutation == "tail_codes_reordered":
        codes[1], codes[2] = codes[2], codes[1]
    for code in codes:
        events.append(("dispatch", ux, player, code, CB))
    return events


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    f = build_fixtures(rig.machine)
    fixed = []
    for case in fixed_cases(f):
        case["client"] = f["client"]
        case["control"] = f["control"]
        fixed.append(case)
    for number in range(max(count, len(fixed))):
        case = fixed[number] if number < len(fixed) else random_case(rng, f)
        want_events = model(case, mutation)
        events = rig.run_case(case)
        if events != want_events:
            return f"case {number}: events {events} != expected {want_events}"
    return None


MUTATIONS = [
    "pkt11_value_inverted",          # the pushed pkt-11 value flips 1 -> 0 and back
    "player_identity_check_dropped", # bit 11 fires for a unit equal to the player too
    "sent_flag_ignored",             # the +0xc8 block runs whatever the sent flag at [EBP+0xc] says
    "mode_gate_from_c8",             # the mode send gates on bit 0 of +0xc8 instead of +0xc4
    "stats_gate_inverted",           # unit_stats_send_both fires for a zero answer and stays silent for a nonzero one
    "tail_codes_reordered",          # codes 0x43/0x44 trade slots with 0xc in the tail sends
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, 6)} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()