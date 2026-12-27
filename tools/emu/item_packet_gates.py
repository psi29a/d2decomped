# SPDX-License-Identifier: GPL-3.0-or-later
"""The client's item packets in PlrMsg.cpp: what each handler checks before ItemMode.cpp acts.

    export D2_MPQ_DIR=/path/to/d2
    uv run python item_packet_gates.py                    # game.exe against the reading
    uv run python item_packet_gates.py --mutation-check

game.exe's own code runs for the item gates FUN_005490e0, FUN_00549150, FUN_005491b0,
FUN_00549220, FUN_005492f0, FUN_00549350 and FUN_00535060 (with FUN_0063c1e0,
FUN_0063ad50, FUN_00628250 and FUN_00554100 under them) and for the handlers of C->S
0x17, 0x19, 0x1a, 0x1c, 0x1d, 0x1e, 0x1f, 0x21, 0x24, 0x25, 0x27, 0x28, 0x29:
FUN_0054ab40, FUN_0054acd0, FUN_0054ad90, FUN_0054aec0, FUN_0054af50, FUN_0054b030,
FUN_0054b0f0, FUN_0054b300, FUN_0054b450, FUN_0054b4e0, FUN_0054b280, FUN_0054b650,
FUN_0054b710.

Hooked, not claimed: the unit lookup FUN_00552f60, the body slot's item FUN_0063bde0,
the ItemMode.cpp actions the handlers end in (their arguments are asserted), the
movement permission FUN_00535610, the belt check FUN_00567840, the trade check
FUN_005678a0, the full-cursor message FUN_00549a60, and for a ground scroll
FUN_00548a80 (acts differ), FUN_00548ef0 (reach) and FUN_0045adf0 / FUN_0045ae20.
An action answers success or a refusal (its out flag set), so a handler's 0 / 3
return is checked too. d2d is not run here (tests/game/test_item_packet_gates.cpp).
"""
# gaps-runs: 0x5490e0 0x549150 0x5491b0 0x549220 0x5492f0 0x549350 0x54ab40 0x54acd0 0x54ad90 0x54aec0
# gaps-runs: 0x54af50 0x54b030 0x54b0f0 0x54b280 0x54b300 0x54b450 0x54b4e0 0x54b650 0x54b710
import itertools
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX

LIMIT = 100000
# An item's state: None (no such unit) or (mode, owned): modes 0 stored, 1 worn, 2 belt, 3 ground, 4 cursor, 5, 6.
STATES = (None,) + tuple((mode, owned) for mode in range(7) for owned in (True, False))
PAGES = (0, 1, 2, 3, 4)


def need(cond, what):
    """Stop the run on something the reading doesn't expect (python -O keeps it)."""
    if not cond:
        raise SystemExit(f"item_packet_gates: {what}")


class Game:
    """game.exe with a player, its cursor and two items (ids 101 and 102)."""

    def __init__(self, exe=None):
        """Plant the game, player and inventory and hook what the handlers call out to."""
        e = self.e = emu.Emu(exe=exe)
        self.game = e.alloc(0x2000)
        self.player = e.alloc(0x200)
        self.inv = e.alloc(0x40)
        self.pkt = e.alloc(0x40)
        e.w32(self.player + 0x60, self.inv)
        e.w32(self.inv, 0x01020304)                     # FUN_0063c1e0's magic
        self.units, self.body, self.calls = {}, {}, []
        self.act, self.allowed, self.belt_ok, self.trading = (True, False), True, True, False
        self.other = e.alloc(0x200)                     # a cursor item that is neither
        e.w32(self.other, 4)
        self.items = {101: e.alloc(0x200), 102: e.alloc(0x200)}
        self.data = {ident: e.alloc(0x100) for ident in self.items}
        self.acts_differ, self.reach = 0, 0
        self._hooks()

    def _hooks(self):
        """The hooks of the module docstring."""
        e = self.e
        reg = e.mu.reg_read

        def lookup(_):
            """FUN_00552f60(game, type, id)."""
            need(reg(UC_X86_REG_ECX) == self.game and (reg(UC_X86_REG_EDX) == 4 or e.arg(0) == 500), "lookup args")
            return self.units.get(e.arg(0), 0)

        def body(_):
            """FUN_0063bde0(inventory, slot)."""
            need(e.arg(0) == self.inv, "body inventory")
            self.calls.append(("body", e.arg(1)))
            return self.body.get(e.arg(1), 0)

        def allow(_):
            """FUN_00535610(game, player, item)."""
            need((reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX)) == (self.game, self.player), "allow args")
            self.calls.append(("allow", e.arg(0)))
            return 1 if self.allowed else 0

        def belt(_):
            """FUN_00567840(game, player)."""
            need((reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX)) == (self.game, self.player), "belt args")
            self.calls.append(("beltcheck",))
            return 1 if self.belt_ok else 0

        def trade(_):
            """FUN_005678a0(game, player, flag)."""
            need((reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX)) == (self.game, self.player), "trade args")
            self.calls.append(("trade", e.arg(0)))
            return 1 if self.trading else 0

        def full(_):
            """FUN_00549a60: the full cursor's message."""
            self.calls.append(("full",))
            return 0

        def action(name, nstack, out_at):
            """An ItemMode.cpp action: records its stack arguments, answers self.act."""
            def run(_):
                """The hooked action: record, set its out flag, answer."""
                need((reg(UC_X86_REG_ECX), reg(UC_X86_REG_EDX)) == (self.game, self.player), f"{name} registers")
                args = [e.arg(i) for i in range(nstack)]
                if out_at is not None:
                    e.w32(args[out_at], 0 if self.act[0] else 1)
                    del args[out_at]
                self.calls.append((name, *args))
                return 1 if self.act[0] else 0
            return run

        e.hook(0x552F60, lookup, 1)
        e.hook(0x63BDE0, body, 2)
        e.hook(0x535610, allow, 1)
        e.hook(0x567840, belt, 0)
        e.hook(0x5678A0, trade, 1)
        e.hook(0x549A60, full, 0)
        for addr, name, nstack, out_at in (
                (0x560420, "take", 6, 1), (0x5606B0, "equip", 4, 3), (0x560CD0, "unequip", 3, 2),
                (0x560F00, "swapbody", 4, 3), (0x561220, "swaphand", 3, 2), (0x561B00, "swapgrid", 5, 4),
                (0x561ED0, "identify", 3, 2), (0x55E7C0, "stack", 3, 2), (0x562250, "frombelt", 2, 1),
                (0x55EB30, "swapbelt", 3, 2), (0x562660, "socket", 7, 2), (0x55EF20, "tobook", 3, 2),
        ):
            e.hook(addr, action(name, nstack, out_at), nstack)
        # FUN_00563c00(game, player, id): the drop answers nothing the handler reads.
        e.hook(0x563C00, action("drop", 1, None), 1)

        def acts(_):
            """FUN_00548a80(player in EAX, item on the stack)."""
            need(reg(UC_X86_REG_EAX) == self.player and e.arg(0) == self.items[101], "act args")
            return self.acts_differ

        def reach(_):
            """FUN_00548ef0(player in EAX, range in EBX, x, y): 0 in reach."""
            need((reg(UC_X86_REG_EAX), reg(UC_X86_REG_EBX)) == (self.player, 10), "reach registers")
            need((e.arg(0), e.arg(1)) == (11, 12), "reach spot")
            return self.reach

        e.hook(0x548A80, acts, 1)
        e.hook(0x548EF0, reach, 2)
        e.hook(0x45ADF0, lambda _: 11, 0)
        e.hook(0x45AE20, lambda _: 12, 0)

    def place(self, ident, state, page=0):
        """Give item `ident` its state (None: no unit)."""
        e = self.e
        unit, data = self.items[ident], self.data[ident]
        self.units.pop(ident, None)
        if state is None:
            return
        mode, owned = state
        e.w32(unit, 4)
        e.w32(unit + 0xC, ident)
        e.w32(unit + 0x10, mode)
        e.w32(unit + 0x14, data)
        e.w32(data + 0x5C, self.inv if owned else 0x1234)
        e.mu.mem_write(data + 0x45, bytes((page,)))
        self.units[ident] = unit

    def cursor(self, which):
        """Set the cursor: None, 101, 102 or "other"."""
        unit = 0 if which is None else self.other if which == "other" else self.items[which]
        self.e.w32(self.inv + 0x20, unit)

    def call(self, addr, payload, size=None):
        """Run a handler on `payload` (the id byte first): (its return, the calls)."""
        e = self.e
        self.calls = []
        e.mu.mem_write(self.pkt, payload.ljust(0x40, b"\0"))
        got = e.call(addr, self.pkt, len(payload) if size is None else size, ecx=self.game, edx=self.player, limit=LIMIT)
        return got, self.calls


def gate_game(game, addr, ident):
    """A gate function's own answer for item `ident`, run directly."""
    e = game.e
    if addr in (0x549220, 0x549350):                    # ecx game, the player in EDI / EAX, the id on the stack
        register = "edi" if addr == 0x549220 else "eax"
        return e.call(addr, ident, ecx=game.game, regs={register: game.player}, limit=LIMIT)
    return e.call(addr, game.player, ident, ecx=game.game, limit=LIMIT)


def owned_or_held(state, cursor_is_it):
    """FUN_00549220's pass: the item in this inventory, or the cursor's."""
    return state is not None and (state[1] or cursor_is_it)


def gate_model(addr, state, cursor_is_it, mutant=""):
    """The reading of each gate: 0 passes."""
    exists = state is not None
    mode = state[0] if exists else None
    owned = exists and state[1]
    if addr == 0x5490E0:                                # the cursor's item of that id
        ok = exists and mode == 4 and (cursor_is_it or mutant == "no_cursor")
    elif addr == 0x549150:                              # stored, in this inventory
        ok = exists and (mode == 0 or (mutant == "worn_stored" and mode == 1)) and (owned or mutant == "no_owner")
    elif addr == 0x5491B0:                              # stored or worn
        ok = exists and mode in ((0,) if mutant == "stored_only" else (0, 1)) and owned
    elif addr == 0x549220:
        ok = owned_or_held(state, cursor_is_it and mutant != "no_held")
    elif addr == 0x5492F0:                              # a belt item
        ok = exists and mode == 2 and (owned or mutant == "no_owner")
    else:                                               # 0x549350: the scroll
        if not exists or mode > 4:
            ok = False
        elif mode == 3:
            return None                                 # the reach path, checked apart
        else:
            ok = owned_or_held(state, cursor_is_it)
    return 0 if ok else 1


def check_gates(game, mutant=""):
    """Every gate over every item state and cursor."""
    n = 0
    for addr in (0x5490E0, 0x549150, 0x5491B0, 0x549220, 0x5492F0, 0x549350):
        for state, cursor in itertools.product(STATES, (None, 101, "other")):
            game.place(101, state)
            game.cursor(cursor)
            want = gate_model(addr, state, cursor == 101, mutant)
            if want is None:
                continue
            got = gate_game(game, addr, 101)
            need(got == want, f"gate {addr:x} {state} cursor {cursor}: game {got}, reading {want}")
            n += 1
        game.place(101, None)
        got = gate_game(game, addr, 999)
        need(got == 1, f"gate {addr:x} of a missing id: {got}")
    # FUN_00549350 on the ground: the acts must match (FUN_00548a80, else its value) and the spot be in reach
    # (FUN_00548ef0, else its value).
    for differ, out, cursor in itertools.product((0, 2), (0, 3), (None, "other")):
        game.place(101, (3, False))
        game.cursor(cursor)
        game.acts_differ, game.reach = differ, out
        want = differ or (0 if mutant == "no_reach" else out)
        got = gate_game(game, 0x549350, 101)
        need(got == want, f"ground scroll {differ} {out}: {got} vs {want}")
        n += 1
    game.acts_differ, game.reach = 0, 0
    return n


def dwords(packet_id, *values):
    """A packet: the id byte then dwords."""
    return bytes((packet_id,)) + b"".join(struct.pack("<I", v) for v in values)


# handler: (address, id, size). The packet's fields are built in expect().
HANDLERS = {
    "drop": (0x54AB40, 0x17, 5), "take": (0x54ACD0, 0x19, 5), "equip": (0x54AD90, 0x1A, 9),
    "unequip": (0x54AEC0, 0x1C, 3), "swapbody": (0x54AF50, 0x1D, 9), "swaphand": (0x54B030, 0x1E, 9),
    "swapgrid": (0x54B0F0, 0x1F, 17), "stack": (0x54B300, 0x21, 9), "frombelt": (0x54B450, 0x24, 5),
    "swapbelt": (0x54B4E0, 0x25, 9), "identify": (0x54B280, 0x27, 9), "socket": (0x54B650, 0x28, 9),
    "tobook": (0x54B710, 0x29, 9),
}


def cases(name):
    """The cases of one handler: each a dict of the world and the packet's fields."""
    world = dict(a=None, b=None, cursor=None, slot=4, worn=False, allowed=True, belt_ok=True,
                 trading=False, act=True, page=0, interaction=None, second=102)
    cursors = (None, 101, 102, "other")
    one = [dict(world, a=s, cursor=c, act=act, allowed=al)
           for s, c, act, al in itertools.product(STATES, cursors, (True, False), (True, False))]
    two = [dict(world, a=s, b=t, cursor=c, act=act)
           for s, t, c, act in itertools.product(STATES, STATES, cursors, (True, False))]
    if name in ("take", "frombelt"):
        return one
    if name == "drop":
        return [dict(c, trading=t) for c in one for t in (False, True)]
    if name == "equip":
        return [dict(world, a=s, cursor=c, slot=slot, act=act)
                for s, c, slot, act in itertools.product(STATES, cursors, (0, 1, 4, 8, 10, 11, 12, 255), (True, False))]
    if name in ("unequip", "swapbody", "swaphand"):
        states = STATES if name != "unequip" else (None,)
        curs = cursors if name != "unequip" else (None,)
        return [dict(world, a=s, cursor=c, slot=slot, worn=w, allowed=al, belt_ok=bk, act=act)
                for s, c, slot, w, al, bk, act in itertools.product(
                    states, curs, (0, 1, 4, 5, 8, 10, 11, 12, 255), (True, False), (True, False), (True, False), (True, False))
                if s in (None, (4, True)) or (slot == 4 and w and al and bk and act)]
    if name == "swapgrid":
        return [dict(c, page=p, allowed=al) for c in two for p in PAGES for al in (True, False)
                if (c["a"] == (4, True) and c["cursor"] == 101) or (p == 0 and al)]
    if name == "socket":
        return [dict(c, interaction=i) for c in two for i in (None, 0, 1)
                if (c["a"] == (4, True) and c["cursor"] == 101) or i is None]
    if name in ("identify", "stack"):
        return [dict(c, second=sec) for c in two for sec in (102, 101) if sec == 102 or c["b"] is None]
    if name == "tobook":
        return [dict(c, a=c["a"]) for c in two if c["a"] is None or c["a"][0] != 3]
    return two                                          # swapbelt


def expect(name, case, game, mutant=""):
    """The reading of one handler: (return, calls), from the case."""
    a, b, cursor, slot = case["a"], case["b"], case["cursor"], case["slot"]
    held = cursor == 101
    second = case["second"]
    held_b = cursor == second
    ret3 = 0 if case["act"] else 3
    allow = [("allow", game.items[101])]
    if name == "drop":
        if gate_model(0x5490E0, a, held, mutant):
            return 1, []
        # FUN_00535060 is 1 here (the cursor holds it), so only the trade check decides.
        calls = [("trade", 0)]
        if case["trading"] and mutant != "no_trade":
            return 3, calls
        return 0, calls + [("drop", 101)]
    if name == "take":
        if gate_model(0x549150, a, held, mutant):
            return 1, []
        if cursor is not None and mutant != "full_takes":
            return 2, [("full",)]
        if not case["allowed"]:
            return 0, allow
        return ret3, allow + [("take", 101, 1, 0, 0, 0)]
    if name == "equip":
        if gate_model(0x5490E0, a, held, mutant):
            return 1, []
        if not 1 <= (slot & 0xFF) <= (12 if mutant == "switch_slots" else 10):
            return 2, []
        return ret3, [("equip", 101, slot, 0)]
    if name == "unequip":
        if not 1 <= slot <= (12 if mutant == "switch_slots" else 10):
            return 2, []
        unit = game.items[101] if case["worn"] else 0
        calls = [("body", slot), ("allow", unit)]
        if not case["allowed"]:
            return 0, calls
        if slot == 8:
            calls.append(("beltcheck",))
            if not case["belt_ok"]:
                return 0, calls
        return ret3, calls + [("unequip", slot, 0)]
    if name in ("swapbody", "swaphand"):
        if gate_model(0x5490E0, a, held, mutant):
            return 1, []
        if not 1 <= slot <= 10:
            return 2, []
        if name == "swaphand" and slot not in ((1, 4, 5) if mutant == "slot_any" else (4, 5)):
            return 3, []
        if not case["worn"] and mutant != "empty_slot":
            return 1, [("body", slot)]
        unit = game.items[101] if case["worn"] else 0
        calls = [("body", slot)]
        if name == "swapbody" and slot == 8:
            calls.append(("beltcheck",))
            if not case["belt_ok"]:
                return 0, calls
        calls += [("body", slot), ("allow", unit)]
        if not case["allowed"]:
            return 0, calls
        action = ("swapbody", 101, slot, 0) if name == "swapbody" else ("swaphand", 101, slot)
        return ret3, calls + [action]
    if name == "swapgrid":
        if gate_model(0x5490E0, a, held, mutant):
            return 1, []
        if gate_model(0x549150, b, held_b, mutant):
            return 1, []
        page = case["page"]
        if page in (1, 2) and mutant != "any_page":
            return 3, []
        calls = [("allow", game.items[102])]
        if not case["allowed"]:
            return 0, calls
        return ret3, calls + [("swapgrid", 101, 102, 7, 8)]
    if name in ("stack", "identify"):
        for state, is_held in ((a, held), (b if second == 102 else a, held_b)):
            if gate_model(0x549220, state, is_held, mutant):
                return 1, []
        if name == "stack":
            if second == 101 and mutant != "onto_itself":
                return 3, []
            return ret3, [("stack", 101, second)]
        return ret3, [("identify", 101, second)]
    if name == "frombelt":
        if gate_model(0x5492F0, a, held, mutant):
            return 1, []
        calls = [("allow", 0)]
        if not case["allowed"]:
            return 0, calls
        if cursor is not None and mutant != "full_takes":
            return 2, calls
        return ret3, calls + [("frombelt", 101)]
    if name == "swapbelt":
        if gate_model(0x5490E0, a, held, mutant) or gate_model(0x5492F0, b, held_b, mutant):
            return 1, []
        return ret3, [("swapbelt", 101, 102)]
    if name == "socket":
        if gate_model(0x5490E0, a, held, mutant) or gate_model(0x5491B0, b, held_b, mutant):
            return 1, []
        # An interaction with a player (unit type 0, a trade) stops it.
        if case["interaction"] == 0 and mutant != "trade_sockets":
            return 0, []
        return ret3, [("socket", 101, 102, 1, 1, 1, 1)]
    # tobook
    if a is None:
        return 1, []
    if gate_model(0x549350, a, held, mutant) or gate_model(0x549150, b, held_b, mutant):
        return 1, []
    return ret3, [("tobook", 101, 102)]


def packet(name, case):
    """The packet of one case."""
    _, ident, size = HANDLERS[name]
    if name == "unequip":
        return bytes((ident,)) + struct.pack("<H", case["slot"])
    if size == 5:
        return dwords(ident, 101)
    if name in ("equip", "swapbody", "swaphand"):
        return dwords(ident, 101) + struct.pack("<I", case["slot"])[:4]
    if name == "swapgrid":
        return dwords(ident, 101, 102, 7, 8)
    return dwords(ident, 101, case["second"])


def setup(name, case, game):
    """The world of one case."""
    game.place(101, case["a"])
    game.place(102, case["b"], case["page"])
    game.cursor(case["cursor"])
    game.allowed, game.belt_ok, game.trading = case["allowed"], case["belt_ok"], case["trading"]
    game.act = (case["act"], None)
    game.body = {case["slot"]: game.items[101]} if case["worn"] else {}
    e = game.e
    player = game.player
    e.mu.mem_write(player + 0x6C, bytes((0 if case["interaction"] is None else 1,)))
    e.w32(player + 0x64, 500)
    e.w32(player + 0x68, 0 if case["interaction"] is None else case["interaction"])
    if case["interaction"] is not None:
        partner = e.alloc(0x40)
        e.w32(partner, case["interaction"])
        game.units[500] = partner


def check_handler(game, name, mutant=""):
    """All of one handler's cases, and its wrong lengths."""
    addr, _, size = HANDLERS[name]
    n = 0
    for case in cases(name):
        setup(name, case, game)
        payload = packet(name, case)
        need(len(payload) == size, f"{name} packet of {len(payload)}")
        got = game.call(addr, payload)
        want = expect(name, case, game, mutant)
        need(got == (want[0], want[1]), f"{name} {case}: game {got}, reading {want}")
        n += 1
        game.units.pop(500, None)
    for bad in (size - 1, size + 1):
        got = game.call(addr, bytes((HANDLERS[name][1],)) + bytes(size), bad)
        need(got == (3, []), f"{name} of length {bad}: {got}")
        n += 1
    return n


MUTANTS = ("no_cursor", "worn_stored", "no_owner", "stored_only", "no_held", "no_reach", "no_trade", "full_takes",
           "switch_slots", "slot_any", "empty_slot", "any_page", "onto_itself", "trade_sockets")


def run(game, mutant=""):
    """The gates and every handler: the case count."""
    total = check_gates(game, mutant)
    for name in HANDLERS:
        total += check_handler(game, name, mutant)
    return total


def main():
    """Run the reading against game.exe, or the mutants against it."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    game = Game(exe)
    if args == ["--mutation-check"]:
        print(f"ok: {run(game)} cases")
        for mutant in MUTANTS:
            try:
                run(game, mutant)
            except SystemExit:
                print(f"caught: {mutant}")
                continue
            raise SystemExit(f"item_packet_gates: mutant {mutant} was not caught")
    elif not args:
        print(f"ok: {run(game)} cases, game.exe as read")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
