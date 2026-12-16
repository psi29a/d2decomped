# qserver_message_answer

The class-2 pump turn that answers a QServer message with a client packet, `FUN_0052cc20`,
traced against game.exe 1.14d and modeled by an oracle that runs the real bytes.

| Address | Name | Notes | Counterpart |
| --- | --- | --- | --- |
| `FUN_0052cc20` | `qserver_message_answer` | ECX a message packet, plain RET. The byte at +5 picks an action through the index table at 0x52cee0: opcodes 1 and 0xfd build a unit snapshot reply (0x165 or 0xbd bytes), 0xfa raises the counter and answers with an ip text, 0xfb drops and lowers it, 0xfc answers alone; anything else reaches the epilogue at once | net-join.md routes class 2 here from the pump; its QServer helpers are in qserver.md |

## Evidence

`objdump -d -M intel` over `0x52cc20..0x52cec8` on 2026-12-15, cross-checked with Ghidra's
decompilation of the same range and with a run of the oracle below. The dispatch reads two
tables: the byte table at `0x52cee0` maps opcode 1 to index 0, 0xfa..0xfc to indices 1..3,
0xfd back to index 0, and the opcodes left in that range to index 4, which is the epilogue. Both return sites are plain `ret`.

Four facts the disassembly fixes:

- The accept test is `opcode - 1 <= 0xfc`, so 0 and anything from 0xfe up leave without doing
  anything; the snapshot reply additionally needs the server object pointer at `0x883d50` set
  with both its +0x10 word and its method at +0x30 nonzero.
- The three ip answers send 0x10 bytes whose first byte is the opcode, and they read nothing of
  the object's words; only the snapshot path does.
- `FUN_004135d0` copies the name at snapshot+0x28 into the packet with a 0x80 limit, so the
  packet holds at most 0x7f bytes of name plus one NUL.
- The counter at `0x883d64` is raised on 0xfa and lowered on 0xfb by emu's own Interlocked
  stubs; each case resets it, and the snapshot payload's +0xad/+0xb5/+0x113 fields carry the
  resulting counter value (the send log itself does not record the counter).

## What it does

The snapshot reply calls the method through ECX to fill a snapshot, then shuffles it into a
packet built on the function's own frame: ten dwords from snapshot+0x0..+0x24 land at packet
offsets 1, 5 .. 0x25 with four bytes of gap between them; eight dwords move from snapshot+0xf0
to packet+0xc1; and the tail fields come from snapshot+0xa8..+0xe6. Two sums appear: packet
+0xad takes snapshot+0xb0 + snapshot+0xac, and packet +0xb5 takes snapshot+0xbc plus the
difference between snapshot+0xb8 and the counter, which is also stored on its own at +0x113. A
word from snapshot+0xd4 lands at packet+0xf5. A memset zeroes packet+0x11b for 0x4a bytes, and
`FUN_0052b330(2, client, packet, len)` sends it with len 0x165 for opcode 1 and 0xbd otherwise.

## What belongs to it

The pump `FUN_0052cfe0` routes class 2 here, and the ip text helper `FUN_0052b490`, the sender
`FUN_0052b330` and the drop `FUN_0052b570` are documented in qserver.md; only their use from
this function is traced here. The bounded string copy `FUN_004135d0` runs for real under the
oracle, matching the rule bnclient.md records for the sender family.

## Oracle

    cd tools/emu && .venv/bin/python qserver_message_answer.py --exe /path/to/game.exe --count 200
    cd tools/emu && .venv/bin/python qserver_message_answer.py --exe /path/to/game.exe --mutation-check

The oracle runs `FUN_0052cc20` on real bytes with the ip text helper, the sender and the drop
hooked (each logged, the sender also keeping the bytes it was handed), the server object's
method running from a stub slot that fills a fixed snapshot, and IsDebuggerPresent answered 0
for `__security_check_cookie`. It compares the call log and the packet bytes against a model,
plus ESP. The frame region is zeroed before each call so the bytes the three ip answers leave
undefined are deterministic on both sides. `--mutation-check` plants eight defects in the
model: a name limit one byte wider, two head sources trading places, a sum addend dropped, the
counter ignored, a term dropped from the second sum, the word copy dropped, one dword short of
the block move, and the two packet lengths swapped.

The d2d tree cites this address in a comment in components without porting it, so nothing here
is compared against a port.