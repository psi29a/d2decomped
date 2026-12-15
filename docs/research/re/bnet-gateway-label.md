# FUN_00431af0 — `bnet_gateway_label`

The title screen's gateway-label writer: it turns the current Battle.net
gateway's name into the text of the gateway button and hands it to the record
at `DAT_007795ac`. frontend-menu-table.md step 3 calls it "the gateway's label"
on both title variants; XrefsTo on 2026-12-15 found three call sites in two
functions: `d2d_title_rules_title_primary_bottoms` (0x4336f3 and 0x433737, the
expansion and classic arms of the title build `FUN_004336c0`) and `FUN_00434600`
(0x4346eb, the gateway list's own handler). The function takes no arguments and
its answer is unused; the range 0x431af0..0x431c26 ends in a plain RET.

## The name: interface slot then BNGatewayAccess::Name

`MOV EAX,[DAT_0077abf0]` (0x431af3) loads the Battle.net client interface
frontend-mainmenus.md describes, `MOV ECX,[EAX+0x98]` (0x431af8) takes its
gateway slot and `CALL ECX` answers an object; frontend-mainmenus.md's OK path
takes "the gateway from the client's +0x98", so the object is a BNGatewayAccess.
Its current index sits at +0xc (bnetgw.py reads that field after a reload).

    00431b0c  MOV ECX,[EAX + 0xc]        ; the gateway index
    00431b0b  PUSH 0x100                 ; kept as a third word, see below
    00431b10  PUSH ECX                   ; the index
    00431b11  PUSH EAX                   ; the object
    00431b12  CALL FUN_005180a0          ; BNGatewayAccess::Name(int), RET 8

`FUN_005180a0` (gateway-ini.md's `Name`) walks past the DNS and GMT strings of
entry `idx` and returns the name pointer. It cleans two stack words, so the
leading `PUSH 0x100` survives on the stack and becomes the size argument of the
copy that follows — a residue trick worth keeping in any reimplementation:

    00431b17  PUSH EAX                   ; the name pointer
    00431b1e  PUSH EDX                   ; [ebp-0x300], a fresh 0x200-byte window
    00431b1f  CALL FUN_004135d0          ; (dst, src, 0x100): the truncated narrow copy

## Widen, label, format

The four windows of the frame share one EBP base and take their part in order:

| Window     | Role                                        | Filled by |
|------------|---------------------------------------------|-----------|
| `[ebp-0x300]` | the narrow name copy                      | FUN_004135d0 |
| `[ebp-0x500]` | units of that copy                         | FUN_00526320 utf8_to_units (ECX dst, EDX src, 0x100 on the stack) at 0x431b44 |
| `[ebp-0x700]` | units of TBL string 0x2b29                 | FUN_00524a30 then FUN_005267e0 wide_copy (ECX dst, EDX src) at 0x431b6a |
| `[ebp-0x200]` | the formatted result                       | FUN_005269d0 at 0x431baa, cleared by STOSD.REP and again by FUN_00681ef0 |

The label id 0x2b29 is not traced (frontend-menu-table.md already says so); the
formatter takes four stack words in the order chat_send_line.py documents —
size 0x100, destination `[ebp-0x200]`, source the label's units, argument the
wide name — and its caller discards the frame with `ADD ESP,0x1c` afterwards.

## The tail: uppercase through the cp1252 table

    00431bba  CALL FUN_00526800          ; wide_length: units before the first zero
    ...      while i < length: w = [ebp-0x200 + 2i]; if w < 0x100 then w = word[2w + 0x730578]

A probe on 2026-12-15 (reading the 256 words at 0x730578 in the emulator) shows
that table is the cp1252 uppercase mapping: a-z fold to A-Z, the accented runs
map to their uppercase counterparts, unit 0 is the only entry that maps to zero and
no entry reaches 0x100 or above. The loop therefore uppercases in one pass and
the length it re-reads from FUN_00526800 each round stays at the same value; ascii_casefold_equal
(names.tsv) uses the same table.

## The hand-off

    00431c08  MOV ECX,[DAT_007795ac]     ; the gateway button's record
    00431c0e  PUSH 0x0                   ; stack word two
    00431c16  PUSH EDX                   ; [ebp-0x200], the mapped buffer
    00431c17  MOV EDX,0xa                ; kind/argument in EDX
    00431c1c  CALL FUN_005009d0          ; unlabeled text setter

The record at `DAT_007795ac` is the gateway entry kept across the title build
(frontend-menu-table.md step 3: "gateway, kept at 0x7795ac").

## Oracle

`tools/emu/bnet_gateway_label.py` runs the function's own bytes with each callee
replaced by a synthetic stub, not an equivalent (narrow bytes are widened one
unit per byte and the copy reads bytes; `FUN_00526800` runs for real). It checks
call ordering and the uppercase loop, not real string conversion. The Name hook's cleanup count of two stack words reproduces the
residue above exactly. Checks: the whole event list — targets, frame offsets and
sizes at each callee — and the final mapped units together with the record and
kind handed to `FUN_005009d0`. Twelve fixed cases cover the copy cap, the format
cap met exactly, empty name or label, 0xFF bytes and accented-only strings; random
cases draw short strings from ASCII, cp1252 letters and 0xFF. Nine planted
deviations are caught by `--mutation-check` on seeds 1 and 7 (run 2026-12-15).