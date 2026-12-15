# frontend_screen_fit — FUN_004f5bc0 (game.exe 1.14d)

`FUN_004f5bc0` (`0x4f5bc0..0x4f5d4b`, one stack argument, `RET 4`) fits the game
window to the desktop before the frontend screens run. The argument is a
resolution index: video-drivers.md ("The window and the resolution") already
records its two constant call sites passing 1, both inside d2d_frontend_screen_run
(at `0x435bf3` and `0x435c28`), while FUN_004f9cc0 passes a variable index. XrefsTo
measured on 2026-12-15 found those three call sites and no others.

The function opens on three globals: `[0x7c8cc0]`, the renderer table pointer that
renderer_start stores there (video-drivers.md); a zero makes it run the diagnostic
block first — FUN_00408090 with 0x232 pushed, then FUN_00408a60 with the empty
string at `0x6cc837` and that answer, `ADD ESP, 0xc` clearing the three dwords, a
-1 into the exit thunk FUN_00681e09, which does not return. A non-zero pointer
skips the block. Then the
argument is stored into `[0x7c8cb8]`, the layout word help-screen-close-release.md
reads through FUN_004f5160, and `[0x7c8cb4]` (the windowed-flag slot os_cursor_hide
and renderer_ready test, client-frontier.md / unnamed-frontier.md) is compared
against 1: unless it equals exactly 1 the function returns having stored nothing
else.

On the fitting path the order is: GetClientRect on `[0x7c8cbc]` (the HWND global
window_handle_get reads); a signed size gate that leaves the window alone when the
client area exceeds 800×600 in either axis; SystemParametersInfoA(SPI_GETWORKAREA)
into a zeroed local rect; `renderer_resolution_size` (0x4f5570) with the argument,
whose two answers land as the right/bottom words of another stack rect whose
left/top are zero; that rect adjusted by AdjustWindowRectEx with style 0xcb0000 —
the windowed style renderer_open_window uses — expanding both corners by the border and caption margins.
The position then comes out of the same numbers: each axis difference through the
CDQ/SUB/SAR pair (arithmetic halving), added to the work area's left/top, clamped
at zero from below by a JNS/XOR pair. SetWindowPos places the handle with those
coordinates, the adjusted sizes and flag 0x14 (no Z-order). The height delta —
adjusted bottom minus the resolution size's bottom — goes into `[0x7c9270]`. The
tail calls `renderer_resolution_size` a second time for the argument (answers at
`[0x7c9168]`/`[0x7c916c]`) and GetWindowRect on the saved handle into `[0x7c9160]`.

## Oracle

`tools/emu/frontend_screen_fit.py` runs game.exe 1.14d's own code with each callee
hooked at its entry. The WinAPI entries are data pointers into the stub region, so
their handlers install through the slot table (`GetClientRect`,
`SystemParametersInfoA`, `GetWindowRect`, `AdjustWindowRectEx`, `SetWindowPos`),
while FUN_004f5bc0's own diagnostic callees and `renderer_resolution_size` take
code hooks. The caller adds nothing to ESP after these calls, so each stub pops the
argument words itself: 2/4/2/4/7 for the imports and 3 for the helper.

The scripted imports write per-case values — client rect, work area, window rect,
two margin knobs that only grow right/bottom, and two resolution-size words — so
the function's own arithmetic is the claim. The observable is the ordered hook log
plus eleven globals; each is preset dirty before each run, and the three
read-only ones (`[0x7c8cc0]`, `[0x7c8cb4]`, `[0x7c8cbc]`) must keep the value
the case set.
Six fixed cases cover the plain path, the zero-gate triad, the non-1 flag, an
oversized client area, a window wider than the work area (the x clamp) and an
offset work area; random cases re-roll them up to 300 runs per invocation.

Six mutants are planted in the model: `diag_report_args_wrong`, `size_gate_off`,
`flag_gate_inverted`, `xy_swapped`, `delta_store_omitted` and `xy_clamp_dropped`;
each is caught by a fixed case (the first hits on cases 1, 3, 0, 0, 0 and 4).

d2d has no counterpart of this function: the window manager is the launcher's, so
there was nothing to compare against.

Trace date: 2026-12-15. Verified with tools/emu/frontend_screen_fit.py, 300 runs
plus --mutation-check, with the six mutants caught (measured 2026-12-15).