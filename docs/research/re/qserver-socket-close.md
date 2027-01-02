# SOURCE: qserver client socket close — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-16
(`python3 tools/gaps.py`; net-join.md cites it twice — line 557, where
`FUN_0052cc10` runs `FUN_0053b220()` then `FUN_0052b570(x)`, and line 969, the
end of the disconnect path: "`FUN_0052b570` closes the socket") but had no
oracle of its own. It sits among the QServer forwarders that net-join.md's
"QServer forwarders" table lists (`FUN_0052b550` `qs_disconnect_ip` and
`FUN_0052b5a0` around it), in address order; the queue entry that brought it
here is T488 of the workspace TODO.md. Re-check with
`tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052b570` | `qserver_socket_close` | One stack word x, no this-call register, `ret 4`. Pushes the server handle from `DAT_00882d08`, then x, the source string `.\SRC\Server.cpp` at `0x6e0474` and the reason `0x1d4`, and calls `qs_disconnect` (`FUN_006c06b0`, cdecl `ret 0x10`: a0 the server, a1 the client id, a2 the source string, a3 the reason — qserver.md "Disconnect by client id", tailing `FUN_006c0420` `qs_close_client`). The answer is ignored; nothing of this call writes memory. Run: `cd tools/emu && .venv/bin/python qserver_socket_close.py --exe /path/to/game.exe --mutation-check` | not compared |
| `FUN_0052cc10` | `client_b0_and_close` | Fastcall `ECX` client id, `ret 0` (16 bytes): calls `FUN_0053b220(ECX)` to send the 1-byte `0xb0` system packet, then calls `FUN_0052b570(client_id)` to close the QServer socket. Run: `cd tools/emu && uv run python s2c_b0_flush.py --exe /path/to/game.exe --mutation-check` | not compared |
| `FUN_0053b220` | `s2c_b0_flush` | Fastcall `ECX` client id, `ret 0` (26 bytes): stores `0xb0` in a 1-byte stack local and calls `FUN_0052b330(0, client_id, &byte_b0, 1)` (`ret 0x10`), returning its status in `EAX`. Run: `cd tools/emu && uv run python s2c_b0_flush.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_0052b570` (`0x52b570..0x52b590`, 33 bytes, read 2026-12-16 with `Disasm`)
is

    0052b570  PUSH EBP
    0052b571  MOV EBP,ESP
    0052b573  MOV EAX,dword ptr [EBP + 0x8]  ; x, the one stack word (the client id)
    0052b576  MOV ECX,dword ptr [0x00882d08] ; the QServer handle
    0052b57c  PUSH 0x1d4                     ; a3, the reason
    0052b581  PUSH 0x6e0474                  ; a2, ".\\SRC\\Server.cpp" (the string at that address)
    0052b586  PUSH EAX                       ; a1, x
    0052b587  PUSH ECX                       ; a0, the server handle
    0052b588  CALL 0x006c06b0                ; qs_disconnect
    0052b58d  POP EBP
    0052b58e  RET 0x4

The callee is `qs_disconnect` (names.tsv row `006c06b0`, qserver.md's table:
"Disconnect by client id"); its prologue reads its four words at `[EBP+8]..
[EBP+0x14]`, tails `FUN_006c0420` (`qs_close_client`: "marks closing,
closesocket, drops the reference") with the handle in ECX and returns with
`ret 0x10`, so the four words are consumed there and this forwarder's `ret 4`
cleans only its own argument. The string at `0x6e0474` is `.\\SRC\\Server.cpp`
(read from the image, 2026-12-16); qserver.md's other forwarders pass their own
source strings the same way (`qs_disconnect_ip` logs "from FILE:%s").

XrefsTo (`0x52b570`, 2026-12-16) gives five call sites, none of the four
functions named in names.tsv: `FUN_0052caf0` (`0x52cb8e`, three sends failed —
net-join.md "Three send failures in a row drop the client": it flushes with
`FUN_0053b220` then pushes the client id in EDI and calls), `FUN_0052cc10`
(`0x52cc19`, the net-join.md line 557 shape: `FUN_0053b220()` then
`FUN_0052b570(x)`), `FUN_0052fa50` (`0x52fb63`), `FUN_005303d0` (`0x53057b`)
and `FUN_0052cc20` (`0x52ccac`, the QServer message handler qserver.md's
receiving section covers).

## Verification

`tools/emu/qserver_socket_close.py` runs the real bytes under Unicorn with
`qs_disconnect` hooked: it records the four words from `machine.arg(0..3)` and
answers with a distinct random value per case, which this forwarder carries
back untouched in EAX. The model — written from the disassembly above —
compares the recorded tuple, EAX (the hooked answer), EDX (0, untouched), ESP
(the `ret 4` balance), EBP/ESI and EIP == RET_MAGIC, and the sentinel window
around `DAT_00882d08`, which must hold exactly what the case seeded (no write
of this call reaches memory). Fixed cases cover a normal id, client id 0, an id
of 0xFFFFFFFF and a null handle; random cases add other handles and ids.
Planted defects: `call_dropped`, `server_arg_wrong`, `client_arg_wrong`,
`source_string_dropped`, `reason_wrong`, `order_swapped`, `global_read_dropped`,
`ret_word_wrong`.

    cd tools/emu
    .venv/bin/python qserver_socket_close.py --exe /path/to/game.exe --mutation-check