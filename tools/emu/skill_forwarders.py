# SPDX-License-Identifier: GPL-3.0-or-later
"""Small Skills.cpp functions, as the oracle: what each calls, with which arguments, and what it writes.

    D2_MPQ_DIR=/path/to/mpqs uv run python skill_forwarders.py [--mutation-check]

One check per function (the table CHECKS): FUN_0056b6c0 (vitals held to their maxima), FUN_0056bd90 (a pet cap from
its PetType row's skills), FUN_0056caf0 (the Kick's start), FUN_0056d810 (the do table), FUN_0056d8d0 (a summon's
tail), FUN_0056de40 and FUN_0056e900 (skill refresh, state end), FUN_0056e230 (a plain attack), FUN_0056e450 and
FUN_004c7b20 (a spot clear for a missile), FUN_00644150 and FUN_00644360 (getters), FUN_004c6030, FUN_004c7630 and
FUN_004c7890 (client forwarders). Every callee is hooked and logged with its
registers and stack arguments; the whole log is compared with this module's reading of the function. No d2d function
is run here (docs/research/re/skills-core-verified.md).
"""
import struct
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI

import emu

FILE, TABLES = 0x6DAB88, 0x744304
NEG = 0xFFFFFFFF


def check(what, got, want):
    """Raise unless got is want."""
    if got != want:
        raise AssertionError(f"{what}: got {got!r}, want {want!r}")


class Game:
    """game.exe with a made-up unit, tables and a log of the hooked callees."""

    def __init__(self, exe=None):
        """Lay out the units and the Skills, PetType, Missiles and MonStats-free tables."""
        e = self.e = emu.Emu(exe)
        self.log, self.answers = [], {}
        self.unit, self.other, self.node, self.record = (e.alloc(0x200) for _ in range(4))
        self.data, self.skills = e.alloc(0x1000), e.alloc(16 * 0x23C)
        self.pets, self.missiles = e.alloc(4 * 0xE0), e.alloc(4 * 0x1A4)
        e.w32(TABLES, self.data)
        for offset, value in ((0xBA0, 16), (0xB98, self.skills), (0xBF0, 4), (0xBE8, self.pets), (0xB6C, 4),
                              (0xB64, self.missiles)):
            e.w32(self.data + offset, value)
        self.hooked = set()

    def hook(self, address, name, nstack, regs=()):
        """Log calls of `address` as (name, registers..., stack arguments...), answering answers[name]."""
        def run(h):
            values = [h.mu.reg_read(r) for r in regs] + [h.arg(i) for i in range(nstack)]
            self.log.append((name, *values))
            answer = self.answers.get(name, 0)
            return (answer(*values) if callable(answer) else answer) & NEG
        if address not in self.hooked:
            self.e.hook(address, run, nstack)
            self.hooked.add(address)

    def call(self, address, *args, **kwargs):
        """Run one function to its return; answers EAX and leaves the log."""
        self.log = []
        answer = self.e.call(address, *args, limit=20000, **kwargs)
        check("returned", self.e.mu.reg_read(UC_X86_REG_EIP), emu.RET_MAGIC)
        return answer


FAST = (UC_X86_REG_ECX, UC_X86_REG_EDX)


def vitals(g, bug):
    """FUN_0056b6c0: life, mana and stamina (stats 6, 8, 10) over their maxima come down to them."""
    g.hook(0x625D10, "max life", 1)
    g.hook(0x625D60, "max mana", 1)
    g.hook(0x625DB0, "max stamina", 1)
    g.hook(0x625480, "read", 3)
    g.hook(0x627260, "write", 4)
    g.hook(0x623F50, "sync", 3)
    u = g.unit
    cases = 0
    for over in range(27):
        have = {stat: 100 + (over // 3 ** i) % 3 - 1 for i, stat in enumerate((6, 8, 10))}
        g.answers = {"max life": 100, "max mana": 100, "max stamina": 100, "read": lambda unit, stat, layer, have=have: have[stat]}
        g.call(0x56B6C0, ecx=u)
        want = []
        for name, stat in (("max life", 6), ("max mana", 8), ("max stamina", 10)):
            want += [(name, u), ("read", u, stat, 0)]
            if have[stat] > 100 and not (bug and stat == 10):
                want.append(("write", u, stat, 100, 0))
        check(f"vitals {have}", g.log, want + [("sync", u, FILE, 0x10B)])
        cases += 1
    return cases


def pet_cap(g, bug):
    """FUN_0056bd90: the PetType row's cap is the highest petmax (at least 1) over its skills with a level above 0."""
    e = g.e
    g.hook(0x6439F0, "node", 0, FAST)
    g.hook(0x6442A0, "level", 3)
    g.hook(0x646CA0, "calc", 4)
    g.hook(0x575850, "cap", 2, FAST)
    for i in range(16):
        e.mu.mem_write(g.skills + i * 0x23C + 0xBE, bytes([2 if i < 8 else 0]))
        e.w32(g.skills + i * 0x23C + 0xC0, 0x1000 + i)
    listed = (1, 2, 3)
    e.w32(g.pets + 2 * 0xE0 + 0xBC, len(listed))
    e.mu.mem_write(g.pets + 2 * 0xE0 + 0xC0, struct.pack("<3h", *listed))
    cases = 0
    levels = (None, -1, 0, 4)        # no node, then the node's level
    for pick in range(4 ** 3):
        for values in ((5, -3, 0), (0, 0, 0), (2, 9, 4)):
            level = {skill: levels[(pick // 4 ** i) % 4] for i, skill in enumerate(listed)}
            value = dict(zip(listed, values, strict=True))
            g.answers = {"node": lambda unit, skill, level=level: 0 if level[skill] is None else 0x50000 + skill,
                         "level": lambda unit, node, bonus, level=level: level[node - 0x50000],
                         "calc": lambda unit, field, skill, lvl, value=value: value[skill]}
            g.call(0x56BD90, 1, ecx=0x777, edx=g.unit)
            best = max([0] + [value[s] if bug else max(value[s], 1) for s in listed if (level[s] or 0) > 0])
            check(f"cap {level} {value}", g.log[-1], ("cap", 0x777, g.unit, 2, best & NEG))
            check("calcs", [c[1:] for c in g.log if c[0] == "calc"],
                  [(g.unit, 0x1000 + s, s, level[s]) for s in listed if (level[s] or 0) > 0])
            cases += 1
    for unit_type, skill in ((1, 1), (0, -1), (0, 16), (0, 9)):    # not a player, no such skill, no pet type
        e.w32(g.unit, unit_type)
        g.call(0x56BD90, skill, ecx=0x777, edx=g.unit)
        check("guard", g.log, [])
        cases += 1
    e.w32(g.unit, 0)
    return cases


def kick_start(g, bug):
    """FUN_0056caf0: the Kick's start hits at once for MinDam << HitShift, no roll."""
    e = g.e
    g.hook(0x553540, "target", 2)
    g.answers = {}
    seen = []

    def damage(game, unit, target, rec, flags):
        """Keep the 0x70-byte damage record."""
        seen.append(e.read(rec, 0x70))
        return 0
    g.hook(0x57DBF0, "damage", 3, FAST)
    g.answers["damage"] = damage
    cases = 0
    for min_dam, shift in ((1, 8), (3, 0), (250, 8), (-4, 8)):
        e.w32(g.skills + 0x23C + 0x1A8, min_dam)
        e.mu.mem_write(g.skills + 0x23C + 0x1A4, bytes([shift]))
        for target in (0, g.other):
            g.answers["target"] = target
            seen.clear()
            answer = g.call(0x56CAF0, 1, 1, ecx=0x777, edx=g.unit)
            check("answer", answer, int(bool(target)))
            check("calls", [c[0] for c in g.log], ["target", "damage"] if target else ["target"])
            if target:
                check("hit args", (g.log[1][1:4], g.log[1][5]), ((0x777, g.unit, target), 0x80))
                want = bytearray(0x70)
                struct.pack_into("<IHxxI", want, 0, 2, 9, (min_dam << shift) & NEG if not bug else min_dam & NEG)
                struct.pack_into("<I", want, 0x60, 1)
                check("record", seen[0], bytes(want))
            cases += 1
    return cases


def do_table(g, bug):
    """FUN_0056d810: a do id under 0xbf with a function calls it with the two other arguments."""
    e = g.e
    g.hook(0x6F0000, "do", 2)
    g.answers = {}
    table = [e.r32(0x7322B0 + 4 * i) for i in range(0xC0)]
    cases = 0
    for number in range(-1, 0xC0):
        real = table[number] if 0 <= number < 0xC0 else 0
        if real:
            e.w32(0x7322B0 + 4 * number, 0x6F0000)
        g.call(0x56D810, number, 11, 22)
        args = (22, 11) if bug else (11, 22)
        check(f"do {number}", g.log, [("do", *args)] if real and number <= 0xBE else [])
        if real:
            e.w32(0x7322B0 + 4 * number, real)
        cases += 1
    return cases


def summon_tail(g, bug):
    """FUN_0056d8d0: flag 8 clear marks the unit a pet (+0xc4 bit 31); flag 2 runs two more calls; then pet_add."""
    e = g.e
    g.hook(0x56D840, "before", 0, (UC_X86_REG_ESI,))
    g.hook(0x554040, "linked", 0, FAST)
    g.hook(0x575D90, "pet add", 3, FAST)
    g.answers = {}
    cases = 0
    for flags in (0, 2, 8, 10, 0xF5):
        for unit in (0, g.unit):
            for limit in (-5, 0, 1, 7):
                e.mu.mem_write(g.record, struct.pack("<9i", flags, 31, 0, 0, 0, 0, 0, 4, limit))
                e.w32(g.unit + 0xC, 99)
                e.w32(g.unit + 0xC4, 0)
                g.call(0x56D8D0, unit, regs={"ebx": g.record, "eax": 0x777})
                check("flag", e.r32(g.unit + 0xC4), 0x80000000 if unit and not flags & 8 else 0)
                names = (["before", "linked"] if flags & 2 else []) + ["pet add"]
                check("calls", [c[0] for c in g.log], names)
                if flags & 2:
                    check("linked", g.log[1][1:], (31, 99 if unit else NEG))
                check("pet add", g.log[-1][1:], (0x777, 31, unit, 4, limit & NEG if bug else max(limit, 1)))
                cases += 1
    return cases


def refresh_and_state_end(g, bug):
    """FUN_0056de40, and FUN_0056e900 which ends a state and does the same after."""
    e = g.e
    g.hook(0x646F20, "passives", 1)
    g.hook(0x554010, "game of", 0, (UC_X86_REG_ECX,))
    g.hook(0x575900, "pet caps", 0, FAST)
    g.hook(0x5C0B50, "state off", 2, FAST)
    g.hook(0x5541B0, "dead", 0, (UC_X86_REG_ECX,))
    g.hook(0x63A4A0, "stays on death", 2)
    g.hook(0x639DB0, "set state", 3)
    g.hook(0x623F50, "sync", 3)
    u, cases = g.unit, 0
    after = [("game of", u), ("pet caps", 0x777, u)]
    for unit_type in (0, 1):
        e.w32(u, unit_type)
        g.answers = {"game of": 0x777}
        g.call(0x56DE40, ecx=u)
        check("refresh", g.log, [("passives", u), *(after if unit_type == 0 else [])])
        for dead in (0, 1):
            for stays in (0, 1):
                g.answers = {"game of": 0x777, "dead": dead, "stays on death": stays}
                g.call(0x56E900, ecx=u, edx=55)
                want = [("game of", u), ("state off", 0x777, u, 1, 55), ("dead", u)]
                if dead:
                    want.append(("stays on death", u, 55))
                if not (dead and stays) or bug:
                    want += [("set state", u, 55, 0), ("sync", u, FILE, 0x485), ("passives", u),
                             *(after if unit_type == 0 else [])]
                check(f"state end {unit_type} {dead} {stays}", g.log, want)
                cases += 1
    e.w32(u, 0)
    g.call(0x56DE40, ecx=0)
    check("refresh null", g.log, [("passives", 0)])
    return cases + 3


def plain_attack(g, bug):
    """FUN_0056e230: a player is put in mode 7 on the right skill's id, a monster gets an action record."""
    e = g.e
    g.hook(0x553570, "before", 1)
    g.hook(0x620210, "clear", 2)
    g.hook(0x6439B0, "attack skill", 1, FAST)
    g.hook(0x580A70, "player mode", 5, FAST)
    g.hook(0x5A7E60, "monster record", 3)
    seen = []

    def act(game, rec, one):
        """Keep the record's target pointer."""
        seen.append(e.r32(rec + 8))
        return 0
    g.hook(0x5A7C20, "monster act", 3)
    u, cases = g.unit, 0
    target = g.record
    e.w32(target, 11)
    e.w32(target + 0xC, 22)
    for unit_type in (0, 1, 2):
        e.w32(u, unit_type)
        g.answers = {"attack skill": 0x123, "monster act": act}
        seen.clear()
        check("answer", g.call(0x56E230, target, ecx=0x777, edx=u), 1)
        head = [("before", 1), ("clear", u, 0), ("attack skill", u, 0, NEG)]
        check("head", g.log[:3], head)
        rest = g.log[3:]
        if unit_type == 0:
            check("player", rest, [("player mode", 0x777, u, 0x123, 7, 11, 22, 0 if bug else 1)])
        elif unit_type == 1:
            check("monster", [r[0] for r in rest], ["monster record", "monster act"])
            check("record args", (rest[0][1:3], rest[1][1], rest[1][3]), ((u, 4), 0x777, 1))
            check("target", seen, [target])
        else:
            check("other", rest, [])
        cases += 1
    e.w32(u, 0)
    return cases


def spot_clear(g, bug):
    """FUN_0056e450 (server) and FUN_004c7b20 (client): the target point clear of mask 5 at the missile's size."""
    e = g.e
    g.hook(0x620BB0, "room", 1)

    def point(x_at, y_at):
        """Write the case's target point through the two pointers."""
        e.w32(x_at, g.spot[0])
        e.w32(y_at, g.spot[1])
        return 0
    g.hook(0x56D2C0, "server point", 2, FAST)
    g.hook(0x4C52E0, "client point", 1, FAST)
    g.hook(0x64D800, "blocked", 6)
    cases = 0
    e.mu.mem_write(g.missiles + 2 * 0x1A4 + 0x18A, bytes([3]))
    for room in (0, 0x5000):
        for spot in ((0, 7), (7, 0), (40, 50)):
            for hit in (0, 1, 5, 0x10000):
                g.spot = spot
                g.answers = {"room": room, "server point": lambda game, unit, x, y: point(x, y),
                             "client point": lambda unit, x, y: point(x, y), "blocked": hit}
                clear = int(bool(room) and all(spot) and not hit & (NEG if bug else 0xFFFF))
                tail = [("blocked", room, spot[0], spot[1], 3, 3, 5)] if room and all(spot) else []
                for address, kwargs, args, asked in ((0x56E450, {"ecx": 0x777, "edx": g.unit}, (2,), "server point"),
                                                     (0x4C7B20, {"ecx": g.unit, "edx": 2}, (), "client point")):
                    check(f"spot {room} {spot} {hit}", g.call(address, *args, **kwargs) & 0xFF, clear)
                    check("calls", [c[0] for c in g.log], ["room", *([asked] if room else []), *[t[0] for t in tail]])
                    check("test", [c for c in g.log if c[0] == "blocked"], tail)
                    cases += 1
    return cases


def getters(g, bug):
    """FUN_00644150: 2 under state 0x86, else 0. FUN_00644360: a skill node's +8, 0 for none."""
    e = g.e
    g.hook(0x639DF0, "has state", 2)
    cases = 0
    for has in (0, 1, 5):
        g.answers = {"has state": has}
        check("shrine", g.call(0x644150, g.unit), 2 if has else int(bool(bug)))
        check("asked", g.log, [("has state", g.unit, 0x86)])
        cases += 1
    for mode in (0, 7, 18, NEG):
        e.w32(g.node + 8, mode)
        check("mode", g.call(0x644360, g.node), mode)
        cases += 1
    check("no node", g.call(0x644360, 0), 0)
    return cases + 1


def client_forwarders(g, bug):
    """The client's three: Attack's do (FUN_004c6030), a target command and a state callback."""
    e = g.e
    u, cases = g.unit, 0
    g.hook(0x64F460, "bow", 1)
    g.hook(0x645F00, "shot", 2)
    g.hook(0x4C5420, "client missile", 2, FAST)
    g.hook(0x4648F0, "target", 0)
    g.hook(0x4E4050, "melee", 0, FAST)
    for bow in (0, 1):
        for shot in (-1, 0, 9):
            def shot_row(unit, out, shot=shot):
                """The bow's missile row and, through the pointer, its second value."""
                e.w32(out, 77)
                return shot
            g.answers = {"bow": bow, "shot": shot_row, "target": 0x6000}
            e.w32(u + 0xC4, 1)
            check("attack", g.call(0x4C6030, 3, ecx=u, edx=4), 1)
            check("attack flag", e.r32(u + 0xC4), 0x01 if bug else 0x41)
            names = ["bow", "shot", *(["client missile"] if shot != -1 else [])] if bow else ["bow", "target", "melee"]
            check("attack calls", [c[0] for c in g.log], names)
            if bow and shot != -1:
                check("missile", g.log[2][1:], (u, shot, 4, 77))
            cases += 1
    g.hook(0x480C10, "command", 2, FAST)
    seen = []

    def command(kind, unit, request, one):
        """Keep the 0x1c-byte request."""
        seen.append(struct.unpack("<7I", e.read(request, 0x1C)))
        return 0
    g.answers = {"command": command}
    target = g.record
    e.w32(target, 1)
    e.w32(target + 0xC, 55)
    for at, kind, ident in ((target, 1, 55), (0, 6, NEG)):
        seen.clear()
        check("queued", g.call(0x4C7630, ecx=u, edx=at), 1)
        check("command", (g.log[0][1:3], g.log[0][4]), ((0x16, u), 1))
        check("request", seen, [(0, NEG, kind, ident, 1, 0, 0)])
        cases += 1
    g.hook(0x620250, "used", 1)
    g.hook(0x639DF0, "has state", 2)
    g.hook(0x6446A0, "node flags", 1)
    g.hook(0x643CE0, "skill id", 3)
    g.hook(0x4CA000, "charge", 0, (UC_X86_REG_ECX,))
    g.hook(0x4C9420, "whirlwind", 0, (UC_X86_REG_ECX,))
    g.hook(0x4C8B80, "leap", 0, (UC_X86_REG_ECX,))
    takes = {0x43: "charge", 0x4C: "whirlwind", 0x4D: "leap", 0x4E: "leap"}
    for do in range(0x40, 0x52):
        e.mu.mem_write(g.skills + 2 * 0x23C + 0x2E, struct.pack("<h", do))
        for node, state, flags, skill in ((0x50000, 0, 0, 2), (0, 0, 0, 2), (0x50000, 1, 0, 2), (0x50000, 0, 2, 2),
                                          (0x50000, 0, 0, -1), (0x50000, 0, 0, 16)):
            g.answers = {"used": node, "has state": state, "node flags": flags, "skill id": skill}
            g.call(0x4C7890, 0, ecx=u)
            runs = node and not state and not flags & 2 and skill == 2
            check(f"callback {do:x}", [c for c in g.log if c[0] in ("charge", "whirlwind", "leap")],
                  [(takes[do], u)] if runs and do in takes else [])
            cases += 1
    return cases


CHECKS = {
    "vitals": vitals, "pet cap": pet_cap, "kick start": kick_start, "do table": do_table, "summon tail": summon_tail,
    "refresh": refresh_and_state_end, "plain attack": plain_attack, "spot clear": spot_clear, "getters": getters,
    "client forwarders": client_forwarders,
}


def run(exe, bug=None):
    """Run every check on a fresh game each (their hooks differ); `bug` breaks that one's reading."""
    return {name: fn(Game(exe), name == bug) for name, fn in CHECKS.items() if bug in (None, name)}


if __name__ == "__main__":
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args not in ([], ["--mutation-check"]):
        sys.exit(__doc__)
    done = run(exe)
    print("ok: " + ", ".join(f"{name} {count}" for name, count in done.items()))
    if args:
        for name in CHECKS:
            try:
                run(exe, name)
            except AssertionError:
                print(f"caught: {name}")
            else:
                raise SystemExit(f"NOT caught: {name}")
        print("mutation check ok")
