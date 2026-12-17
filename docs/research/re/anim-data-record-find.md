# FUN_0066aa80 — `anim_data_record_find`

Reads the timing of one AnimData.d2 record by name and its event frame. The
four stack words (`ret 0x10`) are a name buffer and three out pointers; XrefsTo
on 2026-12-17 lists one caller, FUN_0062a710 at 0x62a7bb (/tmp/t533_xref.txt),
which builds the name first (the COF-name builders of this family: cof_table_slot_store
passes the address of an out slot built by FUN_0064fa00, unnamed-frontier.md:518).
The caller takes the answer as found/not-found: 0 returns 45; on 1 it demands a
nonzero second out word (fatal line 0x1538) and then turns the two timing words
into milliseconds with an `IMUL` by the speed word and the 0x51eb851f divide.

## The disassembly (0x66aa80..0x66aafd)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x66a8f0  | the lookup's head                    | uppercases the name buffer in place, sums its bytes into a bucket (& 0xff) and walks that bucket's chain of 0xa0-byte records (datatbls.md:257); the caller hands it the name in EBX at 0x66aa84 with no pushes |
| 0x66aa91  | `[A+8]`, `[A+0xc]`                   | *out2 = the record's frame-count word, *out3 = its animation-speed word — the two fields the header defaults sit at (datatbls.md:420: nFrames +0x40c = 0x800, nAnimSpeed +0x410 = 0x100) |
| 0x66aaa1  | `MOV EDX,[A+8]` … `CMP ECX,0x90`     | the event scan: i below min(count, 0x90), reading the flag byte at record+0x10+i; a nonzero byte stops it with i in *out4 — the event (hit) frame d2d reads into `AnimTiming.action` (gamedata.hpp) |
| 0x66aac6  | `[EAX] = ECX`                        | no set byte: *out4 = the bound itself, min(count, 0x90); a zero count leaves 0 (the JBE skips the loop); answer 1 |
| 0x66aad4  | `CALL 0x611d20`                      | no record — the global getter of datatbls.md:862 answers the header block |
| 0x66aae2  | `[G+0x40c]`, `[G+0x410]`             | *out2 = the default frame count, *out3 = the default speed; *out4 reads *out2 back through the out pointer (the stored word again); answer 0 |

The lookup's in-place uppercase write is part of the contract: the caller's
name buffer comes back uppercased whatever the record answers.

## The oracle

`tools/emu/anim_data_record_find.py` plants the name buffer, a record with its
two timing words and flag bytes, and a header block carrying the defaults; the
two callees are hooked — the lookup applies the uppercase write as it logs, so
the mutation of the buffer is checked along with the log. The model computes the
three out words, the return and the log, including the event-scan bound and the
default path's read-back. Six fixed cases cover a found record with its event
byte set, a record with no set flags, a zero count, a count over the cap with the first set
byte past it, the no-record defaults and a mixed-case name; random padding
brings the total to 60. Six planted defects — a miss answering 1, the event test
inverted, the 0x90 cap dropped, the default read-back zeroed, the two timing
words swapped and the uppercase write skipped — each diverges on a fixed case;
caught at the default count and at `--count 1` (/tmp/t533_mc_default.txt,
/tmp/t533_mc1.txt). No counterpart in d2d as one function: the timing side feeds
`timing_of`'s cache (components/game/gamedata/gamedata.cpp) and the COF loader
reads the event frame itself.