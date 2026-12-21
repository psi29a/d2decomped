# SOURCE: the QServer client-value forwarder — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-19
(`python3 tools/gaps.py`): net-join.md cites `FUN_0052b610` twice — line 192,
the "QServer forwarders" table ("`qs_client_value`; for client 0,
`DAT_00882d0c`"), and line 451, where `client_current_game` hands the answer to
the game-table lookup — but had no oracle of its own. The queue entry that
brought it here is BK777 of the workspace QUEUE-blackknight.md. Re-check with
`tools/ghidra/scripts/Disasm.java` through `analyzeHeadless`, as the commands
below show. The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052b610` | `qs_client_value_forward` | One stack word (the client id), no this-call register, `ret 4`. A clear id answers with the dword at `DAT_00882d0c` and runs no call; any other id is pushed with the server handle from `DAT_00882d08` and goes to `qs_client_value` (`FUN_006bf0c0`, cdecl `ret 8`: a0 the server, a1 the id), whose answer comes back in EAX. Six call sites (`0x52fee5` .. `0x5303e8`). Run: `cd tools/emu && .venv/bin/python qs_client_value.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_0052b610` (`0x52b610..0x52b633`, 35 bytes, read 2026-12-19 with `Disasm`)
is

    0052b610  PUSH EBP
    0052b611  MOV EBP,ESP
    0052b613  MOV EAX,dword ptr [EBP + 0x8]  ; the client id
    0052b616  TEST EAX,EAX
    0052b618  JZ 0x0052b62a                  ; client 0: no call
    0052b61a  PUSH EAX                       ; a1, the id
    0052b61b  MOV EAX,[0x00882d08]           ; the QServer handle
    0052b620  PUSH EAX                       ; a0, the server
    0052b621  CALL 0x006bf0c0                ; qs_client_value
    0052b626  POP EBP
    0052b627  RET 0x4
    0052b62a  MOV EAX,[0x00882d0c]           ; the value client 0 keeps
    0052b62f  POP EBP
    0052b630  RET 0x4

The pair is the one net-join.md's forwarder table describes: `FUN_0052b5e0`
(`qs_client_set_value`) stores a value for client 0 at `DAT_00882d0c` instead of
in the server's hash, and this function reads that word back for client 0. The
`ret 4` cleans the one argument word on both paths, and no instruction of this
function writes memory.

The callee is `qs_client_value` (names.tsv row `006bf0c0`, "+0x20"; qserver.md's
client-record layout puts the caller's value at `+0x20`). Read the same day
(`Disasm 0x6bf0c0 0x6bf0e0`), it answers 0 when its second word is clear,
otherwise takes the server in ECX and the id on the stack to `qs_client_find`
(`FUN_006be540`: ECX the server, EDX the id, a plain `ret`) and answers with
that client's `+0x20`, or 0 when the find misses. qserver.md gives the server's
client hash (`+0xc` the mask, `+0x14` the bucket heads, `+0x1c` one critical
section per bucket) and the client record's `+0` id, `+4` the next by id and
`+0x20` the value.

## The call sites

`XrefsTo 0x52b610` on 2026-12-19 lists six unconditional calls, one per
handler:

    0052fee5 -> FUN_0052fee0    005300f9 -> FUN_005300f0
    00530195 -> FUN_00530190    0053027c -> FUN_00530270
    0053031e -> FUN_00530300    005303e8 -> FUN_005303d0

`FUN_0052fee0` is `client_current_game` (names.tsv row `0052fee0`), which
net-join.md describes: the id goes here and its answer keys the game-table
lookup. The other five handlers have no names.tsv rows yet.

## The oracle

`tools/emu/qs_client_value.py` runs the real bytes with the two Win32
critical-section imports (`0x6cc218`, `0x6cc214`) scripted, so the walk through
`qs_client_find` runs for real against a server block the model plants: the
hash mask at `+0xc`, a fresh bucket-head array at `+0x14`, the lock array at
`+0x1c` and client records linked into the bucket their id hashes to. Each case
seeds `DAT_00882d08` with that block and `DAT_00882d0c` with a value, then
compares the answer in EAX, the bucket the walk lands in, the id and value words
that bucket's chain holds, the critical sections entered and left (address and
order), the callee-saved registers, the ESP balance the `ret 4` leaves and the
two global words afterwards. A case with a clear server handle exercises the
null-server path, where `qs_client_find` answers 0 and no lock runs.

    cd tools/emu && .venv/bin/python qs_client_value.py \
        --exe /path/to/game.exe --mutation-check

Eight planted defects are caught: the call dropped, the server argument or the
id argument wrong, the two arguments swapped, the handle read dropped, client 0
sent to the server, client 0 answered from the server's value, and the `ret`
word wrong.