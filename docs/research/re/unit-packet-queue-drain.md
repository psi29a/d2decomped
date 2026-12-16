# The unit packet queue's drain

`FUN_0045fa40` (`0x45fa40..0x45fb33`, 236 bytes, ECX the unit, plain `RET`)
runs the S -> C packets a unit has queued and empties the queue. Its one caller
is `FUN_00480810` (collision.md:1410, the client's per-unit frame dispatch),
which reaches it at `0x480912` with the unit in ECX. net-packets.md:52 cites
it as the step that runs a queued unit packet later in the frame; the queue
itself is filled by `FUN_0045f730`.

    ECX        the unit
    the queue record: FUN_00464770 (unit_get_server_cmd), unit +0xd8
      +0x00    the capacity, in slots
      +0x04    the queued count
      +0x0c    the buffer
    DAT_007a5230  the slot size

`FUN_0045f610` (net-packets.md:978) grows the capacity by five at a time and
derives the slot size from the client's packet table: the largest size among
the ids 0x00..0xae plus 5, cached on first use. That scan steps 12 bytes from
`0x7114d4` to `0x711d08`, the same 175 records this function's id test covers.

## The reading

1. A null record answers 0 at once, the answer `FUN_00464770` gave. A count
   above the capacity is fatal: string 0x1525, `FUN_00408a60` with the site
   the call left (`0x45fa6a`), then `FUN_00681e09(-1)`.
2. For each queued packet, at `buffer + DAT_007a5230 * i`:
   `FUN_0052b920(entry, slot, &size)` answers whether the packet's size is
   known and writes it into the local word (net-join.md:69 — the same call the
   splitter uses, against the server's table `DAT_00730ae8`). A zero answer
   stops the drain where it stands: the queue stays filled, the answer is 0.
3. The packet's first byte is the id. At 0xaf or above the run is fatal
   (string 0x1531), past the client's table.
4. The record at `0x7114d0 + id * 12` holds the plain handler at +0, the size
   at +4 and the unit handler at +8 (network.md:141). A size that is not -1
   has to equal the low word of the size just worked out, or the run is fatal
   (string 0x1534).
5. The unit handler runs with ECX the unit and EDX the packet. A null handler
   is fatal (string 0x1536).
6. Then the buffer is zeroed over `count * slot` bytes through `FUN_00681ef0`
   (memset) and the count goes back to 0.

The answer is the memset's own — the buffer address — and 0 when the queue
holds nothing or the drain stopped early.

| String | Line | Where |
|---|---|---|
| 0x1525 | 5413 | the queued count above the capacity |
| 0x1531 | 5425 | an id at 0xaf or above |
| 0x1534 | 5428 | the packet's size differs from the table's |
| 0x1536 | 5430 | an id without a unit handler |

## The oracle

`tools/emu/unit_packet_queue_drain.py` hooks the report, the fatal exit, the
packet size and eight handler stubs, logging each call with its arguments. It
plants the unit, the record and its buffer, the slot size, the server's size
entries and the client's table entries for the ids the case queues, runs the
function, and compares the call log, the answer, whether the game exited, and
the buffer and count left behind. The 20 planted defects cover the null record,
the capacity test, the loop bound, the packet stride, the size gate, the id
limit, the size comparison (including the word width), the handler field, the
handler's arguments, the clear, the count reset and the report's line.

    cd tools/emu && .venv/bin/python unit_packet_queue_drain.py --exe /path/to/game.exe --mutation-check

No counterpart in d2d: the client's packet queue is not ported.