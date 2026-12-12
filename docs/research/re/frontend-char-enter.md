# frontend_char_enter — FUN_00434a00

The selected-character apply: it seeds the global character record (DAT_007795d4)
from the name string and hands off to the frontend transition machinery. The two
callers are FUN_00439840 and FUN_00439af0, both in the 0x439xxx character-screen
family; src-frontier.md's frontier notes point here for the record write itself.

## Shape

`frontend_char_enter(ECX name, EDX flags)` with RET 0x8: `[EBP+8]` is read once
and dropped, `[EBP+0xc]` is a second string. The prologue copies the ECX string
NUL-inclusive into record+0xbd and the `[EBP+0xc]` string into record+0xd5, keeps
the flag word in BX, stores it as the word at +0x1ef, then runs char_create_class_flags
(0x431e70, names.tsv) on the record. The copy-loop residue — EDX one past the
second string — is what the class-flags call and some later arms see.

DAT_007795ec selects the path:

| State | Behaviour |
|---|---|
| 1, 3 | calls the interface method at DAT_0077abf0+0x68 (realm front-end table); a zero answer runs FUN_0043c4f0 and FUN_0043bf60, and a zero FUN_0043bf60 answer returns 0; otherwise FUN_0043c180(record, pushed 0) runs and its zero answer also returns 0. A nonzero method answer skips the block and re-enters the switch below |
| 0 | +0x35e = 1, DAT_007795e8 = 1, record+0x19 = 0, then the config dance and FUN_004f9190; returns 1 |
| 2 | +0x35e = 3, DAT_007795e8 = 1, then the same tail without the +0x19 write (its jump lands after that store) |
| other, second string non-empty | game type via FUN_00432480: answer 1 returns 0; answer 2 fetches TBL string 0x145b and calls frontend_back's dialog helper (0x433380) with it, returning 1. Otherwise the first FUN_00449c00 answer picks |
| other, second string empty | clears +0x22d and the first byte of +0xd5, sets +0x35e = 4, runs the dance writes, DAT_007795e8 = 3, the connecting screen (0x42f6e0), next screen 0x431d10, FUN_004f9190; returns 1 |

## The realm branch

With a non-empty second string and a game type outside {1, 2}, the first
FUN_00449c00 answer (the frontier poll) decides:

- nonzero → close the realm connection (FUN_00449ad0), poll again; result 2 keeps
  string id 0x145b, only 0x47 switches to 0x145c, anything else falls back to
  0x145b — that string goes through FUN_00524a30 into the dialog helper, return 1.
- zero → the connect path: record+0xbd pushed to FUN_00449e10 (the send-name
  wrapper), FUN_0042f6e0 with the next screen 0x432fe0 (src-frontier.md), then a
  third poll picks: 0x46 → teardown (FUN_0042f3f0), message on string 0x140d,
  return 0; otherwise FUN_00449b30 — zero takes the same teardown+message arm.

A non-zero answer with the result equal to 0x7b builds two vectors from source
pointer 0x42f530 (the MSVC array-constructor loop, FUN_00403040), narrow_to_wide
of the record name into the second, closes the realm again, converts TBL string
0x2b89 through FUN_005269d0, tears down and dialogs, restoring DAT_0070b738
(held as 0x7089c4 inside that window) around the dialog call; returns 0. Any
other answer with DAT_00779974 zero sets +0x35e = 2 and takes the shared tail;
nonzero DAT_00779974 tears down and returns 0.

## The config dance

Record+0x209 gets 4, or 0x804 when flag bit 2 is set (the hardcore overwrite —
the state-2 arm reaches it through a jump that skips only the +0x19 store), plus
0x100000 when the low byte of the +0x1ef word has bit 5 (expansion). States 0/2
then call FUN_004f9190 (frontend-menu-table.md) and return 1. The empty-string
arm performs the same writes into +0x209 before its connecting-screen tail.

## Oracle

`tools/emu/frontend_char_enter.py` runs the function with each callee hooked and
checks the event list (targets, order, ECX/EDX, stack arguments), the return value
and the final memory: the record's written fields (+0x19, +0x209, +0x1ef, +0x35e,
+0x22d), both string-copy windows, DAT_007795e8 and the DAT_0070b738 save/restore.
Twelve planted deviations are caught by --mutation-check. Two call-site quirks the
oracle models: the connect path's second FUN_00449c00 poll is the run's second
answer (the close-realm branch consumes the first), and the 0x7b arm's
FUN_005269d0 call leaves four dwords on the stack that its caller discards with
ADD ESP,0x10 — the hook peeks them instead of popping.