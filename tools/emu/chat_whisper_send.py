# SPDX-License-Identifier: GPL-3.0-or-later
"""Who gets a chat line on game.exe 1.14d's host: C->S 0x15's handler with its two callbacks.

    export D2_MPQ_DIR=/path/to/d2
    uv run python chat_whisper_send.py                    # game.exe against the reading
    uv run python chat_whisper_send.py --cases            # the rows, for d2d's test
    uv run python chat_whisper_send.py --mutation-check

Four players (Amy speaks; Bob, Cid and a second "bob") with their relation nodes. FUN_0054a5d0 runs
whole, with the walk over the clients FUN_0052ded0, the callbacks FUN_0054a470 (no target) and
FUN_0054a510 (a target named), the relation test FUN_0055b300 and the name match FUN_00413590 for
real; every S->C 0x26 (FUN_0053c750) and 0x5a (FUN_0053c850) is kept with the client it goes to.

A line with a target goes to each client whose name matches whatever the case, unless that player
squelched the speaker (their flag 4) or the speaker set them not heard (the speaker's flag 2). The
speaker then gets one answer: 0x5a event 0xd (someone refused it), else event 4 (nobody has the
name), else the line back as 0x26 type 6 under the target's name. A line without one goes to
everybody those flags let hear it, the speaker too, with no answer.

Hooked, not claimed: the unit and player data lookups, the speaker's level FUN_00625480 and the
third-party test FUN_0054a420 (0: nobody is trading).
"""
# gaps-runs: 0x54a5d0 0x54a510 0x54a470
import itertools
import sys

import _monster_world as mw
from _monster_world import require

NAMES = ("Amy", "Bob", "Cid", "bob")
FLAGS = (0, 1, 2, 4, 6, 8, 0xB)
TARGETS = ("", "Bob", "BOB", "bO", "Bobb", "Cid", "Amy", "Zed", "ABCDEFGHIJKLMNO", "ABCDEFGHIJKLMNOP")
MUTATIONS = ("case-kept", "prefix-matches", "squelch-ignored", "not-heard-ignored", "flags-other-way", "first-match-only",
             "nobody-before-refused", "echo-always", "one-heard-is-enough", "no-echo", "echo-own-name", "own-line-skipped")
mutation = None


def mut(name):
    """True while the reading carries the deliberate defect `name` (--mutation-check)."""
    return mutation == name


class Rig:
    """One game.exe with four clients in a game."""

    def __init__(self):
        """Lay out the game, its client list and each player's data with a relation node a head."""
        self.w = mw.World()
        self.m = m = self.w.m
        self.game = m.alloc(0x200)
        self.clients = [m.alloc(0x600) for _ in NAMES]
        self.units = [m.alloc(0x100) for _ in NAMES]
        self.data = [m.alloc(0x200) for _ in NAMES]
        self.nodes = [[m.alloc(0x20) for _ in NAMES] for _ in NAMES]
        m.w32(self.game + 0x88, self.clients[0])
        for index, name in enumerate(NAMES):
            client = self.clients[index]
            m.w32(client + 4, 4)
            self.w.write(client + 0xD, name.encode() + b"\0")
            m.w32(client + 0x1A8, self.game)
            m.w32(client + 0x4A8, self.clients[index + 1] if index + 1 < len(NAMES) else 0)
            m.w32(self.units[index] + 0xC, index + 1)
            m.w32(self.data[index] + 0x9C, client)
            others = [other for other in range(len(NAMES)) if other != index]
            m.w32(self.data[index] + 0x38, self.nodes[index][others[0]])
            for place, other in enumerate(others):
                m.w32(self.nodes[index][other], other + 1)
                m.w32(self.nodes[index][other] + 0x10, self.nodes[index][others[place + 1]] if place + 1 < len(others) else 0)
        self.sent = []
        m.hook(0x62_21A0, lambda c: self.data[self.units.index(c.arg(0))], 1)
        m.hook(0x53_7860, lambda c: self.units[self.clients.index(c.arg(0))], 2)
        m.hook(0x55_2F60, lambda c: self.units[c.arg(0) - 1], 1)
        m.hook(0x62_5480, lambda _c: 9, 3)
        m.hook(0x54_A420, lambda _c: 0, 2)
        m.hook(0x53_C750, self.line, 0)
        m.hook(0x53_C850, self.event, 0)

    def registers(self):
        """The fastcall pair (the client's index, the packet)."""
        read = self.m.mu.reg_read
        return self.clients.index(read(mw.UC_X86_REG_ECX)), read(mw.UC_X86_REG_EDX)

    def line(self, current):
        """S->C 0x26: (client, "line", type, name, message)."""
        client, packet = self.registers()
        name, message = (current.read(packet + at, size).split(b"\0")[0].decode() for at, size in ((0xA, 16), (0x1A, 0x100)))
        self.sent.append((client, "line", current.read(packet + 1, 1)[0], name, message))
        return 0

    def event(self, current):
        """S->C 0x5a: (client, "event", event, name)."""
        client, packet = self.registers()
        self.sent.append((client, "event", current.read(packet + 1, 1)[0], current.read(packet + 8, 16).split(b"\0")[0].decode()))
        return 0

    def say(self, target, theirs, ours, only):
        """Amy's line to `target`; everyone's flags toward her `theirs` (`only` Bob's: the others' 0), hers toward everyone `ours`."""
        for other in range(1, len(NAMES)):
            self.m.w32(self.nodes[other][0] + 4, theirs if other == 1 or not only else 0)
            self.m.w32(self.nodes[0][other] + 4, ours)
        packet = bytes([0x15, 2 if target else 1, 0]) + b"hi\0" + target.encode() + b"\0\0"
        self.sent.clear()
        require(self.w.run(0x54A5D0, self.m.put(packet), len(packet), ecx=self.game, edx=self.units[0], nstack=2) == 0, "refused")
        return list(self.sent)


def reading(target, theirs, ours, only):
    """What `Rig.say` should have sent."""
    target = target[:15]
    sent, found, blocked = [], False, False
    for index, name in enumerate(NAMES):
        flags, mine = theirs if index == 1 or not only else 0, ours
        if mut("flags-other-way"):
            flags, mine = mine, flags
        refused = (flags & 4 and not mut("squelch-ignored")) or (mine & 2 and not mut("not-heard-ignored"))
        if not target:
            if (index == 0 and not mut("own-line-skipped")) or (index and not refused):
                sent.append((index, "line", 1, "Amy", "hi"))
            continue
        same = name == target if mut("case-kept") else name.lower() == target.lower()
        if mut("prefix-matches"):
            same = name.lower().startswith(target.lower())
        if not same or (found and mut("first-match-only")):
            continue
        if index and refused:
            blocked = True
            continue
        found = True
        sent.append((index, "line", 2, "Amy", "hi"))
    if target:
        if not found and (not blocked or mut("nobody-before-refused")):
            sent.append((0, "event", 4, target))
        elif blocked and not (found and mut("one-heard-is-enough")):
            sent.append((0, "event", 0xD, target))
        elif not mut("no-echo"):
            sent.append((0, "line", 6, "Amy" if mut("echo-own-name") else target, "hi"))
        if mut("echo-always") and blocked:
            sent.append((0, "line", 6, target, "hi"))
    return sent


def run_rows():
    """Every target against every pair of flags: the rows (target, theirs, ours, only, sent)."""
    rig, rows = Rig(), []
    for target, theirs, ours, only in itertools.product(TARGETS, FLAGS, FLAGS, (0, 1)):
        got, want = rig.say(target, theirs, ours, only), reading(target, theirs, ours, only)
        require(got == want, f"to {target!r}, flags {theirs} / {ours}: game.exe {got}, read as {want}")
        rows.append((target, theirs, ours, only, got))
    return rows


def run_all():
    """The count (the harness's hook)."""
    return len(run_rows())


if __name__ == "__main__":
    if "--cases" in sys.argv[1:]:
        print("// tools/emu/chat_whisper_send.py --cases: Amy's line to `target`, everyone's relation flags toward her, hers toward them, 1 when only Bob has his,")
        print("// and what each of Amy, Bob, Cid and bob is sent: a line's type (1, 2, 6) or an event (0x5a's 4, 0xd), then its name")
        for target, theirs, ours, only, sent in run_rows():
            each = ["".join(f"{entry[2]:x}:{entry[3]};" for entry in sent if entry[0] == index) for index in range(len(NAMES))]
            print(f'{{ "{target}", {theirs}, {ours}, {only}, {{ ' + ", ".join(f'"{text}"' for text in each) + " } },")
        sys.exit()
    mw.drive(__doc__, sys.modules[__name__], run_all, "chat lines handed out by game.exe's host")
