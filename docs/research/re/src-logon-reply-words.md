# SOURCE: the logon-reply words — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`):
`Disasm` over each function's own range, `DumpBytes` for its bytes and `XrefsTo`
over the two globals (`grep -nE '^0051a5' build/gaps/functions.tsv` lists the
rows). Four small accessors sit around two adjacent globals, `0x8818bc` and
`0x8818c0`; the one caller of the setters is `FUN_00521220`, the 0x50 AUTH_INFO
reply handler that [battlenet.md](../../design/battlenet.md) lines 81 and 92
describe. What the two words hold is not established from the image, so the rows
below claim the store and the load and nothing about their meaning. The **d2d**
column is as in [game-frontier.md](game-frontier.md). Each oracle's `ok:` line
prints how many fixed cases ran, and its `--mutation-check` run prints one
`caught` line per mutant, so the totals are read from those runs.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051a540` | `logon_reply_word_set` | 7 bytes, no callee: `MOV dword ptr [0x8818bc],ECX` then `RET`. No stack argument, no register change, the answer is whatever `EAX` held. `XrefsTo 0x8818bc` on 2026-12-09 lists this function as the only write and five reads: `FUN_0051a550`, `FUN_0051a580` (the 0x29 LOGONRESPONSE sender), `FUN_0051a660` (the 0x3A LOGONRESPONSE2 sender), `FUN_0051a7d0` (the 0x31 CHANGEPASSWORD sender) and `FUN_0051b460` (`d2d_bnet_logon_realm`, the 0x3E LOGONREALMEX sender). Its one caller `FUN_00521220` moves `[reply + 4]` into `ECX` at `0x52127d` and calls it at `0x521282`. | not compared |
| `FUN_0051a550` | `logon_reply_word_get` | 6 bytes, no callee: `MOV EAX,[0x8818bc]` (`A1` with the 32-bit offset) then `RET`, the answer in `EAX`. `XrefsTo 0x51a550` on 2026-12-09 lists four calls: three in `FUN_0051e0b0` (`0x51e120`, `0x51e13d`, `0x51e1dd`) and one in `FUN_0051e340` (`0x51e34a`). Neither caller has a names.tsv row; [battlenet.md](../../design/battlenet.md) line 61 lists `FUN_0051e0b0` as the sender of the 0x42 packet whose name is unconfirmed, and lines 101 to 102 place `FUN_0051e340` in the hashed CD key block of the 0x51 AUTH_CHECK send. | not compared |
| `FUN_0051a560` | `logon_reply_word_2_set` | 7 bytes, no callee: `MOV dword ptr [0x8818c0],ECX` then `RET`. `XrefsTo 0x8818c0` on 2026-12-09 lists this function as the only write and `FUN_0051a570` as the only read. Its one caller `FUN_00521220` loads `[reply]` into `EDI` at `0x521268`, moves `EDI` into `ECX` at `0x521287` and calls this at `0x521289`. | not compared |
| `FUN_0051a570` | `logon_reply_word_2_get` | 6 bytes, no callee: `MOV EAX,[0x8818c0]` (`A1` with the 32-bit offset) then `RET`, the answer in `EAX`. `XrefsTo 0x51a570` on 2026-12-09 lists six calls: `FUN_0051c320` (`0x51c32a`), `FUN_0051c350` (`0x51c359`), `FUN_0051c3b0` (`0x51c3ba`) and three sites at `0x51c246`, `0x51c2a6` and `0x51c2d6` that Ghidra leaves without a function. `XrefsTo 0x8818c0` gives `FUN_0051a560` as the only write and this as the only read. | not compared |

## `FUN_0051a540` (`logon_reply_word_set`)

7 bytes, `890dbc188800c3` (`DumpBytes 0x51a540 0x51a550 0x10`; the `cc` bytes
past the `RET` are padding):

```
0051a540  MOV dword ptr [0x008818bc],ECX   ; 89 0d bc 18 88 00
0051a546  RET                              ; c3
```

The store is the whole of the function: `ECX` goes into `0x8818bc`, the four
registers and `ESP` keep what they came in with, and the `RET` leaves `ESP` four
bytes above the entry `ESP`. The four readers load the word into a local slot
and hand the slot's address to `FUN_005209d0` (`0x51a5da` in `FUN_0051a580`,
`0x51a825` in `FUN_0051a7d0`), which is the double broken-SHA-1 the design doc
calls XSHA1.

The oracle is `tools/emu/logon_reply_word_set.py`:

```
cd tools/emu
.venv/bin/python logon_reply_word_set.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_reply_word_set.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

No callee runs. Each case lays a 32-byte pattern over `0x8818ac..0x8818cc`, so
the stored word and its neighbours, `0x8818c0` among them, show up as one
observable, next to the 0x40 bytes below and at the entry `ESP`, the seven
registers, `ESP`, `EIP == emu.RET_MAGIC` and a heap buffer the function must not
touch. The fixed cases walk twelve values from the word edges, the float
patterns 1.0 and 2.0 and mixed byte patterns; the mutants cover the store
(including a word that lands on `0x8818c0` instead), the neighbours, the
registers, the stack windows and the `ESP` the `RET` leaves.
## `FUN_0051a550` (`logon_reply_word_get`)

6 bytes, `a1bc188800c3` (`DumpBytes 0x51a550 0x51a55c 0x10`; the `cc` bytes
past the `RET` are padding):

```
0051a550  MOV EAX,[0x008818bc]           ; a1 bc 18 88 00
0051a555  RET                            ; c3
```

The load is the whole of the function: `EAX` answers with the word, the other
six registers and `ESP` keep what came in, and the `RET` leaves `ESP` four bytes
above the entry `ESP`. The three calls in `FUN_0051e0b0` and the one in
`FUN_0051e340` take the answer as a plain value, the way the senders take
the word into their own locals.

The oracle is `tools/emu/logon_reply_word_get.py`:

```
cd tools/emu
.venv/bin/python logon_reply_word_get.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_reply_word_get.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

No callee runs. Each case pre-loads a word at `0x8818bc` inside a 32-byte
pattern, so the word and its neighbours, `0x8818b8` and `0x8818c0` among them,
read back as one observable, next to the 0x40 bytes below and at the entry
`ESP`, the seven registers, `EIP == emu.RET_MAGIC` and a heap buffer the
function must not touch. The fixed cases walk the same twelve values as the
setter, each with a different `EAX` coming in so a returned `EAX` shows; the
mutants cover the answer (`EAX` zeroed, the incoming `EAX`, the words at
`0x8818b8` and `0x8818c0`, a dropped high byte, a dropped low byte, reversed
bytes), the span write, the stack windows, the heap and the `ESP` the `RET`
leaves.

## `FUN_0051a560` (`logon_reply_word_2_set`)

7 bytes, `890dc0188800c3` (`DumpBytes 0x51a560 0x51a568 0x8`; the `cc` byte
past the `RET` is padding):

```
0051a560  MOV dword ptr [0x008818c0],ECX ; 89 0d c0 18 88 00
0051a566  RET                            ; c3
```

The store is the whole of the function: `ECX` goes into `0x8818c0`, the four
registers and `ESP` keep what they came in with, and the `RET` leaves `ESP` four
bytes above the entry `ESP`. The reply handler `FUN_00521220` stores `[reply]`
into `EDI` at `0x521268` and `[reply + 4]` into `EBX` at `0x521264`, so the two
setters it calls take the second and then the first word of the record
(`0x521282` then `0x521289`).

The oracle is `tools/emu/logon_reply_word_2_set.py`:

```
cd tools/emu
.venv/bin/python logon_reply_word_2_set.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_reply_word_2_set.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

No callee runs. Each case lays a 32-byte pattern over `0x8818b0..0x8818d0`, so
the stored word and its neighbours, `0x8818bc` among them, show up as one
observable, next to the 0x40 bytes below and at the entry `ESP`, the seven
registers, `ESP`, `EIP == emu.RET_MAGIC` and a heap buffer the function must not
touch. The fixed cases walk the same twelve values as the first setter; the
mutants cover the store (including a word that lands on `0x8818bc` instead),
the neighbours, the registers, the stack windows, the heap and the `ESP` the
`RET` leaves.

## `FUN_0051a570` (`logon_reply_word_2_get`)

6 bytes, `a1c0188800c3` (`DumpBytes 0x51a570 0x51a578 0x8`; the `cc` bytes past
the `RET` are padding):

```
0051a570  MOV EAX,[0x008818c0]           ; a1 c0 18 88 00
0051a575  RET                            ; c3
```

The load is the whole of the function: `EAX` answers with the word, the other
six registers and `ESP` keep what came in, and the `RET` leaves `ESP` four bytes
above the entry `ESP`. It is the only reader of `0x8818c0`, so the value the
reply handler stores there comes back out through this call.

The oracle is `tools/emu/logon_reply_word_2_get.py`:

```
cd tools/emu
.venv/bin/python logon_reply_word_2_get.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_reply_word_2_get.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

No callee runs. Each case pre-loads a word at `0x8818c0` inside a 32-byte
pattern, so the word and its neighbours, `0x8818bc` among them, read back as one
observable, next to the 0x40 bytes below and at the entry `ESP`, the seven
registers, `EIP == emu.RET_MAGIC` and a heap buffer the function must not touch.
The mutants are the same set as for `logon_reply_word_get`, with the word
below and the word above taken from this global's own neighbours.
