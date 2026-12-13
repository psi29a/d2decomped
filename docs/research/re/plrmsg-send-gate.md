# SOURCE: the PlrMsg packet send gate — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0054aa40`, cited
earlier for what it sends (combat.md's kill-message builder). Read from the
disassembly of the function and its two helpers; run by
`tools/emu/send_message_to_clients.py` (`--mutation-check`) with a fake
member list, FUN_0052ded0 unhooked and the packet callback hooked. Re-check
with `python3 tools/ghidra/fn.py 0054aa40`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0054aa40` | `send_message_to_clients` | ECX the connection struct, EDX a packet buffer; scans the sixteen bytes at buffer + 8..+ 23 and, when one of them is zero, passes (struct, callback 0x54aa30) to `FUN_0052ded0`, which walks the list at [struct + 0x88] through +0x4a8 and calls that callback for each node with dword +4 == 4; the callback (`FUN_0053c850` by tail call) copies ten dwords from the buffer and delivers it to the node via `FUN_0053b280`. A field of sixteen nonzero bytes sends nothing. Six callers (XrefsTo 2026-12-13) | not compared with d2d yet |

## What FUN_0052ded0 walks (read, not claimed here)

`__fastcall(this, callback)`: fatal 0x1578 on a null this, fatal 0x1579 via
IsBadCodePtr on a bad callback, then for each node of the `+0x88` list whose
`+4` is 4: `CALL callback(node in ECX, buffer in EDX)`; `RET 4` pops the
buffer argument. The buffer pointer arrives as FUN_0054aa40's only pushed
word; it survives the walk in the callee's saved EBX.

## The six callers (XrefsTo, measured 2026-12-13)

FUN_0052caf0, FUN_0052d440, FUN_0052f4c0, FUN_00530300, FUN_005303d0 and
FUN_0054d8a0 (combat.md's kill-message site). At one of them, FUN_0052caf0,
the packet is a stack local that starts zeroed, gets opcode byte 0x5a at +0
and a colour byte at +1, and its +8..+23 region stays as the filler left it;
the remaining five callers were not traced here.