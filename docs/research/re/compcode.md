# Composite component table — game.exe 1.14d

What a .d2s appearance byte means. The save header stores 16 bytes at
0x88 (one per composite layer: HD TR LG RA LA RH LH SH S1..S8) and 16
tint bytes at 0x98. Char-select builds each character's portrait from
them (`FUN_005066c0(class, mode, appearance, tints)`), and each byte is
an index into a table built once at startup.

## Builder: `FUN_00506000` → table at `0x87d838`

12-byte entries `{code, wclass, type}` (+ 2-handed wclass in a parallel
array at `0x87e430`), count forced to 0xff at the end.

1. Entries 1..3 are hard-coded `"lit"`, `"med"`, `"hvy"` (body-part
   armour tiers). Entry 0 = none.
2. Walk every item record (0x1a8 bytes; weapons, then armor, then misc).
   Code = `+0x90` alternategfx, else `+0x80` code. Skip it if the code
   already appears **below the cursor**.
3. Keep only items whose type (`+0x11e`) is-a Weapon (ItemTypes 45),
   Armor/tors (3), Any Shield (51) or Helm (37), and not Circlet (75).
   Is-a = `FUN_00504a20`, walking Equiv1/Equiv2.
4. Slot search starts at the cursor (initially 4) and skips a slot if
   its **reserved type** and the item are both weapons (45), or both any
   armour (50), or the slot is taken. Reserved types are the first dword
   of each 12-byte record of a static list at `0x72e1e8` (283 entries,
   embedded in components/compcode). Past 0xfe → cursor slot.
5. The cursor advances only when an item lands on it.

Weapon classes come from the record's `+0xc0` / `+0xc4` wclass codes
mapped through `{code, n}` pairs at `0x72ef68` (bow 1hs 1ht stf 2hs 2ht
xbw 1js 1jt 1ss 1st ht1 ht2 → 1..13).

The step-4 quirk is visible in the result: claws (`clw` 43, `skr` 44,
`ktr` 45, `axf` 46) land ahead of the battle bows/crossbows (47..50)
that precede them in weapons.txt.

## Verification

Equipped items in 19 real 1.14d saves (items list, location 1 = body,
slot 1 head / 4 right hand / 5 left hand) paired with their appearance
bytes: every pair matches (`tests/test_compcode.cpp`), e.g. 4 hax,
11 bwn, 43 clw, 51 ob1, 53 ob4, 57 cap, 61 ghm, 79 buc, 82 tow, 83 bhm,
89/90/91 ba1/ba3/ba5, 93/94 pa3/pa5. Circlets are 0xff (not drawn).

Two things tripped the first model: weapons.txt spells the column
`alternateGfx` (armor.txt `alternategfx`), and the "Expansion" separator
rows are not items.

## Weapon class: `FUN_00504af0`

Picks the composite's weapon class from the RH / LH / SH bytes. Ids
index D2Comp's token list (`"" hth 1ht 2ht 1hs 2hs bow xbw stf 1js 1jt
1ss 1st ht1 ht2`, after the layer names at 0x72e0f0); an item's wclass
token maps to the same id through `{code, n}` pairs at 0x72ef68 and
0x72ef30[n] (unmatched → 1, hth).

- Both hands used → both sides take their two-handed class; a lone RH
  weapon (LH and SH empty) also takes its two-handed class (lone giant
  sword → 2hs).
- Claw classes (13/14) only count for the Assassin; an armour-typed
  item in a hand counts as nothing.
- Pairs: 1hs+1hs → 1ss, 1hs+1ht → 1js, 1ht+1hs → 1st, 1ht+1ht → 1jt,
  2hs with 1ht / 1hs / 2hs → 1ss, bow+bow / xbw+xbw kept, staff wins,
  two claws → ht1 (not ht2). Anything else → 0, and the caller
  (`FUN_00504040`) falls back to class 7, mode TN, hth.
- Composite name tables sit together in game.exe: classes (count 25 at
  0x72e04c: AM SO NE PA BA DZ AI RO RH RH O1..), modes (count 20: DT NU
  WL RN GH TN TW A1 ..), layers (HD TR LG RA LA RH LH SH S1..S8), armour
  tiers (lit med hvy), weapon classes (count 15).

## The COF name: `FUN_0064f5b0`, `FUN_0064f380`, `FUN_0064fa00`

`.\COMPOSIT\Composit.cpp`. Verified by `tools/emu/composit_cof.py` (callees
hooked and logged, 2372 cases; `--mutation-check` breaks the model 9 ways and
each is caught).

**`FUN_0064f5b0(unit, class, mode, type, inv, out, &wclass, full, special)`**
(stdcall, `ret 0x24`) writes the COF name into `out`. `type` 0 player, 1
monster, 2 object, anything else: returns, nothing written or called. Three
tokens, type / mode / weapon class, each a dword whose first three bytes are
used, **each 0x20 byte turned into NUL** (so `"a b "` prints as `a`; the
fourth byte is ignored). Output `"%s%s%s"` (type, mode, wclass) or, when
`full`, `<dir>\<type>\COF\<type><mode><wclass>.COF` with dir
`DATA\GLOBAL\CHARS`, `MONSTERS` or `OBJECTS`.
- Player: type token = the line at `FUN_0065b480(class, 0)`, mode token =
  `FUN_0065b480(mode, 1)` (+0x20 of each record; names are Redivivus leads).
  With `special` set: mode 0 or 0x11 → `hth `, else `FUN_0064f060(unit, 0,
  class, mode, inv, &index)`; the result is stored to `*wclass`. **With
  `special` 0 the caller's `*wclass` is used as it stands.** Then the
  override table (`0x745900`, count `0x745910`, entries `{token, mode}`;
  game.exe ships `"gh  "` for modes 0x12 and 0x13, so those two names end in
  `gh`): a matching mode replaces the mode token, the last match wins. Last,
  mode 0xb keeps `*wclass` only if it is `1hs 1ht 1js 1jt 1ss 1st`, else
  `hth ` is stored.
- Monster: class outside `0..nTxtMonStats` (signed) returns untouched. Type
  token = MonStats +0x10 (`Code`) of row `class` directly; mode token =
  `FUN_0065b500(mode, 1)`. Modes 0 and 0xc call `FUN_004638a0(class, 0x10)`
  (MonStats2 flag bit 16, Redivivus "compositeDeath"); clear → `hth `, set →
  the resolver `FUN_0064f060(unit, 1, ...)`; other modes resolve. Its
  own override table (`0x745914`, count `0x74591c`; shipped: `"gh  "` for
  mode 0xd). No mode-0xb rule.
- Object: `FUN_0065b570(class, 0)` / `(mode, 1)`, resolves on each call with
  unit type 2; no overrides, no 0xb rule.
- The resolver's index cell is the caller's own argument slot (arg 6, the
  `&wclass` slot, for players; arg 4, the `inv` slot, for monsters and
  objects), harmless as both are read first.

**`FUN_0064f380(unit, inv, &index, mode, flag)`** returns the weapon-class
token (index through `&index`). Null unit → `hth ` (`0x20687468`) with
nothing called. Mode -1 → `FUN_00621190(unit)`. If unit +0xc8 bit 3 (a
transform state) is set, `FUN_00645270` may replace unit type, class and mode
(`Composit.cpp` line 0x236). **`flag` is not "ignore the transform" as
Redivivus names it: flag 0 restores the original mode (type and class stay
transformed), non-zero keeps the transformed mode.** Then
`FUN_0064f060(unit, type, class, mode, inv, &index)`.

**`FUN_0064fa00(unit, out, &wclass, full, special, inv, mode)`** (`ret 0x1c`):
null unit is fatal (assert line 0x106). Always runs `FUN_00621190` and then
`FUN_00645270` (line 0x10c, no flag test of its own), uses `mode` unless it
is -1 (then the transformed mode), and tail-calls `FUN_0064f5b0(unit, class,
mode, type, inv, out, &wclass, full, special)` with the transformed type and
class.

d2d: players try `<class><mode><weapon class>.cof` and fall back to hth
(`player_cof`). Monsters use `cof_weapon_class` (`npc_cof`): hth for death (DT,
DD) unless MonStats2 `compositeDeath` is set, else BaseW. Before it d2d named
BaseW for death too, so goatmen (GM 2hs), fetishes (FE 1hs) and bone fetishes
(FK 1hs) asked for a COF that doesn't exist, and skeleton archers (SK bow) and
Act 5 barbarians (0A) played their weapon's death. Not done: d2d still names a
monster's knockback COF `<code>KB<BaseW>`, which no MonStats row has, so
`Fight::knock_back` never starts; game.exe names mode 13 `gh`.

Not covered: the callees run as hooks (the resolver `FUN_0064f060`, the state
transform, the token-line getters and the table contents behind them), so what
tokens the real tables hold is not checked; the fatal exit is intercepted;
a null token-line record (index past the table) would fault in game.exe and
is not run.

### The resolver: `FUN_0064f060` (batch 20)

`FUN_0064f060(unit, type, class, mode, inventory, &index)` (0x318 bytes,
`0064f060`..`0064f378`, `ret 0x18`) answers a weapon-class token dword and
stores the weapon-class ID in the index cell through `&index`. The stock
thirteen-entry token table maps `"1hs "` to 2
(`tools/emu/weapon_class_from_token.py`). Verified by
`tools/emu/weapon_class_resolve.py` (2026-12-18): its twelve callees are
hooked and logged, and the rig owns the unit, the inventory, two item blocks,
a MonStats2 row, the MonStats rows behind a fake table at `0x744304` and the
index cell, which starts at a sentinel. Its `FUN_0064f020` hook answers
fixed pointers (0x1107 for `"1hs "`), so the oracle checks that the resolver
propagates the hook result, not the stock token mapping.

- **Type 0, the player.** The component scan reads the inventory's slots 4 and
  5 through `FUN_0063bde0` and keeps an item that passes `FUN_0062a4e0`; a
  usable slot-4 item that is not item type 4 answers 0 and leaves the index
  cell alone, and `FUN_00628660` gives the component byte of the item kept.
  The MonStats row is `class * 0xc4 + [[0x744304]+0xbc4]` while the class sits
  inside `[[0x744304]+0xbc8]`, and its `+0x4c` answers when the mode is 0 or
  0x11, no item is kept, or the component is outside 5 and 6. The class-4 and
  class-6 blocks run after that gate: both classes refetch slots 4 and 5 with
  `FUN_0063bde0` and keep each item through `FUN_0062a4e0`. Class 4 requires
  both items to pass `FUN_00629bb0(item, 0x2d)`, maps the item returned by
  `FUN_0063bef0(inventory)` when nonzero (otherwise slot 4, after calling
  `FUN_0063d1d0(inventory, slot4)`) with `FUN_00629fe0`, stores that first
  mapping in the inventory argument slot `[EBP+0x18]`, and maps the other item
  of that pair (slot 5 when the first was slot 4, else slot 4); it answers
  `1js ` for mappings (2, 3), `1jt ` for (3, 3), `1st ` for (3, 2) and
  `1ss ` otherwise. Class 6 requires the same two `FUN_00629bb0(item, 0x2d)`
  passes and answers `ht2 `. If either check fails (or the class is other than
  4 or 6), the fallback at 0x64f312 calls `FUN_0063d340([EBP+8], [EBP+0x18])` —
  the inventory pointer, because the class-4 path reaches the fallback only
  before it stores a mapping, while a successful pair stores the mapping and
  returns its token — and answers the token from `FUN_00628530` when it
  returns 2, else from `FUN_00628500`, each through `FUN_0064f020`. A class
  that put the row at 0 still reads its `+0x4c`, so it faults in game.exe.
- **Type 1, the monster.** `FUN_00451fe0(class)` is a MonStats2 row (plain
  `RET`, ECX the class); a null row answers `hth `. Modes 0 and 0xc test
  row `+0x6` against the byte at `0x6ce268` (shipped as 1) and take `hth ` when
  the bit is clear; otherwise row `+0x10` answers.
- **Type 2** answers `hth `; any other type writes 0 into the index cell and
  answers 0.
- The token lookup `FUN_0064f020` is `weapon_class_from_token` (names.tsv),
  one stack word over the thirteen-entry table at `0x6eb748`.

Re-check: `python3 tools/ghidra/fn.py 0064f060`; disassemble
`0064f060`..`0064f378`.

d2d: type 0 is `rules::unit_weapon_class` (`tests/test_unit_weapon_class.cpp`), which times the hero's
modes (`Fight::player_anim` → `GameData::composite_timing`). The look bytes' class (`FUN_00504af0`,
`compcode::weapon_class`) differs where it reads items this doesn't: a broken or flagged weapon (here
hth), two claws (ht1 there, ht2 here), a Barbarian's pair (by hand there, by the wielded weapon here).
The hero is drawn by this class too (below).

**Which class draws the unit** (traced 2026-12-25). `FUN_00504af0` has two callers, `FUN_00504f80` (a
list row's preview built by `FUN_00447fd0`) and `FUN_005066c0` (char-select and lobby previews; its other
callers are the screens in `char-select.md`, not individually traced): both store its answer in the preview composite's +0x24, which
`FUN_00504040` only validates. The in-game unit's COF name is `FUN_0046e740` -> `FUN_0064fa00(unit, name, &wclass,
full 1, special 1, inv, mode)` -> `FUN_0064f5b0`, whose player branch asks `FUN_0064f060` about the unit (the
rows above), so the in-game COF name is not taken from the look bytes (`FUN_0046e740`'s own callers are not walked up to the draw loop). The layers' own DCC names use the COF's per-layer
weapon class, as d2d's `load_composite` does. With `special` set, mode 0 / 0x11 answer `hth` without the resolver and
mode 0xb keeps the answer only for `1hs 1ht 1js 1jt 1ss 1st`, else `hth`.

d2d: `rules::draw_weapon_class` (`rules::unit_weapon_class` through `rules::player_cof_class`,
`tests/test_player_cof_class.cpp`; `tools/emu/player_cof_class.py` runs `FUN_0064f5b0` over the 14 tokens x 20
modes against it). `Scene::composite` takes the class (its cache keyed by it): the hero's draw (`session/draw.cpp`,
`view_seq`) passes it off the worn items, and a corpse, in mode 0's look, `hth`. Another player
(`net.cpp`, `View::others`) still draws by the look bytes' class, which game.exe does not: `FUN_0046e740`
takes the unit being drawn (EAX) and hands `FUN_0064fa00` that unit's own inventory (`+0x60`), whoever
it is; the one exception is a disguised unit (`+0xc8` bit 3) with state 0x25, which takes the inventory
of `FUN_004639d0`'s unit. It is called from the unit draws (`FUN_0046e8d0`, `FUN_0046e980`,
`FUN_0046ea50`, `FUN_0046fa80`, `FUN_00470610`). So another player's class is the same
`FUN_0064f060` answer over the items the client holds for them. Not ported: d2d's `View::OtherPlayer`
carries no items or class. Which items the server sends a client for another player was not traced.

## Disguise: `FUN_00645270`, `FUN_00645190`

The state transform above. **`FUN_00645270(unit, &type, &class, &mode, 2
unread)`** (stdcall, `ret 0x18`) changes nothing for a null unit or one
without `+0xc8` bit 3. It walks the disguise list (data tables `+0x17c`, a
short count at `+0x180`) in order and asks `FUN_00639df0(unit, state)` for
each. The first held state that is a row (id < `+0xc4`) with States.txt
gfxtype (`+0x2d`) 1 or 2 decides; a held state of another gfxtype doesn't
stop the walk:

- gfxtype 1: type 1 (a monster), class = gfxclass (`+0x2e`, signed); a
  player's mode becomes `FUN_00645190(mode, gfxclass)`.
- gfxtype 2: type 0 (a player), class = gfxclass; a monster's mode becomes
  `0x6eb308[mode]`, except gfxclass 6 (the Assassin) in A1 (4), which is
  KK (12).

Either keeps a unit that is already that type in its own mode.

**The list.** `FUN_00618100` (States.txt's load) builds it with
`FUN_00611dc0(0x96bdac, 0x96bdb0, 0x10)`: every row whose flags at `+0x10`
have bit 16. The column descriptor at `0x6183d5` names that bit `disguise`.
In 1.14d's States.txt: dopplezon, valkyrie (gfxtype 2, class 0),
shadowwarrior (2, 6), wolf (1, MonStats 430 `40`), bear (1, 431 `TG`),
monsterset (1, 135) and delerium (1, 212). **The flag.** `FUN_00625a70` (a
state on or off) sets `+0xc8` bit 3 when a state with row byte `+0x12` bit 0
(that same bit 16) goes on. It clears the bit when one goes off and
`FUN_0063a7b0(unit, 0x10)` finds no other, so the bit means "holds a
disguise state".

**`FUN_00645190(player_mode, class)`** (stdcall, 2 args; the mode returns in
EAX at `0x645240`, which Ghidra's `void` misses) starts at `0x6eb348[mode]`,
the PlrMode's MonMode twin:

| PlrMode | DT NU WL RN GH TN TW A1 A2 BL SC TH KK S1 S2 S3 S4 DD SQ KB (20) |
|---|---|
| MonMode | 0 1 2 15 3 1 2 4 5 6 7 4 11 8 9 10 11 12 14 13 (1) |

It then tests the class's MonStats2 row (MonStats `+0x18` short, rows of
0x1a8 at `+0xa78`, count `+0xa80`; MonStats2 rows of 0x134 at `+0xa90`, count
`+0xa98`) for that mode's bit at `+0xf0`: byte `mode >> 3`, mask
`0x6ce268[mode & 7]`. MonStats2's mDT..mRN are bits 0..15 in MonMode
order (the loader's descriptors `0x657a09..0x657a55`: mKB 13, mSQ 14,
mRN 15). A miss, or a class without a row, steps along the jump table at
`0x645248` (index bytes `0x645260`): A2 and SC go to A1, BL to GH, S2..S4
to S1, RN to WL, and anything else to NU. NU returns unchecked. DT
(`mode - 1` below the unsigned range test at `0x645204`) goes to NU too.
The wolf and the bear have neither DT, DD, S2 nor SQ: a Werewolf's death
shows NU, its S2 shows S1.

`0x6eb308`, a MonMode's PlrMode twin: DT NU WL GH A1 A2 BL SC S1 S2 S3 S4 DD
KB xx RN → 0 1 2 4 7 8 9 10 13 14 15 16 17 19 18 3.

d2d: `rules::disguise_look` / `disguise_monster_mode` /
`disguise_player_mode` (components/rules/monsters/disguise.hpp), checked by
`tools/emu/disguise_look.py` (both bodies native, every instruction
reached). `GameData::disguise_of` asks it for a player's held states
(`GameData::disguise_rows`, `Npc::modes` now all 16 bits;
tests/game/test_disguise_body.cpp on the game's tables), and
`Scene::disguise_anim` draws the hero and the other players in a gfxtype
1 state as that monster. Not done: the disguised player's mode lengths and rates
still come from its class's AnimData (game.exe's come through the same
look), and a monster in a gfxtype 2 state (a Shadow) still draws as its own
MonStats graphic.

## The look from what's worn

The header's 16 bytes follow from the worn items (body locations 1 head,
3 torso, 4 right hand, 5 left hand), each through its armor / weapons /
misc.txt `component` column (0 HD, 1 TR, 5 RH, 6 LH, 7 SH, 10 S3 for a
necromancer's head, 16 none; the token table and the per-item writer are in
[inventory.md](inventory.md) "The look's token table"):
- a helm, weapon, shield or head: its index in this table, the first entry
  holding its alternategfx or its code (`FUN_0063d900`, so a Halberd, `hal`
  drawn as `pax`, is 34, `hal`'s entry, not 36: `compcode::look_index`,
  `tests/look_index.inc`); a one-hand weapon (component 5) in the left
  hand goes on LH when nothing is wielded; bows are component 6 (LH) wherever they're held;
  circlets aren't drawn (0xff). The save's look (`FUN_0063da70`) puts the
  hands by `FUN_0063c050` instead: its component-5 item on RH and its 6 on
  LH, a one-hand weapon by whether it's the wielded one, so a lone short
  sword held in the left hand is on RH (`GameData::look_of`,
  `tests/game/test_save_look.cpp`); and with the weapon class xbw
  (`FUN_0064f380`) `FUN_0063d930` puts RH's item on LH too, so a crossbow
  is on both (its bow branch asks for an Items row `lit `, which 1.14d
  lacks). `FUN_0063d930` passes mode -1, so `FUN_0064f380` takes the
  unit's own (`FUN_00621190`), and `FUN_0064f060` answers the class's
  `hth` in DT (0) and DD (0x11): a dying or dead player's save has the
  crossbow on RH alone. d2d asks `rules::unit_weapon_class` with the
  player's class and `Fight::pmode` (`World::save_header`: a joined
  player's save sent back, a local co-op ghost's, a save on exit), checked
  by `tools/emu/save_look.py`. `FUN_0063e510` walks the inventory's
  list and `FUN_0063da70` writes each item's code, runs `FUN_0063d930`
  (a hand item of component 5 or 6), then writes its tint; a
  `FUN_0063d900` miss (0) sets the code and the tint to 0xff on the
  item's own component layer (not its hand); a hit by an item
  `FUN_0063c050` names neither 5 nor 6 goes on its component too (a
  component-5 item in the left hand on RH; in 1.14d
  every weapon a second hand can hold is one-handed by its wclass, even a
  two-handed sword's `1hs`, so `FUN_0063c050` names both), and a miss on
  RH's item in
  `FUN_0063d930` does the same to LH. d2d does all of it in one pass in
  list order (`compcode::save_look`,
  `tests/test_compcode_save_look.cpp`); no 1.14d head or hand item
  misses with a layer (`tests/look_index.inc`: the quivers, component
  16), so only made-up data shows it;
- body armour: TR LG RA LA S1 S2 = 1 (lit) + its Torso, Legs, rArm, lArm,
  rSPad, lSPad tier (0..2);
- nothing worn: the sprite uses lit for TR LG RA LA S1 S2. The save
  writer initializes all appearance bytes to 0xff at `LAB_0056923a`
  before `FUN_0063e510` overlays equipped pieces. A bare body in a save
  therefore keeps 0xff on those layers. Older d2d saves can store lit
  explicitly and both forms render as lit.

Checked against all 20 real saves (test_d2s). d2d rebuilds the look each
tick (`GameData::look_of`), so equipping changes it.

The body-armour layers and their tiers, in `FUN_0063e510` (the save's look)
and `FUN_004db7b0`'s COF parameters: `FUN_0064f420(layer)` is 1 for TR, LG,
RA, LA, S1, S2 (layers 1, 2, 3, 4, 8, 9) only. `FUN_0063d690` copies the
armour's ItemsTxt bytes +0x116..+0x11b, which `FUN_006315d0`'s column list
names rArm, lArm, torso, legs, rspad, lspad, in that order (six zeros for no
item). `FUN_0064f500(layer, bytes)` takes TR torso, LG legs, RA rArm, LA
lArm, S1 rspad, S2 lspad; any other layer is fatal (`Composit.cpp` line
0x274, 0x265 for 16 and up). d2d's `compcode::look` uses the same layers
and columns (`kTier`). Verified by `tools/emu/composit_layers.py`, which
also reads both tables from compcode.hpp, and checks that
`each_layer`'s `kLayer` lists the same layers.

### The hands and shield as drawn

The sprite's cel request (`FUN_004db7b0`) takes the hands from
`FUN_0063c050`, as the save does: a lone one-hand weapon in the left hand is
on RH, the only layer with `1hs` art. `FUN_004dad80` then overrides a token:

- with the weapon class `xbw`, RH and LH both show the right hand's item: a
  crossbow's art is in two halves (`AMRHLXBTNXBW.dcc`, `AMLHLXBTNXBW.dcc`);
  LH, with no item of its own, isn't tinted (`FUN_004db570`);
- with `bow`, RH is `lit `;
- in state 0x65 (`holyshield`) with a usable shield in cell 4 or 5
  (`FUN_0063c8f0`), SH is `hsh `, Holy Shield's large shield, a token no
  Items row has.

A broken item (flags 0x100, 0x4000: `FUN_0062a4e0`) isn't drawn: its torso's
tiers read bare (`FUN_004daab0`), its hand or shield `lit `, for which there's
no art, and it isn't tinted (`FUN_004db570`).

d2d: `GameData::look_of` for the sprite, `rules::layer_token`
(`components/rules/items/layer_token.cpp`), checked by
`tools/emu/layer_token.py`, `tests/test_layer_token.cpp` and
`tests/game/test_sprite_look.cpp`. Gear with no weapon wielded (a preview's)
keeps each one-hand weapon on its own hand.

### Tints (+0x98)

Each drawn layer's tint = ((its armor / weapons.txt Transform x 32) + 1 +
colour) & 0xff, colour the Colors.txt row (0 whit .. 20 bwht); 0xff for
no colour or Transform 0, 3 or 4. The colour (FUN_0062c100):
- unique: UniqueItems chrtransform (by row without separators);
- set item: SetItems chrtransform;
- magic, rare: the first suffix with a transformcolor (item data
  +0x3e..0x42), else the first prefix (+0x38..0x3c), else the class
  automod (+0x36, AutoMagic). Affix ids index the raw MagicPrefix /
  MagicSuffix rows, separators included (the save's ids).
- anything else, crafted included: if it's socketed (flag 0x800) and can
  hold sockets, its first socketed item's gems.txt `transform` when that
  item is a gem (ItemTypes 20 and its children: not runes or jewels), else
  the automod. The saves' 25 worn runeword items (runes in, 0xff) agree;
  no worn item holds a gem.

Transform 8 wraps past the byte (uld white → 0x01, uth dark purple →
0x13), on purpose: `FUN_005066c0` (character select) stores each tint as
byte − 1 (0xff stays), and the reader, `FUN_005038d0`, takes that stored
byte: colour = the low 5 bits, Transform = the byte >> 5 (arithmetic),
and it sends Transform 0 to Transform 8's colormaps (bugs.md #12, not a
bug).

`FUN_005038d0` run for real (`tools/emu/tint_colormap.py`, 520 cases: every
stored byte, 8 wider values, every d2s byte through the minus one): it
returns `0x842710 + (Transform * 0x69 + colour) * 0x100`, Transform 0
as 8; none (0) for a colour above 20 and for Transforms 3, 4 and 9 up.
Its one caller, `FUN_00503ba0` (call at 0x503dad), skips a stored 0xff.
d2d's `compcode::tint_of` gave Transform 3 / 4 colormaps for the 42 d2s
bytes 0x61..0x75 and 0x81..0x95 where game.exe has none (the oracle found
it; fixed with `tints_with`: `tints()` never writes such a byte, a
hand-edited save could). The minus-one store in `FUN_005066c0` is read, not
run; its other tint-byte writers are not traced. All 20 real saves' tints match (test_d2s,
`compcode::tints`).

The automod id is 1-based into AutoMagic (FUN_00633ee0 looks every
affix up 1-based in one table: MagicSuffix, MagicPrefix, AutoMagic rows,
built at ItemTbls.cpp). The saves' class items show it: paladin shields
hold 26/27, Prismatic/Chromatic (all resists) 1-based but "Sharp" (attack
rating) 0-based; orbs 13 and 21 land on life and mana, a necromancer head
33 on poison. No worn item's colour comes from its automod in the saves.

Drawing (FUN_00600c20): the layer's pixels go through colormap
0x8adbb8 + (Transform x 105 + colour) x 256 before the palette: the files
`Data\Global\Items\Palette\<name>.dat`, 21 x 256 each, by Transform
1 grey, 2 grey2, 3 gold, 4 brown, 5 greybrown, 6 invgrey, 7 invgrey2,
8 invgreybrown. d2d remaps a layer's pixels once when it's decoded
(`PlayerAnim::layer`); the look carries the tints as bytes 16..31.

The same colour, with `inv` set, tints an item's picture in the inventory,
stash, store, belt and cursor: InvTrans (armor/weapons/misc) for the
colormap set, a unique's / set item's `invtransform` for its colour
(FUN_0062c100's last argument picks +0x142 / +0x39 / +0x41). Items on
the ground are drawn by the unit draw (`FUN_00471ec0`, unit type 4) with
the character's colours (Transform, chrtransform). d2d: `Scene::item_map`.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00503920` | a portrait's 64-step facing for its COF row by the table 0x6dca60; portraits all face row 0 | a figure's direction is composite_frames' argument (apps/d2d/render/world_view.cpp) |
| `FUN_00504d60` | an old save's look bytes put in today's table: over 3 on TR LG RA LA, or no helm on HD. The writer (FUN_00568f20) gives 1 + a tier, and armor.txt's tiers are 0..2 (table read) | takes only saves from 1.10 on (components/d2s/d2s.hpp kMinVersion), whose body layers are 1..3 and head a helm's |
