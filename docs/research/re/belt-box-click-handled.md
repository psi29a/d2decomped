# A press over a belt slot lifts that slot's item into the hand

`FUN_00499d10` sits at 0x499d10, 208 bytes long and taking one stack argument (`ret 4`), a message record. It is a click
handler for the belts: after two gates it asks whether the cursor sits on a belt slot, reads the cursor state twice, maps
the point onto a belt box, and takes that box's item out with `FUN_00498a90`. Oracle:
`tools/emu/belt_box_click_handled.py` (50-case sweep, eleven mutants caught).

```text
0x499d13 CALL FUN_0044da30 / TEST EAX,EAX / JNE 0x499dd2   ; DAT_0x7a0620, the leave flag
0x499d20 CALL FUN_00463df0 / TEST EAX,EAX / JNE 0x499dd2   ; the player unit and its mode
0x499dd2 [record+0x18] = 0                                  ; both gates, and nothing else on this path
0x499d2f ESI = record
0x499d32 EAX = word [ESI+0xe] (y), stored over the argument slot
0x499d37 EDI = word [ESI+0xc] (x)
0x499d3e EBX = FUN_00463dd0()                               ; client_player, names.tsv row for that address
0x499d47 CALL FUN_00498dc0(ECX record)                      ; d2common-items.md:25 reads the answer as "on a belt slot"
0x499dc1 miss: EAX = 0; [ESI+0x18] = 0; DAT_0x7bef94 = 0    ; no notify, and the result word is left alone
0x499d50 hit:  [ESI+0x18] = 1; [ESI+0x1c] = 0
0x499d5e EAX = FUN_00468830()                               ; DAT_0x7a6af0, the cursor state (one instruction: MOV/RET)
0x499d63 if state == 6: CALL FUN_00453ec0()                 ; argumentless; reads DAT_0x7a6abc itself
0x499d6f else read the state a second time, and if it is 8: ECX 0x4c, EDX -1, CALL FUN_00478680
0x499d83 ECX = y (the stashed word), one stack dword pushed, CALL FUN_004987e0
0x499d8e test/jge: a negative answer is "no box under this point" -> [ESI+0x18] = 0 and return, no notify
0x499da0 EAX = (record[+0x8] >> 2) & 1, ECX = [EBX+0x60], EDX = EBX, CALL FUN_00498a90
0x499db5 CALL FUN_00420290(record)                          ; the notify, and this is its only path
```

Two details carry weight. The second cursor state read happens on the branch where the first one was not 6, so a case
with the state at 8 reads that global twice; and the negative box answer un-marks handled after the hit path already set
the result word to 0, which is why the exit there leaves `+0x1c` at 0.

## What belongs to it

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00499d10` | `belt_box_click_handled` | One stack argument (`ret 0x4`), a message record. Skips the body when `DAT_0x7a0620` is non-zero or `FUN_00463df0()` returns non-zero, leaving `+0x18` = 0. Otherwise it reads the record's y and x words, takes the client player (`FUN_00463dd0`), and asks `FUN_00498dc0(record)` whether the point lies on a belt slot; when it does not, `DAT_0x7bef94` is cleared. On a hit it sets `+0x18` = 1 and `+0x1c` = 0, runs `FUN_00453ec0()` for cursor state 6 or `FUN_00478680(0x4c, -1)` for state 8 after a second read, maps the y word through `FUN_004987e0` and, when that answer is not negative, calls `FUN_00498a90((record[+0x8] >> 2) & 1, player[+0x60], player)` then `FUN_00420290(record)`. No direct call site in the image (call and pointer scan, 2026-12-09) | no counterpart in `apps/d2d/session/input.cpp`, which maps belt boxes to hit points at lines 926-932 without taking an item out of one |

## The gates

`FUN_0044da30` is `mov eax,[ds:0x7a0620]; ret`. net-join.md:1041 calls that global the leave flag, and
frontier-ring.md:213 has the client's game start write it. `FUN_00463df0` reads `[ds:0x7a6a70]`, returns 1 when that is
null, and otherwise compares `[unit+0x10]` with 0x11; collision.md reads +0x10 as the unit's current mode and uses 0x11
for a dead player target. The pair guards a hundred call sites across the binary (the disassembly shows it at 0x468990,
0x4689dd and 0x468b20), so it is the usual "is input allowed here" pair rather than anything specific to this handler.

## The two cursor state reads

`FUN_00468830` is `mov eax,[ds:0x7a6af0]; ret`. ui-module-frontier.md:104 documents `belt_hover_set` as testing the same
global for 6 or 8 before choosing between the box under the mouse and the box's item, so those two values are states of
the thing the cursor holds. `inv_click_left_half` (names.tsv row for that address) runs `FUN_00453ec0()` on state 6 as
well, which points at the same convention in the inventory click path.

`FUN_00498a90`, reached only when a box exists, is the take: unit-sounds.md:539 lists it among the places an item leaves
the belt for its use sound, and `item_use_check` (ui-module-frontier.md:105) names it as that check's caller. Its first
argument is one bit of the record's dword at +0x8, shifted out by 2.

## How it is reached

The disassembly of the whole binary holds no `call` to 0x499d10. A byte scan finds one absolute pointer to it, at VA
0x6d5f54 in `.rdata`, inside a run of twelve-byte records read by `FUN_00451db0` and `FUN_00451e10`: each takes a base in
EDX and passes `[base]`, `[base+4]` and `[base+8]` on to `FUN_00451c70` / `FUN_00451d10`. The record holding this address
starts at 0x6d5f4c with the id 0x204 in its second word; the neighbours carry 0x200 through 0x204. act1-end.md:212 reads
that numbering for the same kind of table as "0x201 / 0x204 press, 0x202 / 0x205 release, 0x200 move", which makes 0x204 a
press code. So the handler is reached by registration rather than by a call site, and its input is a press record.

## d2d

`apps/d2d/session/input.cpp` walks `scene->belts[...]` to produce hit points for the belt boxes (lines 926-932) and asks
for `rules::auto_belt` when a held item is dropped over them (line 1075), while `net.cpp:595` sends `c2s::auto_belt`.
What is missing here is the press path that lifts an item back out of a belt box through `FUN_00498a90`.

## Oracle notes

- Each of the ten callees is stubbed, so what is measured is the order of the calls plus three watched words: `+0x18`, `+0x1c`
  and `DAT_0x7bef94`. The record sits inside a larger block at offset 16 so a derived pointer shows as a different offset,
  and the block is filled with a sentinel to show which fields moved.
- Cases: both gates clear or one set, the slot test both ways, cursor states 6, 8 and another value, an existing box and
  a negative one, two y points far apart, and two index words so the shifted-out bit takes both values: 48 combinations, plus
  the two gate cases the script appends (50 in the sweep).
- `FUN_00420290` needs a hook: its real body runs against the watched record.