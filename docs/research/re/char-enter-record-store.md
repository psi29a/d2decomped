# FUN_00432480 — `char_enter_record_store`

The record store of the character-entry family: ECX carries a string and EDX a
flag, the function reads no stack words and ends with a plain `RET`. The four
call sites `XrefsTo 0x432480` measured on 2026-12-19 are frontend_net_check
(00434960, call at 00434973), frontend_mcp_check (004349b0, call at 004349c3),
frontend_char_enter (FUN_00434a00, call at 00434b53) and an unnamed handler at
FUN_00435e10 (call at 00435e22); each zeroes EDX first, so the flag is clear at
each known site — three of them treat the answer as a game type (`ADD EAX,-1`
then an unsigned compare against 1: answers 0, 1 and 2 take the "proceed" arm).
FUN_00435e10 passes the empty block `char_select_block_addr` hands back
(src-frontier.md); that is how an empty argument reaches the function.
The helpers keep to roles other pages already cite: FUN_00449b30 is the realm
test (chatdlg.md), FUN_00449ad0 closes the realm connection
(frontend-char-enter.md), FUN_0042f6e0 carries the Ghidra label
`d2d_connecting_rules_connecting_screen`, FUN_0042f3f0 tears down
(frontend-char-enter.md's connect path) and FUN_004135d0 is the bounded string
copy the chat and logon families use (its write extent was re-measured by direct
call for this page: the bytes up to and including the first NUL, or size-1 bytes
plus a NUL when none fits). The interface object at `DAT_0077abf0` is the
battle.net client interface of bnet-gateway-label.md; its +0x44 method has no
documented slot elsewhere. This page does not trace past those entries, so the
reading below stays mechanical.

## The disassembly (0x432480..0x4325a6)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x432480..0x43249a | `PUSH EBX` / `PUSH EDI`; ECX moves to EDI (the string), EDX to EBX (the flag); an empty first byte jumps past the compare to the tail; otherwise `[0x7795d4]+0x22d` — the first window of the "character being created" record (char-create-table.md) — is tested for a zero first byte and also jumps to the tail | two guards before any work: an empty argument, and a record window that holds nothing |
| 0x43249c..0x4324c7 | an unrolled compare loop reads two bytes per step from EDI's string and the record window; equal pairs advance, a differing pair reaches `SBB EAX,EAX` / `SBB EAX,-1`, which leaves −1 when the argument byte is below the window byte and +1 when it is above — nonzero in both directions | the loop decides one thing only: whether the two C strings are identical (each stops at its own NUL); any difference lands on a nonzero EAX and `JNZ 0x4324d2` skips the realm test |
| 0x4324c9..0x4324d0 | only an exact match gets here: `CALL 0x449b30`; a nonzero answer jumps to the bare return (POP EDI, zero EAX, POP EBX) | on the realm with the same string already stored, the call ends early — no screen change, no state write |
| 0x4324d2..0x4324ed | the shared tail: `CALL 0x42f6e0` when the flag is zero, then `CALL 0x449ad0`, then `[0x779994] = 0`; a nonzero first byte continues to the query path | the connecting screen runs for the clear-flag callers only; the connection close and the state-word clear run on both |
| 0x4324ef..0x432515 | the empty-argument arm: one byte at record+0x22d and one at +0xd5 is zeroed (the pair frontend-mainmenus.md clears together in its mode-3 teardown), `CALL 0x42f3f0` when the flag is zero, then return 0 | an empty string erases both windows' first bytes without touching the rest of them |
| 0x432516..0x432535 | `PUSH ESI`; `[0x77abf0]` null → the answer-2 tail; otherwise the method at `[obj+0x44]` runs with ECX = the string and EDX = `0x6d423c`, the constant `"password"` (read from the PE's .rdata); a null answer, or one whose first word is 8, → the answer-2 tail | the interface query keys on the argument; type 8 answers like a null one |
| 0x432537..0x432548 | the answer-2 tail: `CALL 0x42f3f0` when the flag is zero, then POP ESI/POP EDI, `EAX = 2`, POP EBX | 2 leaves for the callers' dialogs (frontend-char-enter.md reads string 0x145b on it) |
| 0x432549..0x43257d | the copy path: `CALL 0x4135d0` twice, each with three pushed words `0x100`, the argument string, the window — `PUSH ECX` last makes the windows the first argument (dst, src, size); +0x22d first, then +0xd5; no `ADD ESP` follows either call because the helper self-cleans with `RET 0xc`; then `ESI += 4` and the answer-plus-4 goes to `CALL 0x44a130` (`RET 0x4`) | both windows receive the argument through the bounded copy; the query's answer object is handed to the snapshot-and-thread helper four bytes in |
| 0x432582..0x4325a6 | the flag set → `ESI = 3` and return; otherwise `PUSH 0x432450` (a small callback: it raises `[0x779994]` when `[0x779974]` is set and then asks FUN_00432400 itself, `RET 0x4`) into `CALL 0x4fa590` (`RET 0x4`), then `CALL 0x432400`, whose byte answer moves to ESI after `CALL 0x42f3f0`; return it | the copy tail answers 3 for the flag set; for a clear flag it pumps screen code 0x432450, takes FUN_00432400's byte (1 while `[0x779994]` is set, else poll and derive) and tears down |

Three facts pin the model. First, the SBB pair makes both mismatch directions
nonzero, so the realm test runs only on an exact match — a reading that treats
one direction as "less than" would call it for near misses too. Second, the
equality is C-string equality: each string stops at its own NUL, and bytes past
the window's NUL are invisible (the oracle holds `"ab"` against a window of
`"ab\0ZQ…"` apart from a mismatching one). Third, the early exit after a nonzero
realm answer skips the tail entirely — `[0x779994]` keeps its value and neither
screen helper runs, which is why the state word is planted with a sentinel in
each case.

## The oracle

`tools/emu/char_enter_record_store.py` replays the function under Unicorn against
a freshly planted record per case (0x400 bytes of filler with the two windows'
contents written at +0x22d and +0xd5), a sentinel in `DAT_00779994`, an argument
string at a chosen alignment offset and a scripted realm answer. The interface
object is a planted allocation whose +0x44 slot points at a hook that records
the string pointer and the `"password"` constant it receives; its answer is 0,
absent or a planted word. The eight callees run as hooks with the stack cleanup
each measured from its `RET` instruction: the realm test, the connection close,
both screen helpers, FUN_00432400 and the query method take no stack words; the
copy helper takes three and the pump and snapshot helpers one. A case compares
the call log in its entirety (targets, order, arguments), the final EAX and ESP, the state
word and the record's 0x400-byte image against a model transcription of the
instructions, including the copy helper's measured write extent. Fourteen fixed
cases hold apart each arm — both empty-argument flags, the early exit with the
state word untouched, the offline continuation, a near miss with a live realm
answer, the empty-window guard, trailing bytes past a NUL, the type-8 answer,
both copy tails, the 255-byte boundary that fills a window to its last byte, an
unaligned source and an over-long source that hits the truncation branch — and
random draws cover the rest. Twelve planted model defects are each caught by
that run at the default count and at `--count 1`.

`d2d` has no counterpart of this function (not compared).