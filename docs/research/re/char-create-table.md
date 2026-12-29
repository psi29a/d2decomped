# Char-create master table — game.exe 1.14d

Source binary: `game.exe` (1.14d monolith). Master menu table for the
character-creation screen sits at **`0x00708e00`** conceptually (same
kind-dispatch system as [[frontend-menu-table]]), but the char-create
records themselves live in a contiguous block at **`0x0070ae40..0x0070b500`**
— 33 records × 48 bytes each.

Record layout is identical to `frontend-menu-table.md` (kind, x, y, w, h,
flags, tbl_string_id, handle_slot, on_click, sub_table, pad, pad).

Kinds observed in this block:
- `2` — sprite / static background
- `3` — paired-anim / class silhouette (uses `sub_table` for anim slots)
- `4` — hitbox (invisible click zone)
- `6` — button (chrome + label + click handler)

## Records (decoded from a raw byte dump)

| Addr       | Kind | (x,y,w,h)              | tbl_id | handle       | on_click     | sub_table    | Purpose |
|------------|------|------------------------|--------|--------------|--------------|--------------|---------|
| 0x70ae40   | 2    | (0, 599, 800, 600)     |        | `0x00779724` |              |              | Char-create BG (charactercreationscreenEXP.dc6) — y=599 = bottom-Y BG convention |
| 0x70ae70   | 3    | (345, 470, 110, 127)   |        | `0x00779728` |              |              | Fire — lower copy (fire.dc6) |
| 0x70aea0   | 3    | (345, 454, 110, 127)   |        | `0x00779728` |              |              | Fire — upper copy |
| 0x70aed0   | 3    | (195, 341, 88, 184)    |        |              | `0x00433bf0` | `0x00708aa0` | Class silhouette (classic layout) |
| **0x70af00** | 3  | **(301, 333, 88, 184)** |       |              | `0x00433bf0` | `0x00708af0` | **NECROMANCER** (LoD: FUN_00435580 index 0xb5) |
| **0x70af30** | 3  | **(400, 330, 88, 184)** |       |              | `0x00433bf0` | `0x00708b40` | **BARBARIAN** (matches our kClassPos) |
| 0x70af60   | 3    | (521, 344, 88, 184)    |        |              | `0x00433bf0` | `0x00708b90` | Class silhouette |
| 0x70af90   | 3    | (610, 359, 88, 184)    |        |              | `0x00433bf0` | `0x00708be0` | Class silhouette |
| 0x70afc0   | 3    | (217, 360, 88, 184)    |        |              | `0x00433bf0` | `0x00708af0` | Necromancer anims, but not the record LoD builds the class from |
| **0x70aff0** | 3  | **(626, 353, 88, 184)** |       |              | `0x00433bf0` | `0x00708b90` | **SORCERESS** |
| **0x70b020** | 3  | **(521, 339, 88, 184)** |       |              | `0x00433bf0` | `0x00708be0` | **PALADIN** |
| **0x70b050** | 3  | **(100, 337, 88, 184)** |       |              | `0x00433bf0` | `0x00708aa0` | **AMAZON** |
| 0x70b080   | 4    | (339, 581, 100, 32)    |        |              |              |              | Hitbox — HARDCORE label click zone |
| **0x70b0b0** | 6  | **(319, 560, 15, 16)**  |       | `0x007797c0` (clickbox.dc6) | `0x00430730` |     | **HARDCORE checkbox — sets bit 0x04** |
| 0x70b0e0   | 4    | (339, 561, 200, 32)    |        |              |              |              | Hitbox — LADDER label click zone |
| 0x70b110   | 6    | (319, 540, 15, 16)     |        | clickbox     | `0x00430750` |              | LADDER checkbox — sets bit 0x40 |
| 0x70b140   | 4    | (339, 581, 200, 32)    |        |              |              |              | Alt hitbox |
| 0x70b170   | 6    | (319, 560, 15, 16)     |        | clickbox     | `0x00430750` |              | LADDER checkbox — alt position |
| 0x70b1a0   | 4    | (339, 601, 200, 32)    |        |              |              |              | Alt hitbox |
| 0x70b1d0   | 6    | (319, 580, 15, 16)     |        | clickbox     | `0x00430750` |              | LADDER checkbox — alt position |
| 0x70b200   | 4    | (0, 180, 800, 100)     |        |              |              |              | Wide hitbox (upper class-select zone?) |
| 0x70b230   | 4    | (250, 210, 300, 100)   |        |              |              |              | Wide hitbox |
| 0x70b260   | 4    | (210, 610, 430, 120)   |        |              |              |              | Wide hitbox (bottom-of-screen no-op?) |
| **0x70b290** | 2  | **(319, 519, 169, 26)** |       | `0x007797bc` (textbox.dc6) |     |         | **Name-entry field chrome** |
| 0x70b2c0   | 4    | (321, 512, 200, 32)    |        |              |              |              | Name-field hitbox |
| 0x70b2f0   | 4    | (339, 561, 100, 32)    |        |              |              |              | Alt HC label hitbox |
| 0x70b320   | 6    | (319, 540, 15, 16)     |        | clickbox     | `0x00430730` |              | HARDCORE — alt position |
| 0x70b350   | 1    | (318, 510, 157, 16)    | 8, 4   |              | `0x004369f0` |              | Kind 1 marker — name-field enter handler |
| 0x70b380   | 2    | (268, 350, 264, 176)   |        | `0x00779780` |              |              | Side panel (class description bg?) |
| 0x70b3b0   | 6    | (281, 337, 96, 32)     | 0x13ef |              | `0x00436590` |              | Popup button — EXIT / CANCEL for modal |
| 0x70b3e0   | 6    | (421, 337, 96, 32)     | 0x13ee | `0x007797b0` | `0x00436360` |              | Popup button — OK for modal |
| 0x70b410   | 4    | (268, 320, 264, 120)   |        |              |              |              | Popup hitbox |
| **0x70b440** | 3  | **(232, 364, 88, 184)** |       |              | `0x00433bf0` | `0x00708a00` | **ASSASSIN** |
| **0x70b470** | 3  | **(720, 370, 88, 184)** |       |              | `0x00433bf0` | `0x00708a50` | **DRUID** |
| 0x70b4a0   | 4    | (339, 561, 200, 32)    |        |              |              |              | Alt LADDER hitbox |
| 0x70b4d0   | 6    | (319, 540, 15, 16)     |        | clickbox     | `0x00430770` |              | EXPANSION checkbox — sets bit 0x20 (gated by unlock check) |

## Checkbox click handlers

Decoded by disassembling the raw bytes at each `on_click` address —
Ghidra didn't auto-recognize them as functions because they're inline
handlers in a code gap (0x00430700..0x00430790 between the surrounding
`FUN_004306c0` and `FUN_004307a0`).

All three follow the same shape:

```asm
mov eax, [0x7795d4]                      ; load per-character-in-creation struct pointer
or  word ptr [eax+0x1ef], <mask>         ; set flag bit(s) at struct+0x1ef
mov eax, 1
ret 4                                    ; stdcall, 1 arg
```

The `[0x7795d4]` global holds a pointer to the "character being created"
struct. Offset `+0x1ef` is the `Character Status` byte in the D2S save
file format, so:

| Handler      | Mask   | Bit | D2S Character-Status meaning |
|--------------|--------|-----|------------------------------|
| `0x00430730` | `0x04` | 2   | **Hardcore** |
| `0x00430750` | `0x40` | 6   | **Ladder** |
| `0x00430770` | `0x20` | 5   | **Expansion** (guarded by a `FUN_?` check first — likely the LoD-installed check) |

Multiple records with the same handler at different `(x, y)` are
alternative-layout versions of the same checkbox that the drawer
enables/disables based on screen mode (classic vs LoD, char-create vs
char-select, etc.). LoD 1.14d uses:
- **HARDCORE** at (319, 560) — record `0x70b0b0`
- **EXPANSION CHARACTER** at (319, 540), record 0xD4, with its label
  hitbox 0xD3 (339, 561, 200 x 32, string 0x58cb) and 0xD5, the same spot
  drawn with `joingameclickboxgrey.dc6` (`DAT_007797c4`). On an LoD
  install `FUN_00435580` registers all three hidden. Picking a class
  (`FUN_00433bf0`, from 0x433f72) shows the label and sets status bit 0x20
  every time. For classes 0..4 it shows 0xD4 ticked (`FUN_005009a0`) and
  hides 0xD5. For Druid / Assassin (5, 6) it hides 0xD4 and shows 0xD5,
  the locked box. So a new character is LoD unless it's a classic class
  with the box cleared. d2d: `render_charcreate` / `handle_charcreate_click`.
- LADDER checkboxes exist in the table but aren't rendered here (the
  Battle.net char-create path).

## Sub-table for classes — `0x00708a00`

Kind 3 class records point `sub_table` into `0x00708aa0..0x00708be0`
(and `0x00708a00..0x00708a50` for the LoD-added Assassin/Druid). This
is a 16-byte-per-record class table; each row holds the 5 animation
slot pointers (nu1, nu2, fw, nu3, bw). Documented in
[[class-table]].

## OK / EXIT on the char-create screen — RE'd

The bottom-row buttons are NOT in the char-create table proper; they
sit **immediately before it**, as the last two records of the
char-select master table (which runs `0x70ac00..0x70ae40` and shares
its bottom-bar buttons with the char-create screen):

| Addr       | Kind | (x, y, w, h)       | flags | tbl_id | handle       | on_click     | Purpose      |
|------------|------|--------------------|-------|--------|--------------|--------------|--------------|
| **0x70ade0** | 6  | **(33, 572, 128, 35)** | 0x1b | 0x13ed | `0x00779744` (MediumSelButtonBlank) | `0x00430c30` | **EXIT** |
| **0x70ae10** | 6  | **(627, 572, 128, 35)** | 0x0d | 0x13ee | `0x00779744` | `0x004369f0` | **OK** |

Both use `MediumSelButtonBlank.dc6` chrome, TBL ids `0x13ed`/`0x13ee`.
Record y is the BOTTOM row (see [[frontend-menu-table]]), so they span
y=538..572 — our first placement used 572 as the top and clipped them.

The `flags` byte differs (0x1b on EXIT, 0x0d on OK) — likely render
hints (highlight/disabled state; the main-menu EXIT record at
`0x708fe0` also uses 0x1b, suggesting a "quit-family" marker).

The two records at `0x70b3b0` / `0x70b3e0` (x=281/421, y=337) that ARE
inside the char-create table proper are the **modal-popup** OK/CANCEL
that appears when the user commits or aborts an in-progress creation
("Are you sure you want to create <name> the <class>?"), separate from
the always-visible bottom-bar buttons above.

## Name input and OK gating

Init sets the name field's capacity to 0x10 at `004356b7` and registers
`FUN_00430590` as its input callback at `004356ce`. The callback accepts
ASCII letters. At `004305ab`..`004305e7` it also accepts hyphen (`-`) or
underscore (`_`), but only away from cursor position zero and only if the
existing text contains neither mark. Apostrophes, spaces, digits and
non-ASCII bytes are rejected.

`FUN_00430620` updates OK's enabled state. At `00430651`..`0043069b` it
requires 2..15 characters, fewer than two `-` / `_` marks, and no mark at
either end. This callback alone does not reject spaces, apostrophes or
digits; the input callback has already excluded them from normal entry.
The `tools/emu` oracle confirms both stages, including `X` being rejected
by OK, `A-B` being accepted, and apostrophes being rejected by input.
d2d implements the combined rule in `components/d2s/character_name.hpp`.
Unlike the TCP host check, character creation does not accept apostrophes.

## Preceding table (char-select, 0x70ac00..0x70ae40)

The char-select records are outside the scope of this doc but were
captured en route to finding the bottom buttons. Notable rows:

| Addr       | Kind | (x, y, w, h)       | tbl_id  | handle   | Purpose (guessed) |
|------------|------|--------------------|---------|----------|--------------------|
| 0x70ac00   | 6    | (233, 528, 168, 60) | 22732  | 0x779730 (TallButtonBlank) | Bottom-row "CONVERT..." button? |
| 0x70ac30   | 6    | (433, 528, 168, 60) | 5272   | 0x779730 | Bottom-row button |
| 0x70ac90/acc0/acf0 | 6 | (264, 297/340/383, 272, 35) | 10018/10017/10016 | 0x779738 (WideButton) | 3 stacked char-list slots |
| 0x70ad50   | 2    | (237, 400, 326, 200) | | 0x77976c | Char-select BG panel |

## Screen state machine — how records get onto the screen

The whole record pool sits at **`DAT_00708d10`**, one contiguous
48-byte-record array. A record's *global index* is `(addr - 0x708d10) / 48`
— so the char-create BG at `0x70ae40` is record `0xB1` (177 decimal), and
the Hardcore checkbox at `0x70b0b0` is record `0xBE` (190).

Two runtime primitives own the pool:

| Address       | Fn                    | Role |
|---------------|-----------------------|------|
| `FUN_0042f430(N)` | `register_record(N)` | Copies record N into the active screen's live list: calls `FUN_004f93c0(&DAT_00708d10 + N * 0x30)`, stores the returned handle at `DAT_00779350[DAT_00779944++]`. Caps at 64 records (`0x3f`). |
| `FUN_0042f480()`  | `teardown_screen()`  | Walks `DAT_00779350[0..DAT_00779944]`, calls `FUN_004f95c0(handle)` (destroy) on each, resets the count to 0. Called at the start of every screen-init. |

`FUN_004f93c0` is the record processor — a per-kind dispatch:

| Kind | Handler       | Purpose                       |
|------|---------------|-------------------------------|
| 1    | `FUN_005001d0` | Kind-1 marker (name-field enter handler etc.) |
| 2    | `FUN_004fd6c0` | Sprite / static background     |
| 3    | `FUN_00500850` | The animated image (class silhouette, fire): see "Kind 3" below |
| 4    | `FUN_004fc7a0` | Hitbox                         |
| 5    | `FUN_005084f0` | (unknown — sub-menu marker?)    |
| 6    | `FUN_00501290` | Button (chrome + label + click) |
| 7    | `FUN_005075e0` | The kind-7 list control: `list_control_new` (list-control-new.md) |
| 8    | `FUN_004fd9d0` | The D2Win timer control: see "Kind 8" below |
| 9    | `FUN_00506b70` | (unknown)                       |
| 10   | `FUN_00507e50` | The kind-10 control built from `.\Src\D2WinProgressBar.cpp` (`d2win_progressbar_new`, checked by tools/emu/d2win_progressbar_new.py --mutation-check); its handler `kind10_draw_red_rect` paints one rectangle at the record's x, y |
| 12   | `FUN_00507ca0` | The account list (`D2WinAccountList.cpp`): see "Kind 12" below |
| 13   | `FUN_004fd770` | The image widget (`.\Src\D2WinImage.cpp`): `image_widget_new` (image-widget-new.md) |

So there is no "drawer that iterates the master table". Each kind's
handler registers itself with the game's global draw/tick lists at
create-time, and per-frame drawing runs off those subsystem lists —
not off `DAT_00779350` directly.

## Kind 3: the animated image (`FUN_00500850`)

`FUN_004f93c0` passes a kind-3 record to `FUN_00500850`
(`.\D2WinAnimImage.cpp`; fastcall, ECX x = record +4, EDX y = +8, then
+0xc / +0x10 the size, the DC6 the cell at +0x1c holds (0 without a cell),
+0x14 the frame delay, +0x20
on-press, +0x24 the animation frames, +0x18 the draw mode, +0x28 notify).
It allocates a 0x60-byte control (line 0x1c), zeroes it and sets type 2,
state bits 0 and 2, the draw and push handlers (`0x5005b0`, `0x500790`),
the animation handler `0x5003a0` only when there are frames, the start
tick (`GetTickCount`), animate on, and the draw mode, **0 stored as 5**
(opaque; 3 is additive, as in world_view.hpp's list). Then
`FUN_004f9210` adds it to the control list.

All 15 kind-3 records: the campfire (`0x70ae70`, `0x70aea0`) gives delay 1
and draw mode 3, which d2d's frontend draws with `blit_additive`; the
class records and the two at `0x708e30` / `0x708e60` give 0, so 5.
Checked by `tools/emu/anim_image.py`.

## Kind 8: the D2Win timer (`FUN_004fd9d0`)

`.\Src\D2WinTimer.cpp`; fastcall with ECX the record's first argument and EDX
its callback. It debug-allocates a 0x48-byte control (tagged with the source
file, poisoned then zeroed), sets kind 8 at +0, ORs the flags word at +8 with
the two live table words `[0x6ce268]` and `[0x6ce270]`, stores the kind-8
handler `0x4fd860` (asserts kind 8, waits for both flag bits and calls the
callback once whole seconds pass beyond the record's own threshold), leaves
+0x3c at 0, puts the EDX callback at +0x34, the check `0x4fd970` at +0x30,
the ECX argument at +0x40 and the creation tick (`GetTickCount`, via
`[0x6cc260]`) at +0x44 — then `FUN_004f9210` appends it to the control list
and EAX hands back the record. Checked by
`tools/emu/d2win_timer_new.py --mutation-check`.
## Kind 12: the account-list control (`FUN_00507ca0`)

`FUN_004f93c0` passes a kind-12 record to `FUN_00507ca0`
(`.\Src\D2WinAccountList.cpp`; stdcall, ECX x = record +4, EDX y = +8, then
+0xc / +0x10 the size, +0x2c a sub-table id, +0x28 a pointer to a two-dword
pair or 0). It allocates a 0x58-byte control (line 0x24) through the debug
allocator `FUN_0040b380`, zeroes it and sets type 12, the two state masks ORed
(`DAT_006ce268 | DAT_006ce270`), x, y, the size, the sub-table id at +0x4c, the
draw handler `0x507b30`, the grid-select handler `0x507a10` (named
`slot_store_at_index` in names.tsv), and at +0x50 / +0x54 either the pair's two
dwords or `{1, 0}` when the pointer is 0. Then `FUN_004f9210` adds it to the
control list — the same tail as the other D2Win constructors, and it pairs with
`account_list_destroy` (`FUN_00507af0`, type 0xc). No kind-12 record sits in the
image's static record pool, so `tools/emu/account_list_create.py` builds each
case's inputs itself.

## Char-create init — which records this screen actually shows

`FUN_00435580` (called by `FUN_00435e10`, the screen dispatch) is the
init. It first calls `FUN_0042f480` (tear down previous screen), then
zeros the character-status flags word:

```c
*(undefined2 *)(DAT_007795d4 + 0x1ef) = 0;
```

...then makes many `register_record(N)` calls (captured from raw x86
asm; the decompiler hid the fastcall ECX args). The exact indices for
LoD 1.14d:

```
0xB1 charcreate_bg (0x70ae40)
0xC5 wide hitbox (0x70b200)
0xC7 wide hitbox (0x70b260)
0xAF EXIT button (0x70ade0) ← from the preceding table
0xC8 name-field textbox (0x70b290)
0xCC name-field enter marker (0x70b350)
0xD3 ladder hitbox (0x70b4a0)   ┐
0xD4 EXPANSION checkbox y=540  ├ inside `if (DAT_007795ec == 1)` branch
0xD5 (past table, 0x70b500)    ┘   — only registered in mode 1 (the server list), not by the expansion
0xBE HARDCORE checkbox y=560   ← THE primary HC render
0xBD HARDCORE hitbox           ← its label click zone
0xC3 (hitbox 0x70b1a0)
0xCA (hitbox 0x70b2f0)
0xCB HARDCORE checkbox y=540   ← alt / modal-dialog variant (also drawn)
0xC1 (hitbox 0x70b140)
0xBF (hitbox 0x70b0e0)
0xB0 OK button (0x70ae10)      ← from the preceding table
```

Alt-checkbox mystery resolved: **BOTH** HC records (0xBE at y=560 and
0xCB at y=540) are registered on the LoD char-create path. The y=560
record is the canonical rendered position (matches D2's reference
screen). The y=540 one is likely for the "confirm creation" modal
overlay that opens on OK-click — the char-create table's records at
0x70b380..0x70b410 look like modal-panel content, and 0xCB sits in
that same cluster.

Runtime flags used by init:

| Global         | Meaning                                        |
|----------------|------------------------------------------------|
| `DAT_007795d4` | Pointer to "character being created" struct    |
| `+0x1ef` byte  | D2S Character Status: bit 2=HC, 5=Expansion, 6=Ladder |
| `DAT_007795ec` | The menu's mode, 0 to 3 (`FUN_004359d0`), not the expansion: 1 lists characters from a server, the others the save folder ([[char-select]] "Building the list") |
| `DAT_00779da4` | Non-zero = some LoD sub-mode toggle (guards the alt-load path) |
| `FUN_00408f20()` | Returns non-zero when expansion mode is active |

## How this table was captured

Three new Ghidra headless scripts under `tools/ghidra/scripts/`:

- **`DumpBytes.java`** — dumps a virtual-address range as one line per
  record (hex bytes + 32-bit LE dwords side-by-side). Ideal for 48-byte
  struct-array tables like this one:
  ```
  analyzeHeadless project D2Decomp -noanalysis -process game.exe \
    -postScript DumpBytes.java 0x70ae40 0x70b500 0x30 out.txt
  ```
- **`FindPattern.java`** — scans every loaded memory block for a byte
  pattern with `??` wildcards. Used to sweep for records with a specific
  `(y, w)` shape (e.g. `06 00 00 00 ?? ?? ?? ?? 3c 02 00 00` = kind=6
  button at y=572).
- **`XrefsTo.java`** — lists every reference to a target address, with
  the containing function. Used to walk from `FUN_004326f0` (asset
  loader) → `FUN_00435580` (screen init) → `FUN_00435e10` (dispatch).
- **`Disasm.java`** — raw x86 disassembly for a range. Needed to read
  the fastcall `ECX` args to `FUN_0042f430` which the decompiler drops.

The three checkbox handlers (`0x430730`, `0x430750`, `0x430770`) were
disassembled by hand from the raw byte dump because Ghidra hadn't
identified them as function entries — they're small stubs in a code
gap between `FUN_004306c0` and `FUN_004307a0`.

## The class under the mouse (`FUN_004307a0`)

`FUN_004307a0(ECX on, EDX class, name id, description id)` (RET 8) runs
only while no class is picked (`DAT_0070cb80 == -1`). On: it sets the text
of two kind-4 boxes `FUN_00435580` registers, record 0xc5 (`0x7795d8`:
0, bottom 180, 800 x 100) to the class name and 0xc6 (`0x7795dc`: 250,
bottom 210, 300 x 100) to its description, both centred (+0x2c = 2), and
remembers the class (`0x708d0c`). Off, for that class: both cleared. The
style pair at +0x28 points to `0x7089b4` (2, 0) and `0x7089c4` (1, 0):
`FUN_004fc7a0` keeps it at the box's +0x94 / +0x98, and the draw
(`FUN_004fbf30`) sets font +0x94 (0x4fbfdb: Font30, Font16) and never
reads +0x98. Both texts are added in colour 0, white (0x4307c1 /
0x4307e7 push 0, 0, 0 before `FUN_004fc9b0`; line +0x14 is the colour
`FUN_00502320` draws with).

| Class | Name | Description |
|---|---|---|
| Amazon | 0xfab | 0x1408 |
| Sorceress | 0xfaa | 0x140b |
| Necromancer | 0xfa9 | 0x1409 |
| Paladin | 0xfa8 | 0x140c |
| Barbarian | 0xfa7 | 0x140a |
| Druid | 0x2771 | 0x57f6 (`FUN_004308e0`, expansion only) |
| Assassin | 0x2772 | 0x57f7 (`FUN_004308a0`, expansion only) |

The click handler `FUN_00433bf0` calls it too before it records the pick.
The picked class keeps both texts even when the pointer leaves it.
d2d draws the picked class, otherwise the hovered class, in
`render_charcreate` (frontend.cpp). The Character Name prompt uses
record 0xc9's left edge at x=321, beside the edit box at x=319.
