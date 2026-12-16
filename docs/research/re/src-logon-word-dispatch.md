# SOURCE: the reply-word dispatch — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over each function's own range, `DumpBytes` for its bytes, `XrefsTo` for its
references and its callees (`grep -nE '^0051c3' build/gaps/functions.tsv` lists
the rows). Three functions in the `0x51c3xx` block take an object in `ECX`,
store a global into it and answer with an entry of the per-id reply array
`0x882128`, the choice made from the reply word `0x8818c0`. The table getter is
`bnet_table_882128` (names.tsv:1430) and the word comes from
`logon_reply_word_2_get` ([src-logon-reply-words.md](src-logon-reply-words.md)).
The two getters the picks call for their own globals, `FUN_00520b10` and
`FUN_00520b20`, have rows here too, after the three they serve. The **d2d**
column is as in [game-frontier.md](game-frontier.md). Each oracle's `ok:` line
prints how many fixed cases ran, and its `--mutation-check` run prints one
`caught` line per mutant, so the totals are read from those runs.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051c320` | `logon_reply_word_pick` | 43 bytes, three callees. `FUN_00520b10` answers with the global `0x8822a4` and the answer lands in `[ECX]`. `FUN_0051a570` then gives the reply word, and `SUB EAX,0` / `SUB EAX,1` decide: the word 0 tail-jumps to `bnet_table_882128` with `CL = 0x3d`, the word 1 with `CL = 0x52`, and any other word answers 0 through `XOR EAX,EAX ; RET`. `XrefsTo 0x51c320` on 2026-12-09 lists one reference, the data word at `0x72fb04`, which is the slot `+0x64` of the API table at `0x72faa0` ([bnclient.md](bnclient.md) line 12). | not compared |
| `FUN_0051c350` | `logon_word_send_pick` | 89 bytes, four callees, one stack word (`RET 0x4`). `FUN_0051a570` gives the reply word; the word 1 branch calls `FUN_00520c00` with `CL = 0x56` and then `FUN_005221f0`, whose `EAX` is the answer; the word 0 branch calls `FUN_00520c00` with `CL = 0x31` and then `FUN_0051a7d0` (the 0x31 CHANGEPASSWORD sender) and answers 1; any other word answers 0. `XrefsTo 0x51c350` on 2026-12-09 lists one reference, the data word at `0x72fb3c`, the slot `+0x9c` of the API table. | not compared |
| `FUN_0051c3b0` | `logon_reply_word_2_pick` | 43 bytes, three callees: the sibling of `FUN_0051c320`. `FUN_00520b20` answers with the global `0x8822a0` and the answer lands in `[ECX]`; the reply word then picks `CL = 0x31` for the word 0 and `CL = 0x56` for the word 1 for `bnet_table_882128` by tail `JMP`, and any other word answers 0. The two indices are the pair `logon_word_send_pick` clears. `XrefsTo 0x51c3b0` on 2026-12-09 lists one reference, the data word at `0x72fb40`, the slot `+0xa0` of the API table. | not compared |
| `FUN_00520b10` | `logon_reply_word_pick_get` | 6 bytes, no callee: `MOV EAX,[0x8822a4]` (`A1` with the 32-bit offset) then `RET`, the answer in `EAX`. `XrefsTo 0x520b10` on 2026-12-09 lists one call, `FUN_0051c320` (`logon_reply_word_pick`) at `0x51c323`. `XrefsTo 0x8822a4` lists this read and six writes at `0x5215d7`, `0x5215ef`, `0x521600`, `0x521611`, `0x521622` and `0x52165a`, sites Ghidra leaves without a function of their own. | not compared |
| `FUN_00520b20` | `logon_reply_word_2_pick_get` | 6 bytes, no callee: `MOV EAX,[0x8822a0]` then `RET`, the answer in `EAX`. `XrefsTo 0x520b20` on 2026-12-09 lists one call, `FUN_0051c3b0` (`logon_reply_word_2_pick`) at `0x51c3b3`. `XrefsTo 0x8822a0` lists this read and two writes, at `0x521a3b` and at `0x521a87` (`MOV dword ptr [0x8822a0],0x0`), both sites without a function of their own. | not compared |

## `FUN_0051c320` (`logon_reply_word_pick`)

43 bytes, `0x51c320..0x51c34a` (`DumpBytes 0x51c320 0x51c34c 0x2c`; the `cc`
byte past the last `RET` is padding):

```
0051c320  PUSH ESI                       ; 56
0051c321  MOV ESI,ECX                    ; 8b f1
0051c323  CALL 0x00520b10                ; e8 e8 47 00 00
0051c328  MOV dword ptr [ESI],EAX        ; 89 06
0051c32a  CALL 0x0051a570                ; e8 41 e2 ff ff
0051c32f  SUB EAX,0x0                    ; 83 e8 00
0051c332  POP ESI                        ; 5e
0051c333  JZ 0x0051c344                  ; 74 0f
0051c335  SUB EAX,0x1                    ; 83 e8 01
0051c338  JZ 0x0051c33d                  ; 74 03
0051c33a  XOR EAX,EAX                    ; 33 c0
0051c33c  RET                            ; c3
0051c33d  MOV CL,0x52                    ; b1 52
0051c33f  JMP 0x00520bf0                 ; e9 ac 48 00 00
0051c344  MOV CL,0x3d                    ; b1 3d
0051c346  JMP 0x00520bf0                 ; e9 a5 48 00 00
```

The three callees are `FUN_00520b10` (`MOV EAX,[0x8822a4] ; RET`, six bytes, no
names.tsv row), `FUN_0051a570` (`logon_reply_word_2_get`) and `FUN_00520bf0`
(`bnet_table_882128`: `MOVZX EAX,CL` then `MOV EAX,[EAX*4 + 0x882128]`, the
per-id reply arrays bnclient.md line 161 calls them). `MOV CL,imm` replaces the
low byte only, so `ECX` still carries the object above the index when the tail
`JMP` runs, and `POP ESI` puts the incoming `ESI` back before either branch.

The oracle is `tools/emu/logon_reply_word_pick.py`, with the three callees
hooked:

```
cd tools/emu
.venv/bin/python logon_reply_word_pick.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_reply_word_pick.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The observables are the calls the hooks saw (address, return word, `ESP` delta
from the entry, `ECX`), the object `ECX` points at and the three other object
buffers plus a scratch buffer that stay put, the 0x40 bytes below and at the
entry `ESP` (the `PUSH ESI` word and the return word of the second `CALL`), the
seven registers and the `ESP` the tail `JMP` or the `RET` leaves. The fixed
cases walk twelve reply words, the first four of which are the two picks and the
two words that answer 0; the mutants cover the three call records, the two
picks and the `ECX` they run with, the object word, the registers, the stack
windows, the heap buffers and the `ESP`.
## `FUN_0051c350` (`logon_word_send_pick`)

89 bytes, `0x51c350..0x51c3a8` (`DumpBytes 0x51c350 0x51c3aa 0x5a`). The
prologue keeps `EBP`, `ESI` and `EDI`, `ESI` takes `EDX` and `EDI` takes `ECX`,
and the reply word from `FUN_0051a570` picks one of three paths:

| Word | Calls | Answer |
|---|---|---|
| 0 | `FUN_00520c00` with `CL = 0x31`, then `FUN_0051a7d0` | 1 (`MOV EAX,0x1`) |
| 1 | `FUN_00520c00` with `CL = 0x56`, then `FUN_005221f0` | the `EAX` of `FUN_005221f0` |
| other | nothing | 0 (`XOR EAX,EAX`) |

Both branches pass `EDI` as `ECX`, `ESI` as `EDX` and the stack word
(`[EBP + 8]`) on the stack, and both end in `RET 0x4`, so the caller's argument
goes with the return word. `FUN_00520c00` is the clear half of the reply arrays:
`MOVZX EAX,CL`, `ADD EAX,EAX` twice, `XOR ECX,ECX`, then the two stores
`[EAX + 0x882128]` and `[EAX + 0x8822a8]`, the slots `bnet_table_882128` reads.
`MOV CL,imm` again leaves the object in the high bytes of `ECX` for the call.
The two senders end in `RET 0x4` at `0x522307` and `0x51a8e5`; `FUN_0051a7d0`
is the 0x31 CHANGEPASSWORD sender ([battlenet.md](../../design/battlenet.md)
line 55). It has its own names.tsv row (line 1770) and its own oracle
`tools/emu/bnet_logon_srp_send.py`; `FUN_005221f0` has both too.

## `FUN_0051a7d0` (`logon_change_password_send`)

The sender the word 0 branch runs, `0x51a7d0..0x51a8e8` (280 bytes), takes
`ECX`, `EDX` and one stack word and sends logon message 0x31:

| step | site | what it does |
|---|---|---|
| copy EDX's string into bufA | `0x51a7f8` | `FUN_004135d0(bufA, EDX, 0x100)`; at most 0xFF bytes plus the NUL |
| lowercase bufA | `0x51a813` | `CharLowerBuffA` via `[0x6cc518]`, length = `strlen(bufA)` |
| tick and word | `0x51a819/25` | `GetTickCount` (via `[0x6cc260]`) to `[EBP-0x120]`; the reply word `DAT_008818bc` (`logon_reply_word_set`) to `[EBP-0x11C]` |
| digest 1 | `0x51a83d` | `FUN_005209d0(out=[EBP-0x118], data=bufA, len=len1)` — the old broken SHA-1 under a SHA-1 hook in the oracle |
| copy the stack word's string | `0x51a84f` | overwrites bufA; `CharLowerBuffA` again at `0x51a86a` |
| digest 2 | `0x51a896` | `XSHA1(out=[EBP-0x248], data=[EBP-0x120], len=0x1c)`: tick, word and digest 1 together |
| digest 3 | `0x51a8a8` | `XSHA1(out=[EBP-0x234], data=bufA, len=len2)` of the lowered stack-string copy |
| send | `0x51a8cb` | `FUN_0051c5c0` with `CL = 0x31`, `EDX = [EBP-0x250]`, and a stack length: `ECX`'s string copied to `[EBP-0x220]` at `0x51a8ba`, its return value (the bytes before the NUL) plus `0x31` |

The packet is therefore `tick || word || digest2 || digest3 || ECX's copy of
the string`, 0x30 prefix bytes plus the NUL-terminated copy, and the send's
length argument covers that whole size. The answer is 1 (`MOV EAX,0x1` at `0x51a8d7`)
whatever the send returns; the stack-cookie check at `0x51a8dd` leaves `ECX` at
the cookie value `DAT_00749de0`. [bnclient.md](bnclient.md) places it with the 0x31 message but outside the
BnSend.cpp senders, and [src-logon-reply-words.md](src-logon-reply-words.md)
already lists its read of the reply word at `0x51a825`.

The oracle is `tools/emu/logon_change_password_send.py`: the string copy and
`strlen` run for real, `CharLowerBuffA` and `GetTickCount` are scripted from
the slot table, `FUN_005209d0` runs under a SHA-1 hook that logs its inputs and
`FUN_0051c5c0` is logged with the bytes it is handed. The observables are the
send record (id, data, length), the three hash inputs in order, the input string
buffers untouched, and the seven registers plus `ESP`; the reply word is written
before each call so its read site is observable.

```
cd tools/emu
.venv/bin/python logon_change_password_send.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
```

The oracle is `tools/emu/logon_word_send_pick.py`, with the four callees hooked:

```
cd tools/emu
.venv/bin/python logon_word_send_pick.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_word_send_pick.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The observables are the calls the hooks saw (address, return word, `ESP` delta
from the entry, `ECX`, `EDX` and the word above the return word), the object
`ECX` points at and the three other object buffers plus a scratch buffer that
stay put, the 0x40 bytes below and at the entry `ESP` (the three pushed
registers, the argument word and the return words), the seven registers and the
`ESP` the `RET 0x4` leaves, eight bytes above the entry. The fixed cases walk
twelve reply words; the mutants cover the four call records, the two indices
and the `ECX` they run with, the three answers, the registers, the object and
scratch buffers, the stack windows and the `ESP`.

## `FUN_0051c3b0` (`logon_reply_word_2_pick`)

The second pick of the pair has the same shape as `FUN_0051c320`, with its own
global and its own two indices:

```
0051c3b0  PUSH ESI
0051c3b1  MOV ESI,ECX
0051c3b3  CALL 0x00520b20     ; MOV EAX,[0x8822a0] ; RET
0051c3b8  MOV dword ptr [ESI],EAX
0051c3ba  CALL 0x0051a570     ; logon_reply_word_2_get
0051c3bf  SUB EAX,0x0
0051c3c2  POP ESI
0051c3c3  JZ 0x0051c3d4
0051c3c5  SUB EAX,0x1
0051c3c8  JZ 0x0051c3cd
0051c3ca  XOR EAX,EAX ; RET
0051c3cd  MOV CL,0x56 ; JMP 0x00520bf0
0051c3d4  MOV CL,0x31 ; JMP 0x00520bf0
```

| Reply word | `CL` | Answer |
| --- | --- | --- |
| 0 | `0x31` | the word `bnet_table_882128` reads |
| 1 | `0x56` | the word `bnet_table_882128` reads |
| other | nothing | 0 (`XOR EAX,EAX ; RET`) |

`FUN_00520b20` is six bytes, `MOV EAX,[0x8822a0] ; RET`
(`logon_reply_word_2_pick_get`, the row below); the first pick reads `0x8822a4`
instead. `bnet_table_882128` is
`MOVZX EAX,CL` then `MOV EAX,[EAX*4 + 0x882128]`
([bnclient.md](bnclient.md) line 161), and the two indices `0x31` and `0x56` are
the pair `logon_word_send_pick` above clears through `FUN_00520c00`, so the same
two ids drive both halves. `XrefsTo 0x51c3b0` on 2026-12-09 lists one reference,
the data word at `0x72fb40`, the slot `+0xa0` of the Bnclient API table, which
puts it next to the `+0x9c` slot of the send pick.

The oracle is `tools/emu/logon_reply_word_2_pick.py`, with the three callees
hooked:

```
cd tools/emu
.venv/bin/python logon_reply_word_2_pick.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_reply_word_2_pick.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The observables are the calls the hooks saw (address, return word, `ESP` delta
from the entry, `ECX`), the object `ECX` points at, four object buffers and a
scratch buffer that stay put, the 0x40 bytes below and at the entry `ESP`, the
seven registers and the `ESP` the tail `JMP` leaves — which ends the run at
`emu.RET_MAGIC` the way a `RET` would. The fixed cases walk twelve reply
words; the mutants cover the three call records, the two indices and the `ECX`
they run with, the answers, the registers, the object and scratch buffers, the
stack windows and the `ESP`.

## `FUN_00520b10` (`logon_reply_word_pick_get`)

6 bytes, `a1a4228800c3` (`DumpBytes 0x520b10 0x520b18 0x8`; the `cc` bytes past
the `RET` are padding):

```
00520b10  MOV EAX,[0x008822a4]           ; a1 a4 22 88 00
00520b15  RET                            ; c3
```

The load is the whole of the function: `EAX` answers with the word, the other
six registers and `ESP` keep what came in, and the `RET` leaves `ESP` four bytes
above the entry `ESP`. `logon_reply_word_pick` moves the answer into `[ECX]`
before it reads the reply word, so this is where the value that pick stores into
its object comes from. `XrefsTo 0x8822a4` on 2026-12-09 lists this read and six
writes, at `0x5215d7`, `0x5215ef`, `0x521600`, `0x521611`, `0x521622` and
`0x52165a`, which Ghidra leaves without a function of their own. What the word
holds is not established from the image.

The oracle is `tools/emu/logon_reply_word_pick_get.py`:

```
cd tools/emu
.venv/bin/python logon_reply_word_pick_get.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_reply_word_pick_get.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

No callee runs. Each case pre-loads a word at `0x8822a4` inside a 32-byte
pattern, so the word and its neighbours, `0x8822a0` among them, read back as one
observable, next to the 0x40 bytes below and at the entry `ESP`, the seven
registers, `EIP == emu.RET_MAGIC` and a heap buffer the function must not touch.
The mutants are the same set as for the getters of `src-logon-reply-words.md`,
with the word below and the word above taken from this global's own neighbours.

## `FUN_00520b20` (`logon_reply_word_2_pick_get`)

6 bytes, `a1a0228800c3` (`DumpBytes 0x520b20 0x520b28 0x8`; the `cc` bytes past
the `RET` are padding):

```
00520b20  MOV EAX,[0x008822a0]           ; a1 a0 22 88 00
00520b25  RET                            ; c3
```

The sibling of the getter above, on the global four bytes below it.
`logon_reply_word_2_pick` moves the answer into `[ECX]` before it reads the reply
word. `XrefsTo 0x8822a0` on 2026-12-09 lists this read and two writes, at
`0x521a3b` and at `0x521a87` (`MOV dword ptr [0x8822a0],0x0`), both sites without
a function of their own. What the word holds is not established from the image.

The oracle is `tools/emu/logon_reply_word_2_pick_get.py`:

```
cd tools/emu
.venv/bin/python logon_reply_word_2_pick_get.py --exe "$D2_GAME_EXE" --count 300 --mutation-check
.venv/bin/python logon_reply_word_2_pick_get.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The same case shape as above, on `0x8822a0`, with the mutants taking the word
below and the word above from this global's own neighbours.
