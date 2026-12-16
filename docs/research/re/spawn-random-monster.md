# FUN_005b3570 — `spawn_random_monster`

The random-monster pick behind one game message (message 39 handler FUN_005ac1d0 is among
the callers). It is a fastcall with EDX = room, ECX = unit and two stack words (a, b), so
it cleans 8 bytes: the epilogue is `RET 0x8` at 0x5b3635. The range covered by the entry
is 0x5b3570..0x5b3693, 291 bytes of instructions.

The arguments: [ebp-8] keeps the room, [ebp-c] the unit, and the two stack words land at
[ebp+8]/[ebp+0xc]. Two helper calls precede the pick: FUN_0061a1b0 turns the room into a
level id (one pushed stack argument) and FUN_0061db70 turns that id into the level record,
which lands in EBX. The entry count N is the byte at [EBX+0x33].

## Empty table: assert 0x4f0

`TEST AL,AL` at 0x5b3592 exits through the fatal path when N is zero before any seed
draw runs, so a level record with an empty entry list does not advance the RNG. The fatal
path (reached from both asserts): PUSH assert id, CALL FUN_00408090, then report via
FUN_00408a60 cdecl with file string 0x6cc837 and the assert's return value, then a call to
FUN_00681e09(-1) at 0x5b35b0; the process ends there.

## One draw of the seed pair

The state block is [room+0x6c] when the room pointer is non-null (the code builds it with
`LEA ECX,[ESI+0x6c]`, else a null pointer), N zero-extended into EDX, then one call to
FUN_0045c3e0 (`seed_rand_below`). The draw advances that 64-bit pair in place. Two shapes
matter for a model of the index:

- For non-power-of-two N the function stores the entire 64-bit product into the state block
  and then runs `XOR EDX,EDX` before `DIV ESI`, so the returned index is the **low dword**
  of the product modulo N (verified against a code hook in the emulator on 2026-12-14).
- For power-of-two N it takes the low dword masked with N−1.

## The scan: pre-increment, mode bit 0

From 0x5b35e0 the loop reads `ADD ESI,1` before the entry fetch at 0x5b35ee
(`MOVSX EDX,[EBX+ESI*2+0x36]`), and wraps ESI back to zero when it reaches N. The first
entry read therefore sits at index (start + 1) mod N, where start is the draw; after up
to N trials the scan lands on the entry under the draw again. Each fetched word goes
through a signed range check: below zero or at least [g+0xa80] (`MOVSX` keeps it signed)
the object pointer becomes null and 0x5b3616 faults reading address 0xc; an in-range word
becomes `[[g+0xa78]] + word*0x1a8`. The live mask byte loaded at [0x6ce268] gates the
selection: bit of [object+0xc] set, jump to the tail. A trial that misses bumps an attempt
counter at [ebp-4] and loops while it stays under N.

The `-1` compare at 0x5b3628 sits after both the selection jump and the fall-through of
the loop. A negative word routes to null during the scan, though, so on the machine's own
mappings that compare is defensive; a model sees in-range entries only.

## Success: record to FUN_005b2a00, answer 1 or 0

The tail at 0x5b3647 packs a spawn record at [ebp-0x34]: nine dwords
(unit, room, 0, selected word, 1, 0, a, b, 5) followed by one word and two untouched stack
bytes, with the record pointer in ECX for `CALL FUN_005b2a00`. The answer is whether that
callee returned nonzero: `NEG EAX` / `SBB EAX,EAX` / `NEG EAX` turn nonzero into 1 and zero into 0. On the
success path the registers leave as eax = answer, ecx = record address (frame-relative),
edx = unit, esp = caller stack + 12.

## Exhaustion: assert 0x507

After N trials with no mode-bit match the loop falls out at 0x5b3626 with attempts >= N;
the `-1` compare misses and 0x5b363d pushes id 0x507 into the same fatal path. The seed
state has advanced by then (the draw ran before the scan), which distinguishes this from
the empty-table assert: the RNG state readback differs in exactly that one call.

## The oracle

`tools/emu/spawn_random_monster.py` re-rolls a fake level record, entry table and object
mode bytes per case, scripts FUN_0061a1b0 / FUN_0061db70 / FUN_005b2a00 with hooks (the
callback logs the packed record and returns a scripted answer) and traps the assert and
report calls. Fixed cases cover the empty table, an exhausted scan, single-entry success,
plus eight start-targeted shapes where exactly one mode matches so the trial order shows;
random cases mix entry counts up to 8 with random modes (a candidate bit is planted so the
success path stays possible) and random seed states. It checks kind, assert id, report
tuple, packed block, answer, the four success registers, and the room state words after
the run. Mutants `empty_id_is_exhausted`, `seed_state_untouched`, `draw_ignored`,
`read_before_advance`, `mask_never_matches`, `record_a_is_b`, `record_word_is_zero`,
`answer_passthrough` and `exhausted_id_is_empty` are each caught in the standard run.

Two probes on 2026-12-14 fixed what reading alone left open: the scan pre-increment (a
read-before-advance mutant is what exposes it) and the low-dword remainder of
FUN_0045c3e0 for non-power-of-two N. Inputs with negative or out-of-range entries fault in
the original at 0x5b3616; the oracle drives in-range tables only.