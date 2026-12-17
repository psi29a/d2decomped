# label_compose

How item and player labels get their connector words, `FUN_005272b0`, traced against
game.exe 1.14d and modeled by an oracle that runs the real bytes.

| Address | Name | Notes | Counterpart |
| --- | --- | --- | --- |
| `FUN_005272b0` | `label_compose` | ECX a destination buffer, EDX a wide name, stack `(p1, lim, style)`, RET 0xc. When `len(p1) + len(name) + 5` words do not fit under `lim` it copies p1 into dest and returns dest, or leaves dest untouched and returns the length of p1; otherwise a jump table keyed by a remap of `style` (byte table at 0x527644, targets at 0x527628) assembles dest from wide_copy/wide_append/narrow_to_wide: p1 + " de " + name, name + possessive piece + p1, p1 + (" d'" or " de ") + name, p1 + " di " + name, p1 + "(" + name + ")" + " ", or "(" + name + ")" + " " + p1 | cursor-units.md cites the function for the player-name labels and left its switch unread; names.tsv line for item_text_ear_name (FUN_00484c90) describes the call shape. This file pins the gate, the remap and the seven blocks |

## Evidence

Ghidra `Disasm` over `0x5272b0..0x527625` on 2026-12-15, plus raw-byte reads of the image
(pefile) for the remap table at `0x527644` (`[0, 1, 2, 3, 6, 4, 6, 6, 6, 6, 5, 6, 0]`), the
dword jump table at `0x527628` (the seven block entries) and the connector records at
`0x6e0384..0x6e03ae` (" di ", "aeiou", "s ", "sz", " de ", "' " as a word plus NUL, "s").
XrefsTo gave four callers: `item_text_ear_name` (0x484c90), `item_text_ear_name2`
(0x484d30), `player_name_label` (0x452af0) and `FUN_0048c060`.

Three facts that fix what the callers left open:

- The capacity gate compares in words with signed tests: it switches to the block table
  when `len(p1) + len(name) + 5 <= lim`, copies p1 alone when `len(p1) < lim` (strict: at equal length the destination is left untouched and `len(p1)` is answered), and
  otherwise writes nothing and answers `len(p1)`.
- Style is remapped through the byte table before the jump: styles 0 and 12 share the first
  block, style 4 reaches the default bracket block and style 5 the " di " block; any style
  above 12 (the table test is an unsigned `ja`) also takes the default block.
- The two character predicates read one character of the name only — the last one for the
  `ends_in_set` form (0x5271a0, which loops over the set's words and reads word `name - 2`
  when the name is empty), the first one for the `starts_in_set` form (0x527090, which takes
  its name from the stack). The style-10 block calls a vector ctor iterator (0x403040) whose
  result at the frame scratch is overwritten by the next conversion before any read.

## What it does

The call takes the destination in ECX and the name in EDX, with p1, `lim` and `style` on the
stack, and ends in `ret 0xc`. It measures both wide strings with `wide_length` (0x526800),
then either answers through the gate above or enters the switch. Each block builds its
connector piece as a narrow byte string in a frame buffer — "' ", "'s ", "s ", " de ",
" d'" or " di " depending on the predicate outcomes — converts it with `narrow_to_wide`
(0x526f20) or an inline byte-to-word loop, and assembles dest from `wide_copy` (0x5267e0)
and `wide_append` (0x526700). The style-10 block wraps the name in parentheses plus a trailing
space; the default block starts with a bare "(" copied over dest and finishes by appending p1.

Each switch path ends with EAX holding the destination pointer, because the last helper it
runs returns its dst; the untouched exit answers `len(p1)` instead. The cookie epilogue calls
`__security_check_cookie` (0x681a48), which only compares ECX with its global — EAX survives
it in game.exe, and the oracle's hook reproduces that.

## Oracle

`tools/emu/label_compose.py` runs the real bytes with the eight callees hooked; it compares
the call log (including the frame pointers of the piece conversions), the whole destination
buffer planted with a sentinel so stray writes show up, and EAX against an independent model
of the composition. Fixed cases pin each claim: both predicate branches per set (including an
empty name, which makes the last-character predicate read word `name - 2`), the remap for
styles 4, 5, 10, 12, above-table and negative styles, and the gate at total == lim, one word
over it and the untouched exit; random cases cover the rest. `--mutation-check` plants sixteen
defects (gate boundaries, remap table, piece and set swaps, block assembly order) and catches
each one at both the default count and `--count 1`.