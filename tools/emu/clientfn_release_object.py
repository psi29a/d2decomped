# SPDX-License-Identifier: GPL-3.0-or-later
"""ClientFn 13 of the object dispatch table: FUN_004bdc10, the object's release.

Run: cd tools/emu && .venv/bin/python clientfn_release_object.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004bdc10

`FUN_004bdc10` (139 bytes, 0x4bdc10..0x4bdc9a) is the ClientFn 13 entry of the
19-slot table at `0x7277f0`.

    004bdc10  PUSH ESI / MOV ESI,ECX
    004bdc13  TEST ESI,ESI / JE 0x004bdc1d   ; a null object skips the state test
    004bdc17  CMP dword ptr [ESI + 0x10],0x0
    004bdc1b  JNE 0x004bdc97                 ; busy (state != 0): answer 1, nothing else
    004bdc1d  PUSH EDI / CALL 0x00463dd0     ; the client player
    004bdc23  MOV EDI,EAX
    004bdc25  TEST EDI,EDI / JE 0x004bdc92   ; no player: answer 1
    004bdc29  PUSH 0x0 / PUSH 0x27
    004bdc31  CALL 0x004b32d0                ; (0x27, 0) -> a handle
    004bdc36  PUSH EAX / CALL 0x0065c310     ; (handle) -> the first sub-object
    004bdc3b  TEST EAX,EAX / JE 0x004bdc92   ; null sub-object: answer 1
    004bdc3d  PUSH 0x4 / PUSH 0x27
    004bdc42  CALL 0x004b32d0                ; (0x27, 4) -> a handle
    004bdc47  PUSH EAX / CALL 0x0065c310     ; (handle) -> the second sub-object
    004bdc4c  TEST EAX,EAX / JNE 0x004bdc92  ; busy sub-object: answer 1
    004bdc4e  CALL 0x00463dd0                ; the player again
    004bdc53  PUSH EAX / PUSH ESI
    004bdc55  CALL 0x006416d0                ; (object, player) -> the distance
    004bdc5a  CMP EAX,0x19
    004bdc5d  JGE 0x004bdc92                 ; signed: 25 or more: answer 1, no release
    004bdc5f  MOV EDX,[EDI + 0x2c]
    004bdc62  TEST EDX,EDX / JE 0x004bdc6d   ; nothing to free
    004bdc64  PUSH EDX
    004bdc68  CALL 0x00648730                ; free()
    004bdc6d  MOV EAX,[ESI + 0xc]            ; the object's handle
    004bdc70  PUSH 0x0 / PUSH EAX / PUSH 0x2
    004bdc77  MOV ECX,0x13 / MOV EDX,EDI
    004bdc7c  CALL 0x00481030                ; (0x13, player, 2, handle, 0)
    004bdc81  PUSH 0x2 / PUSH ESI
    004bdc84  CALL 0x00624690                ; (object, 2)
    004bdc89  XOR EDX,EDX / MOV ECX,ESI
    004bdc8d  CALL 0x00470610                ; (object, 0)
    004bdc92  POP EDI / MOV AL,0x1 / POP ESI / RET
    004bdc97  MOV AL,0x1 / POP ESI / RET

The state gate is an equality against zero (`JNE`), so any non-zero dword at
`+0x10` answers 1 without touching anything else. Otherwise the body needs
the client player from `0x463dd0` (NULL answers 1), resolves the two
sub-objects and answers 1 if the first lookup is NULL or the second is
non-NULL, and then measures the distance with `0x6416d0(object, player)`.
That distance is compared signed with 0x19 (`JGE`): 25 or more answers 1 with
nothing released. Below it the body frees the *player's* `+0x2c` pointer when
it is set, dispatches kind 0x13 with the player, sub-kind 2 and the object's
`+0xc` handle, then calls the pair with word 2 and answers 1.

Cases cover states 0, 1 and 0xffffffff, a NULL first and second sub-object, a
NULL and a set player pointer, distances of 0, 0x17, 0x18, 0x19, 0x1a,
0x7fffffff, 0x80000000 and 0xffffffff (both sides of the signed 0x19), and a
NULL client player. `--mutation-check` plants one defect at a time in the model
and requires each of them to be caught. Checks game.exe only.
"""
import _clientfn_rig as rig

FUNC = 0x4BDC10
NAME = "clientfn_release_object"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MUTATIONS = ("busy_ignored", "player_zero_ignored", "kind_sub_five", "second_handle_null",
             "threshold_18", "threshold_26", "threshold_unsigned", "no_free",
             "dispatch_word_one", "dispatch_word_three", "dispatch_handle_swap",
             "pair_word_three", "missing_player", "missing_load")


def signed(value):
    """A dword as the x86 `JGE` sees it."""
    return value - 0x100000000 if value & 0x80000000 else value


class Model(rig.Model):
    """The state gate, the two lookups, the signed 0x19 and the release."""

    defect = None

    def body(self, case):
        if self.state != 0 and self.defect != "busy_ignored":
            return 1
        player = self.call("PLAYER", value="player" if case.player else 0)
        if player == 0 and self.defect != "player_zero_ignored":
            return 1
        label = player
        first = self.call("KIND_LOOKUP", 0x27, 0, value=self.lookup("KIND_LOOKUP", (0x27, 0), 0x1000))
        if self.call("HANDLE_LOOKUP", first, value=self.lookup("HANDLE_LOOKUP", first, 1)) == 0:
            return 1
        sub = 5 if self.defect == "kind_sub_five" else 4
        second = self.call("KIND_LOOKUP", 0x27, sub, value=self.lookup("KIND_LOOKUP", (0x27, sub), 0x1000))
        busy = self.call("HANDLE_LOOKUP", second, value=self.lookup("HANDLE_LOOKUP", second, 0))
        if busy != 0 and self.defect != "second_handle_null":
            return 1
        if self.defect != "missing_player":
            self.call("PLAYER", value="player" if case.player else 0)
        distance = self.call("DISTANCE", "obj", label, value=self.answer("DISTANCE", 0))
        threshold = {"threshold_18": 0x18, "threshold_26": 0x1A}.get(self.defect, 0x19)
        above = distance >= threshold if self.defect == "threshold_unsigned" else signed(distance) >= threshold
        if above:
            return 1
        if self.player_free != 0 and self.defect != "no_free":
            self.call("FREE", "free", value=self.answer("FREE", 0))
        word = {"dispatch_word_one": 1, "dispatch_word_three": 3}.get(self.defect, 2)
        handle = "obj" if self.defect == "dispatch_handle_swap" else ("handle" if self.handle else 0)
        self.call("DISPATCH", 0x13, label, word, handle, 0, value=self.answer("DISPATCH", 0))
        flag = 3 if self.defect == "pair_word_three" else 2
        self.call("STATE_FLAG", "obj", flag, value=self.answer("STATE_FLAG", 0))
        if self.defect != "missing_load":
            self.call("STATE_LOAD", "obj", 0, value=self.answer("STATE_LOAD", 0))
        return 1


def _case(label, *, state, distance, first, second, free, player=True):
    """One case, with the two handle lookups resolved by their table values."""
    return rig.Case(label=label, state=state, handle=0x5000, player_free=free, player=player,
                    answers={"KIND_LOOKUP": {(0x27, 0): 0x1000, (0x27, 4): 0x2000},
                             "HANDLE_LOOKUP": {0x1000: first, 0x2000: second},
                             "DISTANCE": distance, "FREE": 1, "DISPATCH": 1,
                             "STATE_FLAG": 1, "STATE_LOAD": 1})


def cases(count):
    """Every gate of the release: state, both sub-objects, the signed 0x19 and the free."""
    out = []
    distances = (0, 0x17, 0x18, 0x19, 0x1A, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    for state in (0, 1, 0xFFFFFFFF):
        for first in (0, 1):
            for second in (0, 1):
                for distance in distances:
                    for free in (0, 0x7000):
                        out.append(_case(f"state {state:#x} first {first} second {second} "
                                         f"distance {distance:#x} free {free:#x}",
                                         state=state, distance=distance, first=first,
                                         second=second, free=free))
    for first in (0, 1):
        for second in (0, 1):
            for free in (0, 0x7000):
                out.append(_case(f"no player first {first} second {second} free {free:#x}",
                                 state=0, distance=0, first=first, second=second, free=free, player=False))
    while len(out) < count:
        index = len(out)
        out.append(_case(f"random {index}", state=0 if index % 3 == 0 else 1,
                         distance=(index * 0x35) & 0x3F, first=index % 2,
                         second=(index // 2) % 2, free=(index % 2) * 0x7000))
    return out


if __name__ == "__main__":
    rig.cli(FUNC, NAME, SHA256, Model, cases, MUTATIONS)
