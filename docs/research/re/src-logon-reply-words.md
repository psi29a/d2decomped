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
column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051a540` | `logon_reply_word_set` | 7 bytes, no callee: `MOV dword ptr [0x8818bc],ECX` then `RET`. No stack argument, no register change, the answer is whatever `EAX` held. `XrefsTo 0x8818bc` on 2026-12-09 lists this function as the only write and five reads: `FUN_0051a550`, `FUN_0051a580` (the 0x29 LOGONRESPONSE sender), `FUN_0051a660` (the 0x3A LOGONRESPONSE2 sender), `FUN_0051a7d0` (the 0x31 CHANGEPASSWORD sender) and `FUN_0051b460` (`d2d_bnet_logon_realm`, the 0x3E LOGONREALMEX sender). Its one caller `FUN_00521220` moves `[reply + 4]` into `ECX` at `0x52127d` and calls it at `0x521282`. | not compared |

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
touch. The 12 fixed cases walk twelve values from the word edges, the float
patterns 1.0 and 2.0 and mixed byte patterns; the 18 mutants cover the store
(including a word that lands on `0x8818c0` instead), the neighbours, the
registers, the stack windows and the `ESP` the `RET` leaves.