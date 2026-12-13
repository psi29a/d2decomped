# FUN_00411dc0 — `storm_free_run_coalesce`

A pure-logic function over a run of blocks: TODO.md (T341) counts 2 callers and 0 internal calls,
and XrefsTo for 0x411dc0 (measured 2026-12-10) finds exactly two static call sites — the ones at
0x412184 inside FUN_00412080 and 0x412be2 inside FUN_00412ba0. The structure pointer arrives in
EAX; the function ends with a plain `ret` and makes no calls.

## The disassembly (0x411dc0..0x411ef2)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x411dc6..0x411dfc | nine `LEA`s of EAX+0x38..+0x58 stored into the stack slots at [EBP−0x24]..[EBP−0x4] | the nine per-class cursors start out pointing at the struct dwords (the list heads) |
| 0x411df9..0x411e04 | EDX = [EAX+0x1c], ECX = 0, compare against [EAX+0x20] | run start in EDX, a NULL candidate pointer in ECX, the walk stops at the sentinel in [EAX+0x20] |
| 0x411e10..0x411e14 | `TEST byte[EDX+3],2`, occupied jumps straight to the advance | bit 1 of the flags byte marks a free block; an occupied block is skipped whole — no writes, and it does not become the candidate |
| 0x411e16..0x411e1f | `MOV dword[EDX+4],0` before any test | each visited free block gets its +4 dword zeroed unconditionally |
| 0x411e21..0x411e2c | ESI = word[candidate], EDI = candidate+size, compare with the current address | adjacency means the current block starts exactly where the candidate's (accumulated) header ends; occupied blocks in between are judged across using that header |
| 0x411e2e..0x411e3c | sum of the two u16 sizes, `CMP EBX,0xffff` / `JA` to the insert path | a merge is allowed only while the summed size stays ≤ 0xFFFF — a sum of exactly 0x10000 blocks it |
| 0x411e3e..0x411e46 | `MOV word[candidate],DI` with the summed size | the merged size lands in the candidate's header and the candidate pointer stays put, so a chain of adjacent blocks folds into one head |
| 0x411e48..0x411e62 | cls = min(header>>5, 8); `*cursor[cls] = candidate`; cursor advances to candidate+4 | insertion: an unused class writes its struct dword (the head), a used one chains through the last inserted block's +4 |
| 0x411e64..0x411e6e | candidate = current, EDX += word[EDX] | per-iteration bookkeeping; the advance uses each block's own size word |
| 0x411e70..0x411e91 | trailing flush: the same insert for a surviving candidate | after the walk ends, one last candidate is inserted |
| 0x411e96..0x411ee1 | nine `MOV dword[*cursor[cls]],0` | terminator: an unused class clears its struct dword, a used one re-zeroes the final link (which already holds 0) |
| 0x411ee7..0x411ef1 | `[EAX+0x24] = 0`, epilogue, `ret` | the counter dword at +0x24 is cleared on the way out |

The shape — u16 size word at +0, flags byte at +3, a link dword at +4, nine lists indexed by
min(size >> 5, 8) — matches chunk_relocater (0x411c70), which relinks into the same `min((diff &
0xFFFF) >> 5, 8)` slot scheme with the old head kept at +4.

## The oracle

`tools/emu/storm_free_run_coalesce.py --exe game.exe [--mutation-check]`. The rig pre-fills a run
buffer with 0x5A, writes each block's size word and flags byte, presets [struct+0x24] to a nonzero
poison and the nine class dwords to 0xCC00CC00|i, then runs the real function. Sizes are at least 8
so a link write at +4 stays inside its own block. The observable end state — the counter dword, the
nine head dwords, each block's header word and +4 dword — is compared against a Python simulation
of the walk above, with addresses resolved to real buffer positions.

Twelve fixed shapes cover the arms: empty run; lone free block (flush alone inserts it); occupied
only; adjacent merge; a sum of exactly 0x10000 (the guard blocks the merge); an occupied block
breaking adjacency but not the link chain; gaps producing several classes; a single block clamping
at class 8; a merge crossing a boundary then clamping; two merges with a third blocked at 0x10000;
an adjacent merge exactly at the 0xFFFF edge; and a trailing occupied block. A seeded sweep fills
the remaining cases up to --count (default 26).

Mutants claimed: a merge guard that also accepts a sum of exactly 0x10000, a class shift of 6
instead of 5, skipping the zeroing on visit, and dropping the trailing flush. Each is caught
against the real run on the default sweep; `--mutation-check` prints which case catches it.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00411dc0` | `storm_free_run_coalesce` | EAX structure pointer, plain `ret`, zero calls: walks the block run at [EAX+0x1c] to the sentinel at [EAX+0x20], zeroing each visited free block's +4; adjacent free blocks fold into one candidate while the summed u16 stays ≤ 0xFFFF (a sum of exactly 0x10000 blocks it); candidates insert into nine lists at +0x38..+0x5b via a cursor that chains through the last inserted block's +4, class = min(size >> 5, 8); a trailing flush runs after the walk, then each of the nine cursors writes 0 and [EAX+0x24] is cleared. Occupied blocks are skipped without becoming the candidate. 2 static call sites (XrefsTo, 2026-12-10): FUN_00412080, FUN_00412ba0 | no counterpart found in the tree |