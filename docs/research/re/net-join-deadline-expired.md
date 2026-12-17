# FUN_0044dff0 — `net_join_deadline_expired`

net-join.md's table already reads this function: "ECX: a pair of dwords `{+0
base, +4 length}`. Returns 1 when the length is 0 or the time has run out
(`base + length` at or below `GetTickCount`, unsigned); then both dwords are
cleared. Otherwise returns 0", with `FUN_00455510` as its caller and the
millisecond-returning sibling `FUN_0044dfb0` beside it. The tick getter is the
import pointer at `0x6cc260` that debug-overlay-frame.md names
(`CALL dword ptr [0x006cc260] ; GetTickCount -> EAX`).

## The disassembly (0x44dff0..0x44e038, ECX the pair, plain RET)

| Address   | Instruction                              | Reading                                                |
|-----------|------------------------------------------|--------------------------------------------------------|
| 0x44dff3  | `CMP dword [ESI+4],0` → `JZ 0x44e032`    | a zero length answers 1 before anything else           |
| 0x44dffa  | `CALL dword ptr [0x6cc260]`              | GetTickCount                                           |
| 0x44e005  | `LEA EDI,[ECX+EDX]`                      | end = base + length, wrapping in 32 bits               |
| 0x44e008  | `CMP EAX,EDI` → `JC 0x44e025`            | tick below end is the live path                        |
| 0x44e013  | `MOV [ESI],0` / `MOV [ESI+4],0`          | the expiry clears both dwords, then SETZ answers 1     |
| 0x44e025  | `SUB/ADD`, discards                      | live path computes end − tick and throws it away       |

Two details the table row does not carry: the zero-length answer happens before
the tick is read and leaves the pair untouched, and on the live path the code
computes `end - tick` into ECX but stores nothing — only the comparison against
zero decides the answer. The caller clears nothing either way; the pair it hands
over belongs to the join deadline in net-join.md.

## The oracle

`tools/emu/net_join_deadline_expired.py` scripts GetTickCount through a trampoline
with fixed immediates reading its tick and a call counter from two data cells, so
each case swaps in its own values while a cached translation block stays valid.
Fixed cases cover a zero length with a non-zero base, the tie at end, a live pair,
a negative tick against a positive end and an end wrapping above 0x80000000;
random cases pick ticks at end−1/end/end+1 and random values around wrapped ends.
Each case checks EAX, the pair afterwards, how many times the getter ran (zero on
the zero-length path), EDI and the stack. Five planted defects — the zero path
clearing too, a strict comparison that keeps the tie alive, a signed reading of
tick against end, an expiry that answers without clearing, and the live path
storing its discarded remainder — each diverge on a fixed case at both `--count 60`
and `--count 1`. Checks game.exe only.