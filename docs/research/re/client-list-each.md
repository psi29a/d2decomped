# SOURCE: the client list walk — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0052ded0`, the walk
that plrmsg-send-gate.md describes from the caller's side. Read from the
disassembly (109 bytes, `RET 4`); run by `tools/emu/client_list_each.py`
(`--mutation-check`), which replaces the IsBadCodePtr import, hooks the report
and the exit, leaves the assert helper native and puts a recording stand-in at
the callback. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x52ded0 0x52df40`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0052ded0` | `client_list_each` | `__fastcall(this, callback)` with one pushed word: ECX the connection struct, EDX the callback, ESP+4 a packet pointer; `RET 4` pops that word. A null this reports line 0x1578, a callback that `IsBadCodePtr` rejects reports line 0x1579, and either report ends in an exit with -1. The walk then reads the list head at `[this + 0x88]` and, for each node whose dword at +4 is 4, calls `callback(node in ECX, packet in EDX)` and follows `[node + 0x4a8]`. The packet pointer survives in the callee's saved EBX across the body | not compared with d2d yet |

## The two guards (read from the body)

The null-this guard is a `TEST ESI, ESI` right after `MOV ESI, ECX`; the bad
callback guard is `PUSH EDI; CALL dword ptr [0x6cc34c]`, the IsBadCodePtr
import named in names.tsv, with its one stack word popped by the import. Both
take the same three-word path: `FUN_00408090` returns its caller's return
address (0x52dee7 for both, since the bad-callback branch jumps into the middle
of the null-this report), `FUN_00408a60` gets the tag at 0x6cc837, that address
and the line, and `FUN_00681e09` exits with -1.

## What the oracle pins

Fifteen planted model defects, each caught: tolerating a null this, both
report lines, the IsBadCodePtr result inverted, a dropped report or exit, an
exit value of 0, the kind test dropped, the kind value wrong (5 instead of 4),
the list head read at +0x84 instead of +0x88, the first node skipped, the call
order reversed, the walk dropped, the struct passed to the callback in place of
the node, and the callback stand-in's second argument taken from the callback
address rather than the pushed packet word. Fixed cases cover the empty list,
each kind value, a mixed list, a long list, both fatal lines, a null callback
and a packet of 0xFFFFFFFF; the 13 fixed cases leave the rest up to `--count`
random (the oracle prints the total; run 2026-12-15: 32 cases).
