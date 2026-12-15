# editbox_view_window_adjust — FUN_004fe7c0, two window fields moved around an edit box's caret

One function per row here; tables sorted by address. Verified with tools/emu/editbox_view_window_adjust.py.

| address | name | what the disassembly shows |
|---|---|---|
| 0x004fe7c0 | editbox_view_window_adjust | ESI a kind-1 edit box; sets its font from +0x270 through set_font (FUN_00502ef0), builds a display copy of the inline text at +0x5c in a zeroed 300-unit frame buffer (wide_copy when flag bit 0 of +0x260 is clear, otherwise '*' repeated L via narrow_to_wide plus STOSD/STOSW pattern stores), measures it with FUN_00501820/FUN_005017d0 and moves the two integer fields at +0x4c/+0x50 so a window around the caret at +0x25c fits limits built from [+0x14] − 2*[+0x40]; plain RET with no stack words |

## Signature and the object

- ESI is the box (the four call sites measured 2026-12-12 by XrefsTo pass it in that
  register: FUN_004ff5a0 — editbox_set_narrow in src-frontier.md — writes the caret to the
  new length at 0x4ff5f5 and calls here at 0x4ff5fb; FUN_004feae0 at 0x4ff003, FUN_004ff050
  at 0x4ff1cd and d2d_editbox_mouse at 0x4ffd40). No stack words; RET leaves the epilogue's
  value in EAX (nothing after the last store sets it deliberately).
- The two fields this function owns are +0x4c (lower) and +0x50 (upper); the model calls them
  start/end. The caret is +0x25c, L is the wide_length of the text at +0x5c (editbox_text in
  src-frontier.md names that buffer). Fields +0x14/+0x40 feed the limit: `w_lim = [+0x14] −
  2*[+0x40]`, stored to [EBP-0x14] at 0x4fe7e5. Bit 0 of the flags byte at +0x260 selects the
  masked display (d2win-messages.md ties that word to the box's character behaviour).

## Display build and the two measures

- Not masked: wide_copy ([EBP-0x26c] ← +0x5c) at 0x4fe849..0x4fe852. Masked: narrow_to_wide
  converts a single '*' (word written at [EBP-0x10], count 2 pushed, call at 0x4fe81f), then
  `SHL/MOV/STOSD.REP` + `STOSW.REP` write that unit twice per dword and once more for an odd L
  (0x4fe828..0x4fe847); L ≤ 0 skips the pattern stores, so the buffer stays zeroed.
- FUN_00501820 is a tail wrapper around FUN_005017d0 with EDX = wide_length(text) (its body at
  0x501820..0x50182d); FUN_005017d0 sums glyph-record widths per unit, skips linefeeds and
  stops at NUL or after its EDX count (0x5017db..0x50180c; frontend-text-box.md). The whole
  display is measured once into EDI at 0x4fe862; a '_' word built the same way at [EBP-0xc] →
  [EBP-0x8] is measured at 0x4fe884.

## The decision ladder (0x4fe891..0x4fe9d1)

- X = W(display) + W('_') when caret == L, else W(display). X ≤ w_lim (signed JLE at
  0x4fe89d) reaches the fits tail: [+0x50] = L−1, [+0x4c] = 0.
- Otherwise the working limit drops by W('_') when caret == L (`SUB EDI,EAX` at 0x4fe8a7 — the
  decompiler renders it as a separate assignment) and the fields are repositioned:
  - caret > end: [+0x50] = C, [+0x4c] = C−1 first (0x4fe8b3/b6); then a step-down loop measures
    the span [start..end] through FUN_005017d0 and decrements start while the width stays below
    the limit and start ≠ 0; exit adds 1 to start (0x4fe8e4).
  - caret ≤ end and caret > start+1: block 0x4fe942 measures the whole tail from start through
    FUN_00501820. At or above the limit it enters the grow loop at 0x4fe9a3 (start fixed, end
    increments while below L and widths fit, then −1 at 0x4fe9c7). Below it, [+0x50] = L−1 and
    [+0x4c] = L−2 (EBX carries the decremented length into both stores), then a step-down loop
    over whole tails from start while widths fit, exit adds 1 at 0x4fe98c.
  - caret ≤ end and caret ≤ start+1: start clamps C−1 to 0 (SETL/SUB/AND at 0x4fe8fb..0x4fe905),
    end = clamp+1; a grow loop over spans from start runs while end < L, and the shared exit at
    0x4fe938 subtracts 1 — reached with or without looping.

## Oracle notes

- tools/emu/editbox_view_window_adjust.py plants the box (text at +0x5c, caret, flag bit, font)
  and hooks set_font (its body reaches an import slot), wide_length (to pin the source pointer),
  and both measures; narrow_to_wide and wide_copy run natively since they are pure buffer code.
  The stand-ins read the frame through EBP so each measured pointer resolves to a display index
  or the '_' buffer, and each event carries the width answer, which also pins what the native
  helpers really put into the buffer. Seven mutants planted in the model are caught at
  --count 1 and at the default count (run 2026-12-15: `cd tools/emu && .venv/bin/python editbox_view_window_adjust.py --exe <game.exe> --mutation-check`).
- Signedness matters twice here: the limit arithmetic wraps as a 32-bit word compared with
  CMP/JGE (a caret==L case can drive the working limit negative), and the clamp path's SETL
  test is signed, so a caret of 0 keeps start at 0 rather than −1.