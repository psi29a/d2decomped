# SPDX-License-Identifier: GPL-3.0-or-later
"""A d2d client's whole stay on a game.exe 1.14d host, the host run by game.exe's own code.

    uv run python host_session.py [--exe game.exe] [--mutation-check]
    uv run python host_session.py [--exe game.exe] inc > ../../tests/host_session_cases.inc

# gaps-runs: FUN_0052fa50 FUN_00539a30 FUN_00530190 FUN_005389a0 FUN_0052db10 FUN_00538ce0 FUN_005303d0
# gaps-runs: FUN_0052e320 FUN_0052e440 FUN_0052e110 FUN_00538f80 FUN_00538fc0 FUN_0052ca10 FUN_0052c8e0
# gaps-runs: FUN_0052caf0 FUN_0052cbe0 FUN_00530270

The bytes a d2d client sends (components/net/join.cpp) go into the server's packet handler 0x53f100, which is
stock with everything of the join under it:

- 0x68 -> 0x52c690 (the request's checks), 0x52fa50, 0x539a30 (the client's record), then 01, 00 and 02;
- 0x6c -> 0x52db10, 0x538ce0: the save put together from its chunks;
- 0x6b -> 0x530190: into the game, or B4 with the reason and the record gone;
- 0x6d -> 0x5389a0: the pong and the time it was heard;
- 0x69 -> 0x52c8e0 (only once in the game), 0x5303d0: everyone saved, 05, the save in B3 chunks, B0, 06;
- 0x6e, the library's lost connection -> 0x52cbe0, which lets it on to 0x530270 only for an id it does not
  know: a client on the host's list is never dropped by it.

The game's flush 0x52e440 -> 0x52e320 sends what is queued, and the save chunk by chunk through 0x52e110 (after
the autosave 0x52ca10 -> 0x532400 -> 0x532340 -> 0x538ce0, 0x538f80); its third failed send in a row runs
0x52caf0. What the others are told, 0x5a, goes into the client's handler 0x49eb10, for the line it shows.

Hooked: the sockets (0x52b330 the sends, 0x52b570 and 0x52b4f0 the closes, 0x52b5e0 and 0x52b610 the client's
game key), the game table 0x52e860, the allocator, reading the save (0x539760, which answers the case's
refusal) and writing one (0x569ad0, which writes the case's), placing the player (0x52c210, 0x5394a0), its units'
end (0x539da0, only its unlinking kept) and the string table.

tests/test_host_session.cpp runs the same stays with d2d's JoinSession: it must send each byte game.exe took here
and, from what game.exe sent, end in the same state with the same save.

`--mutation-check` changes game.exe's code one place at a time; the stays must notice each.
"""
import argparse

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

PACKET, FLUSH, SAVE_EACH = 0x53F100, 0x52E440, 0x52CA10
OURS, OTHER = 0x105, 0x206
IN_GAME = 4
SLOT, KEY = 1, 0x77
NAME = b"Tester"
MUTATIONS = {
    "02 not sent": (0x52FC0C, "e80fb70000", "9090909090"),
    "a reason of its own": (0x5301ED, "8bd0", "8bd6"),
    "chunks laid over each other": (0x538D72, "03c1", "9090"),
    "the save never complete": (0x538DC8, "751f", "eb1f"),
    "a pong unheard": (0x538A6E, "898ed8030000", "909090909090"),
    "chunks of 254": (0x52E173, "bbff000000", "bbfe000000"),
    "chunk every seventh": (0x52E14C, "05000000", "06000000"),
    "nobody saved on leaving": (0x530441, "e8cac5ffff", "9090909090"),
    "left as dropped": (0x5304D4, "c645d503", "c645d500"),
    "a fourth failure allowed": (0x52E3FF, "83bec401000003", "83bec401000004"),
    "lost for a known client": (0x53F34A, "0f8426ffffff", "909090909090"),
    "leaving from the load": (0x52C8E0, "ba04000000", "ba01000000"),
}


def pattern(size, salt):
    """A save's bytes; tests/test_host_session.cpp makes the same."""
    return bytes((index * 7 + salt) & 0xFF for index in range(size))


def character(size):
    """The .d2s a stay uploads: the fields the join reads, then the pattern."""
    save = bytearray(pattern(size, 3))
    save[:4] = b"\x55\xaa\x55\xaa"
    save[0x14:0x24] = NAME.ljust(16, b"\0")
    save[0x28] = 3
    return bytes(save)


def join_packets(save):
    """What the client sends on the host's hello: 0x68, then the save in 0x6c chunks."""
    request = bytearray(37)
    request[0] = 0x68
    request[5:7] = SLOT.to_bytes(2, "little")
    request[7] = save[0x28]
    request[8:12] = (14).to_bytes(4, "little")
    request[0x15:0x15 + len(NAME)] = NAME
    chunks = [bytes([0x6C, len(part)]) + len(save).to_bytes(4, "little") + part + b"\0"
              for part in (save[at:at + 255] for at in range(0, len(save), 255))]
    return [bytes(request), *chunks]


class Host:
    """One game with a player of its own on it, in the emulated game.exe."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.exe_strings = machine.alloc(0x40)
        machine.mu.mem_write(self.exe_strings, "x%s".encode("utf-16-le"))
        self.record, self.flags = machine.alloc(0x400), machine.alloc(0x40)
        machine.w32(self.flags + 8, 4)
        self.now = 1_000_000
        for address, (name, _) in list(machine.slots.items()):
            if name == "GetTickCount":
                machine.slots[address] = (name, lambda _: (self.now, 0))
        ecx, edx = (lambda e: e.mu.reg_read(UC_X86_REG_ECX)), (lambda e: e.mu.reg_read(UC_X86_REG_EDX))
        machine.hook(0x52E860, lambda e: self.game if ecx(e) == KEY else 0, 0)
        machine.hook(0x52B610, lambda _: KEY, 1)
        machine.hook(0x52B5E0, lambda _: 0, 2)
        machine.hook(0x40B430, lambda e: e.alloc(edx(e)), 3)
        machine.hook(0x40B480, lambda _: 0, 3)
        machine.hook(0x52B330, self.sent, 4)
        machine.hook(0x52B910, lambda _: 0, 0)
        machine.hook(0x52B570, lambda e: self.closed.append(e.arg(0)) or 0, 1)
        machine.hook(0x52B4F0, lambda e: self.closed.append(e.arg(0)) or 0, 3)
        machine.hook(0x539760, self.load, 4)
        machine.hook(0x52C210, lambda _: 0, 0)
        machine.hook(0x5394A0, lambda _: 0, 4)
        machine.hook(0x539DA0, self.remove, 1)
        machine.hook(0x54AA40, lambda e: self.told.append(e.read(edx(e), 40)) or 0, 0)
        machine.hook(0x52D980, lambda _: 0, 0)
        machine.hook(0x554100, lambda e: e.w32(e.arg(1), 6) or 1, 3)
        machine.hook(0x5531C0, lambda e: self.by_unit(ecx(e)), 1)
        machine.hook(0x569AD0, self.write_save, 5)
        machine.hook(0x524A30, lambda e: self.lines.append(ecx(e)) or self.exe_strings, 0)
        machine.hook(0x49E3A0, lambda e: self.lines.append(-(edx(e) & 0xFF)) or 0, 0)
        machine.w32(0x883D38, machine.alloc(0x80))
        machine.w32(0x882D34 + 4 * SLOT, KEY)
        machine.w32(0x8846D8, 1)
        self.unit, self.other_unit = machine.alloc(0x100), machine.alloc(0x100)
        self.game = 0

    def open(self):
        """A new TCP/IP game with one other player in it."""
        machine = self.machine
        for table in (0x8842A8, 0x883EA8):
            machine.mu.mem_write(table, bytes(0x400))
        self.game = machine.alloc(0x2000)
        machine.w32(self.game + 0x18, machine.alloc(0x20))
        machine.w32(self.game + 0x1D28, self.flags)
        machine.mu.mem_write(self.game + 0x6A, b"\x01")
        other = machine.alloc(0x518)
        machine.w32(other, OTHER)
        machine.w32(other + 4, 4)
        machine.mu.mem_write(other + 0xD, b"Host\0")
        machine.w32(other + 0x174, self.other_unit)
        machine.w32(other + 0x1A8, self.game)
        machine.w32(other + 0x3D4, 0x21)                     # its unit known, the host's own client
        machine.w32(self.game + 0x88, other)
        machine.w32(self.game + 0x8C, 1)
        machine.w32(0x8842A8 + 4 * (OTHER & 0xFF), other)
        self.other = other
        self.refusal, self.failing, self.salt, self.save_size = 0, False, 0, 0
        self.wire, self.told, self.closed, self.saved, self.loaded = [], [], [], [], None

    def clients(self):
        """The game's client list."""
        machine, out = self.machine, []
        at = machine.r32(self.game + 0x88)
        while at:
            out.append(at)
            at = machine.r32(at + 0x4A8)
        return out

    def ours(self):
        """Our client's record, or 0."""
        return next((at for at in self.clients() if self.machine.r32(at) == OURS), 0)

    def by_unit(self, unit):
        """0x5531c0: a player unit's client."""
        return next((at for at in self.clients() if self.machine.r32(at + 0x174) == unit), 0)

    def sent(self, machine):
        """0x52b330(flag, client, bytes, length): one frame to a client; 0 when it fails."""
        if machine.arg(1) != OURS:
            return 1
        if self.failing:
            return 0
        self.wire.append(machine.read(machine.arg(2), machine.arg(3)))
        return 1

    def load(self, machine):
        """0x539760(ECX client): the uploaded save read; the case's refusal, or 0 and a unit."""
        client = machine.mu.reg_read(UC_X86_REG_ECX)
        self.loaded = machine.read(machine.r32(client + 0x17C), machine.r32(client + 0x180))
        assert machine.r32(client + 0x3D4) & 8, "the save is not whole"
        if not self.refusal:
            machine.w32(client + 0x174, self.unit)
            machine.w32(client + 0x3D4, machine.r32(client + 0x3D4) | 1)
        return self.refusal

    def write_save(self, machine):
        """0x569ad0(EDX unit, buffer, size*, 0x2000, ..): the .d2s written."""
        unit = machine.mu.reg_read(UC_X86_REG_EDX)
        self.saved.append(unit)
        save = pattern(self.save_size, self.salt)
        machine.mu.mem_write(machine.arg(0), save)
        machine.w32(machine.arg(1), len(save))
        return 0

    def remove(self, machine):
        """0x539da0(ECX game, EDX id): off the game's list and the id table."""
        number, before = machine.mu.reg_read(UC_X86_REG_EDX), self.game + 0x88 - 0x4A8
        while machine.r32(before + 0x4A8):
            at = machine.r32(before + 0x4A8)
            if machine.r32(at) == number:
                machine.w32(before + 0x4A8, machine.r32(at + 0x4A8))
                machine.w32(0x8842A8 + 4 * (number & 0xFF), 0)
                break
            before = at
        return 0

    def receive(self, packet, client=OURS):
        """One packet from a client into the handler; what the host sent for it."""
        self.wire = []
        record = client.to_bytes(4, "little") + packet
        self.machine.mu.mem_write(self.record, record)
        self.machine.call(PACKET, ecx=self.record, limit=3_000_000, require_return=True)
        return self.wire

    def flush(self):
        """The game's flush of every client."""
        self.wire = []
        self.machine.call(FLUSH, ecx=self.game, limit=3_000_000, require_return=True)
        return self.wire

    def line(self, packet):
        """The strings and the colour of the line a client shows for a 0x5a."""
        self.lines = []
        self.machine.call(0x49EB10, ecx=self.machine.put(packet), limit=3_000_000)
        return self.lines


class Stay:
    """One stay of our client's, step by step: what it sent (C) and what the host sent it (S)."""

    def __init__(self, host, upload, refusal=0, autosave=0, last=0, end="leave"):
        self.host, self.steps = host, []
        self.upload, self.refusal, self.autosave, self.last, self.end = upload, refusal, autosave, last, end

    def client(self, packet):
        """The client sends a packet; what the host answers at once."""
        self.steps.append(("C", packet))
        self.heard(self.host.receive(packet))

    def heard(self, frames):
        """Frames from the host."""
        self.steps += [("S", frame) for frame in frames]

    def play(self):
        """The whole stay; raises AssertionError where the host does otherwise than the disassembly says."""
        host, machine = self.host, self.host.machine
        host.open()
        host.refusal = self.refusal
        save = character(self.upload)
        for packet in join_packets(save):
            self.client(packet)
        client = host.ours()
        assert client and machine.r32(host.game + 0x8C) == 2, "no record for the client"
        assert machine.read(client + 0xD, 7) == NAME + b"\0" and machine.r32(client + 8) & 0xFF == save[0x28]
        assert machine.r32(client + 0x3D8) == host.now + 180_000
        assert host.receive(b"\x69") == [] and host.ours(), "left before it was in"
        self.heard(host.flush())
        self.client(b"\x6b")
        assert host.loaded == save, "the save put together otherwise"
        if self.refusal:
            assert not host.ours() and host.closed == [OURS]
            return
        assert machine.r32(client + 4) == 3
        machine.call(0x53B320, ecx=client, edx=IN_GAME)       # what 0x52d440 does once the act is up
        machine.call(0x5386D0, ecx=client, edx=IN_GAME)
        self.heard(host.flush())
        host.now += 5000
        self.client(b"\x6d" + (6000).to_bytes(4, "little") + bytes(8))
        assert machine.r32(client + 0x3D8) == host.now and machine.r32(client + 0x500) == 1
        assert machine.r32(client + 0x4B4) == host.now - 6000 & 0xFFFFFFFF
        self.heard(host.flush())
        assert host.receive(b"\x6e") == [] and host.ours(), "a lost connection took a client off"
        if self.autosave:
            self.save(self.autosave, 11)
            machine.call(SAVE_EACH, ecx=host.game, limit=3_000_000)
            assert sorted(host.saved) == [host.unit, host.other_unit]
            chunks = -(-self.autosave // 255)
            for turn in range(6 * chunks):
                frames = host.flush()
                assert len(frames) == (turn % 6 == 5), "a chunk every sixth flush"
                self.heard(frames)
            assert host.flush() == []
        host.saved.clear()
        self.save(self.last, 23)
        if self.end == "leave":
            self.client(b"\x69")
            assert sorted(host.saved) == [host.unit, host.other_unit], "not everyone saved"
            assert self.steps[-2][1] == b"\xb0"
            event, line = 3, [0xE3A, -4]
        else:
            host.failing = True
            host.receive(b"\x6d" + bytes(12))
            for failed in range(3):
                assert host.ours() and not host.told, f"gone after {failed} failed sends"
                host.flush()
            event, line = 0, [0xE37, -4]
        assert not host.ours() and host.closed == [OURS]
        assert len(host.told) == 1 and host.told[0][:3] == bytes([0x5A, event, 4]) and host.told[0][8:15] == NAME + b"\0"
        shown = host.line(host.told[0])
        assert [shown[0], shown[-1]] == line, f"the line {shown}"

    def save(self, size, salt):
        """What the next save written will be."""
        self.host.save_size, self.host.salt = size, salt


def stays(host):
    """The saves around a chunk's size, the refusals, and both ways out."""
    yield Stay(host, 0x2C, last=1)
    yield Stay(host, 254, last=255)
    yield Stay(host, 255, autosave=256, last=254)
    yield Stay(host, 256, autosave=510, last=511)
    yield Stay(host, 511, autosave=255, last=300)
    yield Stay(host, 600, refusal=0x10)
    yield Stay(host, 300, refusal=0x1F)
    yield Stay(host, 300, autosave=300, last=300, end="drop")


def difference(host):
    """The first stay that goes otherwise, or None."""
    want = STOCK_STEPS
    for number, stay in enumerate(stays(host)):
        try:
            stay.play()
        except (AssertionError, RuntimeError, SystemExit, KeyError, IndexError) as error:
            return f"stay {number}: {error!r}"
        if want and stay.steps != want[number]:
            at = next((n for n, (left, right) in enumerate(zip(stay.steps, want[number], strict=False)) if left != right), "end")
            return f"stay {number}: step {at} differs"
    return None


STOCK_STEPS = []


def main():
    """Check, or print the test's stays."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", nargs="?", choices=("check", "inc"), default="check")
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    host = Host(args.exe)
    wrong = difference(host)
    if wrong:
        raise SystemExit(f"FAIL {wrong}")
    played = list(stays(host))
    for stay in played:
        stay.play()
    STOCK_STEPS.extend(stay.steps for stay in played)
    if args.mode == "inc":
        print("// Stays on game.exe's host (tools/emu/host_session.py inc): the save's size, the refusal, the autosave's and")
        print("// the last save's sizes, whether it left, then what the client sent (C) and the host's frames (S).")
        for stay in played:
            steps = " ".join(f"{who}:{sent.hex()}" for who, sent in stay.steps)
            print(f"    {{ {stay.upload}, {stay.refusal:#x}, {stay.autosave}, {stay.last}, {'true' if stay.end == 'leave' else 'false'},")
            for at in range(0, len(steps), 160):
                print(f'      "{steps[at:at + 160]}"{"" if at + 160 < len(steps) else " },"}')
        return
    print(f"ok: {len(played)} stays, {sum(len(stay.steps) for stay in played)} packets and frames")
    if args.mutation_check:
        for name, (address, stock, changed) in MUTATIONS.items():
            mutant = Host(args.exe)
            assert mutant.machine.read(address, len(stock) // 2) == bytes.fromhex(stock), name
            mutant.machine.mu.mem_write(address, bytes.fromhex(changed))
            caught = difference(mutant)
            if not caught:
                raise SystemExit(f"FAIL mutation '{name}' not caught")
            print(f"caught {name}: {caught[:150]}")


if __name__ == "__main__":
    main()
