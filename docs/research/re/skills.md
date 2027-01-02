# Skills — research notes and plan (1.14d)

Status: the machinery is traced and phase 1 is built (skills.hpp,
skills/bar.hpp); the per-skill functions aren't traced yet. d2d already has the skill tree (spending points,
`docs/research/re/skill-tree.md`); no skill can be used yet. The combat these
skills plug into is in `combat.md`.

## Skills.txt (357 rows, 30 per class)

What a skill is, column by column (the ones that matter first):

- **Dispatch**: `srvstfunc` (on start, 1..65), `srvdofunc` (on the action
  frame, 1..152), `srvprgfunc1..3` (progressive charge finishers),
  `cltstfunc` / `cltdofunc` / `cltprgfunc*` (the client's visuals), plus
  `passive`, `aura`, `summon`, `progressive`. Across the classes: 26
  passives, 26 auras, 32 summons, 6 progressive skills.
- **Animation**: `anim` (SC cast 118, A1 attack 30, SQ sequence 19, S1..S4,
  TH, KK), `seqtrans` / `seqnum` for sequences; `UseAttackRate` = swing at
  the weapon's attack speed (IAS / WSM, `rules::attack_ticks`), else cast
  rate (FCR).
- **Cost**: `mana`, `lvlmana`, `manashift` (mana in 1/2^shift points),
  `minmana`, `startmana`, `usemanaondo`, `AttackNoMana` (fall back to a
  plain attack when out of mana).
- **Targeting**: `range` (h2h / rng / both / none), `itypea1..3` /
  `etypea1..2` (weapon types allowed / excluded), `TargetableOnly`,
  `SearchEnemyXY`, `SearchEnemyNear`, `TargetCorpse`, `LineOfSight`,
  `leftskill` (can go on the left button), `InTown`.
  The weapon-type gate is `FUN_00643f80` (from the usability chain
  `FUN_00647960`, status 2 when it fails): a skill with no itypea1 (+0x18)
  and no etypea1 (+0x24) passes. Else, with h4 / h5 the right / left
  hand items (`FUN_0063bde0(inv, 4 / 5)`; for Left Hand Throw / Swing
  (ids 4 / 5) the active hand's item is dropped, `FUN_0063bef0`), it
  passes when one hand fits set a (itypea1..3 / etypea1..2) and the other
  set b (itypeb / etypeb), either way round:
  `(D_a(h4, h5) && D_b(h5, h4)) || (D_b(h4, h5) && D_a(h5, h4))` (EAX the
  set, 0x644009 / 0x644013). `FUN_00643d90` D(item, other): no item:
  true when the set has no itype and no etype, or, whichever set is asked,
  set a's itype1 (+0x18) is weap 0x2d / mele 0x2e / 0x43, set b's itype1
  (+0x1e) is empty and the other hand isn't a weapon (`FUN_00629bb0(..,
  0x2d)`, 0x643dc2..0x643df9; so Double Swing, mele / mele, refuses bare
  hands); an item of an etype: false; no itype: true;
  an item of none of the itypes: false; of one: flagged 0x4000 / 0x100
  only for skill 0; one whose type shoots (Shoots, `FUN_0062e6f0`) and a
  skill not noammo (flags bit 16, byte +6 bit 0; the Skills.txt field
  table built at 0x616969): skill 0 with its stat 0x9d passes, else the
  other hand must be of that ammunition, skill 0 with its stat 0x9d
  passes, and a stack (`FUN_006295b0` above 0) needs its quantity (stat
  0x46) above 0; else true.
  So Holy Shield and Smite (itypea1 shld, no set b) need a shield in
  either hand: the other hand passes set b's empty test.
  d2d: `weapon_gate` / `hand_fits` (fight.hpp, through `skill_refused`;
  `test_weapon_gate` against game.exe's own answers, `tools/emu/weapon_gate.py`:
  3984 cases, Left Hand Throw / Swing's dropped hand too, bows and quivers
  full, empty, broken and with stat 0x9d); Throw keeps its own gate.
- **Damage**: `ToHit` + `LevToHit`, or `ToHitCalc`; `SrcDam` (128 = all of
  the weapon damage); physical `MinDam` / `MaxDam` with `MinLevDam1..5`,
  elemental `EType`, `EMin` / `EMax` with `EMinLev1..5` / `EMaxLev1..5`,
  `ELen` + `ELevLen1..3`, all shifted by `HitShift`; synergies in
  `DmgSymPerCalc` / `EDmgSymPerCalc` (e.g. Fire Bolt:
  `(skill('Fire Ball'.blvl)+skill('Meteor'.blvl))*par8`).
- **Formulas**: `calc1..4`, `passivecalc1..5`, `aurastatcalc1..6`,
  `auralencalc` are expressions over `lvl`, `blvl`, `par1..8`, `ln12` /
  `ln34` / `ln56` (linear in level: par_a + par_b × (lvl − 1)), `dm12` /
  `dm34` / `dm56` (diminishing returns), and `skill('Name'.blvl)`.
- **Passives / auras**: `passivestate`, `passiveitype`, `passivestat1..5` +
  `passivecalc1..5` (e.g. Claw Mastery: `passive_mastery_melee_th` = `ln12`,
  `_dmg` = `ln34`, `_crit` = `dm56`); `aurastate`, `aurastat1..6` +
  `aurastatcalc1..6`, `aurarangecalc`, `auralencalc`.
- **Missiles**: `srvmissile`, `srvmissilea..c` / `cltmissile*`: Missiles.txt
  rows (the same table as the quill rat's spikes, `Scene::MissileInfo`).

SkillDesc.txt holds the icon, tree position and tooltip lines, and is
already read for the tree.

## game.exe anchors

- Dispatch tables in `.data` (found by the Assassin functions' addresses,
  then `XrefsRange.java` for the code that indexes them):
  - **`srvstfunc` @ 0x732140** (index 0 empty), read by FUN_0056f640 and
    FUN_0056f7f0. `[1]` = 0x56ca40 (Attack), `[23]` = 0x5d32f0
    (Assassin charge-up start), `[32]` = 0x5d7ea0 (Bash).
  - **`srvdofunc` @ 0x7322b0**, read by FUN_0056d790, FUN_0056d810,
    FUN_0056f7f0 and FUN_005d5220. `[1]` = 0x56f070 (Attack), `[2]` =
    0x56f1f0 (weapon hit with skill damage: Bash, ...), `[22]` = 0x5c9b50
    (Poison Nova), `[34]` = 0x5d3490 (Tiger Strike, Cobra Strike, Royal
    Strike), `[35]` = 0x5d35d0 (Fists of Fire, Claws of Thunder, Blades of
    Ice).
  - a third table @ 0x7325b0, read by FUN_0056e740 (~50 entries). Not the
    progressive table: `srvprgfunc` values index `srvdofunc` (see below).
- Per-class server code, by source file (the `.\SKILLS\*.cpp` strings, all
  xrefs in `docs/research/re/game-strings.tsv`): SkillAss.cpp from
  0x5d3e80 (FUN_005d3e80, 5d6630, 5d76e0, 5d7b60, 5d7ce0), SkillMonst.cpp
  from 0x5cb940, SkillNec.cpp, SkillSor.cpp, SkilPal.cpp, SkillDruid.cpp,
  SkillAma.cpp, SkillBar.cpp, SkillItem.cpp. D2Common's skills (levels,
  damage, mana) are around `.\SKILLS\Skills.cpp` @ 0x6438b0..0x643ec2 and
  0x56bad0..0x56bee9.
- FUN_00612750 loads the keyword tables (`compcode`, `elemtypes`,
  `hitclass`, `monmode`, `plrmode`, `skillcalc`, `misscalc`, `skills`,
  `events`, ...) from data\\global\\excel.

## Traced (2026-09-25, second pass)

### Skill records
Skills.txt compiles to 0x23c-byte records at `[0x744304]+0xb98` (count
`+0xba0`). Offsets used below: +0x12e ResultFlags, +0x130 HitFlags, +0x134
HitClass, +0x138 calc1, +0x13c calc2, +0x140 calc3, +0x144 calc4 (calc
fields hold offsets into the calc bytecode), +0x148..0x164 par1..par8,
+0x186 minmana, +0x188 manashift, +0x18a mana, +0x18c lvlmana,
+0x198/0x19c/0x1a0 ToHit / LevToHit / ToHitCalc, +0x1a4 HitShift, +0x1a5
SrcDam (0 → 128), +0x1dc conversion element, +0x1e0 / +0x1e4 EMin / EMax,
+0x210 EDmgSymPerCalc, +0x214..0x224 ELen, ELevLen1..3, ELenSymPerCalc,
+0x98 passivestat1..5 (shorts), +0xa4 passivecalc1..5.

### Per-level values
- **Level brackets** (FUN_00644b70): `*Lev1` for each level 2..8, `Lev2`
  9..16, `Lev3` 17..22, `Lev4` 23..28, `Lev5` 29 up.
- **Elemental damage** (FUN_00644d50 min, FUN_00644e40 max):
  `(EMin + brackets) << HitShift`, plus the synergy calc as a percent of
  that (MulDiv, FUN_00483360), plus the elemental mastery (stats
  0x149..0x14c, FUN_00644c90) when asked. The min adds its synergy only
  when it's over one point (0x100) or the row has an EMinLev1 (0x644db3);
  the max always: Lightning's 1-x stays 1 (emu-checked: `skill_damage.py`).
- **Elemental length** (FUN_00644f20): `ELen + ELevLen1..3` over 2..8,
  9..16, 17 up, plus ELenSymPerCalc as a percent.
- **To-hit** (`skill_to_hit`, FUN_006449f0; stdcall, `RET 0xc`, unit / skill id / level): `ToHit +
  LevToHit × (lvl − 1)` from `+0x198` / `+0x19c` when the row's `+0x1a0` ToHitCalc is -1, otherwise
  the calc bytecode at `+0x1a0` run through `FUN_006c0bc0` over the row's `+0x40` / `+0x44` range.
  A bad id or a level of 0 or less answers 0, and so does a level outside that range. The section "The
  state 0x26 hit" below reads it per disguise state.
- **Mana cost** (FUN_0056bf.. / FUN_0056c160, 8.8 mana):
  `(mana + lvlmana × (lvl − 1)) << manashift`, at least `minmana × 256`;
  skills cast from item charges don't cost mana.

### The calc language
Calcs are bytecode run by a stack machine, **FUN_006c0bc0**(code, length,
operand callback, function table, function count, context):

| op | meaning |
|---|---|
| 1 n | call function n of the table (0..3 arguments) |
| 4 / 5 / 6 | operand from the callback (1 / 2 / 4-byte argument) |
| 7 / 8 / 9 | push a 1 / 2 / 4-byte constant |
| 0x0a..0x0f | `<` `>` `<=` `>=` `==` `!=` |
| 0x10..0x14 | `+` `−` `×` `÷` (÷0 → 0) power |
| 0x15 | negate |
| 0x16 | `c ? a : b` |
| anything else | end: the top of the stack is the result |

The function table (0x745774, 7 entries with arity): 0x6436e0 `min(a, b)`
and 0x6436f0 `max(a, b)` (decompiled 2026-09-29), 0x643700 `rand(a, b)`,
0x646c00 (a skill reference), 0x643740 (a missile field, FUN_0064b340),
0x643770 `stat(id, base / accr / mod)`, 0x646c60 (skill field, three
arguments).

Operands resolve through **FUN_00646460**(unit, code, skill, level). The
code order is **skillcalc.txt** (missiles use misscalc.txt):
`0 ln12, 1 dm12, 2 ln34, 3 dm34, 4 ln56, 5 dm56, 6 ln78, 7 dm78,
8..15 par1..par8, 16 lvl, 17 edmn, 18 edmx, 19 edln, 20 toht, 21 mana,
22 mps, 23 math, 24 madm, 25 macr, 26..34 m1en m1ex m1el m2en m2ex m2el
m3en m3ex m3el, 35..37 m1rn m2rn m3rn, 38 edns, 39 edxs, 40 ulvl, 41 blvl,
42 usmc, 43..48 missile physical, 49..53 enma exma edma enms exms, 54 len,
55..58 clc1..clc4, 59 rng, 60..65 ast1..ast6, 66..70 pst1..pst5, 71 pets,
72 skpt`.
- `ln` (FUN_004e6ca0): `a + b × (lvl − 1)` on the pair (par1, par2), etc.
- `dm` (FUN_00645b20): `a + (b − a) × ⌊110·lvl / (lvl + 6)⌋ / 100`, at most `b`.
- `edmn` / `edmx` are elemental damage in whole points (`edns` / `edxs` in
  256ths), `mps` = mana cost × 25 / 2, `ulvl` = character level, `blvl` =
  base skill level.
- `math` / `madm` / `macr` (FUN_00647e00, `skill_mastery_calc`): the skill's
  passive calc for its to-hit / damage / crit mastery stat (0x156..0x158 melee,
  0x159..0x15b throw). Its fourth argument picks the code pair (0/1/2), it scans
  the row's five +0x98 words for the melee or throw tag, and hands the +0xa4
  offset (`+idx*4`) to FUN_00646ca0 (`skill_calc_at`); a null row, an index past
  the count at [0x744304]+0xba0, level <= 0 or no matching tag yield 0. See
  `tools/emu/skill_mastery_calc.py`.
The keywords aren't in game.exe's strings: they come from skillcalc.txt /
misscalc.txt, which FUN_00612750 loads, so game.exe can compile the calc
text itself (see below). 1.14d also ships the compiled .bin.
d2d compiles the Skills.txt text to the same ops with the same
operand and function lists.

### The calc-text compiler (2026-09-29)

Entry, per-calc-string field on the Skills.txt loader (`FUN_00613f80`):

```
FUN_00611bd0(text in ECX, record in EDX; stack: offset, size, row, column)
  buf[1024]; len = FUN_006c1ae0(text, buf, 1024, LAB_00611930, LAB_006119e0, FUN_006119f0)
  if (len > 0) *((u32*)(record + offset)) = FUN_006118b0(&0x96bc70 buffer, &0x96bc74 size, &0x96bc78 capacity, buf, len)
  else                                           ... = 0xffffffff
```

`FUN_006118b0` copies the bytecode into a shared growing buffer (pointer `DAT_0096bc70`, size `0x96bc74`, capacity `0x96bc78`) and returns its offset; that's what a Skills.txt record's `calc1..4` field ends up holding. The mirror wrapper `FUN_00611c70` has the same shape and the same three callbacks (not a misscalc lookup); it fills the skill description buffer (`0x96bc7c` / `0x96bc80` / `0x96bc84`). Both run in `tools/emu/datatbls_finish.py` (datatbls.md "Fourteen more functions").

**Compiler**: `FUN_006c1ae0(text, out_buf, buf_size, name→fn_tag_cb, fn_tag→arity_cb, ident→operand_cb)`. It's a **shunting-yard** with an operator stack of 64 slots (`local_151[]` for token classes, `auStack_114[]` for values). The tokenizer is `FUN_006c11c0`; the byte emitter is `FUN_006c18a0` (bounds-check + write); the arity-at-pop lookup is `FUN_006c1820`.

Token class → emitted VM op (matches the VM table at line 100+):

| token | meaning | emits |
|---|---|---|
| 0 | operand (identifier / number) | 4 / 5 / 6 (via the operand callback, then push mark `0x02` on op stack) |
| 1 | close paren / end sub-expr | pop until matching `0x02` mark (or `0x01` call marker) |
| 3 | `+` | 0x10 |
| 4 | `-` | 0x11 (binary) or 0x15 (unary, when no operand precedes) |
| 5 | `*` | 0x12 |
| 6 | `/` | 0x13 |
| 7 | `?` (top-level ternary hook) | 0x16 |
| 8 | (paired with 7 at pop) | 0x17 |
| 9 | `^` (power) | 0x14 |
| 10..15 | `<= < > >= == !=` | 0x0c 0x0a 0x0b 0x0d 0x0e 0x0f |
| 16 | `?` (call-site ternary) | routes through `FUN_006c19c0` |
| 17 | `:` | routes through `FUN_006c1a50` |
| 18 | function-call opener | push `0x01` + fn tag onto op stack |

After the token loop, the compiler runs **the VM itself (`FUN_006c0bc0`) with no operand/function callbacks** over the emitted bytecode, then trims and re-terminates: this is **constant folding at compile time**. Purely-literal subexpressions collapse to a single `push const` op.

**Function-name → tag** (`LAB_00611930`, string equality, `FUN_00413590`):

| name | tag | runtime entry (0x745774[]) | arity | shape |
|---|---:|---|---:|---|
| `min` | 0 | 0x6436e0 | 2 | `min(a, b)` |
| `max` | 1 | 0x6436f0 | 2 | `max(a, b)` |
| `rand` | 2 | 0x643700 | 2 | `rand(a, b)` |
| `skill` | 3 | 0x646c00 | 2 | skill(id_via_'Name', field) |
| `miss` | 4 | 0x643740 | 2 | missile field (`FUN_0064b340`) |
| `stat` | 5 | 0x643770 | 2 | `stat(id, base/accr/mod)` |
| `sklvl` | 6 | 0x646c60 | 3 | `skill('Name', 'blvl', ctx)` (arity 3 via `LAB_006119e0`: `(tag==6) ? 3 : 2`) |

This **resolves the "which of 0x6436e0 / 0x6436f0 is min vs max" question**: table[0] is `min`, table[1] is `max`.

**Identifier → operand** (`FUN_006119f0` for skillcalc, `FUN_00661880` for misscalc): packs the first four chars of the identifier as a little-endian `uint32` (padded with `' '` if shorter) and looks it up in `FUN_006bd130(skillcalc[], key, 1)`. Identifiers longer than 4 chars are effectively truncated at 4 for lookup — which matches how skillcalc.txt keys `ln12`, `par1`, `edmn` etc. all fit in 4 bytes. `*param_2` returns 1 for "found in the special keyword tables" (`skills`, `events`, `states`, `hitclass`, `colors`), else 0 for "operand".

Operand-emit is via `FUN_006c1a50`: small values emit op 4 (1-byte operand id), larger ones 5 (2-byte) or 6 (4-byte). The operand id is the skillcalc.txt row number (matches d2d's compiler and the runtime table already documented in **The calc language** above). The constant-push form `FUN_006c19c0` emits ops 7 / 8 / 9 (1-, 2- and 4-byte constants) with a signed room check against the buffer limit; verified by `tools/emu/calc_push_constant.py`.

**Traced in full (2026-10-02)**, from FUN_006c11c0 / FUN_006c18a0 /
FUN_006119f0 and checked black-box: tools/emu can run the compiler itself
(set `DAT_0096c8b4` = 1 before `FUN_00619300` so the .txt link tables are
built, then call `FUN_006c1ae0(text, buf, 0x400, 0x611930, 0x6119e0,
0x6119f0)`). `components/rules/combat/skills.hpp` `compile_calc` is a port, and
its postfix matches game.exe's on all 1650 calc cells of Skills.txt and
SkillDesc.txt and 4000 random strings, except the two `miss()` tooltip
lines (missile names aren't passed in). What it does:

- **Tokens**: whitespace and `"` are skipped anywhere. Digits: a constant
  (32-bit wrap). A name (alnum run) followed, after spaces, by `(` and
  one of `min max rand skill miss stat sklvl` (any case) opens that
  function and eats the `(`. Any other name, a `'quoted name'` and a
  `.name` go through `FUN_006119f0`, keyed on the function whose `(` is
  on top of the operator stack: inside `skill(` / `sklvl(` a skill name
  (any case) gives its id, inside `stat(` an ItemStatCost name gives its
  id, else `base` 1, `mod` 2, anything else 0 (as an *operand* id);
  otherwise the first **four** characters, space padded, are looked up
  in skillcalc.txt (case matters). A plain or quoted name that's a
  table id is a constant, an operand is an operand, unknown is constant
  0. A `.name` is always a constant, and an unknown one ends the text.
  `=` or `!` without `=`, and any other character, end the text.
- **Bone Wall's `par34`** therefore reads `par3` (`04 0a 00`): calc2 is
  Param3 = 8 at every level (bugs.md #2).
- **Precedence** (`FUN_006c18a0`): pop while the in-stack precedence
  (0x6fc874, by op byte: comparisons 15, `+ -` 17, `* /` 19, `^` 20,
  unary minus 21, `?` 22) is at least the incoming op's own byte (0x0a..
  0x16). So comparisons are one left-associative level, `?` is only
  popped by a later operator: `lvl<4?1:2` is `lvl < (4 ? 1 : 2)`, and
  `a?b:c+d` is `(a?b:c)+d`. `:` does nothing; `,` pops down to the
  nearest `(`. `-` is unary unless an operand or a function's `(` came
  last; `,` `?` `(` `)` leave that flag alone, so `min(lvl,-1)` and
  `max(-1,2)` fail.
- **Power** (`^`, VM 0x14): 1 when the exponent is below 1, else repeated
  multiplies.
- **The end**: pops down to a function left open (its call is dropped).
  A `(` left open is written as its mark byte `02`, where the VM stops,
  so `1+(2` is 2, but it still counts as a value for the ops under it.
- **Failure** (0xffffffff, no calc): an op with too few values on the
  stack, `)` with no `(`, nothing at all, 64 pending ops or 1024 bytes.
- **Folding**: when no operand and no function token was seen, the VM
  runs once and its result replaces the code. d2d skips it (same value).

**An item's calc** (misc.txt `calc1..3` and `len`): `FUN_00631530` calls
the same compiler with other callbacks and appends to its own buffer
(0x96bcd0), storing -1 for no text or a failed compile.
- Functions (`LAB_00631430`, case-insensitive): `min` 0, `max` 1,
  `rand` 2, `stat` 3; any other name is not a function. Every one takes
  two arguments (`LAB_00631490`).
- Names (`FUN_006314a0`): inside `stat(` an ItemStatCost name (0x96c800)
  is its id, a constant; else `accr` 1, `mod` 2, anything else 0, as
  operands (so only the dotted `.accr` / `.mod` are the constants 1 / 2).
  Outside `stat(` every name is operand 0.
- The run (`FUN_00627c20`, the calc at its offset in the table's buffer
  +0x98, size +0x9c): the operand callback `LAB_00627b40` returns 0, so
  every operand is 0 (no `ulvl`, no `lvl`); the functions at 0x74463c
  (count 4 at 0x74465c) are `min`, `max`, `rand` (lo when hi isn't above
  it, else lo + `FUN_0045c3e0`(the unit's seed, hi - lo + 1)) and `stat`
  (the unit's stat by id: `.accr` `FUN_006253b0`, `.mod` `FUN_00625500`,
  else `FUN_00625480`; stat 0x13 `FUN_00622560`; 0 for an id out of range).
- d2d: `compile_calc` with `CalcNames::items` (an operand written as the
  constant 0), run by `eval_item_calc`. Its `stat` reads `CalcEnv::stat`
  whatever the second argument.

### Melee skills, start to finish
- **srvstfunc** (e.g. [32] Bash, FUN_005d7ea0):
  1. Roll to hit with the skill's to-hit bonus (FUN_0057ec10 →
     FUN_0057d9b0, combat.md).
  2. On a hit: record flags from ResultFlags / HitFlags / HitClass,
     enhanced damage % = **calc1**, conversion % = calc4 into the element at
     +0x1dc.
  3. Build the damage with SrcDam (FUN_0057dbf0 → FUN_0057b7d0).
  4. Physical += **calc2** × 256 (post-damage add).
  5. Apply the skill's self state.
- **srvdofunc** on the action frame: [1] Attack (FUN_0056f070): the plain
  attack record (a missile weapon fires instead). [2] (FUN_0056f1f0):
  apply the skill's states (target state for the calc at +0x60 ticks, self
  state), then resolve the record built at start. Charge-up skills use
  [34] / [35] (FUN_005d3490 / FUN_005d35d0) and their `srvprgfunc1..3`,
  which are **indices into the same srvdofunc table** (Fists of Fire:
  143, 38, 39). The table at 0x7325b0 is not the progressive table (likely
  aura / passive events).

### Which hand a skill swings (FUN_00535bc0, traced 2026-11-21)
`FUN_00535bc0(unit)` gives the weapon a skill's blow uses; the damage
(`FUN_0057b420`, `FUN_0057b660`, `FUN_0057b7d0`), the to-hit
(`FUN_0057d9b0`, `FUN_0057d3d0`), the ammo (`FUN_0056c3f0`, `FUN_0056c4e0`),
Attack (`FUN_0056f070`), Double Throw (`FUN_005d88b0`) and Whirlwind's gap
(`FUN_005d9320`) call it (game-calls.tsv). Its default is `FUN_0063c9b0`'s
wielded item. Only a two-handed class (`FUN_006235a0`: a Barbarian, an
Assassin, a Shadow) goes on, by the used skill's record byte `+0x168`, Skills.txt
`weapsel` (every 1.14d row's matches, read from the loaded tables in `tools/emu`,
`drlg.boot()`): Double Swing, Double Throw, Frenzy and the
Assassin's claw skills Fists of Fire, Dragon Claw, Claws of Thunder,
Blades of Ice 3; Whirlwind 2; Left Hand Throw, Left Hand Swing 1; Kick,
Smite, Dragon Talon, Dragon Tail, Dragon Flight 4; every other row 0):
- 0: the right-hand component's item (`d2d_inv_worn_by_component(inv, 5)`)
  when it's a weapon (ItemTypes 0x2d), else the left hand's (6).
- 1: the left hand's.
- 2: the right hand's, unless the left holds a weapon and the skill
  node's flags (`d2d_skill_get_flags`) have 0x2000: then the left's.
  Whirlwind's start (`FUN_005d8f50`) sets the flags to 1; its do
  (`FUN_005d9580`) flips 0x2000 after each strike and on a pass that finds
  no unit (0x5d978c), so the hands alternate strike by strike, and
  `FUN_005d9320` takes the next gap from the hand the flag picks.
- 3: by bit 8 of the unit's `+0x38` (with the sign fix-up of an `& 0x80000001`
  test): clear, the right hand's; set, the left hand's. Frenzy's and Double
  Swing's dos (`FUN_005d8e00`, `FUN_005d8470`) test the same bit to send the
  set-bit blow at another target (`FUN_0056bd10`).
- 4: no weapon (the kicks).
The pick must be a usable weapon (0x2d, `FUN_0062a4e0`), else the default.
The components are `FUN_0063c050`'s (body cells 0..10 in order): an item
whose class key (`FUN_00629fe0`) is 1hs, 1ht or ht1 is component 5 when it
is the wielded weapon (`FUN_0063bef0`) and 6 when it isn't, whichever hand
holds it; any other by its Items `+0x115` (weapons 5, bows 6, shields 7).
So weapsel 2 starts on the wielded weapon. A broken one-hander that isn't
the wielded weapon (FUN_0063d1d0 doesn't make an unusable one wielded) is
component 6, and under the flag the pick refuses it for the default.
d2d: `rules::worn_items`, `worn_by_component`, `two_melee`,
`weapsel2_pick` (hand_pick.hpp), Whirlwind's `Fight::move_event`;
`tools/emu/whirl_hands.py` runs both functions on the loaded tables
(tests/game/test_whirl_hands.cpp).
`+0x38` is the sequence position (structs.tsv, units.md `FUN_00621260`), so 3
alternates by row. The weapon's stats on the unit follow the hand:
`FUN_00623c80` (called by the rate set-up `FUN_00623f50` as a mode starts, and by
`FUN_0064b860`) turns the selected weapon's stat list on and the other's off
(`FUN_00627910`, cited-core.md), and the blow's damage (`FUN_0057b420`) reads the
unit's stats 21 / 22. d2d: `Fight::blow_fighter` takes the hand's fighter
(`Hero::hand_combat`, each weapon alone) by `Skill::weapsel`, the left on
Frenzy's and Double Swing's even events, where they also turn to another target
(`test_two_hands_blow`). Not kept: weapsel 2's turn to the left on the node's
flag 0x2000, set by what isn't traced.

### Kicks — Dragon Talon (srvstfunc 24 / srvdofunc 42)
- Start (FUN_005d5970): in reach, the kick count = **calc1**
  (`lvl/6+1`), one less kept, and the first kick's record built.
- Do (FUN_005d5a30), on the action frame: that record lands, then with kicks
  left the next is built and lands at once, and with more the swing starts
  over from frame 0 (FUN_0056e210, 100). So kicks 1 and 2 land together and
  calc1 kicks take calc1 - 1 swings (d2d: `Fight::talon_kicks`).
- Each kick (FUN_005d5880): to hit with toht + stat 325; the record's
  enhanced damage = `ln12`; the last kick adds flags 0x0c.
- Damage (FUN_005d54b0): the skill's own physical damage (FUN_00647bc0:
  (MinDam + brackets + DmgSymPerCalc %) << HitShift) × (1 + ED %), plus
  the kick base (FUN_00646280): stat 137 + the boots' armor.txt
  mindam/maxdam (the file's first pair; a shield's is its smite damage) ×
  (1 + ED % + boots StrBonus × str / 100 + DexBonus × dex / 100 + stat 25
  (at least −90) + stat 17), rolled between. The weapons' stats are taken
  off the unit meanwhile (FUN_00646280: the wielded one, then the other
  hand's item when it too is type 0x2d `weap`, usable and its stats on;
  d2d: `Fight::pf_kick`), and the record is marked built (flags | 3), so
  FUN_0057b7d0 skips the weapon damage and the crit / deadly doubling but
  still adds the rest of the gear's elemental damage and leech. For that
  part FUN_00535d10 (EDX 1) takes both weapons' stats off, but keeps the
  wielded one's on for a Barbarian or an Assassin (classes 4, 6) and a
  Shadow (`tools/emu/kick_lists.py`; d2d: `Fight::kick_fighter`).
- The last kick's knockback (FUN_005d5a30, 0x5d5aeb..0x5d5b8f): the
  chance is 100, or the calc `rules::knockback_calc` picks (calc4 a player
  or a hireling, calc3 a MonStats boss, calc2 monster data +0x16 & 8: a
  champion or a plain unique, not a superunique) at the skill's level (the
  target's level is read twice and cancels); above 0 it draws rand(100)
  on the kicker's seed (FUN_0045c390, +0x20) before the kick's own draws
  (FUN_005d5880) and knocks back below it. Kicks before the last decide
  nothing and draw nothing. `tools/emu/knockback_chance.py`.
- The generic `Kick` skill (FUN_00647bc0's flagged branch): players
  (str + dex − 20) / 4, monsters clvl × 3 / 4.

### Stun and Concentrate (the Bash family's states)
- Bash's start (FUN_005d7ea0) on a hit: the record's flags |= the skill's
  +0x12e / +0x130, hit class +0x134, ED = calc1; if EType (+0x1dc) is set
  and **calc4** > 0, the record's conversion type (+0x65) = EType and % (+0x68)
  = calc4; then FUN_0056e0c0 adds the skill's element: length
  (FUN_00644f20), damage (FUN_00644d50 / 00644e40) into FUN_0056c8e0, the
  record filler by element (1 fire +0x10, 2 lightning +0x1c, 3 magic
  +0x20, 4 cold +0x24 / length +0x30, 5 poison +0x28 / +0x2c, 6..8 life /
  mana / stamina leech, **9 stun +0x44 = damage + length**, 11 burn, 12
  freeze, 10 random of four). After the damage, physical += calc2 × 256;
  then the self state `aurastate` (+0x80), made with no length
  (FUN_006251f0 kind 4), its aurastats set by FUN_005c6cc0.
- Conversion (FUN_0057b7d0, last in the build): pct % of the physical
  (FUN_00483360) leaves it and joins the element (poison: an eighth, 50
  ticks at least; cold: 50 ticks at least).
- Stun (FUN_0057c6c0 → FUN_0057aae0): record +0x44 (or, when 0, gear stat 66
  × SrcDam / 128). Monsters flagged special (FUN_005a0180) shrug it off 90 %
  of the time (the attacker's seed); MonStats boss (+0x0c & 0x40: mask
  0x6ce280 of the bit table at 0x6ce268) or Velocity (+0x32, the loader's
  field at 0x651614) 0 makes them immune; the hirelings (FUN_0063ee90: ids
  0x10f RogueHireling, 0x152 Guard, 0x167 Iron Wolf, 0x230 / 0x231 the act 5
  ones) cap it at 13 frames; others at 250. State 21 (stunned) for that many
  frames, refreshed by a new stun. Special is FUN_005a0180's EDX 8: monster
  data +0x16 & 8, set by FUN_005a0320 on every unique, champion and
  superunique placed (FUN_005a09e0, FUN_005a48c0, FUN_005a4940), not on
  minions. d2d: `Fight::land`.
  Read again whole (cited, decompile only; stack `length`, the struck unit
  in EDI, the attacker as the first argument): the order is **length < 1
  returns; for a monster target: the special test and its 90 % draw first,
  then the boss test, then Velocity (+0x32) 0, then the hireling cap**. So a
  special monster that is also immune (a boss-column unique, say a
  superunique) still takes a step of the attacker's seed (`FUN_005a0180`
  true, seed +0x20 / +0x24 stepped, `% 100 < 90` returns) before the boss
  test returns. The length is capped at 250 for everything but a hireling
  (`FUN_0063ee90`), whose length over 12 becomes 13; a non-monster target
  has only the 250 cap and no immunity test. The end frame is the game's
  frame (+0xa8) plus the length; with state 0x15 already on, its stat list is
  moved to the new end (`FUN_00625310`: replaced, not kept at the longer),
  event 0xc is set for it (`FUN_005417d0`); with none, a list is made
  (`FUN_006251f0`, kind 2, owner the attacker), `FUN_0056e900` is its end
  callback and state 0x15 goes on. d2d (`strike.cpp:537`): reads the same,
  cited from the decompile, no oracle run, on the
  special 90 %, the boss and Velocity tests, the 250 cap and the
  replacement. DISAGREES in the order: d2d tests boss / Velocity first and
  draws only for a stunnable special, so an immune special costs game.exe a
  seed step and d2d none (and d2d's `rng(100)` is not shown to be the
  attacker's unit seed). Re-check: `python3 tools/ghidra/fn.py 0057aae0
  005a0180 0063e9f0 0063ee90`.
- Concentrate: aurastate `concentrate`, aurastat1 skill_armor_percent =
  ln34 (100 + 10 per level); calc4 = Berserk's level, % to magic.

### Other starts resolved by srvdofunc 2 (srvstfunc table 0x732140)
- **6 Power Strike** (FUN_005da940): hit check FUN_0057ec10 with **0** to-hit
  bonus (the column's ToHit / LevToHit don't reach it); on a hit ED =
  calc1, calc4 conversion when EType, the element (lightning, EMin..EMax
  + synergy) via FUN_0056e0c0; no ResultFlags, no calc2 add; SrcDam
  passed as is.
- **39 Berserk** (FUN_005d97f0): Bash's build (toht, ResultFlags, hit
  class, ED calc1, calc4 = 100 → all magic, the element) without calc2's
  add; then, hit or not, the self state `aurastate` for **calc2** ticks
  (10 when that's ≤ 0), refreshed if present: aurastat1 damageresist
  (par5 = 0), aurastat2 armor_override_percent −100 (defense 0).
- **35 Vengeance** (FUN_005cfe10): toht; the physical from FUN_0057b420
  (the weapon's, one additive %), ResultFlags, flags | 1; then its own base
  (FUN_005cfd20, not the physical): stats 21 / 22 (23 / 24 when FUN_0063d340
  says two-handed; bare-handed 21 at least 1, 22 at least 2) x 256, the low
  at least 0x100, the high above it, low + rand(high - low) on the unit's
  seed. Fire (+0x10) = MulDiv(base, calc1, 100), cold (+0x24) calc2,
  lightning (+0x1c) calc3, each % with its mastery (329 / 331 / 330) on top
  as MulDiv(pct, mastery, 100) when both are non-zero; cold length (+0x30)
  += ELen; an overlay cycling fire / cold / lightning (FUN_006444a0 /
  FUN_00644560); SrcDam 128. tools/emu/vengeance.py.
- **58 Fire Claws** (FUN_005c7e00): the shape-shifted Druid's
  (FUN_0056e680 builds the hit); waits for shapeshifting.

### Zeal, Sacrifice, Smite (srvdofunc table 0x7322b0)
- **Zeal**, start 37 (FUN_005daf40): the unit's skill data
  (FUN_00620250) gets the hit count = **calc1** (`min(par5 + lvl − 1,
  par6)`), the target (or one found by FUN_0056bd10, flags 0x20003).
  Do 13 (FUN_005dbc60, shared with Fend), each action frame: the stored
  target (or a new search), hit check with toht; on a hit ED = **calc2**,
  calc4 conversion, the element; SrcDam; FUN_0057dbf0; count − 1, and
  with hits left a new target from FUN_0056bd10 (handed the last one's id)
  and the next hit (FUN_0056e210). No ResultFlags.
  The next hit comes on this action frame, not the swing's end:
  FUN_0056e210 (ECX the unit, EDX = Param2, skill record +0x14c read by
  FUN_004efc20) hands it to FUN_00553b10, which drops the unit's pending
  mode events (FUN_00540e60 0 / 1) and starts the mode over from
  (game frames played) × (100 − Param2) / 100 animation frames, then
  queues its event 1..4 frames and its end (FUN_005417d0). Param2 is 100
  for Zeal and Fury (from frame 0: calc1 − 1 action frames, then one whole
  swing) and 60 for Fend. No target in reach: no FUN_0056e210, the swing
  plays out and the hits left are lost. d2d: `Fight::repeat_hit`,
  `test_zeal_chain`.
- **Sacrifice**, start 29 (FUN_005ce790): requires a weapon (`FUN_00620250`),
  a live target (`FUN_00553540`), and melee reach at swing start
  (`FUN_00622c40(caster, target, 0)`, 0x5ce7ec; out of reach returns 0 without
  storing a hit record). Hit check with toht (`FUN_0057ec10`); on a hit, the
  physical from `FUN_0057b420` with ED = **calc1**, calc4, the element,
  ResultFlags, flags | 1 (the physical is built: `FUN_0057b7d0` skips its
  weapon roll but still does crit, gear elements, leech), then stored on
  caster `+0xac` (`FUN_0057dbf0 -> FUN_0057ca80`). Do 64 (`FUN_005ce8e0`):
  looks up the pre-built hit record (`FUN_0057d690`, 0x5ce934; none returns 1
  with no self-damage or blow), caps the record's resisted physical (`+8`,
  256ths) at the target's life (stat 6, 256ths), multiplies by **calc2**
  (par3 = 8) / 100 via `FUN_00483360` (`MulDiv`), and applies that damage
  directly to the caster (`flags 0x1000`, `result_flags 0`, `reduce 0`:
  `FUN_0057c6c0` at 0x5ce9bc + `FUN_0057cee0` at 0x5ce9ca) **before** calling
  `FUN_0057d4f0` (0x5ce9d6) to resolve the target hit. Thus self-damage runs
  even if the target moved out of reach mid-swing (while `FUN_0057d4f0` then
  drops the record without hitting the target), life leech heals from
  post-Sacrifice life when the player survives, and lethal self-damage (life
  `< 0x100` -> mode 0 `DT`) causes `FUN_0057d4f0` (0x57d5a8) to abort an
  in-reach landed hit without damaging the target, leeching life, or dropping
  the record. Verified by `tools/emu/sacrifice_do.py` (15/15, 9 native
  functions, 5/5 mutations killed) and `tests/game/test_sacrifice_do.cpp`
  (`tests/sacrifice_do_cases.inc`). d2d: `Fight::start_swing` / `Fight::hit`.
- **Smite**, no start, do 150 (FUN_005ce9f0), players: the shield's damage
  (the item record's +0xfe / +0xff: armor.txt mindam / maxdam, << 8), plus
  Holy Shield's own damage (FUN_00647bc0 / 00647d00) while state 0x65
  (holyshield) is on, into FUN_0057b420 on the shield with ED = **calc1**,
  SrcDam 128. On that path (EDX 0) FUN_0057b420 adds the unit's stat 111
  << 8 to both ends, lifts a minimum under 1 to 0x100 and a maximum not
  above the minimum to minimum + 0x100 (0x57b4c3..0x57b4f4), before the
  percents; stun = **calc2** (`min(250, ln12)`, record +0x44), the
  element; hit check FUN_0057ec10 with no bonus, then flags | 1: **always
  hits** (a block still stops it: FUN_0057dbf0 needs flags & 0x8380 clear);
  record flags 2, so FUN_0057dbf0 **skips FUN_0057b7d0** (no crit, gear
  elements, leech, conversion); hit class 0x65. A monster's Smite:
  FUN_005a4f50 mode 5 (A2's damage, elements and to-hit), stun calc2,
  FUN_0057ec10's hit roll (not sure to hit); on a hit (result & 1) the
  skill's ResultFlags (+0x12e, Smite's 8: knockback) into the result and
  HitFlags (+0x130, none) into the flags; hit class 0x65; FUN_0057dbf0
  (EDX 0x80), FUN_0057d4f0.
- **Knockback** (result flag 8, FUN_0057cee0): on a player mode 0x13 (KB,
  FUN_00580a70 -> FUN_0057f190 -> FUN_0057f090): path type 8, 5 subtiles
  on from the attacker (FUN_00648cf0 / FUN_00648e40); no path, NU
  (FUN_0057f020). On a monster with no KB mode (MonStats2 bit 13) it's
  turned into a get-hit (flag 4); else mode 13 (FUN_005a7e60 /
  FUN_005a7c20; start LAB_005a77d0: FUN_0046c140 bits 3 and 13, MonStats2
  mGH and mKB, alive): path type 8, 5 subtiles, 10 for class 0x4e
  (sandleaper1); each frame along the path (LAB_005a8630 -> FUN_00554ca0,
  its 2 at the path's end ignored) till the mode ends (FUN_006217c0), then
  FUN_005a8520: the saved velocity back (FUN_00648dc0), GH (mode 3), a Sand
  Leaper instead thinking 15 frames on (45 stunned).
  A monster's KB draws its GH COF: MonMode.txt's row is `knockback GH KB`
  (token GH), and no monster has a KB COF.
  **The pace.** FUN_00623f50 gives a player in mode 0x13 or a monster in
  mode 0xd path velocity 0x1000 (FUN_00648690, LAB_006240ca), whatever its
  speed; path type 8 neither saves nor sets one (0x6eb690[8] = 0x1e6, no
  0x2000 / 0x8000). FUN_00650840's step is velocity x dir >> 8 (FUN_006502d0,
  FUN_0064fe40; dir from FUN_0064fc60's slope table at 0x6eb7e0, 4096 long),
  one subtile a frame, snapping on the point once within a step on both axes
  (FUN_00650090): 5 subtiles take 5 frames. A monster whose KB is shorter
  stops where its mode ends. The player's KB frame is the walk's
  (0x732c10[0x13] = FUN_00580c20), whose path end is NU (FUN_0057f020), so
  its KB lasts the slide; it's drawn as GH (PlrMode.txt).
  d2d: `Fight::knock_back` (gate: `can_get_hit`, `can_knock_back`),
  `knock_slide` / `knock_moved` / `knock_ms` (ai.hpp), `npc_cof`'s KB token,
  `Fight::hurt_side` (the player). `tools/emu/knock_pace.py` runs
  FUN_00623f50, FUN_0064fe40 and FUN_00650090 on 2000 paths: velocity 0x1000
  on all, frames all match, the step within 361 / 65536 subtile (the slope
  table).
- Record flags seen: 1 = the physical is built (FUN_0057b7d0 doesn't roll
  the weapon), 2 = don't run FUN_0057b7d0 at all, 0x1000 = self damage;
  FUN_0057b7d0 marks 0x20.

### Sequences (anim SQ)
- `seqnum` is record byte **+0x13** (the loader's field table at 0x616300:
  monanim +0x11, seqnum +0x13, seqinput after). FUN_00643d00 returns it
  for players (monsters: MonStats' own). FUN_00663310 finds the frames:
  players `[0x7483b8 + seqnum × 4]` (23 sequences) + weapon index × 12;
  monsters FUN_00659e30.
- Weapon index (FUN_006632c0 → FUN_0064f380's weapon class, through the
  pairs at 0x748418): hth, 1ht, 2ht, 1hs, 2hs, bow, xbw, stf, 1js, 1jt,
  1ss, 1st, ht1, ht2. An entry is `{frames, count, count}`; null: the
  skill has no sequence with that weapon.
- A frame is 6 bytes `{u16 0, mode, frame, direction 0, event}`: the player
  shows `frame` of `mode`'s animation; event **1 is a hit** (the skill's
  srvdofunc runs), 3 comes before some of Jab's and Charge's hits: Jab's
  client do (cltdofunc 16) plays its dosound there (unit-sounds.md).
- Generated into `components/rules/combat/sequences.hpp` by
  `tools/ghidra/gen/sequences.py` (3450 frames, 207 entries). Which skills
  use them: 1 Jab, 2 Sacrifice, 4 Charge, 5 Conviction, 6 Inferno, 8
  Impale, 9 Fend, 10 Whirlwind, 11 Double Swing / Frenzy, 12 Lightning /
  Chain Lightning, 13 Leap, 14 Leap Attack, 15 Double Throw, 16 Fists of
  Fire / Dragon Claw / Claws of Thunder / Blades of Ice, 18 Arctic Blast,
  19 Dragon Talon, 21 Dragon Flight, 22 Werewolf / Werebear, 23 Blade
  Fury. E.g. Jab with a spear: 21 frames, three hits; the claws with two
  claws: A2 hit then S4 hit; Frenzy: A1 hit then S3 hit.
- Per hit: **Jab** do 7 (FUN_005db2d0): toht, ED calc1, the element.
  **Dragon Claw** do 46 (FUN_005d6340 → FUN_005d6200): toht + stat 325,
  the charges' damage (FUN_005d3ac0 / 005d3ba0), ED calc1, the element,
  FUN_0057b7d0, then **release** (FUN_005d5220): each claw hit finishes.
  **Frenzy** do 9 (FUN_005d8e00): the odd (second-hand) frame looks for
  another target (FUN_0056bd10); FUN_005d8c70: when the last hit landed,
  the frenzy state's counter (stat 0xa9) + 1 up to the skill level, for
  auralencalc ticks, its aurastats (velocitypercent dm34, attackrate
  dm56) at that counter; FUN_005d8b10: toht, ResultFlags, ED calc1, the
  element, and the skill node's flag (+0x18, FUN_00644560) set to whether
  it hit. The put runs before the strike, on both hands, so a blow's
  charge goes on at the next do (the second hand's, or the next swing's
  first), hit or miss, and the flag stays over the state's end.
  A target out of reach, or no foe any more, is a miss (FUN_0057ec10
  answers 0) and clears the flag; only a second hand with no target at
  all leaves it.
  `tools/emu/frenzy_do.py` runs the do against the real Fight
  (`tests/game/test_frenzy_do.cpp`). Not traced: whether a block or dodge
  clears the record's hit bit before the flag is written. **Double Swing** do 70 (FUN_005d8470): the odd frame retargets,
  then Bash's build (FUN_005d7ea0).
  FUN_005d8c70 is run by `tools/emu/frenzy_state.py` against
  `Fight::frenzy` and MonFrenzy's strike (`tests/game/test_frenzy_state.cpp`):
  one more charge up to the level, the aurastats read at that count.
  FUN_005d8b10 and Leap Attack's strike FUN_005da660 are run by
  `tools/emu/frenzy_record.py` against `Fight::skill_swing`
  (`tests/game/test_frenzy_record.cpp`). Frenzy's blow reads its row's
  ResultFlags and HitClass. Only Leap Attack's strike takes no ResultFlags,
  HitFlags or HitClass from its row: its hit class is the weapon's
  (FUN_00623c20), and it sets its knockback itself.

### Target search, Fend, Impale, Holy Shield
- **FUN_0056b7e0** walks the units in the rooms around the caster within
  a radius (squared subtiles, FUN_006492a0) that pass a filter
  (FUN_0056b3e0, flags | 0xa783), calling a callback. The melee skills
  pass 0x20003 and FUN_0056e510's radius: the weapon's range + 4
  (FUN_00622870: the hand's weapon, weapons.txt rangeadder at item record
  +0x104, checked for all 306 weapons in tools/emu); 0x20000 is in melee
  (FUN_00622c40: FUN_00641530 within the range + 1 and a clear line, mask
  0x804; under 1 always; classes 0x102 / 0x105 within the range + 8),
  0x200 the bare line from the caster (FUN_0064e260, mask 4), 0x8000
  hostile (FUN_00554200), 0x100 / 0x2000 out of town. Chain Lightning
  (hit 12, FUN_005aa730) passes 0x88583 round the missile's spot, its
  radius sHitPar1 (else the skill's), handed the struck unit's id; when the
  pick is that unit it doesn't hop. d2d: `Fight::in_reach`,
  `rules::ring_pick`. **FUN_0056bc80** counts
  them (callback 0x56bc70). **FUN_0056bd10** picks one (callback 0x56bcd0),
  handed the last target's unit id: the unit with the **next higher id**,
  else the **lowest id** (round the ring). So Zeal's and Fend's hits (do
  13) and Frenzy's / Double Swing's second hand go round the enemies in
  reach in id order; players in reach are among them, which d2d's ring leaves
  out (its hostile players only count toward Fend's hits). d2d keeps its monsters in a vector, so its callers
  (Zeal, Charge, Strafe, Chain Lightning's hop) pick through
  `Fight::pick_after`, which hands `rules::ring_pick` the ids and gives
  back the index (`tests/game/test_pick_by_id.cpp`).
- **Fend**, start 9 (FUN_005dae30): the hit count = min(enemies in reach,
  hostile players among them (FUN_0056bc80), **calc1** = 12), the first target the clicked one (or the
  search's); then do 13 as Zeal: ED calc2 (ln34).
- **Impale**, start 7 (FUN_005dab40; sequence 8, one hit): toht; the
  physical (FUN_0057b420) with ED calc1, the element, flags 1; on a hit
  FUN_005daa40: **calc2** % (par6 − dm34) of the time the weapon loses
  **calc3** durability (stat 72; at 0 FUN_0055f850 breaks it), or, for a
  throwing weapon (FUN_006289f0), one of its quantity (stat 70,
  FUN_0056c3f0). The start is run by `tools/emu/impale_start.py` against
  `Fight::skill_swing` (`tests/game/test_impale_start.cpp`).
- **Holy Shield**, start 36, do 18 (FUN_005c9480; anim SC): the holyshield
  state (0x65) for auralencalc (ln12) ticks, its aurastats (toblock =
  dm56) via FUN_005c6cc0, FUN_005c6dc0's part, the skill and level in
  stats 0x15e / 0x15f, its aura events (+0x84, up to 3, FUN_0056e740).
  Smite adds its MinDam..MaxDam while it's up. FUN_005c6dc0 adds
  passivestat1..5 (+0x98) at passivecalc1..5 (+0xa4, FUN_00646ca0) to the
  state's stats (stat 0x44 velocitypercent also as 0x45); in 1.14d Holy
  Shield's row has no passivestat and no auraevent, so neither adds
  anything (its aurastatcalc2 has no aurastat2 either).

### Skills that move: Whirlwind, Leap Attack, Charge
- **Whirlwind**, start 38 (FUN_005d8f50): a path to the clicked point
  (FUN_0064ea90) at velocity FUN_0056e5b0 = the class's **walk velocity**
  (CharStats +0x40 << 8; monsters MonStats +0x32), sequence mode (0x12),
  the whirlwind state. Do 76 (FUN_005d9580) on each event frame: if the
  hit timer allows (FUN_005d9320: players every 4 / 6 / 8 / 10 / 12 / 14 /
  16 frames as FUN_0062a710's attack frames are < 12 / 15 / 18 / 20 / 23 /
  ≤ 25 / more; 10 without a weapon; monsters every other event), one hit,
  **two with two melee weapons** (FUN_005d92d0: the items worn as
  components 5 and 6, FUN_0063c050, both ItemTypes row 0x2e mele, usable
  or not; a bow, crossbow, orb or throwing potion isn't one; two broken
  one-handers are neither wielded, so component 5 is empty: one hit),
  each on FUN_0056bd10's next
  target within **5 subtiles** (0x5d969f: x and y 0, so FUN_0056b7e0 walks
  round the whirler's own path subtile, each unit at its whole subtile,
  dx² + dy² ≤ 25; a hostile player as a monster; round by id): toht,
  ResultFlags, ED calc1, the element. It ends at the point.
  The roll (FUN_0057ec10, 0x5d96ee) and the resolve (FUN_0057d4f0,
  0x5d9781) each ask FUN_00622c40(whirler, unit, 1) (0x57eca6, 0x57d584:
  `extra` 1 for a player, 3 for a monster): a unit found past the weapon's
  melee reach, or behind a 0x804 wall, isn't struck; FUN_0057d4f0 only drops
  its record (0x57d678).
  d2d: `Fight::move_event` (`rules::area_reach`, then `Fight::hit`'s
  `melee_reach_to`), `tools/emu/whirlwind_reach.py`,
  `tools/emu/whirlwind_melee_gate.py`, `test_whirlwind_reach`,
  `test_player_reach --whirl-hit`.
- **Leap Attack**, start 41 (FUN_005da540): the leap's path to the target
  (FUN_00645ca0 finds the landing spot, held with bits 0x80 till it lands),
  flags 0x1080; no spot is FUN_0056e230's plain attack in reach (paid all
  the same: FUN_0056f640 pays any start that returned nonzero), else the
  start fails. The client's FUN_004c8d90 (Leap Attack) and
  FUN_004c83c0 (Leap) ask the same first; FUN_004c8890 takes the hold off
  again, as it lands. Do 78 (FUN_005da7e0)
  per event, by flags: take off (0x100: FUN_005da120 / 005da490), land,
  strike (0x200: FUN_005da660: toht, **knockback** (flags | 8), flags 0x20,
  ED calc1 (ln34 + Leap's level × par8), the element; a stun on the target
  ends). Sequence 14: S1 frames (events at takeoff and landing), then A1
  (the strike).
- **Charge**, start 31 (FUN_005cf6b0): first validates the Skills.txt id,
  selected skill (`FUN_00620250`) and dynamic path. Its target is
  `FUN_00553540`'s path target. In reach (`FUN_00622c40`), a player takes
  `FUN_0056e230`'s plain attack path; a monster immediately enters A1 (A2
  for class 0x49 and Duriel) and resolves the swing through FUN_005a7c20.
  Otherwise the selected skill stores the target type/id, or 6/0 when there
  is none or it has state 0x36, and field `+0x24` becomes 7 (15 for Duriel).
  A player's base is CharStats **run velocity** (`+0x41 << 8`), a monster's
  MonStats `Run +0x34 << 8` (default 0x100 without a row); the monster path
  is cleared and capped to 0x14 steps. The final velocity is
  `MulDiv(base, max(velocitypercent (67), 50) + Param1, 100)`
  (0x5cf833..0x5cf864: FUN_00625480, FUN_004c9460, FUN_00483360), handed to
  FUN_00648690 before FUN_00649970 calculates the path. It marks the skill
  node `0x1001`, sets state 0x12 and returns 1. These are its significant
  selected-skill, path and state effects.

  For a player entering RN, **FUN_00620e80** has already made a kind-4,
  state-0 stat list (`FUN_006251f0`) owned by that unit. With a nonzero
  CharStats WalkVelocity it writes stat 0x43 as
  `RunVelocity * 100 / WalkVelocity - 100` (integer division) through
  FUN_006270b0 and attaches the list through FUN_00626e10. Chill's state
  contributes -50 to the same aggregate stat. Thus Charge floors only after
  adding the run bonus, chill and other velocitypercent sources, then adds
  Param1; its MulDiv truncation happens before d2d converts 8.8 velocity to
  movement. `rules::charge_velocity` and `Fight::start_move` port that exact
  order; `tools/emu/charge_velocity.py` checks 240 cells and seven mutations.
  Do 67 (FUN_005cf900), `rules::charge_do`, checked against game.exe by
  `tools/emu/charge_do.py` (78 cases from the queue game.exe leaves, six
  mutations, run 2026-12-05). While the run goes on (the node's flag 1) each do clears
  every do event and queues one a frame on (0x5cfaf4), so it runs every
  game frame whatever the sequence's rate. The target in reach,
  FUN_00622c40(charger, target, extra) with extra 0 for a player (3 for a
  monster charger whose node has flag 2; 0x5cf9a7..0x5cf9c5): flags 0, the
  move stops (FUN_00571b70), the sequence jumps to row FUN_005cf8c0 + 1
  (FUN_00553dc0). FUN_005cf8c0 reads the sequence row's +5 once, outside
  its loop (0x5cf8dc), so it returns 7, or -1 when that byte is 0. The jump
  queues row 7's event a frame on, so the attack's do (flags 0, 0x5cfb2f)
  runs the next frame: bit 0x40 on the unit (FUN_00580460 calls no more
  do), the node's target cleared, the sequence from row 7 (its end 8 rows
  on). It strikes the target, or with none a pick within 3 from any id
  (0x5cfb7f), when FUN_00622c40 (extra 3 for a monster charger) has it in
  reach and it's alive (FUN_005541b0): toht, **knockback**, ED calc1, the
  element, hit class 0x70. No target and no pick: the end a frame on. So
  the strike comes a frame after the run reaches, not at the A1 rows'
  event, which no do sees. 7 game frames since the lap began (unit +0x44
  >> 8), the run starts over at row 0 (0x5cface): rows 0..6 at rate 256,
  and no do on an A1 row's event (each run do cleared them). Its path ended (flag 2: FUN_00580460 sets it when FUN_00554ca0
  gives 2) out of reach: flags 0, the move stops; the next unit within 3
  by FUN_0056bd10 (flags 3, radius 3, from the target's id) in reach
  becomes the node's target (0x5cfa4d), else the end a frame on
  (0x5cfa9d). With the pick no do is left, so nothing strikes it and the
  sequence plays on to its end (bugs.md #150). d2d runs it a frame at a
  time (`Fight::charge_do` on `Hero::charge_next_do`), and `skill_step`
  gives it the path's end: walls, units in the way, a point charge there.

### Charge-ups (srvstfunc 23 / srvdofunc 34, 35)
- The hit (FUN_005d3490; [35] FUN_005d35d0 is the same after a dual-claw
  check): a plain melee hit at the skill's to-hit. On a hit, FUN_005d3320
  adds a charge: the state `aurastate` (Tiger: progressive_damage, Cobra:
  progressive_steal, Fists / Claws / Blades: progressive_fire / _lightning
  / _cold) for `auralencalc` ticks (par3 = 375, 15 s); stats 0x15e / 0x15f
  hold the skill id and level, `aurastat1` the count (capped at 3),
  `aurastat2` (progressive_tohit) = `aurastatcalc2` (par4 = 50).
- A finishing hit's damage (FUN_005d3ba0 / FUN_005d3ac0, per progressive
  state, level = max(stored, current)), by `prgdam` (+0x44):
  - 1 Tiger Strike (FUN_005d3680): record ED += calc1 × charges.
  - 2 Cobra Strike (FUN_005d3790): FUN_004e6ca0 (ln12, par1 40 + par2 5 per
    level) added to life leech (damage +0x38) at 1 charge, life and mana
    leech (+0x3c) at 2, both doubled at 3.
  - 3 (FUN_005d3880): elemental damage (FUN_0056e0c0), cold freezing with
    2–3 charges; no 1.14d skill uses it.
  - 4 Fists of Fire, Claws of Thunder, Blades of Ice (FUN_005d3970): the
    skill's elemental damage (FUN_0056e0c0); cold with 3 charges adds
    freeze length = cold length / FUN_004e6c70; if calc1 > 0 (Fists of
    Fire: `lvl*3`) part of the physical moves to the element
    (FUN_00483360 / FUN_0056c8e0), not fully read.
- The release (FUN_005d5220), after Attack's srvdofunc and the finishers',
  on a hit (damage flags & 1): for each progressive state **in state-id order**
  (the data tables' list at +0x16c: Tiger 122, Cobra 123, Royal Strike 124,
  Fists of Fire 125, Blades of Ice 126, Claws of Thunder 127), with n = its
  count (1..3), `srvprgfunc1..n-1` for the earlier charges and
  `srvprgfunc{n}` last (indices into srvdofunc: Fists of Fire's fire
  bursts, Claws of Thunder's novas, Blades of Ice's, Royal Strike's meteor
  / chain lightning / ice), the release overlay (FUN_00571aa0), then the
  state is removed.

### Dragon Tail (srvstfunc 27 / srvdofunc 50)
- Start (FUN_005d7090): a kick at toht + stat 325 (FUN_0057ec10); on a
  hit, the kick damage (FUN_005d54b0) with SrcDam, stored.
- Action (FUN_005d7180): release the charges (FUN_005d5220), then fire =
  the kick's physical × (**calc1** + stat 329 fire mastery) / 100
  (`ln12`: 50 + 10 per level), result flags 9, over an area of
  `aurarangecalc` (par3 = 6 subtiles) around the target (FUN_0056bad0).

### Dragon Flight (srvdofunc 52)
- Do (FUN_005d7850) on each action event, by the event count (unit
  +0x38 >> 8, bit 0): the first teleports to the skill's spot
  (FUN_0056d2c0, FUN_00554ea0; not into collision 0x804 where the room
  asks); the next kicks the unit's target (FUN_00553540): to hit with toht
  + stat 325 (FUN_0057ec10), on a hit the kick damage (FUN_005d54b0) with
  ED `ln12` (FUN_004e6ca0), HitClass +0x1a5 (0x80 when 0); then the
  charges are released (FUN_005d5220), hit or not. No knockback.
- The event's parity is the row the do reads, unit +0x38 >> 8 (0x5d7883:
  `& 0x80000001`): +0x38 steps by the rate from 0 a frame (FUN_00623e00) and
  an event is read at the step's row, so the kick comes at row 9 and the
  flight at 14 at the plain rate (bugs.md 131).
- Its reach is its start's alone (srvstfunc 12, FUN_005c9030: whole
  subtiles, the range squared; server-skills-verified.md): the do has no
  range test, so the flight goes wherever the target has gone since
  (`tools/emu/dragon_flight_reach.py`, `test_dragon_flight_reach`).
- d2d: the player's on its sequence's events (`Fight::strike`,
  `rules::seq_step_row`, `test_dragon_flight_events`); `Fight::spot` alone
  does both (no sequence). A Shadow Warrior's or Master's plays its
  MonStats slot's MonSeq sequence (Sk5mode `seq_swdragonflight`, FUN_00663310's
  monster branch through FUN_00643d00 / FUN_00659e30: SC 0..9, A1 0..12,
  events on rows 9 and 14 as the player's) at its SQ rate
  (`Fight::shadow_sequence`), whether its think asks for a sequence or a
  skill (the Master's FUN_005dead0).
- A target the kick killed is still the flight's: FUN_00553540 runs
  FUN_00553490 first, which clears the path's target (+0x58, FUN_00648b90
  with 0) only when FUN_00552f60 no longer finds it by its id (freed) or
  it's an item in mode 1 or 2. A corpse is found, so the flight goes to
  its spot (FUN_0056d2c0). d2d: the flight while the monster isn't
  `gone`, the kick only at a live one (`Fight::spot`, `Fight::shadow_cast`).

### Choosing skills
- The save holds them: header +0x38 sixteen hotkeys (u32 skill id,
  0xffff = none, 0x8000 = assigned to the left button), +0x78 left skill,
  +0x7c right skill, +0x80 / +0x84 the weapon-swap pair. Erza: left Dragon
  Talon, right Death Sentry, swap Attack / Shadow Master.
- The client's skill buttons are drawn by SkillsBar.cpp (FUN_004c83c0 ..
  LAB_004c9280), the skill picker by SkillsPal.cpp (FUN_004c9b40); icons
  are `Spells\<Cl>Skillicon` (already loaded for the tree).

### Can the skill go now (FUN_00647960, traced 2026-11-07)
`FUN_00647960(unit, entry)` (stdcall, SKILLS/Skills.cpp) answers 0 or the
first reason it can't, in this order (the Skills.txt flag bits are the
loader's, `FUN_00613f80`: dword +4 bit n, n from 0x20 on in dword +8):
1. no row (entry +0), or the row's InGame flag clear (bit 0xa, +5 & 4): 3.
2. level 0 (`FUN_006442a0(unit, entry, 1)`): 7.
3. aura (bit 5, +4 & 0x20, `0x6ce27c`): 6. passive (bit 4, +4 & 0x10): 5.
4. `FUN_00647640` (scrolls and tomes: the entry's count +0x30 above 0 with
   an inventory; Throw, Left Hand Throw / Swing: their hands; else 1),
   then the weapon-type gate `FUN_00643f80` for every skill: 2.
5. mana (`FUN_00647540`): 1. An item's entry (+0x34 not -1) asks only for
   its charges (+0x38 above 0); blood_mana (state 0x72) asks life (stat 6)
   instead of mana (stat 8); srvdofunc 116 passes when `FUN_0063a400`.
   The payment in state 0x72 (`FUN_0056bfe0`, `FUN_0056c110` ->
   `FUN_005d2b60`): short of the cost in life, the state goes and life is
   set to 0x100; else it comes off life, and the state goes once life is
   under the state's skill's Param5 (+0x158; Blood Mana's 40) points.
   1.14d puts it on with the succubus witches' Blood Mana (srvdofunc 30,
   a curse). d2d: `Fight::blood_mana`, `blood_pay` (test_blood_mana).
6. restrict (`FUN_00644060`, +0x228): 0 refuses a unit in a state with
   States.txt restrict (wolf, bear, delerium; `FUN_0063a510`), 2 asks
   one of State1..3 (+0x22a), 1 and others pass: 4. In 1.14d's rows 2 is
   the Druid's forms' (Feral Rage, Maul, Rabies, Fire Claws, Hunger, Shock
   Wave, Fury); d2d: `Skill::restrict_form`, `StateInfo::restrict_form`.
7. startmana (`FUN_006440f0`, a player only): 1 when +0x184 (startmana,
   not minmana +0x186) is above 0, mana is below startmana x 256 and the
   unit isn't in state inferno (0xc). Only Inferno (6), Arctic Blast and
   Blade Fury have one: Inferno needs 6 mana to start, its 36 << 2 price
   alone 0.56 (cases inferno_start_5 / _6 / inferno_burning_5).
8. an item's entry (+0x34 not -1) whose item is in the inventory with no
   charges left, its stat 0xcc (layer skill << 6 | level) 0 in the low byte
   (`FUN_00647840`): 2. An item not found passes (cases item_held_charges /
   item_held_no_charges, item_charges).
9. a player in state skilldelay (0x79) with the skill's delay calc
   (+0x190, `FUN_00646ca0`) above 0 (`FUN_006478f0`): 8; else 0.

So an aura or passive at level 0 is 7, a passive with no weapon 5, a
skill with no weapon and no mana 2. Oracle: `tools/emu/skill_status.py`
(31 cases, the real rows and helpers; `ok`).

The client asks before it sends a skill (`FUN_004610c0`: EDI the unit,
EBX the entry's slot in the input record +0x1c; `FUN_004d9fc0` wraps the
status). On status 1, 2 or 4 a skill with AttackNoMana (bit 0x1c, +7 &
0x10) has Attack's entry (`FUN_006439f0(unit, 0)`) put in the slot and is
asked again (LAB_00461101). Then 0 or 5 goes; anything else sends nothing
and voices 0x711ddc[status] (`FUN_00461070`): 1 needmana (0x15), 2..4
impossible (0x13), 6..8 none. So Jab with no spear, Smite with no shield
or Bash out of mana swings a plain attack, with no voice. Oracle:
`tools/emu/skill_status.py client` (18 cases; `ok`).

Every click path that sends a skill reaches it (traced 2026-11-08). A click
goes to `FUN_004625b0`, which first picks the target through `FUN_004621d0`
-> `FUN_00467880`. That one only asks whether the status is 0, to let the
skill's own search (Skills.txt +6 bits 0x40 SearchEnemyNear / 0x20
SearchEnemyXY / 0x80 SearchOpenXY; cursor-units.md "The skill's own
target search") pick a target; it never refuses. Then `FUN_004625b0` asks `FUN_004610c0` itself (shift
held, a spot skill, or a cast at the point: three calls), or a unit in
reach asks through `FUN_00461c70`. A unit out of reach is walked to
(`FUN_00481030`), unless shift (flag 0x20) is held with a melee skill
(`FUN_00645460` 1 or 4: the row's +0x14 range kind, 3 resolved by the
weapon to 1 or 2; what 4 is wasn't traced): then `FUN_00461700(0)`
swings at the spot and nothing walks (d2d: `UseSkill::stand`,
World::apply; `tests/game/test_stand_attack.cpp`). The
walk's end asks again: `FUN_00461250` commands 0x15 / 0x16 ->
`FUN_00461180` -> `FUN_004610c0`, Attack's entry kept in the slot when it
fell back. d2d: `Fight::skill_status` / `Fight::ask`, asked at the click
for a spot or self cast (world/commands.cpp) and in `start_swing` for a
unit; `tests/game/test_skill_ready.cpp`. Attack at a spot, the fallback's
or a shift click's own (`FUN_00461700(0)`), swings where the player
stands: its start, srvstfunc 1 `FUN_0056ca40`, sets the animation's first
frame, takes the state 0x26 branch (`FUN_005c8980`, the section "The state 0x26
hit" below), checks a missile weapon's ammo (`FUN_0056c4e0`) and asks for no
target; d2d `World::apply`'s `attack_spot`. A shift click first picks a monster beside
the player (SearchEnemyXY, `FUN_00467660`; d2d `ClientSession::shift_pick`). Not
kept: another melee skill at a spot, and a joined game asks only the
weapon (the host asks the rest).

Skill delay. At the end of a skill's do (`FUN_0056f7f0`, from
LAB_0056fa93) the skill's delay calc (+0x190, Skills.txt `delay`, in
frames) above 0 puts a player in state skilldelay (0x79) until the game
frame (+0xa8) plus the delay (`FUN_0056ef90`: the state made or kept,
its end event 0xc through `FUN_005417d0`; `tools/emu/skill_delay_state.py`
against `Fight::start_delay`); an SQ skill (anim +0x10 0x12)
only when unit +0x38 & 0xffffff00 is 0. +0x38 is the sequence position
(units.md: `FUN_00621260` zeroes it, `FUN_00623e00` steps it), so that's
an event on the sequence's row 0, and only Charge's sequences (4) have one;
Charge's delay is 0. Dragon Flight (sequence 21, delay 25, the only SQ
skill with one) has its events on rows 9 and 14, so its do never starts
skilldelay. Werewolf / Werebear's shift back sets it through `FUN_0056f020`
(do 116: the do gives 0, so FUN_0056f7f0's own delay and cost are skipped;
`Fight::shift_back`). While it's on, every skill with a delay above 0 is status
8 (`FUN_006478f0`), the others are not: Meteor (30 frames) blocks Meteor,
Blizzard (45), Fire Wall (35), Hydra (40), Frozen Orb (25), Fist of the
Heavens (25), Valkyrie (150), Poison (15) / Plague Javelin (100),
Immolation Arrow (25), but not Fire Bolt. The server's skill packet asks
too (the call at 0x549b0a in `FUN_00549ad0`). The client keeps its own,
for its player only: `FUN_004c6680` sets 0x7a04fc (`FUN_0044ce40`) to its
frame clock 0x7a0498 plus min(delay, 12), and `FUN_004d9fc0` turns a 0
into 8 before then. Status 8 voices nothing; the buttons draw it as not
usable. Cases delay_meteor, delay_meteor_off, delay_fire_bolt,
delay_meteor_no_mana. d2d: `Fight::start_delay` at each do's action
frame, `Hero::skill_delay`; in a joined game the client asks as game.exe's
does (`game::client_ask`, `test_client_ask`): skilldelay is the host's state
121 on its player (States.txt sends it), and the guard (0x4c68b8, `CMP EDI,0xc`)
runs from the local do (`client_skill_guard`), or for a cast at the ground, which plays no mode on the client, from its send to the SC mode's action frame plus min(delay, 12) (`Fight::ground_cast_guard`); startmana's state inferno is `Hero::burning`
(`FUN_005c8e30`: 20 frames from the start, 6 past each later start while it is on: "Inferno's channel").

### The start's line test (lineofsight, traced 2026-12-20)
`FUN_0056f640` (the server start) tests the row's `lineofsight` byte
(+0x18f, `0x56f6eb`) after its InTown test and before the start function
and the cost. With the byte set and a target point (`FUN_0056d2c0`, `0x56f701`:
the target unit's subtile from `FUN_00553540`, else the path's point
`FUN_00648a00` / `FUN_00648a10`; 0 when either coordinate is 0, which skips
the test), the byte picks a mask: 1 → 4, 2 → 0x1c09, 3 → 0x180, 4 → 0x804,
5 → 0x805, any other returns 0. `FUN_00645950(x, y, caster, mask)`
(`0x56f74b`) is `FUN_0064e260(room, {x, y}, {caster's subtile}, mask) == 0`:
the room line walk from the point to the caster, both ends in, no sizes
(monster-ai.md "Line of sight"; the walk isn't symmetric). A blocked line returns 0
with no sound (the InTown refusal's `FUN_005809d0` is its own branch). The
client's start `FUN_004c6140` runs the same test first (`0x4c617d..0x4c61e2`, its
point from `FUN_004c52e0`). Stock 1.14d sets 4 (0x804: walls that stop missiles,
and doors) on 48 rows: Inner Sight, Slow Missiles, the curses, the golems,
Static Field, Fire Wall, Meteor, Blizzard, Hydra, the Druid's summons,
Eruption, Volcano, Tornado and Armageddon, Fist of the Heavens, Psychic Hammer, the sentries and Shadow Warrior;
none on a monster's row.
Oracle: `tools/emu/skill_sight.py` runs `FUN_0056f640` on 600 cases
(`tests/skill_sight_cases.inc`, `test_skill_sight`). d2d: `rules::start_sight_open`
(start_sight.hpp), asked by `Fight::start_sight_open` in `cast_missile`,
`cast_summon` and `cast` (`test_skill_sight_cast`).

`FUN_0056f640` has two more callers, each testing from its own caster. A pet's cast (`FUN_005a75c0` ->
`FUN_0056faf0` -> `FUN_0056f640`): a Shadow's Psychic Hammer and sentries (`Fight::shadow_cast`). An item's cast of
a row with ItemCheckStart (flags bit 33, +8 & 2, the field table at `0x61682b`; `FUN_005fda80` `0x5fdc05..0x5fdc15`):
of the 0x804 rows, stock 1.14d sets it on Hydra and Bone Prison (`Fight::item_cast`, `test_cast_sight`). Their
start functions run after it (`test_item_cast`): Hydra's (srvstfunc 14, `FUN_005c9220`: the caster in a room, the
point of `FUN_0056d2c0` in it or its near list by `FUN_00463740`, that room not a town's by `FUN_0061ab00`) and Bone
Prison's (19, `LAB_005c3270`: `FUN_00553540`'s target unit, in a room that isn't a town's; none refuses, and an
item's cast at a point has none, `FUN_00648ad0` clearing the path's +0x58). d2d's player cast of Bone Prison at
bare ground isn't refused yet (not this path).

### Bone Prison's start wants a unit (srvstfunc 19, traced 2026-12-30)
`LAB_005c3270` takes the path's target unit (`FUN_00553540`), returns 0
without one, else 0 when that unit's room is a town's (`FUN_00620bb0`,
`FUN_0061ab00`). A cast at a spot names no unit: the cast mode's
at-a-spot entry (0x6e1740, `0x57fe90`) clears the target (`FUN_00620c10(0)`)
before `FUN_0056faf0`. At a unit, `FUN_0056cc60` also clears a dead or
untargetable one. Refused, `FUN_0056f640` pays nothing, and `FUN_0056faf0`
puts the player back in mode 5 (`FUN_005809d0`), no sound. The client's
cltst 22 (`FUN_004f3eb0`) asks for no unit, so a click with nothing under
`FUN_00467490` (SearchEnemyNear) still goes to the host and plays no mode
there. d2d: `Fight::cast_summon` (`unit`), `World::apply`;
test_bone_prison_cast. A summon at a unit casts from where the player
stands (range none); d2d walked up and swung instead. Not ported: the mode
5 ends a walk, and do 62 rings the target's spot as the do finds it
(`FUN_0056d2c0`), d2d the spot the command had.

### Item charges (traced 2026-10-28)
- Stat 0xcc (204, item_charged_skill): param skill << 6 | level, value
  max << 8 | left.
- Entries: the server's stat hook adds a skill entry per item and skill
  (SKILLS_AddOrRemoveItemSkill, entry +0x34 the item's unit id) while the
  item's stats reach its owner (worn in the active weapon set) and charges
  are left; at 0, or taken off, the entry goes, and a hand that held it
  goes back to Attack (left) or skill 0 (right). `game::charged_skills`.
- Level: the entry's own; +skills don't reach it.
- Cost (FUN_0056bfe0, after the start or do function where mana's paid):
  an entry with an item pays one charge and no mana (FUN_0056bec0: the
  stat on the item, else in its sockets, FUN_0065c820; left - 1, at least
  0; stat packet 0x3e). FUN_005531c0 there is the unit's client, not a
  sound. `Fight::pay`. A max outside 1..255 is refused: nothing written, 0
  returned (0x56bf61). left is held to the max. `FUN_0056bfe0` hands that 0 on
  and its callers drop it, after the cast: a max of 0 with charges left casts
  for ever (bugs.md #174). `tools/emu/charge_spend.py`,
  `d2d::game::use_charge`, test_charge_spend.
- Usable (FUN_00647840): the entry's item still in the inventory with the
  stat nonzero, checked when the cast is paid for: an entry gone between
  the click and the swing (used up, unequipped, the weapons swapped) casts
  nothing (`Fight::cast_level`). A queued attack keeps its own entry
  (`Hero::attack_charge`). The client starts nothing from an entry with 0 charges and
  plays the skill's ItemCastSound for an entry's cast (FUN_004c6140,
  Skills.txt +0x122), as for a scroll.
- Picker (SPELLSEL_DrawSkillGrid): rows 0..4 by SkillDesc ListRow; row 4
  holds only the scrolls and tomes (identify, town portal), and the entries
  join them there; the charges left on the icon and the button
  (SPELLSEL_DrawSkillLevel: x + 4, the icon's bottom - 1, colour 3).
  Hotkeys keep the entry's item. d2d: `SkillBar::Pick`, `UseSkill::item`.
- A skill that can't be used now (FUN_004d9fc0 -> FUN_00647960, not 0):
  the picker still lists it in draw colour 1, 4 for status 6
  (FUN_004aa3a0's filters are the left flag, Skills +4 & 0x6ce278 and
  FUN_006446a0 & 8, not the status); the buttons too (FUN_004a8d30). A
  click picks it (FUN_004a9bd0 refuses only a charged entry at 0). The world click casts only at status 0 (FUN_00467880); the
  client's check (FUN_004610c0) voices 0x711ddc[status] (0, 0x15, 0x13,
  0x13, 0x13): 0x13 the class table's +8, `<class>_impossible_1`
  (amazon 0xb89). After an item change FUN_004c1350 -> FUN_004c1200 puts
  a remembered hand skill back unless its status is 2 or 7. d2d:
  `skill_refused` (the weapon-type gate, Throw's own), `Fight::impossible`;
  "Can the skill go now" has the statuses.
  The picker asks each icon as it draws it (FUN_004aa3a0 calls FUN_004d9fc0
  at 0x4aa52a's `LAB_`, then FUN_004a9870 with colour 0, 4 or 1), a charged
  entry's node too. d2d asks `client_status` an icon at a time on the
  screen's player (`SkillBar::status`); a d2d LAN joiner, whose World does
  not move, still has the weapon gate and auras alone.
  ponytail: the remembered hands (FUN_004c1200) aren't kept.
- Tooltip: the button's and the picker's (FUN_004a8d50 -> FUN_004ef990:
  unit, skill, level, calc, draw mode, x, y) is the plain skill tooltip at
  the entry's level, "%d" its only number. No charges line: the charges
  show only on the icon.
- Joined game: the hand's select (C->S 0x3c) carries the entry's item as
  the host knows it, -1 for the character's own skill.
- Local co-op: each player's hands and hotkeys keep their entries while
  another player has the screen (`ClientSession::hand_items`).
- Load: the save keeps skill ids only and a loaded game selects the
  character's own entry (SelectSkill(id, -1)), so a saved charged hand
  falls back.
- Repair: the missing charges are priced (FUN_00628d30 with 10000, after
  the npc's rep mults; none on an ethereal item, FUN_0062a8d0) and
  refilled (FUN_0055fe80, from FUN_005761c0 and the cube's flag 0x400).
  Skills.txt cost mult +0x234, cost add +0x238, reqlevel +0x174.

### Passives and masteries (phase 3)
- Record: +0x94 `passivestate`, +0x96 `passiveitype`, +0x98 passivestat1..5
  (shorts), +0xa4 passivecalc1..5.
- **FUN_00646d60**(unit, skill): the skill's level with item bonuses
  (FUN_006442a0); unless the state at +0x80 is on the unit, it (re)fills
  the passivestate's stat list: each passivestat (up to the first empty
  one) = its passivecalc, **on the layer passiveitype** (0 when none); the
  skill and level go in 0x15e / 0x15f (the refresh is skipped while 0x15f
  equals the level). **FUN_00646f20** runs it for every skill that has a
  passivestate.
- Masteries, **FUN_00645830**(unit, weapon, skill data, 0 to-hit / 1
  damage / 2 crit): the **best** value of stat 342 / 343 / 344 over the
  layers whose item type the weapon is (FUN_00629bb0); a thrown weapon
  (FUN_00645720) reads 345 / 346 / 347 instead. Used by the attack rating
  (LAB_0057da4c: joins stat 119), the damage % (LAB_0057b591: joins
  stat 25) and FUN_0057b7d0, where the mastery crit rolls **first**, then
  critical strike (337), then deadly strike (141); any doubles.
  The pick is run by `tools/emu/weapon_mastery.py` against
  `Fight::player_fighter` (`tests/game/test_weapon_mastery.cpp`).
- Weapon Block, **FUN_0057dca0**: the best stat 348 over the layers either
  hand's item is (layer 0 any); FUN_0057dd60 rolls it when the player
  stands (walking / running rolls evade, 340, instead) and the weapon class
  is 0xd (HT2, two claws), before dodge (338, swings) / avoid (339,
  missiles).
- Item elemental damage takes its mastery as a % (FUN_0057b7d0 →
  FUN_0057a8e0): fire 48/49 + 329, lightning 50/51 + 330, cold 54/55 +
  331, magic 52/53 + 357, poison 57/58 + 332.
  - **FUN_0057a8e0** (EAX the mastery stat, stack `minDamageStat`,
    `bonusStat`, `minPctBonus`, `rangePctBonus`, `accum`; EDI `unit`):
    reads the mastery stat (`FUN_00625480`, `unit_stat_value`); under
    0x800 (8 << 8) it returns `accum` unchanged (clamped to 0 or itself)
    — the base damage isn't rolled at all below that mastery floor.
    Otherwise it reads `minDamageStat` (the base min damage, already
    `<<8` by the caller) and, when `bonusStat` isn't `~STR` (-1), adds
    its value to both `minPctBonus` and `rangePctBonus`. Then it calls
    `FUN_0057a880(mastery<<8, minPctBonus, unit, minDamageStat<<8,
    rangePctBonus, accum)`.
  - **FUN_0057a880** (ECX `range`, EDX `minPctBonus`, stack `unit`,
    `min`, `rangePctBonus`; EAX `accum`): `range<=0` returns `accum`
    unchanged (clamped to 0 or itself). Otherwise it rolls two
    `FUN_00483360(value, pct, 100)` MulDiv percentages (`value*pct/100`):
    `FUN_00483360(min, minPctBonus, 100)` added to `min` for the rolled
    floor, and `FUN_00483360(range, rangePctBonus, 100)` added to
    `range` for the rolled ceiling. `accum` gains the rolled floor; when
    that floor is under the rolled ceiling, `RANDOM_RandomNumberSelector`
    on the unit's own seed (`+0x20`) rolls the gap and adds it too. The
    sum is clamped to 0. So the mastery % (plus any bonus stat) widens
    both ends of the damage's own min/range roll, not a separate
    "extra point" chance.
- Built: `rules::passive_stats` (skills.hpp), `Fight::player_fighter`
  (the layer check, best value), `make_fighter` (342..344, 348, the
  elemental masteries), `monster_blow` (Weapon Block), `panel_stats` (Iron
  Skin's 171 % of defense, Natural Resistance). Increased Speed's
  velocitypercent (67) is taken as FRW. Not yet: the pierces (333..336,
  Cold Mastery) and Pierce (328) wait for spells and missiles (phase 4),
  the throw masteries for thrown weapons, Summon Resist for summons,
  Increased Stamina (no stamina yet), the +0x80 state check.

### Self-state aurastats and Venom

`FUN_005c6cc0` takes the unit in ECX and its state stat list in EDX, with
the Skills row (or null), skill id and level following. A null unit or list
returns. With no explicit row, an id outside the Skills table returns;
otherwise the function walks all six `aurastat` words at row `+0x54` with
their calc dwords at `+0x68`. A stat id must be nonnegative, below the
ItemStatCost row count and name a non-null row. The function evaluates it
with `FUN_00646ca0(unit, calc, skill, level)` and adds a nonzero result to
layer 0 with `FUN_006270b0`. Stat 68 (`attackrate`) also sets stat 69
(`other_animrate`) to the same value with `FUN_00627150`. Every accepted
call ends by refreshing the unit through `FUN_00623f50`; the six-slot walk,
guards, writes and final call are checked by
`tools/emu/skills_combat_helpers.py --mutation-check`.

The resulting list is part of the unit's ordinary stat total. In the melee
record builder `FUN_0057b7d0`, poison min/max are stats 57/58. Once their
roll is nonzero, stat 101 (`skill_poison_override_length`) is read first: a
positive value becomes record `+0x2c`, while only a nonpositive value falls
back to stat 59 (`poisonlength`, divided by stat 326 when that count exceeds
one). Venom (Skills id 278) supplies stats 57, 58 and 101, so its state
changes both the poison damage and the duration of the player's melee hit.
`Fight::player_fighter` now substitutes positive stat 101 for stat 59 in the
copy handed to `make_fighter`, while leaving the actual summed stats intact.
`tools/emu/venom_length.py --mutation-check` checks the original branch and
record write; `test_venom_state` checks the loaded Venom row through d2d.
A Shadow's Venom (its `Pet::buffs`) goes through the same branch:
`Fight::shadow_fighter` joins its stats 57 / 58 to its gear's
poison and runs the whole over its stat 101 (`test_shadow_venom`), its kick
included.

The implicit stat 69 (also written for a 68 by the friendly aura's
`FUN_005cedc0`, and -50 by chill's `FUN_0057af80`) is read by
`FUN_00623f50`'s last branch: the modes no earlier branch takes (a
player's NU and TN) at stat 69 (100 from `FUN_00460bf0`) clamped 15..175
%. d2d: `Hero::other_rate`, the stand's draw rate (`test_stance_rate`).

Not traced here: Fade's stat 109 (`curse_resistance`) and stat 162
(`skill_staminapercent`).

### Shots and ammo
- **The plain attack** (do 1, `FUN_0056f070`): with a bow or crossbow
  (the unit's weapon class 1 / 7, `FUN_0064f460`) it fires the weapon's
  missile (`FUN_00645f00`): magicarrow (Id 27) with stat 157, explodingarrow
  (41) with stat 158, else arrow (0) / bolt (31). It spends ammo unless
  the missile is magicarrow.
- **The Act 1 merc's shot** (RogueMissile, Skills.txt 336, do 110,
  `FUN_005ce1b0`; MonStats roguehire Skill1, Sk1mode A1, Sk1lvl 1): for a
  unit not a player `FUN_00645f00` gives magicarrow at stat 157's value as
  the level, else explodingarrow at stat 158's, else nothing, and then the
  skill's srvmissilea, rogue1 (Id 120), at the skill's level; made through
  `FUN_0056ecb0` (`FUN_0056ee90` with the skill row's +0x04 flag). rogue1
  is arrow with MinDamage / MaxDamage 1 at HitShift 8: `FUN_0064af20` /
  `FUN_0064aff0` give 256 / 256 at any level, and `FUN_0064b860` adds them
  to the record's min / max after the weapon's part (0x64bdf7), so the
  hit's roll (`FUN_005a89a0`) takes them with it: the missile's stat 25
  (the record's +0x78: enhanced damage, the str / dex bonus, 0x64ae64)
  and the demons' / undead's % scale the sum, and a crit (stat 0x8d on the
  missile) doubles it. d2d:
  `Fight::merc_shot`, `Swing::row_lo` / `row_hi`; tools/emu/merc_shot.py
  runs `FUN_005ce1b0` and the row's physical (0 of 100,144 differ, seeds 1
  and 2, 2026-11-23).
- **A missile's physical from its owner's weapon** (`FUN_0064b860`'s
  record, `FUN_0064ac60`, `FUN_005a89a0`'s hit). The record: the weapon's
  stats 21 / 22 (or 23 / 24, 159 / 160) × 256 × SrcDamage / 128 toward
  zero (0x64bc43..0x64bc67), then the missile's own physical added
  unscaled (0x64bdf7): the row's (`FUN_0064af20` / `FUN_0064aff0`), or
  for a row with a Skill (+0x194 over 0) that skill's
  (`d2d_skills_skill_phys` / `FUN_00647d00`), so one roll at the hit takes
  both (d2d: `rules::row_into_record`, from `Fight::strike`). Its +0x78 (0x64bdc2..0x64bddc): the unit's stat 25, the
  mastery % (`FUN_00645830`), the str / dex bonus, the missile's stat 25
  and the larger of the unit's stats 18 / 17, at least -90; its +0x6c the
  unit's stat 121, its +0x70 stat 122 plus 50 with a Blunt weapon
  (`FUN_00629bb0` type 0x39, 0x64bbf9). SrcDamage 0 takes none of the
  unit's (0x64bcfe). `FUN_0064ac60` puts them on the missile as stats
  21 / 22 / 25 / 121 / 122. The hit (0x5a89bf..0x5a89fd): none unless
  both ends are over 0, else the lower end + rand(the gap) on the
  missile's seed (+0x20), the ends swapped when the min is the larger;
  then its % (0x5a8b09..0x5a8bde): stat 25, + 121 against a demon, + 122
  against the undead (no floor of its own), the attacker's stat 0xb4
  layers (0x5a8b8e..0x5a8bd4: each layer's % when `FUN_0057a830`'s MonType
  matrix says the target's MonStats +0x1c type is that layer's; not
  MonProp), at least -90; the roll + roll × % / 100 (0x5a8bff),
  and a crit doubles it after (0x5a8c02..0x5a8c1e). d2d:
  `rules::missile_physical` / `missile_scaled`, player_blow's missile
  swing; tools/emu/missile_record.py runs the three for real (4000 cases,
  0 differ, 2026-11-25), its fixture `tests/missile_record_cases.inc`.
  Half2HSrc (Missiles.txt +4 bit 14, byte +5 & `0x6ce280`'s 0x40):
  with the owner's weapon (`FUN_00623990`, 0x64bab3) a two-hander
  (`FUN_006289c0` → Items +0x11c), SrcDamage is halved toward zero
  (0x64bb12..0x64bb1a) after the SrcDamage-0 test (0x64ba8f), so the
  weapon share and the owner's elemental share (0x64bed9, `FUN_0064aa60`)
  take the half: Blade Fury, Blade Sentinel and Blade Shield's rows
  (blade creeper, bladefury1-3, bladefragment1-3, blade shield missile /
  attachment). d2d: `Fighter::two_handed`, `Swing::half_2h_src`;
  `tools/emu/half_2h_src.py` runs the block on every weapons.txt row.
  The owner's share (0x64bebe..0x64bedf: FUN_0064a930 then FUN_0064aa60,
  skipped at a SrcDamage of 0 and unscaled at 128) takes the gear's
  elements (+0xc..+0x2c, in 256ths), cold length (+0x30), poison per frame
  (+0x34, +0x38), +0x40, life and mana drain (+0x44, +0x4c) and +0x60..+0x68
  x SrcDamage / 128 toward zero; poison length (+0x3c) stays. d2d:
  `rules::missile_owner_share` in `player_blow`'s missile path (whole-point
  ends: the 256ths' fraction is lost); `tools/emu/missile_owner_share.py`
  runs FUN_0064aa60. Not in d2d: the stat 0xb4 % (ItemStatCost row 180,
  damage_vs_montype, from Properties.txt's dmg-mon%: no 1.14d item, set,
  runeword, affix, MonProp, MonUMod, state or skill row sets it), the
  row's +0x12e (SrcMissDmg) branch (0x64bd07: only viper_poisjavcloud,
  Missiles.txt row 649, which d2d never makes).
- **A crossbow's bolts** (do 8 `FUN_005db410` 0x5db51e..0x5db53d, do 10
  `FUN_005db6d0` 0x5db74f..0x5db76b, do 12 `FUN_005dba40`
  0x5dbb20..0x5dbb3f): srvmissilea (+0x48), or srvmissileb (+0x4a) when it
  is set and `FUN_00623c60` isn't 1. `FUN_00623c60` is the weapon's class:
  `FUN_00629fe0` maps its ItemsTxt wclass (+0xc0) through the 8 pairs at
  0x7446a0 (bow 1, 1hs 2, 1ht 3, stf 4, 2hs 5, 2ht 6, xbw 7, ht1 12), 0
  without one. So a crossbow's Multiple Shot shoots multipleshotbolt and
  its Strafe strafebolt; the other do 8 / 10 / 12 rows have srvmissileb
  empty or the same row. d2d: `Fighter::bow`, `Fight::skill_missile`;
  tools/emu/bolt_pick.py runs do 8 for each do-8 row and classes 0..13
  (0 of 56 differ, 2026-11-23).
- **Throw** (do 3, `FUN_0056f460`): the throwable in hand (ItemTypes
  Throwable, `FUN_0062ba80`, or stat 125) flies as its weapons.txt
  missiletype, spending one; `FUN_0056c600` then adds the skill's to-hit
  (stat 19) and damage % (stat 25).
- **A skill's do** (`FUN_0056f7f0`) spends one when Skills.txt
  `decquant` is set; srvstfunc 4 (`FUN_005da8b0`) refuses the skill
  without ammo (`FUN_0056c4e0`).
- **The ammo** (`FUN_0056c4e0` / `FUN_0056c3f0`, players only): with a
  bow / crossbow (ItemTypes 27 / 35) the ammo or throwable in hand 4,
  else hand 5; with any other weapon, the weapon itself. The client's check
  is `FUN_004c54f0` (yes with no weapon), and Attack's start `FUN_004c5f30`
  asks it for a bow or crossbow (`FUN_0064f460`), else refuses a throwing
  potion. V (`tools/emu/ammo_pick.py`, test_ammo_pick: one weapon at most).
  `FUN_0056c310`
  takes 1 off its quantity (stat 70; `sub` then `jns`: below 0 it writes
  0, and INT_MIN wraps to INT_MAX and stays), queues the replenish timer
  (`FUN_00558580`, items.md), puts its durability (stat 0x48) back at the
  max (`FUN_00625e00`; 0x56c383 .. 0x56c39f, written only when it
  differs) and calls `FUN_00580310`. It answers 0 when the quantity went
  below 0, else the new quantity + 1. V (`tools/emu/shot_spent.py`:
  20,000 cases, every callee hooked, every instruction reached).
  d2d: `rules::shot_spent` (components/rules/items/ammo.hpp), from
  `Fight::spend_ammo` and `Fight::impale_wear`.
- **Some left** (`FUN_0062a310`, `FUN_0056c4e0`'s answer for the item it
  picked): a quantity above 0; else an item with stat 0x7d
  (item_throwable) always has, its quantity written 0; else only an item
  whose max stack (`FUN_006295b0`) is 0 or less. V
  (`tools/emu/items_traces2.py`). d2d: `rules::quantity_left`
  (components/rules/items/ammo.hpp), `Fight::ammo_index`.
- **Out of ammo** (`FUN_00580310`, after a spend and when srvstfunc 4
  refuses): hand 4's item, then hand 5's, goes to `FUN_00580030` (the item
  in EAX, the player in EBX, the game on the stack). It acts on a
  stackable (`FUN_006289f0`, ItemsTxt +0x132), throwable (`FUN_0062ba80`)
  or stat-0x7d item whose quantity is under 1 (`jg`, signed):
  1. stat 0x7d set: the quantity is written 0 and the item stays;
  2. a magic or better weapon (type 0x2d, `FUN_0062a0f0`): it breaks
     (`FUN_0055f850`) unless it is broken already, and stays;
  3. anything else leaves its slot (`FUN_00560cd0` with flag 1, the
     player's mode set to 1 first). Then, when its ItemTypes row has
     **Reload** (`+0x11`, `FUN_0062e7e0`; 0x580120), the pack's items of
     its type are walked (`FUN_0063cd80`) to the first of its class (its
     code) that isn't broken (0x100, line 0x531); that one alone is tried:
     it takes the slot when the slot is empty (`FUN_0063bde0`) and
     `FUN_00562a30` puts it on (it refuses one `FUN_0062eaf0`, the
     requirements, won't wear);
  4. when no reload took the slot and the row has **ReEquip** (`+0x12`,
     `FUN_0062e830`; 0x5801bb): `FUN_0057ff70(game, slot)`, the player in
     EDI.

  V (`tools/emu/ammo_out.py`: 20,000 cases, every callee but
  `FUN_00451f60` hooked; every instruction reached but the null-item
  fallback at 0x580186, which can't run: the item was read before).
  `rules::spent_fate` and `rules::reload_pick` match all
  (`tests/test_ammo_out.cpp`). srvstfunc 4 also runs `FUN_00580380` (a
  worn weapon with durability at 0 breaks).
  d2d: `Fight::out_of_ammo`, `cast_missile`; test_game_missiles checks
  both. Step 3's `FUN_00560cd0` refuses with something on the cursor
  (`FUN_0063c1e0` at 0x560d23, answer 0 before the slot is asked) and
  `FUN_00580030` ignores its answer: the spent stack stays in its slot,
  which the reload then finds full (0x5801a3), so step 4 still runs. V
  (`tools/emu/takeoff_cursor.py`). d2d: `Fight::out_of_ammo` keeps the
  stack while `Hero::held` is set, then ReEquip.
- **ReEquip** (`FUN_0057ff70`: the player in EDI, the game and the spent
  slot on the stack, `ret 8`): the player keeps one item id (player data
  `+0x90`; `FUN_006233a0` writes it, `FUN_00623410` reads it; nothing else
  calls either). The writers keep the wielded weapon (`FUN_0063bef0`, only
  when there is one: none leaves the id as it was) as an item is put on a
  body slot: `FUN_005606b0` (an empty slot, not the switch slots 11 / 12),
  `FUN_00560f00` (a swap, code 5), `FUN_00563d20` (code 2), each once
  `FUN_0063de60` (with the requirements, `FUN_0062eaf0`) said yes. Code 7
  (`FUN_00561220`), the reload (`FUN_00562a30`) and the pickup's auto-equip
  (`FUN_00562e00`) don't. `FUN_005606b0` also runs for a save's worn items
  (`FUN_00531040` case 1, the requirements skipped) and a new character's
  gear (`FUN_00534bb0`), so the load keeps one too; its other callers
  (`FUN_0056d5f0`, `FUN_005c5250`: an item made into an empty hand;
  `FUN_0054ad90`, `FUN_0054ced0`) are not traced here. With an id kept,
  the item it names goes on when it is of the game (`FUN_00552f60`, unit
  type 4), on page 0, the inventory (`FUN_00628250`), in the player's
  inventory (`FUN_0063ad50`) and `FUN_0055d710` (mode 0, the auto-equip)
  finds it a slot: `FUN_00562a30`. The spent slot only seeds that slot. A
  slot found that isn't empty is fatal (line 0x4ea). The id is then
  cleared (0x58001d), put on or not. V (`tools/emu/reequip.py`: 20,000
  cases, the four accessors run, every instruction reached but the fatal).
  d2d: `rules::reequip_slot` matches all (`tests/test_reequip.cpp`);
  `Hero::kept_weapon` (written by `rules::equip`, `equip_from_bag` and
  `wield_settle` through `World::take_character`), read by
  `Fight::reequip`; test_game_missiles checks it end to end.

### Missile skills (phase 4)
- **FUN_0056f7f0** (a skill's do): runs srvdofunc (+0x2e), then, when the
  skill has a **srvmissile** (+0x46), launches it — FUN_0056ecb0 (flags
  0x21) or FUN_0056ee90 (0x420), by a +0x04 flag — through
  **FUN_0059fa30** (missile create) from the caster toward FUN_0056d2c0's
  target point; then pays the mana (FUN_0056bfe0) unless srvstfunc did,
  and sets the delay (+400, FUN_0056ef90).
- The missile's damage is built when it's made (FUN_0059fa30 →
  FUN_0059f900 → **FUN_0064b860**): with the row's **Skill** (+0x194) set,
  the skill's physical (FUN_00647bc0 / 00647d00) and elemental damage
  (FUN_00644d50 / 00644e40 with flag 1) and length (FUN_00644f20); the
  weapon's damage only when the skill's SrcDam (+0x1a5, as written) is
  non-zero, × SrcDam / 128, with its mastery, strength / dexterity bonus
  and stat 25 (arrows). Without Skill, the row's own damage columns:
  physical MinDamage / MaxDamage (+0xb0 / +0xb4) with their level
  brackets and DmgSymPerCalc (+0xe0) % (FUN_0064af20 / FUN_0064aff0), the
  element with EDmgSymPerCalc (FUN_0064b100 / FUN_0064b1d0), its length
  FUN_0064b2a0 (`Fight::row_damage`).
  A row with **MissileSkill** (+5 bit 7) takes the missile's own skill
  (FUN_0064a280) instead when that's over 0, else the row's Skill
  (0x64b9b6..0x64b9c2: ECX is the row's +0x194); no skill row returns the
  zeroed record (0x64b9d4 to 0x64bf19). Four 1.14d rows have it: firearrow,
  coldarrow and freezingarrowexp3, made by their own skill (the same pick),
  and explodingarrowexp2 (Skill Exploding Arrow, 16): hit function 4
  (FUN_005b07a0) makes it
  with the arrow's skill and level (FUN_0064a280 / FUN_0064a210), so a
  player's Attack arrow (skill 0, at stat 158's level: FUN_0056f070 →
  FUN_00645f00) bursts with Exploding Arrow's damage, a merc's (RogueMissile,
  336: FUN_005ce1b0 → FUN_0056ecb0) with RogueMissile's, none
  (`Fight::damage_skill`). `FUN_005b07a0` validates the parent missile row,
  copies its owner, missile, skill and level into a zeroed creation request,
  and walks all four HitSubMissile words at +0x24..+0x2a. Each positive row
  is made through `FUN_0059fa30`; when sHitPar1 (+0x4c) is positive, the new
  missile is also handed to `FUN_005adf10(game, new, struck, 1)`. The 1.14d
  explodingarrow row has only HitSubMissile1, explodingarrowexp2 (row 656),
  and sHitPar1 0, so a merc hit makes that one sub-missile without immediately
  applying it to the struck unit. d2d's plain merc-arrow path does the same;
  `tools/emu/merc_exploding_hit.py` compares its row, skill and level with the
  stock call.
- Elemental damage with flag 1 (FUN_00644c90): + the element's mastery %
  of the damage after the synergy: fire 329, lightning 330, cold (and
  freeze) 331, poison 332; none for magic.
- Missile record: +0x0c pSrvDoFunc (table 0x73c768), **+0x0e pSrvHitFunc
  (table 0x73c840)**, +0x10 pSrvDmgFunc (0x73c960); +0x38.. Param1..5,
  +0x4c.. sHitPar1..3, +0x58.. CltParam1..5, +0x6c.. cHitPar1..3 (the
  Missiles loader list; FUN_0064b340's operands 0..4, 10..12, 5..9 and
  13..15, pairs 33..36 on CltParam1..4 and 39 / 40 on cHitPar1 / 2).
- Hit function 1 (**FUN_005a9a70**, Fire Ball): radius = sHitPar1, else
  the skill's calc1; FUN_0056bad0 → FUN_0056b7e0 hits every unit whose
  squared subtile distance is within radius². The record is rolled ONCE
  (FUN_005a8c70) and a copy handed to each unit found; each resists its
  own copy. Hit function 13 (Glacial Spike) the same. d2d: `MissileRoll`
  (combat.hpp), filled by the first blow of `Fight::area`. Confidence: high
  (game.exe's own code under the emulator: one record per burst in 400 of 400
  trials for each skill; d2d 400 of 400 equal after this change, 2 of 400 before).
- A standing missile (no velocity, e.g. a Blizzard shard, Size 2, or a Fire
  Wall flame, Size 1) strikes from its own subtile each frame (FUN_005ae1f0
  -> FUN_00641cb0): the footprint of its Size against the unit's, 5 / 13 / 21
  subtiles for a size 1 / 2 / 3 unit by a shard and 1 / 5 / 9 by a flame
  (`standing_struck`, ai.hpp; `missile_touches` as a moving one). Confidence:
  high for the footprints (game.exe's own hit test against d2d, 6 standing
  rows, 3,726 class x offset cases: 0 differ after this change, 476 before).
- Built: `missile_skill` / `cast_missile` / `fire` / `skill_missile_hits`
  in fight.hpp, `rules::missile_damage` (skills.hpp),
  `rules::missile_blow` (combat.hpp). Magic Arrow, Fire Bolt, Ice Bolt,
  Ice Blast, Lightning, Bone Spear, Fire Ball: cast on a monster (left or
  right) or on open ground (right); SC with FCR as a rate bonus, A1 for the
  bow skills; missiles fly as game.exe (missiles.md: mask 0x184, 0x04 stops)
  rather than walk collision; CollideKill 0 flies through (Lightning, Bone
  Spear), Pierce rows fly on at stat 328 %; ToHit rows (+0x18b,
  FUN_005adf10 0x5ae04c) roll the attack rating, weapon-share or not: Guided Arrow,
  Lightning Bolt and Lightning Fury have no ToHit and never miss. Pierce stats (333..336, Cold Mastery)
  cut the monster's resistance unless it's immune, to −100 at the least
  (the published rule; not traced). Not yet: srvdofunc missile skills
  (Charged Bolt 17, Teeth 8, Multiple Shot, Guided Arrow, ...), srvstfunc 4
  arrows (Fire / Cold Arrow), the other hit functions (Glacial Spike 13,
  Holy Bolt 7, Frozen Orb), explosions on walls, the delay, FCR
  breakpoints, the missile's light. SQ casting: see "Cast rate" below (a
  seqtrans SC sequence runs its steps at the cast speed).
- Part 2: srvstfunc 4 (**FUN_005da8b0**) only checks the ammo
  (FUN_0056c4e0), so the Amazon's arrows and javelins take the same path
  (Fire / Cold / Ice Arrow, Poison Javelin, Lightning Bolt). Do 8
  (**FUN_005db410**, Teeth, Multiple Shot): calc1 srvmissilea missiles
  (srvmissileb when set and the skill's weapon class isn't a bow,
  FUN_00623c60: a crossbow's Multiple Shot bolts, a monster's) at points a step apart across the line to
  the target — the step is the line's vector (caster subtile to the
  point) scaled up while short (FUN_0056d370: x 4 under a squared length
  of 4, then x 2 under 16), turned to (y, -x) and halved toward 0 until
  its squared length is at most 3 (FUN_0056d3b0); the first aim is the
  point less trunc(step x calc1 / 2); (calc1 - calc3) / 2 flagged
  0x10000, then calc3 (calc1 when 0) without, then the rest flagged
  (0x5db4e8..0x5db678). The flag sets missile data +0x14 bit 2
  (0x59fe8d), hit flag 0x80 (0x5ad8a0), so FUN_0057c6c0 skips the
  shooter's event 6 (domissiledamage, 0x57c7bd) for a side one; calc2 is
  the request's +0x44, its activation delay (flag 0x800). d2d: `rules::missile_fan`; V:
  `tools/emu/missile_fan.py` (`test_missile_fan --missile-fan`). The side
  flag's damage path is `tools/emu/fan_owner_events.py`: `FUN_005ad730`
  copies missile flag 2 to record flag 0x80 at `0x5ad8a0`, and
  `FUN_0057c6c0` tests its sign at `0x57c7bd`, skipping only the event-6
  call at `0x57c7cc` while still making the target's event-2 call at
  `0x57c7f3`. d2d tags the side missiles in `Fight::fire` and clears the
  ported event-6 item effects (Crushing Blow, Open Wounds, item_slow and
  item knockback) before `player_blow`; the middle missiles keep them
  (`test_fan_owner_events`). Do 17 (**FUN_005c9300**,
  Charged Bolt): calc1 missiles at the target, each with FUN_005c9290
  steering it. Do 22 (**FUN_005c9b50** → FUN_0056d400, the novas): 64
  missiles toward the offsets in 0x6e1288 / 0x6e1388, at velocity
  FUN_00663270 (Vel + VelLev x level / 8) + calc1 (Howl's "velocity adder"),
  lasting their row's Range + LevRange x level. A row with no Skill (Multiple
  Shot's) carries the weapon's damage at its SrcDamage (96).
  Built as `skill_missile` / `fire` (fight.hpp); a nova's missiles share
  their struck list, so a monster takes one hit from it. Not yet: calc2's
  activation delay, and the other do functions
  (Guided Arrow 10, Strafe 12, Chain Lightning 26, Meteor / Blizzard 28,
  Fire Wall, Blaze, Inferno, Bone Spirit, Blessed Hammer, ...).

`FUN_00663270(missile id, level)` reads the Missiles.txt row (table `0x96c794`,
count `0x96c79c`, rows of `0x1a4`) and answers byte `+0x9a` (Vel) plus byte
`+0x9b` (VelLev) x level / 8, 0 for an id outside the count or a null row.
The multiply is a 32-bit signed `imul` and the division truncates toward zero.
So the value is a velocity (missiles.md puts Vel/VelLev at those offsets;
monster-ai.md and collision.md already call it velocity), not Range
(`+0x96`); the "range" wording above is a
mislabel. `FUN_0056d400` puts a non-zero argument in the maker's params
[10] with flag 4 (missiles.md "Making it"): the velocity of all 64, in
place of the row's at the missile's own level.
Run for real on three synthetic rows (the first with VelLev 0), 43 cases, nothing
hooked: `tools/emu/skills_combat_helpers.py`. No d2d comparison.

### Auras (phase 5, part 1)
- Enemy damage pulses in d2d compare squared integer-subtile distance
  against the squared radius, including its boundary (FUN_0056b7e0,
  LAB_0056b954; distance FUN_006492a0). The original coordinate getters
  FUN_0045adf0 / FUN_0045ae20 read the integer part of the unit's path.
  A nonpositive radius visits no units. Re-check with
  `tools/emu/walk_room_reach.py --exe /path/to/1.14d/game.exe` and
  `test_aura_overlay` / `test_merc_aura`.
  This check covers player and mercenary damage pulses against monsters.
  Persistent aura states and player, partner or pet recipients use separate
  paths; melee and missile range checks use their own rules.
- An aura skill's do runs on its pulse: **65** (FUN_005cf010, friendly:
  Might, Prayer, the resists, Thorns, Defiance, Blessed Aim, Cleansing,
  Concentration, Vigor, Meditation, Fanaticism, Salvation) puts aurastate
  (+0x80) with aurastats (+0x54 ids, +0x68 calcs) on the caster
  (FUN_0056b740 → FUN_005cedc0) and, with auratargetstate (+0x82), on
  every ally within aurarangecalc (+0x64) subtiles by aurafilter (+0x50)
  (FUN_0056b7e0). FUN_005cedc0 puts the state with FUN_0056e970, so a
  unit holds one list per state: a second source of the same aura fails
  under a higher stored level and only extends an equal one, and the
  higher level's stands (Blessed Hammer reads Concentration's that way,
  FUN_006461d0 -> FUN_006256b0). Its loop (0x5cee60..0x5cef8d) takes the
  six aurastats in order: a zero value or an id not over 0 is skipped;
  each is set on the list (FUN_00627150: a later write of the same stat
  stays), 0x43 / 0x44 first raised to the unit's cold effect
  (FUN_0057af30: -50 for a player, else its MonStats coldeffect), and 0x44
  written as 0x45 too. `rules::aura_list`; `tools/emu/aura_list.py` runs
  it (3 000 cases, 6 mutations caught; `test_aura_list`). `tools/emu/boss_aura_stack.py`
  runs `FUN_0056b740` + `FUN_0056b7e0` (`-> FUN_0056b3e0`, `check_no_aura=1` at
  `0x5cf20e`) + `FUN_005cedc0` + `FUN_0056e970` across two-boss enemy-over-player
  and friendly-over-monster cases (21 cases, 8 mutations caught; `test_boss_aura_stack`).
  A target list lasts to the frame after the caster's next pulse (do 81's
  length FUN_0056cd50 + 1 - now, 0x5d09ab..0x5d09bd; event 12,
  FUN_00627460, ends it): so a slow starts on a pulse (d2d's frame loop reads
  the list a frame later; it ends on time), outlasts the
  caster's leaving by up to a pulse, and a lower level pulsing while a
  higher one's list lasts is refused and adds nothing then
  (`tools/emu/holy_freeze_slow.py`, `test_holy_freeze_slow`).
  d2d: the player's friendly auras and a boss's Holy Freeze on the player (`Fight::monster_auras`
  puts `Hero::boss_aura` on the boss's pulse, `update_fighters` reads it), a boss's Conviction on the
  player (do 66's callback FUN_005cf2a0 puts it the same way, 0x5cf349, length FUN_0056cd50 + 1 - now at
  0x5cf426..0x5cf43d: `Hero::conviction` cuts the player's foe; `tools/emu/conviction_list.py`), and on the merc
  (a type-1 hireling unit: the callback tests no type, FUN_0056e970 lets these rows have it, FUN_005c3540 takes no fifth
  for a hireling, FUN_0063ee90: `Hero::merc_conviction`; `tools/emu/merc_conviction.py`; its 0xab joins the merc's own
  armor %, as a player's: FUN_006223f0 scales the bare defense once by the sum, `Fighter::armor`; `tools/emu/merc_defense_cut.py`); a boss's Holy Freeze on the
  merc too (FUN_005d07c0 passes a monster whose coldeffect is below 0, 0x5d0811..0x5d081d, the hireling rows' -50,
  and FUN_0057af30 floors it there: `Hero::merc_holy_freeze`, read by its walk, `merc_state_stats` and `anim_pct`,
  as FUN_00623f50 reads 0x43 / 0x44 / 0x45 at 0x624140 / 0x624202 / 0x624336; `tools/emu/merc_holy_freeze.py`) and on
  the player's pets (nothing in the callback reads an owner; FUN_0056e970 refuses a row with MonStats npc, +0xd & 1 at
  0x56e9eb..0x56e9f4, or without MonStats2 isAtt, +5 & 2 at 0x56e9f6..0x56ea08; a Hydra's blank coldeffect skips it:
  `Pet::holy_freeze`, in its `buff_stats`, read by `pet_walk_pct` and `pet_speeds`; `tools/emu/pet_holy_freeze.py`), the player's and merc's
  enemy auras on a monster, and a boss's friendly/enemy auras in `Fight::monster_auras`
  (one state per friendly aura, `!no_aura` on non-caster allies, `align == 2` hostility gate). **66** (FUN_005cf3a0: Holy Fire, Holy Shock, Sanctuary,
  Conviction) and **81** (FUN_005d0920, Holy Freeze): the caster's
  aurastate gets the skill's **passive** stats (+0x98 / +0xa4) — Holy
  Fire's weapon fire — and every enemy in range gets the target state
  with the aurastats (Conviction's resistances and defense) and a hit of
  the skill's element (FUN_0056e0c0 with the mastery; flags 0xd,
  HitClass +0x134, ResultFlags / HitFlags). The element is rolled once a
  pulse, before the walk (0x5cf5d5 then 0x5cf64e; do 81 0x5d0b5b then
  0x5d0bd4), even with no unit in range: min + FUN_0045c3e0(owner +0x20,
  max - min) in 256ths, and every unit struck takes that roll
  (`rules::aura_element_roll`, `tools/emu/aura_roll.py`). **82** Redemption.
- An aura's mana (FUN_00644b10, skill and level on the stack): Skills.txt
  +0x18a mana plus +0x18c lvlmana x (lvl - 1), shifted by +0x188
  manashift, in 256ths; no minmana floor (`rules::mana_formula`). In 1.14d
  only Prayer (16, 3, shift 4) and Sanctuary (1, 0, shift 8) have one.
  65 and 66 read it against stat 8 (mana, FUN_00625480). On a player
  caster with less mana than that (0x5cf0b9..0x5cf0c4), 65 builds no
  aurastats: they stay 0, so Prayer heals no one. After FUN_0056b7e0,
  with the cost above 0 and a player caster (0x5cf229..0x5cf24d):
  FUN_005cedc0's count (context +0x40: a unit whose stat it changed, for
  hitpoints one not at its max) above 0 sets state 0x55 (nomanaregen,
  FUN_00639db0) and calls FUN_0056c110(ECX caster, EDX cost), which takes
  the cost off stat 8 (state 0x72: FUN_005d2b60 instead); a count of 0
  clears 0x55. So a Paladin's Prayer draws its cost only on a pulse that
  heals someone, and a merc's Prayer (not a player) costs nothing. While
  0x55 is on, the player's mana a frame (FUN_005806f0, 0x580713) skips
  the ManaRegen part: manarecovery (26) alone. A right skill set clears
  it: FUN_005701b0 (0x5701db), for any skill but 5 (Left Hand Swing),
  from C->S 0x3c (FUN_0054be70, 0x54bee4) and from the weapon switch
  when its kept right skill is usable (FUN_005616a0, 0x561aa9). d2d:
  `Fight::prayer_pulse`, `Hero::no_mana_regen`; Sanctuary's (66) side
  isn't built. Who the hitpoints reach: the caster (FUN_0056b740: no radius,
  town or filter test), then FUN_0056b7e0 (0x5cf224) takes every unit within the
  aurarange circle by whole subtile (`area_reach`; none for a radius
  <= 0) that Prayer's aurafilter 0x12003 passes (a living player or a
  living monster of the caster's side, nothing in a town) and that has
  no MonStats.noAura, so the player's pets heal beside the merc, none of
  them in a town; FUN_005cedc0 caps each at its maximum (ItemStatCost
  +0x32) and counts those it moved (`tools/emu/prayer_heal.py`, 20
  cases, 6 mutations; `test_prayer_heal`). Other players (co-op) aren't
  built.
- FUN_00646d60 gates passive stats on `passivestate` (+0x94 > 0, `0x646d9c..0x646da6`):
  skills without a `passivestate` (Holy Fire, Holy Freeze, Holy Shock, Fanaticism,
  Cloak of Shadows, Blade Sentinel, Fade, summons) never grant passive stats while
  inactive. When `aurastate` (+0x80) is already active (`FUN_00639df0 != 0`,
  `0x646dd4..0x646e19`), FUN_00646d60 removes `passivestate`, so Resist
  Fire/Cold/Lightning and Blessed Aim do not stack passive and active bonuses.
  While active on the caster, FUN_005cf010 (`0x5cf152..0x5cf1cc`, `passivestate <= 0`
  and `mana > cost`) overwrites matching `aurastat` entries with `passivestat1..5`
  via FUN_00627150 (Fanaticism's `ln56` ED replaces party `ln56/2`), and
  FUN_005cf3a0 / FUN_005d0920 (`0x5cf46d..0x5cf4f5`, `0x5d0a16..0x5d0a7b`) put
  `passivestat1..5` (Holy Fire/Freeze/Shock weapon elemental damage) onto the
  caster's `aurastate` list (`tools/emu/passive_stats_gate.py`,
  `test_passive_stats_gate`).
- Operands 49..53 (enma, exma, edma, enms, exms) are the elemental damage
  / length with the mastery flag (FUN_00646460 cases 0x31..0x35).
- Built: `Fight::aura` (the right skill when it's an aura), its
  aurastats in `update_fighters` (resists added over the panel, to 95),
  `aura_pulse` (Prayer's hitpoints heal; 66 / 81 strike monsters in
  range), `target_of` (the target state's resistances / defense while in
  range and taken by the aurafilter, as Holy Freeze's slow in
  `monster_states`: `enemy_auras`), thorns_percent (131) on melee hits;
  the merc's aurastats from the auras it stands in (`friendly_auras` in
  its fighter, merc-ai.md "Its auras"). Not yet: perdelay's reader
  (taken as ticks), Sanctuary / Redemption's callbacks, Holy Freeze's
  slow (its cold chills), Sanctuary's mana and its state 0x55
  (FUN_005cf3a0), the aura states on the other players and their mercs.
  The states shown (`Fight::aura_states_on`, `View::aura_states`,
  `View::Merc::states`): a unit's own aura's aurastate, then the target
  state (aurastate when none) of each friendly aura it stands in, so the
  merc in the player's Might wears Might's overlays and the player in a
  totem's range oaksage (not the totem's oaksagecontrol).
- **aurafilter** (+0x50): dos 65, 66 and 81 pass it to FUN_0056b7e0
  (SkilPal.cpp lines 0x1f6, 0x2ba, 0x6ba), which runs the callback only on
  a unit within range that FUN_0056b3e0 takes (a filter of 0 is 0x583).
  The bits on a monster, as read from the decompile (no oracle):
  - 0x2: monsters at all;
  - 0x1000: set, a monster in mode 0xc (dead); clear, one in neither 0xc
    nor 0;
  - 0x4: undead (FUN_0063e990: MonStats +0xd & 8 or & 0x10);
  - 0x4000: no MonStats boss (FUN_0063e9f0, +0xc & 0x40);
  - 0x40000: no prime evil (FUN_0063edc0, +0xc & 0x80);
  - 0x8000: an enemy (FUN_00554200: FUN_00650d70 is 0);
  - 0x10000: an ally (FUN_00554de0: a monster stands for its owner,
    FUN_0058f0d0, then FUN_00650d70).

  For a monster, 0x8000 and 0x10000 take FUN_00650d70's opposite answers,
  so one an enemy aura strikes fails a friendly one's 0x10000. The 1.14d
  rows:
  - Might, Prayer, the resists, Thorns, Defiance, Blessed Aim, Cleansing,
    Concentration, Vigor, Fanaticism, Salvation 0x12003, Meditation 0x12001
    (no monster bit), the totems 0x10103: allies only;
  - Holy Fire, Holy Shock 0xa783 and Conviction 0xa583: living enemies;
  - Sanctuary 0xe786: undead that aren't bosses;
  - Holy Freeze 0x4a283: no prime evil.

  d2d: `rules::aura_filter_takes` is FUN_0056b3e0 on a monster, every bit
  (below); `rules::aura_walk_takes` adds FUN_0056b7e0's own part (0 is
  0x583, 0x2000 skips town rooms). `Fight::aura_takes` in `enemy_pulse`
  and `in_aura`, so a friendly aura's auratargetstate isn't drawn on a
  monster. `Fight::filter_takes` gives it the monster's mode (DD a corpse,
  any other without life dying), MonStats npc, `targetable` for unit
  flags 4 and 8 (flags 0xe), the level a town, and the line from the
  walk's unit, mask 4 (in_reach's); never in melee (0x20000) nor just hit
  (0x80000), which no Skills.txt row asks.
  Re-check: `python3 tools/ghidra/fn.py 0056b3e0` (and 0056b7e0, 005cf010,
  005cf3a0, 005d0920); the rows from Skills.txt's aurafilter column.
- **FUN_0056b3e0 whole: the other unit types and the order** (cited,
  decompile only; ECX the caster, EDX the unit tested, stack `flags`). A
  null target fails. By the target's type, in this order:
  - type 0 (player): needs 0x1; with 0x1000 only mode 0x11 (dead) passes,
    else mode 0x11 and mode 0 fail;
  - type 1 (monster): as above (0x2, then 0x1000 / mode 0xc and 0, then
    0x4, 0x4000, 0x40000);
  - type 2 (object): needs 0x10, nothing more; type 4 (item): needs 0x20;
  - type 3 (missile): needs 0x8 and its Missiles.txt row
    (`FUN_0046ace0`, id in ECX, stride 0x1a4 from `[0x744304]+0xb64`) must
    exist with row byte +4 bit 1 (mask 2) **clear**; which column that is is
    not read;
  - any other type fails.
  Then, for each of types 0 to 4 that got past its own branch (they all fall into the same tail): 0x80 passes only a target with unit flags +0xc4
  bit 2, 0x400 only one with bit 3; 0x100 fails a target whose room's area
  is a town (`FUN_0061ab00` of `FUN_00620bb0`, the same test `FUN_0057c6c0`
  uses); 0x10000 (ally, `FUN_00554de0`) and 0x8000 (enemy, `FUN_00554200`)
  and 0x20000 (`FUN_00622c40(caster, target, 0)`) each first replace a
  **missile caster** (type 3) by its owner (`FUN_00552fd0`; no owner
  fails), and 0x10000 also fails a monster whose MonStats +0xd bit 0 is
  set; 0x80000 fails a target in state 0x56; 0x200 passes only when both
  units have a room and `FUN_0064e260` over their two positions
  (`FUN_0045adf0` / `FUN_0045ae20`, mask 4) returns 0 (a missing room
  fails); no 0x200 → pass. MonStats +0xd bit 0 is the **npc** column:
  FUN_00651210's MonStats column table names "npc" (0x6ec678, the entry at
  0x0065181c) with bit 8 of the dword at +0xc (inTown bit 0xa, lUndead 0xb,
  interact 9 in the same table), and FUN_0056b3e0 tests it against the
  mask byte at 0x6ce268 (1).
  **Verified for a monster** tested by a caster that isn't a missile:
  `tools/emu/aura_filter.py` runs FUN_0056b3e0 for real on 200,000 cases
  (the modes, the unit flags, the npc byte and every bit's order; its
  predicates hooked) and `test_aura_filter` matches each; the old
  `aura_filter_takes` got 23,340 wrong (dying taken by 0x1000, npcs taken
  by 0x10000, the unit-flag, town, melee, state and line bits unread).
  **Verified for a player** too: `aura_filter.py --player` (unit type 0,
  modes 1 / 0 / 0x11; 2,000 cases, `tests/aura_filter_player_cases.inc`)
  and `AuraFilterMonster::player`: 0x1 for 0x2, no undead, boss, prime-evil
  or npc test, the same tail. d2d asks it for a friendly aura's state on
  another player (`World::view`'s `states_over`, FUN_00554de0's side: the
  same player or one party). No object / item / missile branches (no aura
  here strikes one), and no missile caster.
  The friendly auras' states on every unit drawn (`World::view`): each
  player here is a source (`Fight::auras_of`: its own aura at its own
  levels, `hero_level`; its merc's; its totems'), and each unit asked as
  its owner's side: a pet or merc by `aura_takes` (FUN_00554de0 stands it
  for its owner), a player by `player_takes`. 1.14d's hireling and summon
  MonStats rows have no npc bit, so Might's 0x12003 takes them all
  (`test_aura_states`).
- A monster's curse or enemy-aura lowering of a resistance whose base is
  100 or more counts a fifth, truncated toward 0 (FUN_005c3540, from the
  callbacks of do 30, 65 and 66): `apply_target_stats` takes the base.

### Charge-up releases (phase 5, part 2)
- **FUN_005d5220** (a finisher's hit): per charge state held, n = its
  count (1..3), level = max(the state's 0x15f, the skill's now); runs
  srvdofunc[srvprgfunc n] — with **prgstack** (Fists of Fire, Claws of
  Thunder, Blades of Ice) srvprgfunc 1..n−1 first, the count set to each
  in turn; then the state goes.
- The count picks the calc (**FUN_005d3da0**: prgcalc n, +0x34 + n×4;
  prgcalc1 without a charge state) and the missile (**FUN_005d3cf0**: 1
  srvmissilea, 2 srvmissileb, 3 srvmissilec).
- **38** (FUN_005d3e80): the skill's physical (FUN_0056e170) and element
  (FUN_0056e0c0) on everything within prgcalc n subtiles of the target
  (FUN_0056b7e0, aurafilter). **36** (FUN_005d4db0): a nova of the
  count's missile round the target (FUN_0056d400), at velocity
  FUN_00663270 (Vel + VelLev x level / 8) + calc1. **39** (FUN_005d3f90): prgcalc n² tries at random points within
  prgcalc n subtiles of the target, a missile at each that lands on the
  map; each try is r - rand(2r) on x then y (0x5d4080..0x5d409c), on a
  stepped copy of the caster's seed (`rules::release_scatter_offset`). **37** and **143** launch the ring below. **40** (FUN_005d5010)
  stands the count's missile at the target (`Fight::prg`). **41**
  (FUN_005d5080) aims each one at `seed % 0x28 - 0x14` on each axis
  (`rules::release_spread_offset`; a (0, 0) pair is stored as x = 0x14).
- A missile row with no Skill carries its own element by level
  (FUN_0064b100 / 0064b1d0 / 0064b2a0: EMin + MinELev brackets <<
  HitShift, ELen + ELevLen brackets): `rules::row_damage`.
- Built: `Fight::release` / `prg`; devctl `debug charges`, `debug
  release`.

### Summons (phase 5, part 3)
- Record: +0xbc `summon` (MonStats row), +0xbe `pettype`, +0xc0 `petmax`
  (calc), +0xc4 sumskill1..5 with +0xd0 sumsk*calc, +0xe4 `sumumod`,
  +0xe6 `sumoverlay`. Do functions: 56 (FUN_005c5100, the golems), 57
  (Iron Golem, FUN_005c5250: below), 31 (FUN_005c4b00, Raise Skeleton / Skeletal Mage, from a
  corpse), 16 (FUN_005dc1e0, Valkyrie), 119 (FUN_005c7390, the Druid's
  wolves, bear, spirits), 114 (Raven), 15 (Decoy), 44 / 45 (the
  Assassin's traps), 49 (Shadow Warrior / Master).
- **FUN_0056d940** spawns the row at the target (FUN_005b2f20, flags
  0x42, radius -1: the target's subtile alone, three draws of the room's
  seed; the push at 0x56d9a3, the radius slot as FUN_005e0160's `push 2`;
  none there and the request's flag 4 clear (0x56d9bb), again at radius 4,
  0x56d9cb; else none), marks it a pet (+0xc4 |= 0x20000) and ties it to
  its owner.
  Hydra's three (hydra1..3) stand a subtile apart round the target
  (FUN_005ca910: 0x6e312c / 0x6e3120).
- **Do 119's gate** (FUN_005c7390, and 114's FUN_005c6910 alike): the
  skill row, `FUN_0056e620`, then the pettype byte (+0xbe) 0 or more and
  under the PetType row count (tables +0xbf0); its name isn't read, so any
  PetType row summons. d2d: `Fight::summon_skill` (`GameData::pet_type`),
  `test_druid_summon_pettype`; 114's check isn't made (1.14d's one 114
  summon, Raven, has its row).
- **In town**: the start (`FUN_0056f640`) refuses a skill in town only
  when Skills +5 bit 0 (InTown, bin column bit 8 of +4) is clear, so the
  golems, the Valkyrie, the Druid's summons and the Shadows come out in
  town. d2d: `World::apply`'s summon branch, `test_summon_in_town`.
- **FUN_005c49e0**(game, owner; pet, forced, bonus): the pet's level
  (stat 12) = a forced level above 0 as it is, else min(max(owner's × 3 /
  4 + bonus, 1), owner's level). Raise, the golems, the Decoy and the
  Valkyrie pass the skill level as the bonus; 114 / 119 force max(calc2,
  1). Then MonLvl's defense (31) and attack rating (19) at that level
  (+0xb70 rows of 0x78: difficulty and expansion columns) are added to the
  pet's own (FUN_006272b0). `tools/emu/summon_level.py`; pet-ai.md.
- **FUN_005c4470**(pet, owner, skill, level, bonus): the skill's passive
  stats (+0x98 / +0xa4) and aurastats (+0x54 / +0x68, in a state with
  aurastate +0x80) onto the pet, life and max life + calc1 % (stats 6 /
  7), sumskill n at sumsk n calc levels (FUN_0056deb0), the aura events,
  sumumod (FUN_005a4850), sumoverlay, then FUN_005d6b60 with the skill
  level: the pet's MonEquip gear (below).
- **FUN_005d6b60**(game, owner, pet, skill, level, ilvl, oninit): MonEquip
  gear. The pet's MonStats row (0x1a8 bytes, tables +0xa78) gives a
  MonEquip index at +0x2a (none when negative; rows of 0x1c bytes at
  tables +0xbe0, `FUN_005d30a0`). With `oninit` set (a monster being
  made) the first row must have its oninit byte (+4) set. A pet without an
  inventory (+0x60) gets nothing. Rows for this monster are skipped while
  their level (+2) is above `level`; from there every following row of the
  same monster runs: count the item slots (+0x14 loc bytes, 1..10, up to
  3), roll one with the unit's seed (a power of two masks, else modulo),
  and if that body slot is empty equip the slot's item (+8, a code; four
  spaces take the owner's item in the same slot, skipped if the owner has
  none) at item level `ilvl` and quality from +0x17 (outside 0..7: 0),
  through `FUN_00573b20`. So a summoned Valkyrie takes the rows from her
  skill level on: the higher rows give better gear. The callers:
  `FUN_00573cb0` (0x574235: a monster as it's made, no owner, oninit 1,
  level and item level its level), `FUN_005c4470` (0x5c49c7: the pet's
  owner, the skill level; the item level is the caller's argument when not
  0, else min(max(3 × level, 1), the owner's level), 0x5c497c; the
  Valkyrie's do 16 passes calc2, `FUN_00646ca0` on Skills +0x13c at
  0x5dc2ec: ln56, 25 + 3 a level) and `FUN_005d6e70` (0x5d6fcd, the
  Shadows). `FUN_00573b20` looks the code up (`FUN_00633640`; "    " finds
  nothing, so no item), makes it as a drop (`FUN_00559ce0`), flags it
  0x1000, sets its body slot and equips it (`FUN_005606b0`), its
  durability then at its max. V: `tools/emu/mon_equip.py` runs
  FUN_005d6b60 on 2000 calls over synthetic tables, `test_mon_equip`
  (`rules::monster_gear`) matches every call and the seed after.
- **What the gear does.** The items' stats join the monster's as a
  hireling's do (merc-ai.md "Its gear"). A blow's physical
  (`FUN_0057b420`, weapon argument 0 from `FUN_0057b7d0`) takes the
  monster's weapon from its inventory (`FUN_00535bc0`: `FUN_0063c9b0`'s
  hand item, the class check `FUN_006235a0` being for players and the
  Shadows only) and, when `FUN_0063d340` says two-handed (`FUN_006289c0`,
  Items +0x11c), reads stats 23 / 24, which only the weapon fills: the
  mode's damage (`FUN_005a4f50` puts it in 21 / 22) goes unread. With a
  one-handed weapon 21 / 22: the mode's and the weapon's together. With a
  weapon there's no 1 / 2 floor. `FUN_00535d10` switches the weapons'
  stat lists off only when `FUN_0057b7d0`'s third argument is set; the
  melee and skill callers checked (0x56f178, 0x5d62f5) pass 0. So Blood
  Raven's short bow and the Valkyrie's spears and pikes (all two-handed)
  set their whole physical damage. d2d: `rules::gear_sum` /
  `gear_damage`; a made monster's items are made from `Spawn::gear`'s
  seeds in `spawn_monsters` (before a boss's mods scale them), a pet's in
  `Fight::summon_one` (`test_valkyrie_gear`). Its speeds too: the items'
  IAS, FCR and FHR (93, 105, 99) and the weapon's stat 68, minus its
  Weapons.txt speed (`FUN_00557ab0` 0x557d58), are the unit's, which
  `FUN_00623f50` rates its modes by (`FUN_00621740` on 93 / 105 / 99,
  stat 68 in an attack). d2d: `Pet::made_props` / `made_attack_rate`,
  then `Fight::pet_speeds` adds its buffs' each turn.
- **Its gear never drops.** MonItemPercent.txt is loaded
  (`FUN_00654f20` into `0x96d484`) but nothing reads TreasureClassPercent:
  `0x96d484` is read only by the loader, its free (`FUN_00654fc0`) and
  its row getter `FUN_00654fe0`, which nothing calls (stubs.md), and the
  death's drop (`FUN_005a6830` → `FUN_005a6600` → `FUN_0055afa0` →
  `FUN_0055a6d0`) calls no inventory function directly: it rolls the
  treasure class only. Where the worn items go when the unit is freed
  isn't traced.
- Built: `Fight::pets` (a Monster each), `summon_skill` / `cast_summon` /
  `summon` / `pets_turn` / `pet_foe`; monsters take pets as foes; Raise
  Skeleton uses a Blood Moor corpse (`Monster::corpse_used`).
  `Monsters::row` ignores case (Skills.txt says ClayGolem). Not yet:
  FUN_005c4470's stats, sumskills (the skeletal mage's bolt, Fire Golem's
  Holy Fire, Valkyrie's), sumumod, Skeleton / Golem Mastery, pets' own think (NecroPet's since traced: pet-ai.md),
  pets leaving the Blood Moor, Decoy, Shadow Warrior, the Druid's spirits
  and vines, Raven's hit count.

- **Iron Golem** (start 20 and do 57 both run `FUN_005c32a0`): the unit
  cast at (`FUN_00553540`) is an item (type 4) on the ground (mode 3) of a
  metal base (`FUN_00629cc0`: Items bitfield1 & 2), identified (flag 0x10,
  `FUN_006280a0`), its stats not linked to an owner (`FUN_00625820`), else
  no start and no golem. `FUN_005c5250`: the golem (`FUN_0056d940`), the
  item out of its room (`FUN_0061a270`), mode 4, then `FUN_005606b0`(the
  golem, the item, forced, its type's body location) equips it, and only
  then `FUN_005c50c0` puts the summon's stats on (`FUN_005c4470`, Summon
  Resist after the item's absorbs). d2d: `Fight::golem_ground_item` (the item
  the command names, unit type 4: `ClientSession::near_pick` sends Iron Golem's
  pick by its id, as FUN_00467490 leaves it the target), `Fight::summon`, `summon_one`.
### Traps (phase 5, part 4)
- Do 45 (**FUN_005d6170** → **FUN_005d5e10**): the summon path —
  FUN_0056e620 (the pet slot), FUN_0056d940 at the target, FUN_005c49e0 /
  FUN_005c4470 (level, sumskills at their calcs) — then FUN_005a7e60 /
  FUN_005a7c20 hand the trap its mode. The trap monsters (MonStats AI
  AssassinSentry: aidel 15, aip1 100, aip2 10, aip3 15, aip4 13..25;
  DeathSentry) shoot Skill1, a monster skill ('sentry lightning',
  'BoltSentry', 'death sentry ltng', ...) whose missile row names the
  player's skill (sentrylightningbolt → Lightning Sentry), so the damage
  is the Assassin's skill at the trap's sumskill level.
- Built: traps as pets (`Pet::shot_skill / shot_level / shots`,
  `trap_shot`, `trap_fire`), untargetable. Their thinks are the traced
  AssassinSentry / DeathSentry (pet-ai.md "The other thinks",
  `Fight::pet_think_turn`); d2d's first guess at them (`trap_turn`: aip4 as
  the range, the published shot counts) is gone, as no trap reached it.
  Wake of Fire's do 125 (`kWakeOfDestruction`) and Blade Fury's do 48 have
  no handler of their own.

### Do-function missiles (phase 6, part 1)
- Tables: srvdofunc 0x7322b0, missile pSrvDoFunc 0x73c768, pSrvHitFunc
  0x73c840, pSrvDmgFunc 0x73c960 (4-byte entries, index = the column).
- **Do 10** (FUN_005db6d0: Guided Arrow, Bone Spirit): srvmissilea at the
  target unit (flags 0x20; 0x420 with none: flag 0x400, FUN_0056ee90, its
  range the frames to the point; its data +0x28 is 2, 1 at a unit, and +0x2c
  the offset it was sent; `test_guided_no_target`); calc1 through the callback
  **0x5db6a0**, which adds it to the missile's stat 25 (damage %). Missile
  do **7** (FUN_005ae780) ends (returns 2, no step) with its owner gone or
  dead or its room a town's; else it re-aims at a live hostile target when
  its frames left (FUN_0064a380, ticked down after by the step
  FUN_005ae1f0) are a multiple of Param1 (at most 0: 5) and it's 4..24 off
  (FUN_006416d0; `rules::guided_frame`, `tools/emu/guided.py`); hit
  **10** (FUN_005aa650) lets a guided one pass all but its target. One sent
  at a point passes every unit; on its last frame FUN_005adf10 calls hit 10
  with no unit, and FUN_005aa5b0 picks the lowest id within Param2 (15,
  FUN_0056bd10) as its target (+0x28 5), or FUN_005aa460 sends it on by the
  offset (6, any unit is struck then), with its whole Range again, once
  (`tools/emu/guided_arrives.py check`: 0 differ,
  2026-12-23; the client's FUN_004ccbe0,
  FUN_004ccb50 and FUN_004cca00 the same).
- **St 8** (FUN_005dacd0, Strafe): n = the monsters within aurarange,
  clamped to [min(calc3, calc1), calc1] (tools/emu/strafe_start.py runs it
  against Fight::fire, tests/game/test_strafe_count.cpp); **do 12** (FUN_005dba40) shoots one
  at the next (FUN_0056bd10) per call, calc2 as its damage % (0x5db6a0);
  with arrows left it picks the next and starts the swing over
  (FUN_0056e210 -> FUN_00553b10) with Param6 (+0x15c, FUN_004f4110: 50):
  (100 - 50) % of the frames played kept, so each arrow is a shortened
  swing's action frame. d2d: `Fight::strafe_shot`, `restart_swing`,
  `test_strafe_repeat`.
- **Do 26** (FUN_005ca1b0, Chain Lightning): srvmissilea with calc1 hops
  (FUN_0064a710). Hit **12** (FUN_005aa730): with hops > 1, a new one from
  the hit point at another unit within sHitPar1 (else aurarange, at least
  1: 0x5aa7f0) subtiles, filter 0x88583, not the one just hit, a hop fewer.
  The new one (FUN_0059fa30, flags 0x21) starts at the missile's x / y
  (ESI, 0x5aa7a3) and is aimed at the picked unit's (EDI, 0x5aa855:
  request +0x1c / +0x20). d2d: `Fight::skill_missile_hits` sets its
  `Missile::to`; `tests/game/test_chain_lightning_hop.cpp`.
- **Missile do 14** (FUN_005aef70, Grim Ward's grimwardsmall / medium /
  large): every Param1 frames (6; FUN_0064a3b0 the missile's age) it runs
  skill srvdofunc Param2 (30, the curse; FUN_0056d810 -> 0x7322b0) at the
  missile's skill and level (FUN_0064a280 / FUN_0064a210), the missile its
  caster. With no target unit the point is its own spot (FUN_0056d2c0), so
  Terror (Grim Ward's auratargetstate) lands round it: aurarangecalc ln12,
  auralencalc par6 (60) / AiCurseDivisor, the AI swap as a Necromancer's
  Terror (monster-ai.md "Curse thinks"). d2d: the missile update runs
  `spot` with the skill as do 30.
- **Do 28** (FUN_005ca3e0 -> FUN_0056ede0: Meteor, Blizzard, Eruption):
  srvmissilea standing at the target point (within 100). Blizzard's centre
  (missile do **10**, FUN_005aea60) and Eruption's (**25**, FUN_005af880)
  call FUN_005a9820: every calc2 frames SubMissile1 at a random point
  rand(2r) - r on each axis, r = calc1 - 1 (-6..5 subtiles at calc1 7), none where the spot's mask is set
  (`FUN_0064cb30`: do 10 asks 5, do 25 0x45). These and missile do 14, 15, 26,
  27, 28, 29 and 33 count FUN_0064a3b0's frames passed (Range less the frames left, which FUN_005ae1f0 takes
  down after the do): 0 on a missile's first run, so a drop every N frames comes on 0, N, 2N and the recyclers
  (29 / 33) heal on exactly Param1 (`tools/emu/missile_do_frames.py`, `test_missile_do_frames`). d2d's first
  run of a player's missile is at age 1, so `Fight::missile_tick` counts age - 1. Meteor's centre hits (**14**, FUN_005aabb0) when
  its Range runs out (FUN_005adf10 with no unit): the skill's damage within
  sHitPar1 (else aurarange) subtiles (FUN_0056bad0), then FUN_005aaa90
  puts HitSubMissile1 at 18 offsets (x 0x6e2550, y 0x6e2598; every
  sHitPar2th) with flags 0x8001: its Range set to FUN_004cc7c0 = Param3 +
  (level - 1) x Param4 frames (FUN_0059fa30: 0x8000 takes the Range from
  the create struct). The fire burns its own row (meteorfire: EMin <<
  HitShift a frame, + Inferno x 3 %, FUN_0064b100).
- **Do 24** (FUN_005c9ea0, Fire Wall): its target point taken as it
  fires: the target unit's spot then (FUN_00553540, FUN_0045adf0 /
  FUN_0045ae20, 0x5c9f01..0x5c9f1f), else the path's target point
  (FUN_00648a00 / FUN_00648a10); none at a point in town (FUN_00463740,
  FUN_0061ab00). d2d: `monster_update`'s `wall_x` / `wall_y`
  (`test_firewall_point`). From that point two
  srvmissilea makers out across the caster's line, srvmissileb on the
  point (FUN_0059fa30 flags 0x21: maker 1 aims at the point plus
  (-(caster y - point y), caster x - point x), maker 2 at the point minus
  that, so the wall is square to the caster's line in subtiles). The
  maker (missile do **6**, FUN_005ae680) leaves SubMissile1 at its own
  subtile (FUN_0045adf0 / FUN_0045ae20) only on a frame its path entered
  a new subtile: FUN_006505c0 reads path +0x34 & 8. Firestorm's (do
  **23**, FUN_005af790) and Blaze's (FUN_005c9d90: under state 13 blaze,
  the skill and level from the state's stats 0x15e / 0x15f, flags 0x21)
  lay theirs on the same test, at the unit's subtile.
- **Do 19** (FUN_005c8ca0, Inferno, Arctic Blast; st 11 FUN_005c8fa0
  checks the mana): a flame per call lasting calc1 frames (flags 0x8020).
  See "Inferno's channel" below for how a held cast loops it.
- Missile do **5** (FUN_005ae520: the flames of Fire Wall, Meteor, Blaze)
  stands and collides every frame; damage func **3** (FUN_005ad220) only
  rolls a hit flag (0x4000) against a percentage (the missile's seed & 0x7f
  under dParam1, +0x78: the six flames' 19 / 128): the damage is the
  skill's per frame, in 256ths (Fire Wall 1: 15 << 4 = 240 = 23 a second).
  The flames have no GetHit or SoftHit (Missiles.txt +4 bits 0x40 / 0x80,
  FUN_00661b20), so their record has result flag 1 alone (FUN_005ad730):
  no get-hit ever. 0x4000 is a soft hit (missiles.md "Server damage
  function 3"). d2d: `Fight::burn`, the burner in `missiles_update`,
  `test_burn_fraction`.
  A row with no Skill (meteorfire, immolationfire) burns its own row:
  FUN_0064b100 = (EMin + the level's ELev part, FUN_00644b70) plus
  EDmgSymPerCalc % (+0x118) << HitShift, the calc run by FUN_0064b7c0, the
  Missiles.txt calc evaluator (missile, owner, calc offset, row, level). The
  same evaluator gives Immolation Arrow's fire its length: FUN_005aa250 runs
  SHitCalc1 (+0x88) through it and FUN_005a9530 hands that to each fire.
- Built: `Fight::fire` / `missile_tick` / `burn` / `launch` (fight.hpp),
  `Missile::target / hops / ed_pct / fixed` (ai.hpp), MissileInfo
  srv_do / param1..2 / hit_par2 / sub / hit_sub (loaded to a fixed point
  of SubMissile1 / HitSubMissile1). Not traced: FUN_0056bd10's pick (the
  nearest), DamageRate's use, Charged Bolt's and Strafe's timing (arrows
  3 ticks apart).

### Inferno's channel (traced 2026-11-22)

Read in the disassembly (`Disasm 005c8c10 005c9000`) and run where marked
(`tools/emu/inferno_channel.py`). Inferno and Arctic Blast are anim SQ,
`repeat` 1, srvstfunc 11, srvdofunc 19.

- **Start** (st 11 `FUN_005c8fa0`): with state 0xc (inferno) off, mana under
  startmana x 256 refuses; then `FUN_005c8e30`. A monster's start sets its
  skill entry's +0x18 to now + calc2 (+0x13c); a player's doesn't (0x5c8e6d).
  - State 0xc's list missing: a new one (`FUN_006251f0` kind 2, timeout now +
    0x14), event 0xc at the same frame, the removal callback `0x5c8bf0`
    (state off, unit +0xc4 |= 0x40: it ends no mode), state 0xc on, and the
    entry's +0x18 = 0. No flame.
  - The list there (a held cast): `FUN_00553c70(game, unit, 1)`, the list's
    timeout now + 6 (`FUN_006260b0`), event 0xc then, and the do at once
    (0x5c8f84).
  - The cost is paid after a start that returns 1 (`FUN_0056f640`, 0x56f72b).
- **Do** (`FUN_005c8ca0`): a flame when the entry's +0x18 isn't 0
  (0x5c8d22), then +0x18 = 1. So a fresh start's first do makes none. For a
  player (unit type not 1) it then calls `FUN_00553c70(game, unit, 1)` and
  returns. A monster's sets +0x44 = 0xb00, files the next do two ticks on
  while now < +0x18 and state 0xc is on, else ends (`FUN_005c8c10`). The do
  has just written 1 to +0x18 (`FUN_00644560`), so it ends at once whatever
  the start left there (`tools/emu/skill_do_bolts.py`).
- **`FUN_00553c70(.., 1)`** takes the queued type-0 and type-1 events off,
  moves the mode's start (+0x44 >> 8) one tick later and files the
  animation's events again from there. Run: 6 ticks into a 14-frame mode
  with its do on frame 6, the do comes again a tick on and the end 9 on. So
  each do holds the cast on its frame and brings the next: a flame a tick.
- **A held cast mid-channel** is taken: `FUN_005809d0` asks
  `FUN_0057edd0`, which lets SQ (or SC) start a new SQ / SC / A1 only while
  a mode-end event is queued. Run: queued 0 refuses, queued 1 allows. A
  channel always has one queued.

d2d: `Fight::breath_do` (the do: the first arms, each pushes the mode's
start and end a tick), `Fight::breath_again` (a held cast while
`Hero::burning`: 6 frames, the do at once, the cost), the start's 20
frames in `cast_missile`, and the command's re-route in `World::apply`.
Test: `tests/game/test_inferno_channel.cpp`.

What ends a released player's channel: the removal callback's flag 0x40
(`0x5c8bf0`). The do is filed as an event of the mode, and the mode's
action (`FUN_00580460`, the 0x732c10 entry of modes 7, 8, 10..16 and 18)
runs the do runner (`FUN_0056fc50`, 0x5804e2) for an event 1 or 2 only
while unit flag 0x40 is clear (0x5804c2): once the list ends, the
re-filed do runs nothing and files nothing, and the sequence's frames
after it play out. A fresh start clears the flag (`FUN_0057fef0`). d2d:
the dos stop once `Hero::burning` runs out.

How often the client sends a held one: the seqinput gate (`FUN_00464600`
-> `FUN_004645b0`, 10 for both) on the client's sequence position, which
each renewal's client start (cltstfunc 15) puts at row 8
(`FUN_006212c0`, 0x4e314c): a held cast goes once that position is back
at row 10, two rows on (`Fight::press_open`, `inferno_client_start`).

### Pets (phase 6, part 2)
- **FUN_005c4470** is how the masteries reach pets: the summoning skill's
  passive stats (+0x98 / +0xa4, set as base stats) and aurastats (+0x54 /
  +0x68, in its aurastate) go on the pet, their calcs run with the
  owner's skills — Raise Skeleton's maxhp is `skill('Skeleton
  Mastery'.lvl) * par1 * 256`, Clay Golem's tohit `skill('Golem
  Mastery'.ln56) + ...`, the golems' synergies likewise. Then life (with
  that maxhp) + calc1 %, sumskills at their sumsk calcs (FUN_0056deb0),
  the aura events, sumumod, sumoverlay. **FUN_005d6b60** isn't a
  mastery: it's the pet's MonEquip.txt gear.
- A pet's life and damage are MonStats' own columns (a skeleton 21 life,
  1-2 damage in Normal, 30 / 42 in Nightmare / Hell), not MonLvl-scaled:
  every player summon's row but hydra1 (no life) is noRatio (+0xc & 4),
  which the stat init (FUN_00573cb0 -> FUN_006538a0) and the per-mode
  damage (FUN_005a4f50) take as written; Align 1 (row +0x4c, read in the
  emulator: necroskeleton 1, skeleton1 0) skips the players' life bonus
  (FUN_00573930). The Druid's and Raven's rows have no damage. MonStats
  SkillDamage (+0xa8 in the 0x1a8-byte row, the column table's
  "SkillDamage" entry) names a skill on four rows: druidhawk Raven,
  spiritwolf / fenris / druidbear their Summon skill. FUN_005a4f50 first
  calls FUN_0056e050 (ECX the monster): with an owner (FUN_0058f0d0) and
  SkillDamage in 1..the skill count, FUN_0056e000 (EDI the owner, ESI the
  skill, from the asm) gives {FUN_00647bc0 >> 8, FUN_00647d00 >> 8,
  FUN_006449f0} at FUN_00644aa0's level (the owner's, its bonus in, at
  least 0), and each mode's min, max and to-hit (stats 0x15 / 0x16 /
  0x13) add them. d2d (`summon_one`, `test_raven_skill_damage`) adds the
  cast skill's at the cast's level to A1, A2 and S1 and their to-hits
  for a row with no A1 damage; SkillDamage itself isn't loaded.
- Do 149 (**FUN_005ce0b0**, NecromageMissile): srvmissilea + the mage's
  byte +0xf (necromage1..4: poison, cold, fire, lightning).
- Do 144 (**FUN_005ca910**, Hydra): none when the target's room is a town's
  (FUN_00463740 -> FUN_0061ab00); else three, head k of the summon row plus
  k (hydra1..3) at the target plus 0x6e312c[k] (x: -1, 0, 1) / 0x6e3120[k]
  (y: -1, 0, -1), each through FUN_0056d940 with request kind 1 (radius -1,
  then 4), sumskills at level (HydraMissile, whose row 'hydra' carries the
  Hydra skill). Its one caster test is a hireling's (cast as its owner's),
  so a monster's (the Council, baalhighpriest) is the same at its target.
  d2d: `rules::hydra`, for both; tools/emu/hydra.py runs FUN_005ca910
  (0 of 20,024 differ on each of seeds 1 and 2, 2026-11-27).
- The corpse tests (`tools/emu/corpse_tests.py`, `rules::raise_takes`,
  `blast_takes`, `revive_takes`; d2d's `Fight::corpse_near` by the skill's
  srvstfunc). Raise Skeleton / Skeletal Mage (st 15, LAB_005c3070) and
  Corpse / Poison Explosion (st 17, LAB_005c31c0) refuse a corpse in a
  town (FUN_0061ab00). Raise then needs FUN_00645510: a monster in mode
  0xc, not hidden (FUN_0063a770), MonStats2 corpseSel (FUN_004638a0 bit 7)
  and MonStats Velocity (+0x32) not 0; the explosions FUN_00645680, the
  same without Velocity. Revive (st 21, LAB_005c3350 -> FUN_005c3300, no
  town test): MonStats2 revive (bit 8), FUN_005541b0 (+0xc6 bit 0, or mode
  0 / 0xc), FUN_00645510, then FUN_0056e2f0 -> FUN_005dd480 with 7: not an
  imp (BaseId 0x1ec) in state 0x8f (attached), not in state 0x36
  (uninterruptable), FUN_00623470 (MonStats2 mWL, not MonStats boss
  +0xc & 0x40, switchai +0xe & 1), unit flag +0xc4 & 4 or FUN_005541b0,
  monster data +0x16 & 0xa clear (a champion's 0xd: FUN_005a48c0 calls
  FUN_005a0320, which sets 8 at 0x5a0375, then ORs 5 at 0x5a4905; a
  unique's 9, FUN_005a4940), FUN_005b0da0 (1 for a 7).
- Do 58 (**FUN_005c56c0**, Revive): the corpse's monster rises with a
  life rolled at its own level (FUN_006538a0's range, its unit seed),
  brought down with the level to the owner's when above it (MulDiv by
  clvl / level, pet-ai.md), then FUN_005c4470 (200 % life, Revive's speed and
  damage %); the pet's time is calc2 frames. It is the corpse itself
  (FUN_00553540: the unit cast at) on its own MonStats think:
  FUN_005c55c0 sets its owner (FUN_0058f030) and its next think (event 2,
  15 frames on) and swaps no AI (no FUN_005b0e00); FUN_005dd330 points
  its AI control's +0xc / +0x10 at the owner (0x5c561b) and FUN_005543b0
  gives it alignment 2. So its driver's first step (FUN_005b0ff0,
  `rules::leader_follow`) walks it back to a spot 0x13 about the owner
  when over 0x14 off, and backs it off 0x13 when within 1. d2d runs that
  step (`Fight::pets_turn`, `test_revive_follow`), then its own search
  (alignment 2: FUN_005dd0b0 mode 5, `search_foe`), then a stand-in for
  the think: its MonStats think isn't run for a pet yet. Being the same unit, it keeps every stat it was
  made with (its level, damage, defence, to-hit, MonProp stats: an
  expansion Nightmare or Hell corpse's are its area's level's) and its
  unit seed, which the life roll steps. d2d: `Fight::summon_one` copies
  the corpse's `stats`, `props` and `seed`. A MonStats Level of 0 stays 0
  (`FUN_00573cb0` 0x573e18..0x573e70: MonLvl row 0, all 1s), in
  `rules::monster_stats` too.
- Do 15 (**FUN_005dc000**, Decoy): the owner's look (FUN_00621ce0), life =
  owner's max life x calc3 / 100 (FUN_00483360) before FUN_005c4470's calc1
  %; the owner's level (0x5dc144), then FUN_005c49e0's with the skill level
  as the bonus (0x5dc154); gone in calc2 frames.
- FUN_005c7520 holds a third FUN_005c49e0 call (0x5c7653, forced max(calc2,
  1)) but nothing calls or points at it: dead, not a missed caller.
- Do 49 (**FUN_005d6e70**, Shadow Warrior / Master): the owner's level
  (stat 12), skills (FUN_005d6cf0) and look; gear by FUN_005d6b60 at item
  level Param1 + (level - 1) x Param2 (FUN_004efcb0, 0x5d6f81), 1 at least,
  FUN_00611830(0)'s 99 at most, and the skill level for the rows. The
  Warrior's rows: a Cestus and Blade Talons (quality 4), the torso and head
  "    ": an item of the owner's code there (FUN_00628590), made new.
  d2d: `Fight::summon_one` keeps it as `Pet::gear` (`test_shadow_gear`).
- Do 114 / 119 (FUN_005c6910 / FUN_005c7390): FUN_005c49e0 with max(calc2,
  1) as the forced level (0x5c6a29, 0x5c74c9), then FUN_005c4470.
- Built: `Fight::summon_one` (the stats, sumskills: a missile it shoots or
  an aura it runs), `Pet::ranged / aura / res / thorns / fire / until /
  variant / hits / idle / mirror / where`, `pet_aura` (Fire Golem's Holy
  Fire round it), the totems' do-65 auras on the player in range
  (`update_fighters`), `pets_cross` (pets follow the player over a level
  edge; traps stay), devctl `debug pets`. Not traced / not built: the pet
  AI functions but NecroPet's (DruidWolf, Totem, ...; pet-ai.md), the pets' MonEquip gear, sumumod / sumoverlay, Valkyrie's Dodge /
  Avoid / Evade, Clay Golem's slow, Fire Golem's fire absorb, Decoy's and the
  Shadow's look (drawn as their rows), Raven's hit count (Param5).

### Missile hit functions and spot spells (phase 6, part 3)
- A missile's hit function runs when it strikes a unit and, with no unit,
  where its Range runs out (FUN_005ae1f0 -> FUN_005adf10(0, 1)): return
  bit 2 damages the unit, bit 1 ends the missile, 4 passes by. So Fire
  Ball, the exploding arrows and Glacial Spike go off at the end of their
  flight as well.
- **2** (FUN_005a9d80, Plague Javelin), **4** (FUN_005b07a0, Exploding /
  Freezing Arrow), **36** (FUN_005abf70, Fire Blast / Shock Web in the
  air: passes units, lands at its target), **51** (volcano debris):
  HitSubMissile1 there. **3** (bomb on ground): the skill's damage within
  aurarange. **7** (FUN_005a9fb0, Holy Bolt): sHitPar2 1 strikes only the
  undead (FUN_0063e990), 2 demons (FUN_0063e940); with sHitPar1 non-zero
  and an owner (`FUN_00552fd0`/`GetOwnerUnit`, the missile's caster) it
  heals instead. The heal gate is `FUN_005542c0(caster, target, skill) ||
  FUN_00554d20(caster, target, skill)` (re-decompiled to fix a
  caster/target mix-up a prior pass had): `FUN_005542c0` requires both
  non-null, the caster's type 0 (player) or target's type 1 (monster,
  not mode — mode is a separate field), and bounds `skill` against the
  Skills.txt count (`[0x744304]+0xba0`), its record's `+7` bit 1
  (`gadwBitMasks[1]`, `0x6ce26c`, Skills.txt's TargetPet flag). It then
  calls `FUN_0058f090(target, &owner_guid, &owner_type)`: for a monster
  `target` with a resolved pet-owner chain (its own `pAiGeneral`), it
  fills `owner_guid`/`owner_type` from that chain's own owner-GUID and
  owner-type fields; otherwise it sets `owner_guid` to -1 and leaves
  `owner_type` unchanged. `FUN_005542c0` passes only when `owner_type`
  came back 0 and `owner_guid` equals the caster's own GUID — so
  TargetPet only passes for a monster the caster itself owns. TargetAlly
  (bit 0x1a, `FUN_00554d20`) is a player, or a monster owned by a
  player, in the owner's party: `FUN_00540710` is -1 with no party, and
  that fails, so a solo caster is not healed through this path. Not
  traced: `FUN_00554d20`'s own body.

  With the gate passed, the amount is `calc[0]` whole points (skill
  `+0x138`, `FUN_00646ca0`) in 256ths plus a roll of `calc[1] - calc[0]`
  in 256ths on the missile's own seed (`+0x20`, `RANDOM_RandomNumberSelector`/
  `FUN_0045c3e0`); 0 or under falls back to `FUN_005a8910` of missile
  stats mindamage/maxdamage (0x15/0x16). The result is added to the
  target's life (stat 6), capped at max life; `ProgOverlay` (`+0x36`)
  plays when set. Returns 1 (ends, no damage). When the gate fails, the
  type/sHitPar2 check above runs instead (a strike, not a heal).
  **9** (FUN_005aa250, Immolation Arrow): the damage
  within sHitPar1 (else calc1), fire over that ground (FUN_005a9530) for
  the arrow row's SHitCalc1 (+0x88) frames (0x8000), burning its own row
  (immolationfire: + Fire Arrow x 5 %).
  **13** (FUN_005aa8b0, Glacial Spike): the damage within sHitPar1 (else
  aurarange), its length sHitPar2 (else auralen, no floor) put on only
  over 0 (0x5aaa27) and only where the missile's EType picks
  (FUN_005a8f20 through FUN_0064b0c0, row +0xe4): cold +0x30, pois +0x2c,
  stun +0x44, burn +0x18, frze +0x34 (the freeze), none for another. Of
  the three 1.14d hit-13 rows, glacialspike and monglacialspike are frze;
  hellmeteordown (the River of Flame's Hell Meteor, sHitPar2 1) is fire, so
  it freezes nothing. tools/emu/hit_lengths.py; d2d `rules::hit_lengths`. **20**
  (FUN_005ab370, Lightning Fury): HitSubMissile1 at up to sHitPar2 (else
  calc1) units within sHitPar1 (else aurarange). **22** (FUN_005add20,
  Fist of the Heavens): the damage within aurarange of its target, then
  holy bolts at the undead in it (FUN_005ab630). **29** (FUN_005abb00,
  Frozen Orb): HitSubMissile1 toward every sHitPar1th of 64 directions
  (0x6e2738 / 0x6e2638: a circle of radius 30). **47** (FUN_005ac550,
  Molten Boulder): with no unit (a wall, its Range over) or on a large
  monster (MonStats2 flag 11, 0x5ac5a9..0x5ac5c1) the damage within sHitPar1 (else
  aurarange), fire at 0x6e2550's offsets, and it ends (returns 1: no blow of its
  own); any other unit it strikes and rolls through (returns 2). **48** (FUN_005ac6d0): HitSubMissile1
  on toward the target.
- **19** (FUN_005ab110, FingerMageSpider): the missile's skill's
  auratargetstate (+0x82) on the unit struck for auralen (+0x60) frames,
  at least 5, with its aurastats (FUN_005c6cc0); a new hit renews the
  length. Returns 3 (damage, end). d2d: `Fight::marks`, read by the knight's
  and finger mage's thinks through `Foe::states`.
- Missile do **15** (FUN_005af030, Frozen Orb): every Param1 frames
  SubMissile1 toward direction n of 64 (0x6e2b78 / 0x6e2a78), n += Param2.
  **23** (FUN_005af790, Firestorm): SubMissile1 where it is. **27**
  (FUN_005afa30, Tornado): every Param1 (else calc4) frames its damage
  within Param2 (else aurarange). **28** (FUN_005afb80, Volcano): every
  Param1 (else calc4) frames, between frames Param3 and Param4,
  SubMissile1 thrown within Param2 (else aurarange).
- NextHit rows put state 0x56 on the unit they struck (FUN_005adb00); every
  NextHit missile passes it by until frame + NextDelay has run, so it is
  struck again at frame + NextDelay + 1 (Twister, Tornado, Shock Field, the
  war cries).
- Skill dos: **11** (FUN_005db850, Charged Strike): calc1 of its missile
  from the unit struck, away from the caster, wandering: Charged Bolt's
  setup (flags 0x21, FUN_005c9290 with each one's index) aimed at the
  subtile twice the struck unit's less the caster's; none at calc1 < 1
  (Fight::strike_bolts, test_game_missiles). **14**
  (FUN_005dbe50, Lightning Strike): from the unit struck at another within
  calc1 (FUN_0056bd10), calc2 hops. **73** (FUN_005d0040, Blessed Hammer):
  path type 14 (FUN_00648cf0); the missile's magic damage (stats 52 / 53)
  by 100 + Concentration's share (FUN_006461d0: the caster's state 0x2a,
  its damagepercent x Param1 / 8) through MulDiv (0x5d011a..0x5d0161). The
  bonus against the undead is the missile's damage function 5
  (FUN_005ad2f0, tools/emu/hammer_hit.py), not this do. The do is run by
  tools/emu/hammer_do.py against rules::influenced
  (tests/test_hammer_do.cpp). **80** (FUN_005d0670, Fist of the Heavens):
  its delay missile on the target (FUN_0064a710 / FUN_0064a760 its type
  and id), and the skill's srvoverlay (+0x4e, handofgod) on the target as a
  one-shot when the row is in Overlay.txt (0x5d0734..0x5d0752,
  FUN_00621e40; `tests/game/test_foh_overlay.cpp`). **117** (FUN_005c7160, Firestorm):
  calc1 makers, all but the first wandering. **118** (FUN_005c72f0,
  Twister / Tornado): calc1 of them (FUN_005c7040). **123** (FUN_005c8080,
  Volcano): at the point. **43** (FUN_005d5d70 -> FUN_005d5bf0, Shock
  Web): prgcalc of them scattered within aurarange. **48** (FUN_005d68a0,
  Blade Fury): past its entry's +0x18, which it sets prgcalc1 - 1 (4) frames
  on, so one in five while state 0xc is on (start 26, FUN_005d69d0: 21
  frames, 7 more a held press), its mana paid as each leaves (usemanaondo). **33**
  (FUN_005d3140, Psychic Hammer): the skill's damage on the unit, knockback
  at calc1 % (calc2 a champion or a plain unique, calc3 a MonStats boss,
  calc4 a player or a hireling: as Talon's last kick), its rand(100) on
  the caster's seed after the damage record, only for a chance above 0. **51**
  (FUN_005d76e0, Mind Blast): physical and stun, rolled once for all, knocked
  back (ResultFlags 9), within aurarange (or
  prgcalc), conversion through FUN_005d7680: FUN_005d7430 first, and a
  unit it turns takes no blow. FUN_005d72b0 lets a monster (type 1) that
  isn't a hireling (FUN_0063ee90), is evil (FUN_006259b0) and swaps its AI
  (FUN_0056e2f0, EDX 0xb), when rand(100) on the caster's seed (+0x20) is
  at most dm(Param5, Param6) (FUN_00645c10; SETLE at 0x5d72f9: 15..40).
  State 0x35 goes on for Param3 + rand(Param4) frames (0x5d7457: 150 +
  rand(100)), an old one only taking the new end (FUN_006260b0); then
  Conversion's turn (FUN_005d0350's, end callback FUN_005d7310), down to
  the caster's stat 0xc. **20** (FUN_005c9800 ->
  FUN_005c96a0, Static Field): calc1 % of life within aurarange; its walk
  (FUN_0056b7e0 from 0x005c98dd: the caster in EDX, x = y = 0) takes
  Skills.txt +0x50 (0x8783), so a monster behind a wall (0x200, mask 4)
  or in town isn't struck (`Fight::spot`, `filter_takes`). The do is run
  by `tools/emu/static_field_do.py` against `Fight::spot`
  (`tests/game/test_static_field_do.cpp`). The record it
  hands FUN_0057c6c0 / FUN_0057cee0 has result flags 0x4001 (0x5c97d2;
  hit class +0x60 |= 0xd at 0x5c97be, +0x64 = 1): no knockback (8) and no
  get-hit (4), so a monster goes through FUN_0057cee0's 0x4000 path
  (FUN_0064c040, unit flag 0x8000, FUN_005734c0, event 4 FUN_005a43a0) and
  never into GH or KB; d2d's `hurt` still rolls a get-hit (strike.cpp's
  ponytail). **55**
  (FUN_005c4df0, Corpse Explosion): the corpse's average life at its level
  ((min + max) << 7 of FUN_006538a0's range) x calc1..calc2 %, each through
  FUN_00483360 with the % as the value and the life as the times
  (0x5c4f31, 0x5c4f57: over 0x10000 the life is cut to hundredths first),
  rolled on the corpse's seed, cut above the caster's level; calc3 % of it
  fire, the rest physical; the walk within (aurarange + 1) / 2, the
  physical within aurarange / 2 (`tools/emu/corpse_explosion.py`). **63**
  (FUN_005c5e60, Poison Explosion): on a corpse (FUN_00553540, FUN_00645680)
  state 0x76, then FUN_005a9370(corpse, srvmissilea, skill, level, odd 0,
  even 2, life 0): poisonexplosioncloud the 8 even ways from the corpse's
  subtile at its Param1 (2) << 7, flags 0x17 (`Fight::ring`,
  `tools/emu/poison_explosion.py`). **27**
  (FUN_005ca360, Teleport): to the point if it's open and not in town.
  It returns 0 on a refusal (no room, the level's Teleport 0, Teleport
  2's line not clear, FUN_00554ea0 finding no spot) and FUN_0056f7f0,
  with no srvmissile, then leaves at 0x56fa3d before the payment
  FUN_0056bfe0 (0x56fa7a): a refused hop costs no mana.
  **74** (FUN_005d88b0, Double Throw): both weapons' missiles (flag 1)
  with the skill's toht (stat 19) and calc1 damage % (stat 25).
- Built: `Fight::burst / strike / area / spot / spot_skill /
  strike_bolts / land_range`, `Missile::ox / oy / turn / hit_at`,
  MonType undead / demon. Blessed Hammer's path type 14 (FUN_00649760 ->
  FUN_0067a140): 77 subtile points on a spiral from the start subtile's
  centre, each step 0x2580 (16.16) out and 16 of 512 round from angle 0,
  whatever the aim (`rules::hammer_route`, tools/emu/hammer_route.py,
  test_hammer_route); the missile walks them at its velocity. Not traced /
  not built: Holy Bolt's party heal and its
  ProgOverlay (the pet heal is built; the draw uses the fight rng, not the
  missile seed), Static
  Field's floor, Mind Blast's conversion, Volcano's frame window,
  Double Throw (the throwing weapons' missiles). Hit 2's ring
  (FUN_005a9370: Plague Javelin 23 clouds of 87 frames, `test_plague_ring`
  against `tools/emu/hit_ring.py`)
  and the hit with no unit where a flight ends (a wall: FUN_00554ca0 gives
  2, `Fight::kNoUnitHit`, `test_standing_missile`) are built.

### Buffs, curses, war cries (phase 6, part 4)
- Do **18** (FUN_005c9480: Holy Shield, the Sorceress's armors, Bone /
  Cyclone Armor, Burst of Speed, Fade, Venom), **23** (Energy Shield,
  Blaze), **25** (FUN_005ca030, Enchant: on the ally targeted, else the
  caster), **29** (FUN_005ca4d0, Thunder Storm): the aurastate (+0x80) with
  its aurastats for auralen frames, the aura events (+0x84.., FUN_0056e740
  with their function ids +0x8a), the passive part (FUN_005c6dc0).
  **47** (FUN_005d6630, Cloak of Shadows): returns 0 without spending mana if
  the caster already holds aurastate `cloak_of_shadows` (`FUN_00639df0` at
  `005d6693`, payment skipped at `0056fa3d`); otherwise puts `passivestat1..5`
  (`item_armor_percent = +ln78`, added alongside `skill_armor_percent` in
  `FUN_006223f0` `00622425..00622439`) on the caster's `cloak_of_shadows`
  state for `auralen` frames, then walks enemies via `FUN_0056b7e0` with
  `aurarange` (`> 0`, integer-subtile `area_reach`) and `aurafilter`
  (`0xE003`: skips town `0x2000`, MonStats `boss` `0x4000`, and allies
  `0x8000`) to put `auratargetstate` `cloaked` (`aurastat1..6`,
  `skill_armor_percent = -min(ln56, 95)`) and AI toggle via `FUN_005d6520`.
  Oracle: `tools/emu/cloak_of_shadows.py`, `test_cloak_of_shadows`.
- Curses: do **30** (FUN_005c37c0) and **61** (FUN_005c3f20, Confuse):
  auratargetstate (+0x82) with its aurastats for auralen frames on every
  unit within aurarange of the target (FUN_0056e780 -> FUN_005c35c0 /
  FUN_005c3de0). FUN_0056e780's walk: each unit of the near rooms at its
  whole subtile (its path's), in when dx^2 + dy^2 <= radius^2
  (FUN_006492a0; radius 0 takes the point's own subtile), past
  FUN_0056b3e0's filter; FUN_0056b7e0 (round a unit: Inner Sight, Mind
  Blast, Static Field) the same, returning for a radius <= 0
  (`rules::area_reach`, `tools/emu/area_walk.py`). `FUN_005c35c0` gates
  targets with `FUN_005c3420` (for monsters: MonStats2 `mWL` via
  `FUN_0046c140(class, 2)`, not Possessed via `FUN_005a0180(unit, 0x20)`
  from `FUN_005a1230`, targetable bits 1..3, alive, hostile; d2d:
  `rules::curse_takes`, `curse_takes`). Dim Vision and Terror
  swap the monster's AI (special 10 / 11)
  and land only where FUN_0056e2f0 lets (monster-ai.md "Curse thinks"). **59**
  (FUN_005c3b90, Attract) on one target past `FUN_005c31f0` (evil,
  `FUN_0056e2f0(unit, 0x13)`, alive, out of town, hostile, asked of each unit
  its walk draws too; d2d: `swaps_ai`).
  **6** (FUN_005db1c0, Inner Sight / Slow Missiles) round the caster. **71**
  (FUN_005d8570, Taunt) on a monster past `FUN_005d8510` (`FUN_0056e2f0(unit,
  0xc)`, alive, not player-owned) and `FUN_005c35c0` / `FUN_005c3420`: the
  unit cast at (`FUN_00553540`) when `FUN_005d8510` and `FUN_00554200` take
  it, else the nearest within 20 subtiles of the caster (`FUN_0056bbc0` at
  0x5d8601: `FUN_0056b7e0` with filter 0x8783, dx^2 + dy^2 <= 400, and
  `LAB_0056bb20` keeping a unit `FUN_005d8510` takes only when strictly
  nearer, so the first of equals in the walk's order; none: nothing;
  `tools/emu/taunt_pick.py`, `test_taunt_pick`); after the put, taken or
  not, FUN_005dd330(monster, 0) at 0x5d8718 clears its leader, a neutral
  one's too, whose put `FUN_005c35c0` refuses at 0x5c35e4 (monster-ai.md,
  `tools/emu/taunt_leader.py`, `tools/emu/curse_gates.py`,
  `test_curse_gates`). A put taken toggles it to special AI 12
  (`FUN_005c34b0`, state 27); then, put or not, it thinks next frame with
  the caster its path target (0x5d8728..0x5d874b), so it walks at the
  caster and strikes him (`FUN_005e8340`; monster-ai.md "Curse thinks",
  `tools/emu/taunt_after.py`, `test_taunt_after`, `test_taunt_think`).
- War cries: do **68** (FUN_005d83e0): a nova of srvmissilea (FUN_0056d400)
  and the state on the caster (FUN_005d8290). Hit **18** (FUN_005ab0b0):
  the state on an ally it reaches. **21** (FUN_005ab500, Battle Cry): the
  auratargetstate on an enemy. **17** (FUN_005aafb0, Howl, do 22's nova):
  a monster below the caster's level + Param2 (FUN_004efc20, skill
  +0x14c) + the level runs (FUN_005ddd00) for Param5 + Param6 × (level −
  1) frames (FUN_004efcb0, its 4th stack arg, the state block's +0x10);
  FUN_004cc7c0's Param3 + Param4 × (level − 1), its 3rd, is never read
  (bugs.md 41).
- Do **69** (FUN_005d81c0, Find Potion) / **72** (FUN_005d8780, Find Item):
  a corpse without state 0x76 (then marked), at calc1 %: a potion
  (FUN_005d8100) / a treasure drop of a tier by Param1..4 (FUN_005a8000).
  FUN_005d8100: the caster's level id (FUN_00620bb0 → FUN_0061a1b0) to an
  act by 0x6eb2f0's starts {1, 40, 75, 103, 109} (FUN_006427f0), the row act
  + difficulty × 5 of 0x741b58 (15 rows of {healing, mana, rejuvenation}:
  hp2 mp2 rvs; hp3 mp3 rvs ×2; hp4 mp4 rvl ×3; hp4 mp5 rvl; hp5 mp5 rvl ×8);
  the caster's rand(100) below Param3 (+0x150, 30) the mana one, below
  Param3 + Param4 (+0x154, 10) the rejuvenation, else the healing one.
  d2d: `rules::find_potion`, checked on every level and difficulty by
  `tools/emu/find_potion.py`.
- Curse lengths (FUN_005c37a0): auralen / DifficultyLevels AiCurseDivisor
  (+0x1c; 1, 2, 4) for Confuse (FUN_005c3f20), Attract (FUN_005c3bcc), and
  do 30's curses whose auratargetstate is 23 dimvision or 56 terror
  (FUN_005c3400); the other curses keep auralen.
- Aura event functions (FUN_0056e740 -> table 0x7325b0 by auraeventfunc,
  registered with FUN_005c0ad0). The dispatcher FUN_005c0c30 (ECX game,
  EDX event, stack unit / other / hit) calls each matching node's function
  (+0x14) with ECX the game, EDX still the event id, and five stack
  arguments: the unit that holds the list, the other unit, the hit record,
  the node's +0xc and +0x10 (0x5c0c73..0x5c0c8e); each handler ends `ret
  0x14`. For a skill, +0xc / +0x10 are the skill id and level:
  - **1** Chilling Armor (FUN_005cab40, hitbymissile): the missile's owner
    (FUN_00552fd0: unit +0x98 when +0xc8 bit 10), hostile (FUN_00554200),
    and the missile's row ReturnFire (flag bit 9, +5 & 2; checked against
    Missiles.txt): the skill's srvmissilea (+0x48) from the wearer at the
    owner's spot (FUN_0059fa30, flags 0x20).
  - **2** Frozen Armor (FUN_005cac50, damagedinmelee): a player or monster
    whose hit did damage (+8 over 0) gets a hit with flag 0x20 and calc1
    (+0x138) frames' freeze (+0x34; FUN_0057c6c0), the skill's overlay
    (+0x110): resisted by cold res less pierce, then FUN_0057b230 (a special
    is chilled; others frozen at coldeffect < 0, / MonsterFreezeDivisor).
    Nothing in it reads the wearer's type: the merc's runs the same, with
    its calc1 and cold pierce (d2d: `Fight::frozen_armor_freeze` for both).
  - **3** Shiver Armor (FUN_005cad40, attackedinmelee): the skill's
    element (FUN_0056e0c0) as a hit (result 0x4021, flags 0xd;
    FUN_0057c6c0, FUN_0057cee0), the overlay.
  - **4** Iron Maiden (FUN_005c5f50) / **5** Life Tap (FUN_005c61e0): on
    the cursed unit, calc1 % of the damage back / as life to the attacker
    (Iron Maiden's calc2 / calc3 when the wearer is a player or hireling).
    **Life Tap's function (FUN_005c61e0; run, `tools/emu/life_tap.py`).**
    FUN_0057c6c0 raises damagedinmelee / damagedbymissile on the struck
    unit (0x57c7e8..0x57c7f3, through the dispatcher FUN_005c0c30 over the
    unit's +0x90 nodes) once FUN_0057c1e0 has filled the hit, before its
    life goes down (by the total at +0x4c, 0x57c852). The striker, any
    player or monster that isn't dying (0x5c620a, FUN_005541b0), heals
    MulDiv(+8, calc1, 100) (FUN_00483360, 0x5c62d7), 256ths: +8 is the
    physical after resistance (+0x4c = +8 and the element fields,
    0x57c3a5..0x57c3c7), so fire, cold, lightning, poison and magic heal
    nothing. Its life (stat 6) and max
    (FUN_00625d10) above 0, the sum held between 1 and the max. d2d:
    `rules::life_tap_life`, `Fight::land` (the player, the merc, a pet).
    **Iron Maiden's function (FUN_005c5f50; run, `tools/emu/iron_maiden.py`
    for steps 1, 3 and 4).** This one is fastcall
    with ECX the *game* (FUN_00552f60 takes it as its first argument at
    0x5c6016, and 0x5c60fb reads game +0x6d, the difficulty), not the
    wearer; `ret 0x14` takes five stack arguments: A (the cursed wearer,
    which takes the hit), B (the unit it struck), C (the hit it dealt: +8 its
    damage), the skill id, the level. Table slot 4 of 0x7325b0 is 0x7325c0,
    the only reference to it. Steps:
    1. 0 when B or A is missing, A is not type 0 / 1, A is dead
       (FUN_005541b0), or C missing or C +8 under 1.
    2. The skill row (FUN_0045c4b0, `skill_row`); a level under 0 becomes 1.
       Row +0x82 (auratargetstate) must be in range and A must carry it
       (FUN_00639df0), else 0. The state's stat list (FUN_006256b0) names
       the curse's caster (owner type FUN_00625250, id FUN_006252b0), found
       with FUN_00552f60 (it may be 0).
    3. The percent: A a monster that is not a hireling (FUN_0063ee90 0) takes
       calc1 (+0x138); A a player or a hireling takes calc2 (+0x13c) when B is
       a player, else calc3 (+0x140). It is evaluated by FUN_00646ca0 with the
       caster, the skill and the level.
    4. A zeroed 0x70-byte hit record: damage (+8) = C +8 x percent / 100
       (FUN_00483360); result flags (+4) |= row +0x12e | 0x20, hit flags (+0)
       |= row +0x130, hit class (+0x60) = row +0x134. It hits A with B as the
       source: FUN_0057c6c0 (game, B, A, 1, record) then FUN_0057cee0
       (game, B, A, record). So the reflected damage is the row's ResultFlags
       / HitFlags / HitClass, not a thorns number.
    5. A leech tail, only when B is a monster of class 0x122 (the `cmp eax,
       eax` at 0x5c60e3 compares a register with itself, so its jne falls through on this path): B's MonStats
       record (FUN_0055b7e0) byte +0xa0 + difficulty (Drain) must be over 0,
       and B must be evil (alignment FUN_006259b0 0). The reflected damage
       (record +8) is scaled by that Drain percent unless it is 100. Then,
       with A alive and A's owner (FUN_0058f0d0) alive or none, and the
       scaled damage over 0, leech = 20 % of it (`lea edx,[eax+0x14]` with
       eax = 0 from the alive test at 0x5c6152: the constant 0x14). With an
       owner, the owner is
       healed 50 % of it first (FUN_005c5f10, `heal_unit_life`: EAX amount in
       256ths, EBX unit; adds to stat 6 at most up to the unit's max life and
       returns what fitted) and the rest is reduced by it; A is healed
       the rest, the owner whatever A could not take; overlay 0x97 (151,
       FUN_00621e40) plays on A and on the owner. Returns 1 from step 4 on.
    d2d: `rules::iron_maiden_fine` (steps 1, 3, 4: the percent pick, the
    record's +8, 0x4021 and the class); a monster wearer's melee hit
    (ai.cpp, `Monster::reflect_pct` = calc1, states.cpp) sends it back on
    the monster as its own hit, its physical resisted there (res[0],
    `resisted_fine`), the get-hit as Thorns' 0x4021. The wearer rule is
    "hireling" (FUN_0063ee90 classes 0x10f, 0x152, 0x167, 0x230, 0x231), not
    "any pet": a skeleton or a golem is a monster, so calc1. +8 is what the
    struck unit's own events (its absorbs: Bone Armor, Energy Shield) and its
    reduction left: a melee hit's FUN_0057dbf0 runs FUN_0057c1e0 (they're in
    there, 0x57c2fc; called at 0x57dc43) as it stores the record, before
    FUN_0057d4f0's FUN_0057c6c0 (0x57d5c7) raises the striker's domeleedamage
    (0x57c7e3). d2d: a player's blow carries `reflect`
    and `Fight::hurt_side` sends it back after `Fight::absorb`
    (`test_iron_maiden`); a merc or pet has no absorbs, so theirs goes as the
    hit lands. Not ported: the leech tail for class 0x122.
  - **Item stats** use the same table (ItemStatCost itemevent1..2 /
    itemeventfunc1..2, row +0x48 / +0x4c and +0x4a / +0x4e; event ids in
    Events.txt order, 5 domeleedamage, 6 domissiledamage, 9 kill). When such
    a stat changes, FUN_0055b800 takes the hooks off for a new value of 0
    (FUN_005c0b50(2, key)); else, unless FUN_005c0be0(2, key) finds them,
    it calls FUN_0056e740 with node +0xc = key, +0x10 = 0, owner kind (+4)
    2 and key (+8), where key is the stat << 16 | its layer (0x55b897,
    0x55b8b9). FUN_005c0ad0 links each new hook at the head of the
    unit's list (+0x90, the next at +0x1c), and FUN_005c0c30 raises an
    event by walking from the head, so of the hooks on one event the key
    filed last runs first; a key already filed isn't filed again while
    its value stays over 0. The filing order: FUN_00626d40(unit, flags,
    callback, arg) makes the wearer's full list (unit +0x5c) with the
    callback at its +0x5c; FUN_006250b0, which adds a delta to a key on a
    list as FUN_00626920 pushes it up the parents, calls it when the
    stat's ItemStatCost +5 has bit 3. Hanging an item's list on its
    wearer (FUN_00627910 → FUN_00626e10) pushes the item list's entries
    up in array order, and a list's array is sorted by key (stats.md),
    so one item's hooks are filed stat by stat, layer by layer, smallest
    key first; across items, in the order their lists were hung. Taking a
    list off (FUN_006277f0 / FUN_006269f0) pushes the values back
    negated, and a key whose total reaches 0 loses its hook. So the walk
    runs, per event, the key filed last first: of one item, its largest
    key first; of two, the later hung item's own keys first. A list is
    hung again (its keys whose total had gone to 0 filed anew) by every
    stats-on (FUN_0055c2c0 → FUN_00627910) after a stats-off
    (FUN_0055c730 → FUN_006277f0): the requirements pass FUN_0055dbc0
    does both to each worn set piece, body slots 1..10, on every server
    move and a join; a level gained relinks every contributing item
    (FUN_0055f500: FUN_006277f0 then FUN_00627910, each in turn; it walks
    the inventory (+0x60) and takes type 4 units with a stat list
    (FUN_00625820) only, so the owner's full-set bonus list is never
    relinked and its keys stay where they were: `rules::relink_hooks`
    skips a prop with item -1). What
    comes off and goes on is the item's full list (FUN_006269f0 and
    FUN_00626e10 push its full array, +0x48), gems and set sub-lists
    merged by key, so a loaded item's keys file as one after a level,
    smallest first. The walk goes in the
    inventory list's order, which is the order items joined it
    (FUN_0063af20 links at the tail, +0x10; the walk FUN_0063b2c0 /
    FUN_0063dfa0 starts at +0xc), so worn items in the order they were
    last put on. A save's items (the join, a single-player start:
    FUN_0056b180 → FUN_0056a7e0 → FUN_005337f0 mode 0 → FUN_005335e0) go
    on one at a time in the file's order: FUN_00531210 puts a worn item
    through FUN_005606b0 (requirements skipped), which calls FUN_0055c2c0,
    and FUN_0055c2c0 hangs its list with FUN_00627910 (not for the weapon
    switch's slots 0xb / 0xc, which FUN_005606b0 leaves off). The items
    socketed in it are read after it (FUN_005335e0's second loop) and each
    goes in by FUN_00531210 case 6 → FUN_00562660, which calls FUN_0055c2c0
    with the holder as the list's owner (0x5627ed: EDX the gem, the stack
    argument the holder) and FUN_006276c0: the gem's list is hung on the
    holder's, which is already on the wearer, so the gem's keys are pushed up
    after the holder's own, gem by gem, each smallest key first. So of a
    loaded worn item the filing is its own keys, then each gem's; the same
    item put on again (FUN_0055c730 then FUN_0055c2c0) hangs one list with
    the gems in it and files by key. A set piece is put on again by the
    join's pass FUN_0055dbc0 (FUN_0055df00, 0x538146), whose last loop does
    that for each quality 5 body item in slot 1..10 order; FUN_0055c2c0 calls
    FUN_00663cc0 before FUN_00627910, so FUN_00663a20 has switched the
    piece's own set lists (sub-lists of its list) before the hang and they
    are filed with its own keys, by key. A set's bonus list (on the owner,
    not on an item) is made by FUN_00663b40 inside that same FUN_00663cc0,
    so before the piece's own list is hung: cleared (FUN_00627340), then
    FUN_00660120 adds its rows one at a time (FUN_0065fe10), each added
    value pushed up at once, so its keys are filed in row order, ahead of the
    piece's own keys and behind the items hung before the piece. After the
    join's pass the list is the one the highest-slot piece built, whatever
    was put on after it. FUN_0055f500's walk takes type 4 units from the
    inventory list only, so the level-up relink leaves the owner's set list
    alone. d2d: `game::gear_hung_props` (`test_gear_hooks_load`); V:
    `tools/emu/stats_hang_order.py` runs FUN_00626e10 for real (the entries
    pushed in array order through each parent, a gem on a hung holder after
    the holder's, a merged list as one key-sorted run). d2d's relink takes the items in `Character::items`' order, which is
    that list's (a placement appends), not the stamps'. A mercenary's
    items are traced in hireling.md "Its items' event hooks" (PR #1327).
    Not traced: what the corpse's load (FUN_0056a830) does. Each item handler below reads its value with
    FUN_00625500(unit, key >> 16, key) and gives 0 for a value under 1
    unless noted. "Wearer" is the first stack argument, "other" the second.
    d2d: what handlers 8, 9, 13, 14, 17, 18, 20, 21, 28 and 30 do with their values is
    `rules/items/item_events.hpp` (V: `tools/emu/item_events.py`, its
    `CASES` a handler, 500 on 2026-12-12, in `tests/item_events_cases.inc`,
    `test_item_events`); 31
    (item_reanimate, below) is the fight's own.
  - **The strike hooks' draws share one seed, so their order shows.** FUN_005c0c30
    runs the striker's hooks of event 5 / 6 (FUN_0057c6c0, 0x57c7e3) newest key first, and
    each handler draws on the wearer's seed (+0x20 / +0x24): Crushing Blow (stat 136,
    FUN_005bffc0) and Open Wounds (135, FUN_005bfe60) one step % 100 under the value
    (value over 0), the freeze (134, FUN_005bfc60) one step % 100 whatever its chance,
    Howl (112) a step & 127 (a monster, no champion / unique, value over 0), skill on hit
    (198, FUN_005c0470) a step % 100 for each layer (chance 1 or more, the record's flag
    0x20 set). Stun (FUN_0057aae0) comes after both walks. d2d: `rules::roll_hit_hooks`
    makes the draws in `Fighter::hook_order` (`Fight::hit_hook_order`: the filing's
    order) inside `rules::strike_hooks`, Crushing Blow and Open Wounds used there, the freeze,
    Howl and skills taken from `Blow::hook_rolls` by `Fight::item_hit_events`. A stored record
    (a do-2 skill's, Conversion's, Sacrifice's, Talon's first kick) draws none as it is built:
    FUN_0057dbf0 only files it (FUN_0057ca80), and FUN_0057d4f0 raises the events through
    FUN_0057c6c0 after its reach check (FUN_00622c40), so one dropped out of reach, or by a
    Conversion that takes (FUN_005d0350 returns before FUN_0057d4f0), leaves the seed alone
    (`Fight::resolve_hooks`). Nor does a blow at a unit that is no foe of the striker's (a
    converted monster): FUN_0057c6c0 asks FUN_00554200 first (0x57c6d5) and, the record
    without flag 0x1000, returns before both walks (0x57c6e1..0x57c6f5); d2d:
    `Target::takes_blow`, asked by `strike_hooks` for a swing, kick or missile. Oracle:
    `tools/emu/item_hook_order.py` (FUN_005c0c30 for real over node lists of the five
    handlers, `test_item_hook_order`).
    A skill on hit casts inside its hook: FUN_005c0470 calls FUN_005fdca0 (0x5c0536 /
    0x5c0558) or FUN_005fdd60 (0x5c0584) itself, which go through FUN_005fda80 to
    FUN_0056f7f0, and that calls the srvdofunc (table 0x7322b0) and makes the srvmissile
    before it returns. So the cast's draws on the wearer's seed come before those of every
    older hook in the walk, and the whole walk (FUN_0057c6c0) is before the blow's damage
    (FUN_0057cee0). An older Crushing Blow reads the life the cast left. d2d:
    `rules::strike_hooks` calls `Fighter::skill_hook` (`Fight::cast_in_hooks`) at the
    skill hook. Oracle: `item_hook_order.py --casting`, whose casts draw and hurt
    inside the walk (`test_item_hook_order`, `test_cast_in_hooks`).
    Not traced: PvP (the handlers draw on a player struck,
    d2d applies no freeze, Howl or skill on hit there, so draws none); a pet's or a
    Shadow's fighter has no `hook_order` (their gear hooks aren't modelled).
  - **8** item_howl (stat 112, FUN_005bfa10, domeleedamage /
    domissiledamage): other must be a monster (type 1) and not champion or
    unique (FUN_005a0180 mask 0xc); a roll FUN_00472210 (ECX wearer +0x20,
    the seed; EDX 0x80) under the value runs FUN_005ddd00 (ECX game, EDX
    wearer; other, 0x82, 0x14, 0x14), the Howl / Terror run (bugs.md 41)
    (0x5bfa38..0x5bfa88).
    FUN_00472210 is the step's low bits & (EDX - 1): the value is out of
    128. FUN_005ddd00's length is its fourth argument (0x5dddbf), 0x14
    here: 20 frames of Terror. d2d: `Fight::item_hit_events` /
    `Fight::howl_run` (`test_item_hit_events`).
  - **9** item_stupidity (stat 113, FUN_005bfaa0, domeleedamage /
    domissiledamage): a wearer, and other a monster (type 1); chance =
    5 x (wearer's level + 4 x value - other's level + 6), / 3 for event 6
    when above 0, held to 1..99 (0x5bfb04..0x5bfb33); a roll FUN_0045c390
    (the wearer's seed, 100) under it calls FUN_005c39c0 (ECX game, EDX
    wearer; other, level) with level (chance - roll) / 5 + 1, held to 1..20
    (0x5bfb5b..0x5bfb79). FUN_005c39c0 puts Skills.txt row 0x47 (Dim
    Vision) at that level: its +0x60 calc (auralen) over the difficulty's
    AiCurseDivisor (+0x1c, 0 none), up to six of its +0x54 stats with their
    +0x68 calcs, its +0x82 state, through FUN_005c35c0 with the record's +8
    set (not neutral, FUN_0056e2f0, FUN_005c3420, then special AI by state).
    The one 1.14d holder is MonProp druidhawk (the Raven, -1 in every
    difficulty), which its summon rolls as it's made (FUN_00573cb0).
    d2d: `rules::stupidity_level`, `Fight::pet_strike` (`test_item_events`,
    `test_summon_stats`).
  - **10** item_attackertakeslightdamage (stat 128, FUN_005bf720,
    damagedinmelee) / **11** (FUN_005bf7d0; no 1.14d ItemStatCost or
    Skills.txt row names 11, and the 11 calls to FUN_0056e740,
    0x55b897..0x5d929b, pass a number read from memory, no constant): when
    other's +0xc4 bit 2 (& 4) is set,
    a zeroed 0x70-byte hit record with result flags (+4) |= 0x4021, the
    value << 8 as lightning (+0x1c; 11: fire, +0x10) and hit class (+0x60)
    0x4d (11: 0x2d) goes from the wearer to other: FUN_0057c6c0(game,
    wearer, other, 1, record), then FUN_0057cee0(game, wearer, other,
    record).
  - **12** (FUN_005bf880; no row names it either): the same with the value
    << 8 as cold (+0x24), cold length (+0x30) 25, or 25 + 10 x (wearer's
    level - other's level, stat 12) when the wearer's is higher, hit class
    0x3d (0x5bf8d1..0x5bf947).
  - **13** item_damagetomana (stat 114, FUN_005bfbb0, damagedinmelee /
    damagedbymissile): a player wearer and a hit whose +0x4c is above 0;
    with mana (stat 8) under max (FUN_00625d60), mana becomes
    min(max, max(0, mana + FUN_00483360(hit +0x4c, value, 100))) and overlay
    0x98 (152, stealmana) plays on the wearer.
    Where events 1 / 2 / 5 / 6 run: FUN_0057c6c0 (its second stack argument
    1 for a missile) runs none for result flags with 0x20 or without 1
    (0x57c7a5..0x57c7af); a melee record raises 5 on the striker then 1 on the
    struck unit (0x57c7d8..0x57c7f3); a missile's only with hit flags 0x20
    (0x57c7b7), 6 (not with 0x80, a fan's side) then 2. Hit flag 0x20 is
    missile flag 1 (0x5ad893), which FUN_0064ac60 sets from the damage block's
    flag 1, which FUN_0064b860 sets when the missile takes a weapon share:
    SrcDamage (+0x12d) for a row with no Skill and no MissileSkill (+5 & 0x80,
    bit 15: the loader's descriptor at 0x662619), else the skill's SrcDam
    (+0x1a5) unless SrcDamage is 0xff. d2d: `MissileInfo::weapon_share`,
    `StruckBlow::struck_event`, `Fight::struck_events` (`test_item_struck_events`).
    ponytail: a MissileSkill monster missile's share (its firing skill's) and an
    area blast's (FUN_0057e090 -> FUN_005ad730) are taken as none.
  - **14** item_freeze (stat 134, FUN_005bfc60, domeleedamage /
    domissiledamage): chance = 5 x (4 x max(0, value - 1) - other's level +
    10 + wearer's level), with 6 off the wearer's level and the whole / 3
    (signed) when EDX (the event) is 6; held to 0..100. One LCG step of the
    wearer's seed (+0x20: lo x 0x6ac690c5 + hi) % 100 under the chance gives
    a freeze length (+0x34) of 25 + 2 x (chance - roll), held to 25..250, in
    a zeroed record that only FUN_0057c6c0(game, wearer, other, 1, record)
    takes (no FUN_0057cee0) (0x5bfc9b..0x5bfd75).
    The length is at most 225 (chance 100, roll 0): the 250 cap never
    binds. d2d: `Fight::item_hit_events` -> `frozen_armor_freeze`.
  - **17** item_manaafterkill (stat 138, FUN_005c0130, kill): a player
    wearer and a victim; with mana under max, mana becomes min(max,
    max(0, mana + value x 256)); overlay 0x98. Any non-zero value counts.
  - **18** item_healafterdemonkill (stat 139, FUN_005c0260, kill): a
    demon victim (FUN_0063e940); with life (stat 6) under max
    (FUN_00625d10), life becomes min(max, max(0, life + value x 256));
    overlay 0x97 (151, steallife). Any wearer type.
    Both fire as FUN_005a6920 raises event 9 on the killer (0x5a6aff, no
    record), after event 10 on the victim; a hit's kill raises the two in
    FUN_0057c6c0 with its record (0x57c945..0x57c970: result flags with 2
    and without 0x20), so a reflected record's kill (Iron Maiden's,
    thorns') raises none, and a monster's or a pet's kill raises it on that
    unit, which wears no gear (`Fight::KillRecord::none`, reanimate too).
    d2d: `Fight::kill_events`
    (`test_item_kill_events`), the merc's life for 18.
  - **19** item_slow (stat 150, FUN_005c0310, domeleedamage /
    domissiledamage): the value is held to 50 against a player, a champion
    or unique (FUN_005a0180 mask 0xc), a MonStats boss (FUN_0063e9f0(0,
    other)) or a hireling (FUN_0063ee90); to 75 against a superunique (mask
    2); to 90 against other monsters; other types give 0. It puts state 24
    (slowed) on other with FUN_0056e970 {wearer, other, skill 0, level 1,
    length 750, stat 67 velocitypercent = -value}, then sets stats 68
    (attackrate) and 69 (other_animrate) to -value on that state's list
    (FUN_006270b0) and refreshes other's pace (FUN_00623f50)
    (0x5c0347..0x5c044f). A superunique carries +0x16 & 8 too (FUN_005a09e0 0x5a0b61 ->
    FUN_005a0320 0x5a0375, before flag 2 at 0x5a4a99), so the 75 is
    only for the flag 2 alone. A Clay Golem carries it (aura event 27
    below). d2d: the gear's, `Fighter::item_slow` -> `Blow::slow` ->
    `Fight::land` (`rules::item_slow`).
  - **20** item_skillonattack / onkill / onhit (stats 195, 196, 198;
    FUN_005c0470; domeleeattack, domissileattack, kill, domeleedamage,
    domissiledamage): the skill is the layer >> [0x744304]+0xc6c, the level
    the layer & [0x744304]+0xc70, the value the chance. With no hit record,
    or one whose hit flags (+0) have 0x20, one LCG step of the wearer's seed
    % 100 under the chance casts it, if the skill has a row
    (FUN_0045c4b0). A row with flag bit 29 (+7 & 0x20, mask 0x6ce27c; its
    column was not traced) is cast only with an other, by other on itself:
    FUN_005fdca0 (ECX other, EDX skill; level, other, 0) at 0x5c0529..0x5c0536.
    Any other row is cast by the wearer: on other (FUN_005fdca0 ..., 1), or
    with no other at the wearer's own spot (FUN_005fdd60(wearer, skill,
    level, x, y, 1); x / y FUN_00648a00 / FUN_00648a10 of +0x2c)
    (0x5c04c8..0x5c0584).
    Where they're raised: event 7 (domeleeattack) by FUN_0057d4f0 on the
    striker once its stored record is found and FUN_00622c40 lets it reach,
    hit or not, after FUN_0057c6c0 and before FUN_0057cee0 (0x57d60d), the
    record's hit flags 0x20 (FUN_0057b7d0); FUN_0057d4f0's callers are the
    melee dos. None of FUN_005c0c30's 16 calls passes event 8
    (domissileattack), so in 1.14d a skill on attack goes with melee only.
    Event 9 with a hit's record (FUN_0057c6c0 0x57c970) rolls only for one
    with hit flag 0x20 (a weapon's, or a missile's weapon share); with no
    record (FUN_005a6920) always. d2d: `Fight::item_event_skills` from
    `Fight::hit` / `merc_strike` (195), `item_hit_events` (198, on
    `Blow::striker_events`), `kill_events` (196, `Fight::KillRecord`);
    `test_item_event_casts`.
  - **21** item_skillongethit (stat 201, FUN_005c05a0, damagedinmelee /
    damagedbymissile): the same skill, level and chance from the key; a hit
    record whose result flags (+4) have 4, and FUN_0045c3e0(wearer seed,
    100) under the chance; the wearer casts it on other, or at its own spot
    with no other, the last argument 0 (0x5c05f5..0x5c065a).
    d2d: `Fight::struck_events` for the player (a merc's gear when it is
    struck isn't asked).
  - The cast helpers, FUN_005fdca0 (ECX caster, EDX skill; level, target,
    flag) and FUN_005fdd60 (ECX caster, EDX skill; level, x, y, flag): 0 for
    no caster (or no target), when FUN_00554010 fails, or for a caster in
    state 0x36; FUN_005fda80 settles the target, then they hand the skill,
    level, target and flag to FUN_005717c0 / FUN_00571840 (net-packets.md:
    0x99 skill on a unit, 0x9a skill at x, y) and return 1.
    FUN_005fda80 needs the skill's ItemEffect (+0x16a) not 0, then settles
    the target by ItemTarget (+0x120): 1 the caster itself (Enchant); 2 up
    to 10 spots of the caster's subtile + its seed's low dword % 40 - 20 (x,
    then y), the first FUN_0064d870 finds open, else no cast (FUN_005fd850,
    Teleport); 3 a corpse within 10 of the caster (FUN_0056e390, filter
    FUN_0056e370), else no cast (Poison Explosion); 4 with no target the unit
    at caster +0xa0 when +0xc8 has 0x20000 (FUN_00553010; Bone Spirit, Fist
    of the Heavens). A row with +8 & 2 runs its start (FUN_0056f640), then
    FUN_0056f7f0(skill, level, 0, 1, flag): no test that the caster owns the
    skill, the town test, no cost, no delay; with the flag ItemEffect over 1
    is the do and a srvmissile is aimed through the target. ItemEffect 36
    (FUN_005d4db0: Nova, Frost Nova) is FUN_0056d400's ring centred on the
    target, the caster its owner (EDX at 0x5d4e53, the first stack word the
    target), none without a target; 151 (FUN_005ca260) is do 26's bolt with
    dx, dy = target - caster. With flag 0 a Nova is the caster's own ring.
    d2d: `Fight::item_cast` (`test_item_cast`; its ponytail lists what is
    approximated). The merc's self states go through `Fight::merc_add_state`. FUN_005c9480 registers a row's aura
    events (FUN_0056e740) on whatever unit casts, so the merc's Chilling Armor (Fortitude) answers a ReturnFire
    missile (`Fight::return_fire`) and its Bone and Cyclone Armor take from their pool in the state's stats
    (`Fight::absorb`; `test_merc_armors`). Energy Shield isn't taken.
  - **22** Bone Armor (FUN_005c6370, absorbdamage): its pool stat
    (record +0x54) takes the hit's physical (+8); at 0 the state goes.
  - **24** Energy Shield (FUN_005ca6c0): calc1 % of each damage type of
    DAT_006e30e0 (+8, +0x10, +0x1c, +0x24, +0x20; the flagged +0x38..+0x40
    only from a monster), mana (stat 8) taken 16 / calc2 a point; at 0 the
    state goes. Each field loses min(field x calc1 / 100, mana x 16 /
    calc2) (FUN_00483360 at 0x5ca7e1 / 0x5ca7f3): no cap on calc1 in the
    function; Skills.txt's calc1 is `min(edmn,95)`, so it never passes 95.
  - **25** Cyclone Armor (FUN_005c87a0): the pool takes fire, lightning
    and cold (+0x10, +0x1c, +0x24; FUN_005c8780 each). In that order:
    fire (+0x10), cold (+0x24), lightning (+0x1c), each only when above
    0; FUN_005c8780 (EAX the pool, in 256ths as the stat at skill +0x54
    holds it): a field at least the pool loses the pool (pool 0), else the
    field goes to 0 and the pool keeps the rest. It runs in event 0xb, so
    on the unresisted 256ths fields, before FUN_0057c1e0's flat MDR and
    resistances. Pool 0 after: the state goes (FUN_00639db0 / FUN_006277e0);
    else stat 0x54 (the client's shown share, MulDiv of skill +0x56's stat)
    is resent when it moves by 5 or more.
    d2d: `rules::absorb_blows` on each part's raw field (`cyclone_take`,
    then `elemental_fine`); V: `tools/emu/cyclone_armor.py`, 3000 records
    in `tests/cyclone_armor_cases.inc` (`test_cyclone_armor`).
  - **27** Clay Golem (skill 75, FUN_005c6760, damagedinmelee): item_slow
    (stat 150) as the golem holds it at layer 0, not the node's key; held to
    50 against a player or a champion / unique (FUN_005a0180 mask 0xc), to
    90 against other monsters; other types give 0. Then 19's state 24 with
    the same descriptor and stats 68 / 69 (0x5c6796..0x5c6819): on the
    striker of a landed melee hit (FUN_0057c6c0 event 1, 0x57c7a5..0x57c7f3),
    for 0x2ee frames. The put takes no MonStats npc and no MonStats2 row
    without isAtt (flags bit 9; 0x56e9cc..0x56ea08); a re-hit only moves the
    expiry and sets 68 / 69 anew (0x56ea87). The golem's own blows slow
    too: FUN_005c4470 (0x5c4686..0x5c46f2) hooks item_slow's ItemStatCost
    events (19, domeleedamage / domissiledamage) on it (`rules::item_slow`
    in `Fight::pet_strike`; V: `tools/emu/item_slow.py`).
    d2d: `rules::clay_slow`,
    `Fight::clay_slows`, `put_slow`; V: `tools/emu/clay_slow.py`
    (`test_clay_slow --clay-slow`).
  - **28** item_healafterkill (stat 86, FUN_005c01d0, kill): 18 without
    the demon test. d2d: `Fight::kill_events` (`test_item_kill_events`).
  - **29** item_restinpeace (stat 108, FUN_005c0770, kill): state 172
    (restinpeace) on the victim (FUN_00639db0(other, 0xac, 1)); it reads no
    value.
  - **30** item_skillondeath / onlevelup (stats 197, 199; FUN_005c0670;
    killed, levelup): 20's skill, level and roll, the skill only bounded
    against the Skills table ([0x744304]+0xba0 rows of 0x23c), no hit or
    row-bit test; the wearer casts it on other, or at its own spot with no
    other, the last argument 0. Event 10 (killed) goes on the victim, then
    9 on the killer, as a hit takes the life (FUN_0057c6c0 0x57c95e; also
    Sacrifice's price, FUN_005ce8e0's own record) or a poison does
    (FUN_005a6920 0x5a6aeb); the cast helpers read only the caster's room
    (FUN_00554010: +0x80), so a dying wearer casts. Event 12 (levelup), no
    other, after the refill: FUN_0057e510 (0x57e58a: once for a gain that
    moves the level, however many), the merc's FUN_0057e860 (0x57e979).
    d2d: `rules::death_level_cast`, `Fight::death_level_skills` from
    `Fight::die` (before the death mode), `levelled_up` and `merc_share`
    (`test_item_event_casts`).
  - **31** item_reanimate (stat 155, FUN_005c09e0, kill): other a monster
    not champion or unique (mask 0xc); FUN_0045c3e0(wearer seed, 100) under
    the value; from the wearer up the owner chain (FUN_0058f0d0) to the
    first player, else 0. It hooks event 0xd on other directly
    (FUN_005c0ad0, not through the table) with FUN_005c07a0, node +0xc =
    the key's low 16 bits (the MonStats row to raise), +0x10 and key the
    player's id (+0xc), owner kind 0 (0x5c0a5c..0x5c0a74). Event 0xd fires
    as the death ends: mode 0's end (0x5a72b0, no Ghidra function; table
    0x6e2260 row 0 +8) puts the unit in mode 12 (FUN_00553570), then
    FUN_005c0c30(ECX game, EDX 0xd, the corpse, 0, 0) at 0x5a72cd. Other
    sites firing 0xd not traced. FUN_005c07a0 (read in the decompile only) makes
    that row at the corpse's spot (FUN_005b2f20(x, y, row, 1, -1, 0x4a)),
    gives it the player as owner (FUN_0058f030), state 96 (revive) and 118
    (corpse_noselect), an event 7 at frame +1500 (FUN_005417d0), and puts
    state 173 on the corpse. Oracle: `tools/emu/item_reanimate_kill.py`
    (natively runs `FUN_005c09e0`, `FUN_005a0180`, `FUN_0045c3e0`,
    `FUN_005c0ad0`). d2d: `Fight::reanimate_roll` (player and merc gear,
    excluding champion/unique/superunique, summing stat 155 per MonStats
    row on the killer's own seed, attributing merc kills to the player) and
    `Fight::reanimate_rise`: a pet in no PetType list (`Pet::unlisted`: no
    cap, a warp leaves it), killself at 1500 frames (`test_item_reanimate`,
    `test_item_reanimate_kill`).
  d2d: `buff_events` (Foe::fired_by, damaged_by), `absorb` (Taken::physical
  / elemental).
- Built: `self_cast` (all of the above), `start_state`, `state_of`,
  `absorb`, `buff_events`, `buff_tick` (Blaze, Thunder Storm),
  `Monster::curse / cry` with `monster_states` (damage %, pace %, Iron
  Maiden, Terror, blindness) and their aurastats in `target_of`, Life Tap
  in `land`, Battle Orders' maxima in `update_fighters`, Redemption in
  `aura_pulse`, Conversion (st 32 / do 79), Leap / Dragon Flight /
  Telekinesis as spot skills, Grim Ward's totem, `Loot::put`; devctl
  `debug states`.
- **Thunder Storm** (do 29, FUN_005ca4d0): the cast puts the state on with
  the skill and level in stats 0x15e / 0x15f, a periodic skill run every
  perdelay frames while it lasts; each periodic run reads `last_id`
  (`FUN_006444a0`) and `Param7` (`FUN_005c8bc0`, record `+0x160`; 17) and
  calls `FUN_0056bd10(..., 0, 0, Param7, 3, last_id, 0)` which ORs filter
  `0xa783` (`kEnemies | kSkipTownRooms | kUnitFlag8 | kClearLine | kNotInTown | kUnitFlag4 | kMonsters | kPlayers`)
  and walks integer-subtile `Param7` (skipping all when `<= 0`, `0x56b80d`)
  via callback `0x56bcd0` (lowest unsigned unit id above `last_id`, wrapping
  to lowest). On a miss `FUN_005ca4d0` resets `last_id` to `-1` (`0x5ca60a`);
  on a hit `FUN_005ca470` rejects caster-in-town (`0x5ca482`) and
  target-in-town (`0x5ca492`) before spawning `srvmissilea` at the target's
  subtile and landing it immediately (`FUN_005adf10`), then stores
  `target->id` (`FUN_00644560`, `0x5ca5fd`). Oracle: `tools/emu/thunder_storm.py`
  (`tests/thunder_storm_cases.inc`); d2d: `Fight::buff_tick` (`states.cpp`),
  `tests/game/test_thunder_storm.cpp`.
- **Battle Command**'s aurastat1 item_allskills (1) adds to every skill
  while its state is on (World's `skill_level`).
- **War cries on allies** (hit 18, FUN_005ab0b0): the nova's missile
  reaching a unit FUN_00554de0 calls an ally gives it the state too
  (FUN_005d8290: the caster's auralen and level, aurastats FUN_005c6cc0).
  d2d: `merc_cry` (Shout's armor %, Battle Orders' life % on the merc),
  a pet's buffs (`Pet::bo_life`, its armor %), each as a missile of the
  nova crosses its subtiles (`Fight::missile_tick`, `missile_struck`).
- **Leap** (start 40, FUN_005d9d50; do 77, FUN_005da370): the point pulled
  back to aurarangecalc subtiles (FUN_005d9a10, FUN_006417f0), a free spot
  (mask 0x1c09, three tries) reached in a line (FUN_00645910, 0x804) within
  reach, state 0x12; at its first event it flies there (FUN_005d9f70: path
  type 9 at the class's run velocity, CharStats +0x41 << 8; a monster's
  MonStats Run, row +0x34, FUN_00451f80 -> FUN_00648690, which also drops
  path +0x38 to 0xf when the velocity differs from +0x7c; a frame moves
  velocity / 4096 subtiles, so Run / 80 cells; d2d: `Monster::leap_pace`,
  `leap_done`, `test_leap_pace`; not ported: the landing's 0x80 stamp; FUN_005da120's wait for a unit not
  yet there: Leap Attack's only, monster-ai.md), at the next it lands (FUN_005da120) and knocks back each
  monster within calc1 subtiles (result 9, FUN_0056bad0 from 0x5da443, a player leaper's only: x 0 and y 0, so
  FUN_0056b7e0 walks round the leaper's own subtile, dx² + dy² ≤ calc1² on whole subtiles, the place inside
  one no part; a calc1 of 0 or less knocks back nobody, 0x56b80d; `tools/emu/leap_knock_reach.py`,
  `test_leap_knock_reach`). d2d: `Fight::leap`, the landing in `Fight::hurt_side`. FUN_005d9a10 (EAX the skill) in subtiles: range =
  aurarangecalc; d = FUN_006417f0(caster, point) = (short + 2 × long) / 2,
  at least 1; over range the point becomes caster + (point − caster) ×
  range / d (C division, each axis). sx = point y − caster y, sy = caster
  x − point x, each clamped as −2 below −1, 2 above 1 (−1..1 kept). Three
  tries: the point, then (x + sx, y + sy), then (x − sx, y − sy) (from the
  pulled point); each: the nearest free spot to it (FUN_0064e7b0, the
  caster's size, 0x1c09), that spot free (FUN_0064d910, 0x1c09), the line
  from the caster's subtile to it clear (FUN_00645910 -> FUN_0064e260,
  0x804, no sizes) and FUN_006417f0 to it ≤ range. The first that passes
  is the landing; none, no leap.
- **Dragon Flight** (start 12, FUN_005c9030: the target within
  aurarangecalc, neither in town; do 52, FUN_005d7850): the flight is at
  once, to the free spot nearest the target (FUN_00554ea0), unless the
  level's Teleport (Levels.txt, FUN_0061db70 +4) is 0, or 2 without a clear
  line (FUN_006229f0, 0x804: FUN_00622920 with the caster's size,
  FUN_00620510's 2 for a player, and 2 at the point, 0x622a80); then the kick. `Level::teleport` holds the
  column (Acts 1–2: 1, Duriel's Lair 2); Teleport obeys it too.

### The rest (phase 6, part 5)
- Royal Strike's releases: **40** (FUN_005d5010: the count's missile
  standing at the target, its meteor). **37** (FUN_005d4e70 ->
  FUN_005d4150, Claws of Thunder's third) and **143** (FUN_005d4f40 ->
  FUN_005d4870) are not a unit scan. Each calls FUN_0059fa30 with flags 3
  (start at the target, aim relative) once per ring entry, stepping
  prgcalc entries (FUN_005d3da0; 0 falls through to aurarange at skill
  +0x64) while the byte offset stays under 0x100. The 64 offsets are the
  same list in both functions (radius about 30 subtiles), `kReleaseRing`.
  After each create, FUN_004efc20(0x118) reads that skill's Param2
  (+0x14c) and FUN_0064a710 stores it plus 1. 37 does that for every
  missile. 143 does it only when the missile row is 0x238. The path
  callback is FUN_005d40f0 for 37 (range capped at 77, path type 10 by
  FUN_00648cf0, then a straight route by FUN_00649970) and FUN_005d4680
  for 143 (the same cap and type, then a wobble it writes point by point).
  The 10 is the path type (collision.md "Path types"), not a velocity.
  FUN_005d4680's wobble: the heading starts at the direction (64 ways,
  FUN_00621dc0 -> FUN_0064fdc0) toward the path's target; a draw on the
  missile's seed (+0x20) picks the sign (odd +1, even -1), the next the turn
  (% 3 + DAT_00741b10, 2); each of the range's points turns the heading by
  turn x sign, steps two subtiles along its 8-way (0x745600, the steps
  0x6e32ac / 0x6e328c) and is written; after points 0, 15, 30 ...
  (DAT_00741b0c, 15) the sign flips and the turn is drawn again.
  d2d: `Fight::prg` caps the range at 77 and aims the row's own velocity
  straight at the offset; 143's fly `rules::wobble_route` (`Missile::route`,
  on the missile's own unit seed),
  checked by `tools/emu/wobble_route.py` (40 routes, test_release_ring).
  **41** (FUN_005d5080): prgcalc of them toward random points round the
  target. Its offsets are `seed % 0x28 - 0x14` on each axis, and a (0, 0)
  roll is stored as x = 0x14. d2d: `rules::release_spread_offset`
  (`Fight::prg`, `test_release_spread`).
- Do **60** (FUN_005c58b0, Bone Wall): a bonewall on the point, then two
  srvmissilea makers carrying calc2 / 2 (missile do 13 lays the rest).
  With P the first piece's spot (where FUN_0056d940 put it) and (dx, dy)
  = caster - P in subtiles ((1, 0) when both are 0): outside town and
  only when count = calc2 / 2 (C division) is above 1, one maker from P
  toward (P.x - dy, P.y + dx), the other toward (P.x + dy, P.y - dx)
  (0x5c5b04..0x5c5b96), each carrying the first piece's id
  (FUN_0064a710) and the count (FUN_0064a760). Missile do 13
  (FUN_005aeda0, table 0x73c768 + 13 x 4): while its count is above 0,
  on a frame whose move entered a new subtile (path +0x34 & 8, set by
  FUN_00650150 when it crossed one or more), with the first piece still
  there (FUN_00552f60), a piece at the maker's spot (FUN_0056d940,
  joined to the first one's group FUN_0058f030 / FUN_0058f100, its
  stats FUN_005c4470); only a piece made spends one of the count. Then
  it flies on (FUN_005ae1f0): Vel 12, Range 7 + 2 a level, it stops on
  collision (CollideType 8).
  d2d: `rules::bone_wall_makers` (V: `tools/emu/bone_wall.py`, 2000
  casts in `tests/bone_wall_cases.inc`, `test_bone_wall`) and
  `Fight::missile_tick`'s do 13 (`test_bone_wall_lay`).
  **62** (FUN_005c5d00, Bone Prison): twelve round the point (0x6e304c /
  0x6e307c: (-1,-4) (1,-4) (3,-3) (4,-1) (4,1) (3,3) (-1,4) (1,4) (-3,3)
  (-4,-1) (-4,1) (-3,-3)), each by FUN_005c5bc0: none on a spot in a town
  room (FUN_00620bb0 -> FUN_00463740 -> FUN_0061ab00), then FUN_0056d940
  (radius -1, then 4: the spot, else within 4, else none), its stats
  FUN_005c4470, MonUMod 15
  (FUN_005a4850), FUN_005b1990(.., 0, 9). The first made joins the owner's
  AI group (FUN_0058f030), the rest the first's (FUN_0058f030 /
  FUN_0058f100); each made piece faces the point (FUN_0064fdc0 from the
  subtile it got, FUN_006488a0). d2d: `rules::bone_prison`; tools/emu/bone_prison.py
  runs FUN_005c5d00 (0 of 20,028 differ, seeds 1 and 2, 2026-11-26).
  MonUMod 15 (partydead) hook 1, FUN_005a2d10, as a piece dies: its group's
  owner (FUN_0058f0d0); FUN_0058f380 walks that owner's minions only when
  the owner is a monster, each leaving the group and dying (FUN_005a2cc0:
  FUN_005a7e60 mode 0, no credit), then the owner dies too. So a later
  piece broken takes the whole prison down, and the first (its owner the
  Necromancer) falls alone. d2d: `prison_falls` (fight/pets.cpp), cited
  from the read, `test_bone_prison`.
- Do **115** (FUN_005c6a80, the vines): the summon at level calc2, state
  0x96. **116** (FUN_005c6ec0, Werewolf / Werebear): the aurastate for
  auralen frames (1000 + Shape Shifting), a second cast shifts back:
  FUN_0056c740(unit, state, 1) takes off every state of its group (3:
  wolf, bear, maul, feralrage, monsterset, delerium) the unit has, and
  with any off nothing goes on and FUN_0056f020 starts the delay; the do
  gives 0 (no srvmissile), so it pays nothing. Werebear on the wolf is a
  shift back too. d2d: `Fight::shift_back` in the SC cast;
  `test_skill_ready`. **120** (FUN_005c77c0, Feral Rage / Maul):
  the state, its count (stat 0xa9) up by one to calc2. **122**
  (FUN_005c7f10, Hunger): the hit, calc1 % of its finished physical more (d2d differs: [monster-skills-verified.md](monster-skills-verified.md)) and calc2 / calc3
  stolen. st **56** (FUN_005c7690) / **58** (FUN_005c7e00): the
  werebeast hits.
- Do **124** (FUN_005c8190, Armageddon / Hurricane): the state and a timer
  event (FUN_005417d0(5, FUN_004efc80 + frame): Skills +0x154, Param4).
  Event 5 (FUN_0056d790) runs the state's srvactivefunc (States.txt, the
  table 0x7322b0): 145 Hurricane (FUN_005c8380) strikes within aurarange,
  146 Armageddon (FUN_005c8520) lays its control row on a free spot within
  it (5 tries, 0x805); each run files the next Param4 frames on (8 / 20),
  and one in town takes the state off. **44** (FUN_005d6020,
  Blade Sentinel): a trap monster (FUN_005d5e10) sent to the point and
  back (FUN_00554ea0). **54** (FUN_005d7e10 -> FUN_005d7ce0, Blade
  Shield): a periodic skill, struck every perdelay (par3: 25) frames while
  the state lasts: every unit within aurarange (par4) passing aurafilter
  (FUN_0056b7e0, each by FUN_005d7c40) takes a hit at the skill's to-hit
  (FUN_006449f0, unless HitFlags bit 1), its MinDam..MaxDam (FUN_0056e170)
  and element (FUN_0056e0c0), plus the weapon's at SrcDam (FUN_0057b7d0,
  32 / 128), HitClass +0x1a5. **125** (FUN_005d1170, Wake
  of Fire's shot): its maker row toward the target. **95**
  (FUN_005cc4e0, Inferno Sentry's shot): a monster breath's do, the
  sentry's as any monster's (monster-ai.md, `rules::breath_step`): a
  flame each calc3 frames, the last at the first run at or past the
  end calc2 set, its mode held till then and its MonStats2 InfernoLen
  frames on (`Fight::pet_breath`).
- Built: those as `prg` 37 / 40 / 41 / 143, `summon` walls / vines /
  spirits, self casts 116 / 124 / 54 (`buff_tick`: Armageddon, Hurricane,
  Blade Shield), the werebeast melee (st 56 / 57 / 58, do 120 / 121 /
  122), Blade Sentinel (its row back and forth, missile do 20), Double
  Throw (weapons.txt missiletype, `Scene::thrown`), Wake of Fire's maker
  (missile do 31) and Inferno Sentry's flames on traps, Death Sentry's
  corpse blast (`corpse_blast`), pets in the crowd (walls block), devctl
  `debug unbuilt` (lists none). Not traced / not built: the shapeshifted
  look (the Druid keeps his) and the werebeast skills' form requirement,
  Rabies' spread, the walls' time (24 s published) and makers' pace,
  Armageddon's 5 spot tries, Blade Sentinel as a
  monster, Double Throw's toht, Vine Attack / the cyclers (the vines'
  published behaviour).

### Cast rate (FCR)

The "breakpoints" everyone quotes are emergent: game.exe stores a formula
and per-class base frames, not a table. What's stored:

- **Per-class base frames** in `data\global\animdata.d2` (570 304 bytes, 256
  hash blocks of `u32 count` then `count` × 160-byte records; each record is
  `char cofname[8]` + `u32 frames_per_dir` + `u32 anim_speed` +
  `u32 flag_count` + 144 bytes of flags). Read via
  `build/tools/mpq-cat/mpq-cat <mpq> 'data\global\animdata.d2'`. The SC
  (spellcast) frames for the 1.14d ship data, all HTH weapon-mode:

  | Class | cof | base frames |
  |---|---|---:|
  | Amazon (AM) | AMSCHTH | 20 |
  | Assassin (AI) | AISCHTH | 17 |
  | Barbarian (BA) | BASCHTH | 14 |
  | Druid (DZ) | DZSCHTH | 15 |
  | Necromancer (NE) | NESCHTH | 16 |
  | Paladin (PA) | PASCHTH | 16 |
  | Sorceress (SO) | SOSCHTH | 14 |

  The Sorceress "lightning family" cast (Charged Bolt, Nova, Lightning,
  Chain Lightning, Thunder Storm) is anim S1 not SC. `SOS1HTH` in the same
  file is also 14 frames — what matters for the port is the animation the
  skill's `anim` column names.

- **The formula.** `EFCR = FCR × 120 / (120 + FCR)` (integer truncated), the
  same diminishing return as `rules::effective_speed` in
  `components/rules/combat/combat.cpp:103`. Then

  ```
  frames_shown = ceil(base_frames × 256 / (256 + floor(256 × EFCR / 100)))
  ```

- **Traced in game.exe 1.14d** (2026-10-30, `tools/emu/cast_rates.py` runs it):
  - `FUN_00623f50` sets the unit's per-tick rate (+0x4c). Its cast branch
    (0x623fcb..0x624012) runs for a player's SC (mode 10), for a player's SQ
    whose skill has seqtrans SC, and for a monster's SC (`FUN_006216e0` is the
    test). It adds 100 to `FUN_00621740(unit, 2)`, caps the sum at 175, and sets
    the rate to the AnimData record's speed (+0xc) x that / 100, truncated, at
    most 0x7fff.
  - `FUN_00621740` reads the row at 0x6e8e3c (stat 105 faster cast rate, flag 1,
    factor 120; the neighbouring rows are IAS 93, FHR 99, FBR 102, FRW 96 with
    150): with the stat value v it returns 120 x v / (120 + v), truncated, when
    v is not 0. So the effective FCR stops mattering at 75: FCR 200 already
    reaches the 175 cap (speed 448 of 256).
  - A player mode is stepped by the client tick `FUN_00463390`: `FUN_006217c0`
    asks whether it is over, `FUN_00623e00` takes a step if not, and
    `FUN_006217c0` asks again; yes ends the mode. For a plain animation (+0x30
    empty) it is over when current + speed >= +0x48, which `FUN_00624390` set to
    the AnimData frame count x 256 (0x624473); current starts at 0 for SC (the
    start-frame function `FUN_00623b10` returns 0 for it). So the last step is
    skipped: a plain cast lasts ceil(256 x frames / speed) - 1 ticks, at
    least one. A sequence is over when its countdown (+0x48) is <= 0
    (`FUN_00621260` sets it to the sequence's step count x 256, 0x62129a):
    ceil(256 x steps / speed) ticks, no minus one (see the Lightning notes).
  - The sequence's step (`FUN_00623e00`, +0x30 set) moves the position (+0x38,
    from 0) and takes the countdown down by +0x3c, which the cast branch sets to
    the same speed as +0x4c; `FUN_00621210` -> `FUN_00663410` reports the
    events of the steps passed. Lightning / Chain Lightning (sequence 12, 19
    steps, event 1 on step 7, SC frames) last ceil(256 x 19 / speed) ticks:
    19/18/17/16/15/14/13/12/11 at FCR 0/7/15/23/35/52/78/117/194 for speed 256,
    the published Lightning table. Port: `rules::cast_sequence_ticks`,
    `Fight::set_pmode`'s SC branch (Skills.txt `seqtrans`, record +0x12, as
    `FUN_006216e0` tests it); `tests/test_cast_sequence.cpp`. The frames are
    drawn spread over the hold, not step by step.
  - Checked: `tools/emu/cast_rates.py` runs the cast branch and the end test on
    game.exe for FCR 0..400 at AnimData speeds 208 and 256 and the SC frame
    counts below; `test_combat --cast-rates` prints d2d's in the same form and
    the two match. The tick counts are the published tables' (Sorc 13/12/11/10/9/8/7
    at 0/9/20/37/63/105/200; Amazon 19/18 at 0/7; Assassin 16/15 at 0/8, 9 at 174).
  - Not traced: the code that picks the SC animation for each skill (Skills.txt
    `anim`, +0x10), the client's other tick path for a monster's cast, and
    negative FCR (the formula as written gives a negative effective value; d2d keeps v).
  - D2MOO's `Units.cpp` (MIT; its functions carry these 1.14d addresses) reads the
    same: the 120-factor table, the 175 cap, the speed product and the two end tests.

- **Verification.** Running the formula against `SOSCHTH` base = 14 sweeps
  through breakpoints `[0, 9, 20, 37, 63, 105, 200]` matching the community
  Sorc SC numbers exactly — that's what proves the formula is right (the
  breakpoints are 1-frame drops of `frames_shown` across FCR 0..300).
  Per-class emergent breakpoints for reference (FCR value → resulting
  frame count):

  | Class | Base | Breakpoints (FCR → frames) |
  |---|---:|---|
  | Amazon | 20 | 0→20 7→19 14→18 22→17 32→16 48→15 68→14 99→13 152→12 |
  | Assassin | 17 | 0→17 8→16 16→15 27→14 42→13 65→12 102→11 174→10 |
  | Barbarian | 14 | 0→14 9→13 20→12 37→11 63→10 105→9 200→8 |
  | Druid | 15 | 0→15 9→14 19→13 32→12 54→11 86→10 152→9 |
  | Necromancer | 16 | 0→16 9→15 18→14 30→13 48→12 75→11 125→10 232→9 |
  | Paladin | 16 | 0→16 9→15 18→14 30→13 48→12 75→11 125→10 232→9 |
  | Sorceress | 14 | 0→14 9→13 20→12 37→11 63→10 105→9 200→8 |

- **Port.** Nothing lives as a "breakpoint table": `rules::cast_ticks`
  (combat.hpp) times a plain cast by FCR; a player's GH and BL hold
  `get_hit_ms` / `rules::block_ticks` (combat.md "Hit recovery: the length"). The table above counts `frames_shown` of the older formula, which
  assumes AnimData speed 256: there it is one more than the ticks a cast takes (the
  end test above). The Druid's SC runs at speed 208, so its row does not hold:
  `cast_ticks(15, 208, 0)` is 18 ticks at 0 FCR, not 14.

### Skill accessors and the passive refresh (work package 00643690)
Cited from the decompile (no oracle run); re-check with
`python3 tools/ghidra/fn.py <address>`.

- **FUN_00643690**(skill id) -> the skill's `passivestate` (record +0x94,
  short): 0 when the id is outside `[0, [0x744304]+0xba0)`, the record
  pointer (`+0xb98 + id*0x23c`) is 0, or the short is below 1. Callers:
  FUN_0056dfa0, FUN_00570080, FUN_00646fd0, FUN_00647110 (each then sets
  that state on the unit with FUN_00639db0).
- **FUN_00639db0**(unit, state, on): does nothing unless `0 <= state <
  [0x744304]+0xc4` (the States.txt count); then FUN_00625a70 (the state bit
  in the unit's state words, plus its dirty bit) and FUN_0064c040 (once per
  unit, flag 0x2000 at unit +0xc4: links it through unit +0xe0 into the list
  head FUN_00619f90 returns; asserts on a null unit). Callers:
  0045d705/19/2d, 0046df40, 004c2180 and the four skill functions below.
  d2d: reads the same, cited from the decompile, no oracle run. `ai.hpp:412` and `ai.cpp:1572` cite the call for
  state 0x76 / 0xc, and `FUN_00625a70`'s bit is cited by
  `tools/emu/freeze_rules.py:249`. d2d has no one function for the
  bounded set; each caller writes its flag.
- **FUN_00643910**(list) and **FUN_006438f0**(node): both are `p ? p[+4] : 0`
  (byte-identical bodies). A skill list header's +4 is the first node
  (FUN_00647110 reads `list+4` too), a node's +4 the next one. FUN_0056dfa0
  walks `for (n = FUN_00643910(*(unit+0xa8)); n; n = FUN_006438f0(n))`
  (the header pointer at unit `+0xa8`, tested non-null first). Callers
  of 006438f0: 004a9a90..004a9df0 (five), of 00643910: 004c7990, 0053c5d0,
  0056dfa0, 00575900, 005eb970. d2d: **not ported** (the shadow oracle only
  stubs them, `tools/emu/shadow_master.py:350`).
- **FUN_00643ce0**(node) -> `*(short *)node[0]`: the skill id, i.e. the
  first short of the node's record pointer (record +0), 0 for a null node
  (a node with a null record would fault: no check). The body reads only
  its one parameter; the file-name / line arguments Ghidra shows at call
  sites (`".\PLAYER\PlrMsg.cpp"`) are not used by it. Callers include 00461180,
  00462560..00462c20, FUN_0054c0e0 (PlrMsg.cpp lines 0x1209 / 0x120e) and
  FUN_0056dfa0. d2d: **agrees**, combat.md:452 already reads it as the id.
- **FUN_00646d60**(unit, skill): the outline is in "Passives and masteries"
  above. Guards: skill in `[0, +0xba0)`, record non-null, `passivestate`
  (+0x94) in `[1, +0xc4)`, and FUN_00643810 (unit in EAX, skill in ESI: the
  unit's +0xa8 list entry with that id, flag +0x3c clear, preferring the base
  entry +0x34 == -1, else the higher +0x28 level) non-zero. If the record's
  +0x80 is below 1 or that state is **not** on the unit (FUN_00639df0):
  level = FUN_006442a0(unit, entry, 1); FUN_00643620(level) (unit and state
  in EDI / EBX; argument 0 removes the passivestate's stat list, non-zero
  finds or creates it) returns 0 for level 0, and then the function returns;
  if stat 0x15f already equals the level -> return.
  Else for up to 5 slots, stop at a passivestat short outside
  `[0, [0x744304]+0xbd4)`: value = FUN_00646ca0 (calc +0xa4+4k, skill,
  level), layer = passiveitype (+0x96), or 0 when that is below 1;
  FUN_00627150 sets it in the list. Then stats 0x15e = skill, 0x15f = level
  and FUN_00639e30(unit, passivestate, 1). If the +0x80 state **is** on, the
  tail FUN_006256b0 -> FUN_006277e0 + FUN_00626cd0 removes the passivestate's
  list. d2d: **agrees** with skills.hpp:528-537 and skills.md:674; this adds
  the invalid-stat break, level 0 removing the list, and the removal while the
  aura state is on.
- **FUN_0056de40**(unit in ECX) (37 bytes): refreshes that unit's passives,
  then, when it is a player, rebuilds pet limits. The asm (0056de40..0056de64)
  saves ECX and calls FUN_00646f20 with the unit on the stack (the callee
  pops it: both exits pop once and return). A null unit, or a type dword
  (`+0`) other than 0, returns after that refresh. A player calls
  FUN_00554010 (ECX = the unit; it returns the dword at unit `+0x80`, and
  asserts line 0xa29 on a null) and tail-jumps to FUN_00575900 with that
  dword in ECX and the unit in EDX. FUN_00575900's decompiled body does not
  read ECX. It walks the player's skills and sets each PetType row's max
  (pet-ai.md). FUN_005d8290 calls it at 0x5d83c7 with the unit that just
  received the aura state: its EDX, stored at `[ebp-4]`, loaded into EBX,
  then into ECX. Eight other call instructions: 0x532f15, 0x534622,
  0x54be5a, 0x56a7be, 0x583be1, 0x583c5a, 0x5c9468, 0x5d8f38. d2d: **not
  ported**. The aura-state cites (ai.cpp, fight.hpp, missiles.cpp) stop at
  FUN_005d8290. Passives are derived on read (`rules::passive_stats`).
- **FUN_0056dfa0**(unit, in ECX): for every node of the list at unit +0xa8
  (FUN_00643910 / FUN_006438f0): id = FUN_00643ce0(node); if
  FUN_00643690(id) > 0, FUN_00639db0(unit, passivestate, 1) then
  FUN_00646d60(unit, id). So for each node whose FUN_00643690 value is
  above 0 it turns that passivestate on and refreshes that skill, with no
  check of the level (the only loop in the function; nodes with 0 are skipped). Called from FUN_0054c0e0 (its
  unit `+0x10 == 0x11` branch, after FUN_0053fdf0 and before the max life /
  mana / stamina stats are written back and state 0x36 is set then cleared;
  `tick.cpp:572` cites it) and FUN_0055b800. d2d: **not ported**: d2d
  derives passives on read (`rules::passive_stats`, skills.hpp:528) and
  does not replay this refresh; whether that differs in play is untested.
- **FUN_00647110**(unit, skill) -> list entry or 0: 0 for a null unit, a
  skill outside `[0, +0xba0)` or a null record. Sets the passivestate on
  (FUN_00643690 + FUN_00639db0). Walks the unit's list (FUN_00620150): an
  entry for that record with +0x34 == -1 (a base entry) gets level +0x28
  += 1 only while the level is below FUN_004aa8b0() or the unit is a
  monster (`unit[0] == 1`), then FUN_00646d60 and returns it. Else, when the
  unit has a list header (+0xa8): a new 0x40-byte zeroed node from
  `".\SKILLS\Skills.cpp"` line 0x539: +0 record, +8 mode = record +0x11 for
  a monster, 0x10 for a player-type unit (`unit[0] == 0`) of class 6 given
  skill 5, else record +0x10; +0x28 level 1, +0x34 -1, +4 next 0; appended
  at the tail (or as the first node when `header+4` is 0), then
  FUN_00646d60. No header: 0. d2d: reads the same, cited from the decompile,
  no oracle run, on the new node's level 1, mode and tail append (`pets.cpp:942`, pet-ai.md:269, throw.md:30). Not in
  d2d: the +1 on an existing base entry (capped for a player) and the
  class 6 / skill 5 mode 0x10 case; `shadow_give` sets the level directly.
- **FUN_00646fd0**(skill, drop_level): the removing twin of FUN_00647110.
  The unit comes in EBX (Ghidra shows `unaff_EBX`; the asm was not read, so
  the register use is cited, not proven). With a list at unit +0xa8 and a
  first node: passivestate (FUN_00643690) off (FUN_00639db0(unit, ps, 0)).
  The list header holds three selected-skill pointers: +8 (cleared with
  FUN_00643bc0(unit, 0, -1)), +0xc (FUN_00643c50(unit, 0, -1)) and +0x10
  (zeroed); each is cleared if it is the base entry (+0x34 == -1) of this
  skill, **whether or not the level then reaches 0**. Then it finds the base
  entry in the chain: with `drop_level` 0, or when `+0x28 -= 1` leaves less
  than 1, the node is unlinked and freed (FUN_0040b480, Skills.cpp line
  0x4ac); finally FUN_00646d60 refreshes the passive. d2d: **not ported**.
  Callers: 006470f0, 00647280.
- **FUN_00570080**(player, skill) -> 1 when learned: spends skill points.
  Guards as above (skill in range, record non-null). Cost 1, or when record
  +0x170 is not -1 the calc at that offset (FUN_00646ca0; level from
  FUN_006442a0 on the current entry, 0 when there is none; +0x170 is likely
  `skpoints`, unconfirmed). If stat 5 (the unspent skill points) is at least
  the cost: stat 5 -= cost (FUN_006272b0), FUN_00647110 grants the level,
  FUN_00646f20 refreshes all passives, and for a player-type unit
  (`unit[0] == 0`) FUN_00554010 and FUN_00575900 run. On success it calls
  FUN_005531c0(0xd73) and FUN_0053c4a0, then sets the passivestate on and
  FUN_00646d60, and returns 1. When FUN_00647110 returns 0 the stat 5 cost is
  given back and the result is 0. d2d: **not ported** (grep of
  `components/` and `apps/` for 00570080 finds nothing).

### Stat-list helpers and skill starts (work package 0056e520, cited)

- **FUN_00627150**(list, stat, value, layer) (32 bytes): `if (list != 0)
  FUN_006270b0(list, stat, value, layer)`. A null-safe SetStat on a stat
  list; FUN_006270b0 finds the stat's entry (FUN_00624b90) or, for a
  non-zero value, creates it (FUN_00624c80), stores `value` at entry +4
  (value 0 deletes the entry, FUN_00624d10), and returns 0 when nothing
  changed. Used by 80+ callers (game-calls.tsv `grep 00627150`). d2d:
  agrees with the "set, not add" reading in drops.md:193 and
  objects.md:81 (no code port needed).
- **FUN_0056e520**(unit in ECX, value in EDX) (83 bytes,
  `.\SKILLS\Skills.cpp`): makes a stat list with FUN_006251f0(owner 0,
  kind 4, no length, the unit's type and id; type 6 / id -1 for a null
  unit), links it with `d2d_rules_socket_props(unit, list, 1)`,
  sets **stat 0x44 (attackrate) = value** (FUN_00627150) and calls
  FUN_00623f50 (the rate recompute, whose body asserts `.\UNITS\Units.cpp`)
  with the unit, the Skills.cpp file and line 0x12ab (three pushes at
  0x56e55f..0x56e569; FUN_00623f50 ends `ret 0xc`). Callers: Dragon Tail's kick
  start FUN_005d7090 and Bash's start FUN_005d7ea0, both before the
  to-hit roll (FUN_0057ec10). The list's flags 4 make it temporary: hanging
  it sets flag 2 on the unit's list (FUN_00626e10), and SetMode
  (FUN_00624690) runs FUN_006272e0 when the mode changes, which frees every
  flags-4 list on the unit and clears that flag. The start runs after its
  mode is set (the mode entry FUN_0057fef0: FUN_00553570, which is
  FUN_0057c980 then SetMode, before FUN_0056faf0 -> FUN_0056f640 runs the
  srvstfunc), so the attackrate holds for the mode the skill plays and comes
  off at the next. Oracle: `tools/emu/skill_start_attackrate.py` (this
  function and both starts up to their call of it). d2d:
  `rules::start_attack_rate`, added to the swing's SIAS in `Fight::set_pmode`.
  This function does not free the list itself; SetMode does, at the next
  mode change (above).
- **FUN_004c7be0** (83 bytes) is the same body with line 0x9e5 (the client's
  list). Callers: cltstfunc 27 FUN_004c7cf0 (table 0x727a90 + 27 * 4; cltcalc1,
  +0x114, at the skill and level; Skills.txt: Double Swing only) and cltstfunc 9
  FUN_004f26d0 (the row's Param4, +0x154, or 0 for an id outside the table; the
  sites 0x4f26f3 / 0x4f2706; Dragon Tail only, -40). The Bash family has no
  cltstfunc, and the server's flags-4 list is not queued for the client (FUN_006270b0
  queues only on a list with flag 0x80000000), so only Dragon Tail's rate is on both
  units. Its client effect on sounds is nil (no stsounddelay or weaponsnd on its row).
  Oracle: `tools/emu/client_attackrate.py`. d2d: not ported as a list; the draw
  rate of KK (apps) is not traced here.
- **FUN_0056ff10**(unit in EDI, skill in the stack arg; only caller
  FUN_005701b0) (354 bytes): returns at once unless the Skills record
  (stride 0x23c at tables +0xb98) has flag +4 & 0x20 and a valid
  `aurastate` short (+0x80, below the States count at +0xc4), and the
  unit has a level (FUN_006439f0 entry, FUN_006442a0(unit, entry, 1) > 0).
  If record +5 & 0x80 is clear: state +0x80 on (FUN_00639db0), find or
  create the state's list (FUN_006256b0 / FUN_006251f0 kind 0), tag it
  with the state (FUN_006252d0), skill (FUN_006260d0) and level
  (FUN_006260f0), link it (`d2d_rules_socket_props`) and set **stats 0x15e
  = skill, 0x15f = level**. If +5 & 0x80 is set it calls
  `d2d_ai_castable(skill, level, 1, 0, 0)` instead. Both end in
  FUN_0056cda0(skill, level, 1). d2d: **not ported**; the 0x15e / 0x15f
  pair agrees with the passive refresh above (FUN_00646d60).
- **An aura's pulse** (FUN_0056cda0 / FUN_0056ce70, on Skills.txt +4
  flags 0x40 or 0x20): perdelay (+0x128, a calc) at the skill's level,
  under 6 taken as 5, and unit event 8 (9 for FUN_0056ce70) armed at
  `((frame - 1 + d) / d) * d + 1`, frame the game's +0xa8: the first frame
  after now that is 1 more than a multiple of d. Event 8's handler
  (FUN_0056fcb0, slot 8 of 0x6e2490) casts the aura (`d2d_ai_castable`)
  and arms the next the same way, so every aura of one perdelay pulses on
  the same frames however apart they began; the aura's start
  (FUN_0056fc50) casts at once. FUN_0056cd50 is the same sum for the
  states a pulse puts (FUN_005cf010 lasts it to the next pulse + 1). Every
  1.14d aura's perdelay is 50; the Druid spirits' auras and the masteries
  have none, so 5. d2d: `rules::aura_next_frame`, `Fight::aura_due`.
  Nothing in that loop asks where the players are: the walk
  (FUN_005414d0 -> FUN_00541060) runs every node due that frame, the
  dispatch FUN_005a7f80 sends event 8 straight to its handler (byte
  0x5a7fed is 0: no state gate), and FUN_0056fcb0's skill-id branch
  (0x56fd67..0x56fe26: the aura's state and its 0x15e / 0x15f, then the
  cast at 0x56fe0d and the arming at 0x56fe1b, the cast's answer
  untested) has no room or distance input. Event 8 is dropped by
  its own re-arming, the handler's failures, FUN_0056f640 (0x56f7c3),
  FUN_0057f330 (0x57f374), the dead-mode start FUN_005a7390 (0x5a73be),
  the skill/aura switch FUN_005701b0 (0x570306), Revive's FUN_005c5430
  (0x5c5587), or with all of a unit's events at its init or
  monster_free (FUN_00540ee0); none of the 141 FUN_00540e60 callers
  depends on distance, the room or the AI. So a boss pulses on its grid while no
  player is near, as long as its unit lives: a server room1 goes only in
  FUN_0052d240 (every 12th frame), past 10 sweeps without a player
  (FUN_0061a790), so a room left is up at least 120 frames, and a portal's
  pinned room for good (drlg.md "Freeing"). d2d skips a boss no player is
  within 30 of, and keeps a left level's monsters whole; one back in reach
  pulses next on its grid (`Fight::monster_auras`' `late`), not on the
  frame it came back. `tools/emu/boss_pulse_range.py`,
  `test_boss_pulse_range`. Not modelled: a unit of a freed room remade
  (FUN_005424f0) and when its aura starts again; d2d has no remade units
  (drlg.md's ponytail on unit storage).
- **The gear's auras** (item_aura, stat 151; traced 2026-12-15). The
  unit's stat callback FUN_0055b800 (ItemMode.cpp; ECX game, EDX unit,
  stack item, key = stat << 16 | layer, old, new) has case 0x97: a new
  value above 0 calls FUN_005bf510(unit, the item's unit id (+0xc), the
  layer = the skill, the new value); 0 calls FUN_005bf5d0(unit, item id,
  skill). FUN_005bf510 (FUN_0055b800 is its only caller) takes a row with the aura flag
  (+4 & 0x20, mask 0x6ce27c) and an aurastate (+0x80) under the States
  count: it drops the unit's event 9 keyed by that item id
  (FUN_00540e60(9, id)), arms a new one at FUN_0056cd50's frame for that
  level (`FUN_005417d0(9, frame, id, skill)`, 0x5bf59c) and, when the row
  has **`immediate`** (+5 & 0x80, mask 0x6ce284: Skills.txt flag bit 15,
  the loader FUN_00613f80's column entry at 0x6154dc, type 0x1a), casts at
  once (`d2d_ai_castable(skill, value, 1, 1, 0)`, 0x5bf5bc). In 1.14d
  Might, Concentration, Defiance, Fanaticism and Vigor have it; Holy Fire,
  Holy Freeze, Holy Shock, Sanctuary, Conviction, Meditation, Thorns,
  Cleansing and Redemption don't. FUN_005bf5d0 clears the aurastate
  (FUN_00639db0(unit, state, 0)), unlinks and frees its list, and drops
  the event. Event 9 is slot 9 of both event tables (player 0x6e1810 + 0x24,
  monster 0x6e2490 + 0x24: FUN_0056fe40 in each), so a merc's gear works
  the same. FUN_0056fe40 (ECX game, EDX unit, stack item id, skill): with
  the aurastate in range and the unit not dead (FUN_005541b0: a player in
  mode 0 or 0x11, a monster in 0 or 0xc), the level is FUN_00625480(unit,
  0x97, skill), every item's value at that layer summed; above 0 it casts
  (`d2d_ai_castable(skill, level, 1, 1, 0)`, the aura's do function as
  the player's own aura's) and re-arms (FUN_0056ce70, called from here
  alone, with a = the item id); otherwise, or when dead, it drops the event
  (FUN_00540e60(9, id)) and the aura stays off until the stat changes again.
  The 1.14d items with it: Azurewrath (Sanctuary) and the spawnable
  runewords (Bramble, Doom, Dragon, Dream, Edge, Exile, Faith, Beast,
  Hand of Justice, Harmony, Ice, Infinity, Insight, Last Wish, Lawbringer,
  Phoenix, Pride); Plague's Cleansing is on a row not enabled. d2d:
  `rules::item_auras` (the summed level a skill), `Fight::gear_auras_worn`
  (Hero::gear_auras, the player's and the merc's, armed on a new skill or
  level, cast at once with `immediate`), `Fight::gear_aura_pulse`
  (dropped while its holder is dead, armed again when it lives), and
  `Fight::auras_of` (their effects as the holder's own aura's, from the
  first cast: at once with `immediate`, else the first pulse;
  `gear_aura_states` their look); a kill by the merc's pulse is the
  merc's (`merc_blow`), and the merc's enemy aura puts its passivestats
  on the merc (`merc_aura_passives`); test_gear_auras. The callback's item
  is the owner of the list that pushed the change (FUN_00626e10 and
  FUN_006269f0 pass the list's +0x44 down FUN_00626920 to FUN_006250b0),
  so each item has its own event: two items with one aura pulse twice,
  both at the summed level; one taken off while another keeps the sum
  above 0 re-arms its own event, which goes on pulsing; a level gained
  (FUN_0055f500: each item off, then on) re-arms each. d2d: one
  `Hero::GearAuraEvent` an item (`Fight::gear_aura_changed`,
  `gear_auras_relinked`). A merc's level-up relinks nothing (FUN_00572840
  calls no relink). A merc's Redemption (Phoenix) walks the corpses from the
  merc on its seed, its life and mana up (`Fight::redemption_pulse`).
- **An enemy aura's mana** (FUN_005cf3a0, do 66; FUN_005d0e90, do 82, the
  same): the cost is FUN_00644b10 (Sanctuary's: mana 1, manashift 8, one
  point; every other do 65 / 66 / 81 / 82 aura costs 0). The party's list
  (the aurastate +0x80 with passivestat1..5, +0x98 / +0xa4, through
  FUN_0056b740 -> FUN_005cedc0) is made for a non-player caster
  (FUN_0044be50: the unit's type) or one with the mana; the targets' list
  (auratargetstate +0x82 with aurastat1..6, +0x54 / +0x68) only when +0x82
  is a state and the caster has the mana. The cost is paid (FUN_0056c110)
  and nomanaregen (state 0x55) put on only when FUN_005cedc0 counted a
  unit given the target state (+0x40 of the callback's record); otherwise
  0x55 goes off. Sanctuary has no auratargetstate and no passivestats, so
  its pulse never pays and never applies its aurastat1..3
  (item_undeaddamage_percent, item_undead_tohit, skill_bypass_undead):
  read, not run. Redemption's callback is FUN_005d0d70; the rest of do 66
  share FUN_005cf2a0. d2d: `Fight::aura_pulse`.
- **FUN_005a2d80** (124 bytes, no caller in game-calls.tsv, so reached
  through a table or pointer): reads stats 0x15 and 0x16; when 0x16 > 0
  and the unit's class id (+4) is not 0x10f, sets stat 0x15 = max(0, s15
  - 1 + s17) and 0x16 = max(0, s16 - 1 + s18) in the unit's list for flag 1
  (FUN_00625760). Stat names by ItemStatCost row (21..24 = min / max /
  secondary min / max damage) are not checked here. d2d: not ported.
- **FUN_005a23d0** (339 bytes; caller FUN_005a2530, the Cursed boss mod):
  per enemy (FUN_00554200) in the area, with Skills record 0x42 (Amplify
  Damage, stride 0x23c, so the record at +0x9378; its state short at
  +0x82 and its five passivestat-style stat shorts from +0x56 are
  range-checked): two FUN_00646ca0 calls evaluate the record's
  calcs (+0x60, +0x68) for the level (results feed the put-state's
  length / level in registers), `d2d_states_put_state` puts the curse,
  and each of 5 stat slots (short +0x56+2k, calc +0x6c+4k) with a valid
  stat and a non-zero calc is **set** into the new list
  (FUN_00627150). d2d: **agrees** with monster-ai.md "Boss mods in the
  hit"; the set-not-add per slot and the five-slot cap are the details
  this adds.
- **FUN_005c3de0** (320 bytes; caller FUN_005c3f20, Confuse): after the
  FUN_005c3d50 test, `d2d_states_put_state` puts the curse from the skill
  descriptor (param_2: stat ids at +0x20..+0x30, five slots, each valid
  stat set to FUN_005c3540(+0x38+4k) when non-zero); if descriptor +0xc is
  non-zero it re-rates the unit with FUN_00623f50 (call site asserts
  `.\SKILLS\SkillNec.cpp` line 0x3d7); then FUN_005543b0(1) (alignment 1),
  FUN_005b1990(0, 9) (list 9), FUN_00573090(0) (kind 3, per
  monster-ai.md) and event 10 at `now + length` (FUN_005417d0).
  d2d: **agrees** with monster-ai.md "Confuse and Attract"; the
  FUN_00623f50 re-rate is the new detail (d2d does not model it).
- **FUN_005d7ea0** (Bash start, 536 bytes): before the roll it asks
  FUN_0061ab00(FUN_00620bb0(target)) (the town test used by DiabPrison
  above) and returns 0 (no attack) in a town room; then calc3 (+0x140) at
  the skill and level (FUN_00646ca0) goes in EDX to FUN_0056e520
  (0x5d7f0d `MOV EDX,EAX`): the temporary attackrate list is calc3, which
  every shipped srvstfunc 32 row (Bash, Stun, Concentrate, Conversion,
  BearSmite) leaves empty. d2d: skills.md
  "Melee skills" and strike.cpp:481 **agree** on the roll, flags, ED
  and the aurastate list (FUN_006251f0 kind 4, FUN_0056e900 callback,
  FUN_005c6cc0); the attackrate list is `rules::start_attack_rate`;
  **not ported**: the town refusal.
- **FUN_0056e970** (`d2d_states_put_state`, 622 bytes; fastcall, ECX = a
  put-state descriptor {unit-of-caster +0, target +4, state +0x1c,
  skill +8, level +0xc, length +0x10, stat +0x14 / value +0x18, callback
  +0x20}): fails (0) for a state outside the States table, a player whose
  data +0xd & 1, or one without FUN_00451fe0 flag +5 & 2. For a state with
  FUN_0063a420 set (the curse states): stat 0x6d (109, curse resistance)
  >= 100 fails; a non-zero one shortens the length by FUN_00483360(100)
  (a random share); state 0x39 (57) on the target fails. It finds the
  existing list (FUN_006256b0, or FUN_00625760 flag 0x20 for a curse): same
  state, same skill and the same level only moves its expiry to `now +
  length` (event 0xc), a higher stored level returns 0, anything else
  removes it (FUN_006277e0, FUN_00626cd0) and makes a new kind list
  (flags 2 when timed, 0x800 / 8 by the state's table bits), sets the
  stat/value pair, links it and sets the removal callback (default
  FUN_0056e900). d2d: **agrees** with `put_state` (states.cpp:57) on the
  extend / keep-higher / replace rule and state 57's block (Attract: a curse
  on a unit holding it is refused, `put_state`, 0x56ea40..0x56ea4a); **not
  ported**: curse resistance (objects.md:82 already notes it) and the stat pair.
- **FUN_004c6ac0** (796 bytes, client; caller FUN_0045d5e0): for a Skills
  record whose state short (+0x80) and stat short (+0x54) are valid, finds
  or creates the state's list (kind 0, FUN_006251f0), sets the stat to
  the level, runs the client start function from the table at 0x727ba8
  (indexed by the record's shorts from +0xf6, once per earlier level when
  record +4 & 0x80, setting the stat to each level first), plays the
  record's sound / overlay (+0x100 / +0x108 / +0x10a via FUN_004b9a00 and
  FUN_00470390) and restores the unit's +0x28 and the saved position.
  Cited only: the table's meaning is not read. d2d: not ported.
- **FUN_005d7090** (Dragon Tail start, srvstfunc 27, 238 bytes, fastcall;
  only reference 0x7321ac, the srvstfunc table): returns 0 for a skill
  outside the Skills table. Otherwise it first calls FUN_0056e520 with
  Param4 (+0x154, Dragon Tail's -40) as it is (0x5d70d7..0x5d70e1), then
  returns 0 without a target (FUN_00553540); with one, to-hit
  = `d2d_skills_skill_tohit` + stat 0x145 (325) into FUN_0057ec10; on a
  hit (result & 1) FUN_005d54b0 builds the kick damage, then
  FUN_0057dbf0 applies it with SrcDam, record +0x1a5 (0x80 when 0;
  HitClass is the separate field at +0x134);
  returns 1 (also on a miss). d2d: **agrees** with skills.md "Dragon Tail"
  and strike.cpp:434 on the kick at toht + stat 325 and the 0x80 default;
  unlike Bash it has no town refusal. The attackrate list:
  `rules::start_attack_rate` (the kick plays 40 points slower).

### Skill record and skill-list accessors (work package 004c9460, cited)

- **FUN_004c9460**(skill id in ECX) (43 bytes) -> the record's **Param1**
  (`+0x148`, skills.md above: par1..par8 at `+0x148..0x164`): 0 when the id
  is outside `[0, [0x744304]+0xba0)` or the record pointer
  (`+0xb98 + id*0x23c`) is 0. It is the body of skillcalc operand 8
  (`d2d_skills_calc_operand`, FUN_00646460 `case 8`; operands 8..15 are
  par1..par8, the others of them read `+0x160` / `+0x164` inline). Its two other
  callers read it as a speed share: FUN_004c9b40 (SkillsPal.cpp, cltstfunc 25)
  and FUN_005cf6b0 (the Charge start, "SkilPal.cpp" line 0x330 in its own
  spelling) call it after the stat 0x43 read (FUN_00625480) and feed the
  result to FUN_00483360 and FUN_00648690. The decompile shows a file and
  line (0x1ca, 0x330) beside the call; the function itself takes the id only
  (no assert in its body), so the pair is not its. The decompile drops the
  fastcall registers, so what each call passes is inferred. d2d: **agrees**: `skills.hpp:486` returns
  `params[code - 8]` for operand 8 (the table's Param1); the list has no
  separate Par1 reader for the two starts, which are not ported
  (`FUN_004c9b40`: cited only).
- **FUN_00483360**(a in ECX, b in EDX, c on the stack) (122 bytes) -> a × b /
  c, the "MulDiv" behind the percents in the skills code: 0 when c is 0. When a ≤
  0x100000 and b ≤ 0x10000 it multiplies in **32 bits** and divides (the
  product is signed and wraps past 2^31, e.g. a = 0x100000, b = 0x10000 gives
  2^36); else when c ≤ b >> 4 it divides first (`(b / c) * a`, wrapping), and
  for a > 0x100000 when c ≤ a >> 4 `(a / c) * b`; else it widens (`__alldiv`
  of the 64-bit product by c sign-extended). The tests are signed, so a
  negative a or b passes its own bound, but the 32-bit branch needs both
  (a ≤ 0x100000 and b ≤ 0x10000); one over its bound takes the other paths. d2d: **agrees**,
  `rules::mul_div` (`combat.cpp:164`) is the same branch for branch (its
  comment names FUN_00483360); callers in ai.cpp, strike.cpp and
  gamedata.hpp use it. The only wart is the 32-bit wrap (bugs.md #61).
- **FUN_004833e0**(class in ECX) (36 bytes) -> the CharStats record
  (`[0x744304]+0xbc4 + class*0xc4`; count at `+0xbc8`): 0 when the class is
  negative or at least the count. No null test of its own (a missing table gives
  a bad pointer, not 0). Callers: FUN_004c85b0, FUN_004c9120, FUN_004c9b40,
  FUN_004e4d80, FUN_005cf6b0. FUN_005cf6b0 (Charge start) reads its byte
  `+0x41` << 8 (the class's run velocity, as at the Charge row above and
  char-select.md; it goes to FUN_00648690, the movement speed, not a swing
  pace) when the unit is a player (`unit[0] == 0`);
  a monster uses the short at MonStats `+0x34` << 8 instead, and the default is
  0x100. The record walk
  matches drops.md ("walks the class's CharStats row"). d2d: **not ported**
  as a function (CharStats rows are `rules::` tables read by class).
- **FUN_004c7630**(unit in ECX, target in EDX) (102 bytes) -> always 1: builds
  a unit command on its stack (net-packets.md "The unit command", seven
  dwords) `s = {0, -1, type, id, 1, 0, 0}` with type / id the target's
  `[0]` / `[3]` (6 / -1 for a null target), and hands it to FUN_00480c10 with
  flag 1. The command number and unit it passes are in registers the
  decompile drops (inferred: the caller's unit, an attack on a unit). Its only
  caller of note is FUN_004c9b40 (the picker's start) when the target is
  already in reach (FUN_00622c40): the start returns this 1 and does not run
  the rest. Also called by FUN_004c8d90, FUN_004c9120. d2d: **not ported**
  (the client's own click-to-command path is not modelled).
- **FUN_004c7950**(target in ECX) (63 bytes): like FUN_0056e520 it makes a
  stat list with FUN_006251f0 (`+0` 0, `+0x10` **6**, `+0x18` **0x32**, the
  target's type and id in `+8` / `+0xc`, 6 / -1 for a null target), sets the
  list's callback (`+0x38`, FUN_00625ce0) to **FUN_004c7890** and links it
  with `d2d_rules_socket_props(target, list, 1)`; nothing if the list is not
  made. FUN_004c7890 (callback, `.\SKILLS\Skills.cpp` line 0x93d) acts on the
  unit's current skill (FUN_00620250) unless it has state 0x12 (FUN_00639df0)
  or skill-flag bit 2 (FUN_006446a0 `& 2`): by the skill record's `+0x2e` short
  0x43 -> FUN_004ca000, 0x4c -> FUN_004c9420, 0x4d / 0x4e -> FUN_004c8b80.
  Callers: FUN_004c83c0, FUN_004c8d90, FUN_004c9120, FUN_004c9b40 (its last
  call, after the skill-list header is set). What kind 6 or the 0x32 stand
  for is not read here (cited). d2d: **not ported** (a client-side list).
- **FUN_004c9420**(unit) (55 bytes; ECX the unit — the callback's dispatch above
  sends the `+0x2e` value 0x4c here, and the 0xa5 packet handler at `0x45d723`
  calls it too, net-packets.md): passes the unit to FUN_006439f0 (the unit's
  skill lookup by id, collision.md) with EDX untouched. A record back gets
  `skill_get_flags` (FUN_006446a0, its `+0xc` word); bit 0 of the low byte
  (`TEST AL, 1`) then asks for the mark, and `skill_set_flags` (FUN_00644660)
  writes `flags | 2`. With or without a record, FUN_004ca900 runs with
  (unit, 0x9e3) — collision.md's "is a sound in this category already playing
  on this unit" — and the function tail-jumps to FUN_004ba840 with that answer:
  the walker over the global playing-sound list (`DAT_007c5458`) that marks an
  entry. What category 0x9e3 is in Sounds.txt and what the two bits mean is not
  traced here. Run: `tools/emu/skill_flag_and_sound.py` hooks the four callees
  plus the tail target and checks the call order, the arguments and the final
  EAX against a model; five planted defects each diverge on one fixed case.
  d2d: **not ported** (a client-side skill-state handler).
- **FUN_00620250**(unit) (56 bytes) -> the unit's selected (current) skill
  node: FUN_006439a0 returns field `+0x10` of the skill-list header (unit
  `+0xa8`; it takes the header in ECX, fastcall, which the decompile drops;
  checked by `skill_accessors.py`), 0 for
  a null header, and also 0 when the header has no selected skill. A null **unit**
  is fatal: it formats message 0x65c (FUN_00408090 / FUN_00408a60) and calls
  FUN_00681e09(-1) (the exit), so a null unit never returns 0; a unit
  with no header (or no selected skill) gives 0, which FUN_004c9b40 and FUN_005cf6b0 test. Callers include FUN_004611f0, FUN_00463390, FUN_004645b0,
  FUN_00465070, FUN_004654c0. d2d: **agrees** with combat.md "unit skill list
  +0x10" (cited there); the fatal null is not modelled (not checked
  whether any d2d caller can pass a null unit).
- **FUN_00644560**(skill, value) (51 bytes, stdcall `ret 8`; a skill record,
  `D2SkillStrc`, not the list header; `skill_accessors.py`): sets the record's
  `+0x18`; a null record formats message 0xa76 and exits (FUN_00681e09(-1)). Seen as
  the first of the target pair `(+0x18, +0x1c)`: the target's type (FUN_004c9b40,
  FUN_005cf6b0: `*target`, 6 for none) or, for a ground target, the x
  (act1-end.md AndrialSpray), and Thunder Storm's last struck unit id
  (above). `+0x1c` is set by FUN_006445a0. d2d: **agrees** with the Thunder
  Storm use (`fight.hpp:347` `storm_last`); the other uses are not ported.
- **FUN_006445e0**(skill, value) (51 bytes, stdcall `ret 8`, a skill record):
  sets the record's `+0x20`; a null record formats message 0xa88 and exits. FUN_004c9b40 writes 0 to it as its
  last step before FUN_004c7950; other callers FUN_004c83c0, FUN_004c8d90,
  FUN_004c9db0, FUN_004d9260 (not read). d2d: **not ported**.
- **FUN_00644620**(skill, value) (51 bytes, stdcall `ret 8`, a skill record):
  sets the record's `+0x24`; a null record formats message 0xa91 and exits. FUN_004c9b40 and FUN_005cf6b0 set
  it to 7 and then, only for a non-player unit (`*unit != 0`) of class 0xd3
  (Duriel), to 0xf, both before the stat 0x43 read. Other callers FUN_004c6de0,
  FUN_004c83c0, FUN_004c8d90, FUN_00549960. What the numbers mean is not read
  (the unit-mode tables number differently for players and monsters; cited).
  d2d: **not ported**.

### Skill list accessors and the hotkey sweep (work package 006450f0, cited)

Cited, not proven: read from `python3 tools/ghidra/fn.py <address>`; no oracle run.
The assert line numbers are the constant passed to `FUN_00408090` (its body
returns only its return address, so what it makes of the number is not read)
before `FUN_00408a60` and `FUN_00681e09(-1)` (report, then exit). The file
name string was not read, so the "Skills.cpp" in the rows is the nearest
cited module, not a quoted assert.

- **FUN_006450f0**(node) -> node `+0x30`: a skill list node's count, the one
  `FUN_00647640` tests for scrolls and tomes (above). A null node asserts
  with line `0xda4` and exits. Callers: 00496be0, 004a9a90, 004a9ae0,
  004a9b30, 004a9b80, 004a9df0, 004aa3a0, 0055c070 and others (see
  `game-calls.tsv`). d2d: **not ported** (only the always-0 result of the
  count's search is, `skill_text.hpp:389`).
- **FUN_00620150**(unit) -> `FUN_00643910(*(unit +0xa8))`: the header pointer
  stored at unit `+0xa8` is passed, and `FUN_00643910` reads header `+4`, the
  first node of the unit's skill list; a null unit asserts with line `0x638` and exits. d2d:
  **not ported** (it holds the list directly).
- **FUN_00643b00**(node, &item, &skill, &level, &charges) -> 0 when node
  `+0x34` is -1 (a base entry), else 1 with each non-null out written:
  `*item = +0x34`, `*skill = *(short*)node[0]`, `*level = +0x28`,
  `*charges = +0x38`. Null node asserts (line `0x641`). So it reads an
  **item** entry's fields (skills.md "Skill record" above: +0x34 the item's
  unit id, +0x38 charges). Callers: 00496be0, 004a9a00, 004a9bd0, 004a9fc0,
  004aa3a0. d2d: **not ported**; `skills/bar.hpp` keeps the same four fields
  in its own entry type.
- **FUN_004a9a90 / FUN_004a9ae0 / FUN_004a9b30** (and FUN_004a9b80, the
  fourth; only 004edea0 calls the first three): fastcall (unit in ECX, skill
  id in EDX). Four byte-identical bodies. A non-null unit: walk the list from
  `FUN_00620150(unit)` with `FUN_006438f0`, stopping at the first node whose
  record (`FUN_00644140`) is non-null, whose `FUN_006450f0` count is at
  least 1 and whose record's first short equals the skill id. **The result is
  never used: every path returns 0.** This confirms bugs.md 24 for all four
  (the 24 row names the family; 004a9ae0 and 004a9b30 are the second and
  third copies). d2d: **agrees** (`skill_text.hpp:389` shows 0, bugs.md 24).
- **FUN_004a9d70**(record, count): the hotkey sweep. For each of the 60
  ints from `0x7c04e0` up to but not including `0x7c05d0` (the picker's skill
  ids; the 60 ints starting at `0x7c05d0` are the item ids beside them, as
  `FUN_004aa0f0` shows: skill `0x7c04e0[i]`, item `0x7c05d0[i]`) equal to `*(short *)record`,
  each of the 16 hotkey slots k with `0x7c06c8[k]` equal to that value is
  cleared when `count < 1`: `0x7c06c8[k]`, `0x7c07b8[k]` and `0x7c0768[k]`
  all set to -1, then `FUN_004786a0(-1)`. The slot loop runs 16 times (its
  counter 0xffff + k * 0x10000 stops at 0x10ffff).
- **FUN_004a9df0**(): with the player (`FUN_00463dd0` = `[0x7a6a70]`) list from
  `FUN_00620150` (an empty list asserts, line `0x47d`), for every node whose
  record has `+8 & 0x10` it calls `FUN_004a9d70(record, FUN_006450f0(node))`.
  So a hotkey bound to a scroll / tome-type skill whose node count is below 1
  is unbound (the count `+0x30`, the real one, unlike the 004a9a90 family).
  Called once, from `FUN_0048ffe0`. d2d: **not ported**. `skills/bar.hpp:26`
  says nothing clears `0x7c06c8` for a gone entry: that holds (a gone entry
  is not visited), but a count-0 entry with the record flag does clear it.
  Which skills have record `+8 & 0x10` was not read; `FUN_004aa3a0` below
  pairs the same bit with a count above 0, so it marks the count-based
  (scroll / tome) skills (likely).
- **FUN_004d9fc0**(unit in ECX, skill in EDX) -> usable status: `FUN_00647960`
  (unit, skill); when that is 0 and the unit is the client player
  (`FUN_00463de0` = `[0x7a6a70]`) and the frame clock `FUN_0044da90`
  (`[0x7a0498]`) is below `FUN_0044ce50` (`[0x7a04fc]`, the cast delay's end)
  the result is 8, else the status unchanged. d2d: **agrees** with the
  existing rows (above, "frame clock 0x7a0498 plus min(delay, 12)");
  this adds the exact test: strict `<`, player only. Callers: 004610c0,
  00467880, 004a8d30, 004aa3a0, 004c1200.
- **FUN_004aa3a0** (fastcall, `ret 0xc`; the asm of `FUN_004aa7e0` at
  0x4aa80e, 0x4aa83a, 0x4aa861 and 0x4aa887): the picker's list builder.
  ECX is the player (`FUN_00463dd0`), EDX the row's x. Three stack words.
  `[0x7c07fc] == 0` is the right list: EDX is `[0x71146c] - 0x80`, first
  word 0, then the same with the second word 1. `[0x7c07fc] != 0` is the
  left list: EDX is 0x50, first word 1, then the same with the second word
  1. The third word is 0. The second word selects the number draw
  (`FUN_004a8d50` / `FUN_004aa1f0`) instead of the icon. The first word is
  the left list: it must be 0, or Skills.txt byte `+7` tested with the mask
  at `0x6ce280` (the dword 0x40, leftskill, bit 0x1e) must be set (0x4aa48d).
  Per category 0..4, for each node of `FUN_00620150(unit)` (next from
  `FUN_006438f0` read first): record non-null; id in `[0, [0x744304]+0xba0)`;
  Skills row (+0xb98 + id * 0x23c) non-null; its SkillDesc index (row
  `+0x194`) in `[0, +0xb94)` with the row (+0xb8c + idx * 0x120) non-null;
  the left-list test above; record `+4` clear of the mask at `0x6ce278`
  (the dword 0x10, passive, bit 4); `FUN_006446a0(node) & 8` clear (0x4aa4b5).
  `FUN_00643b00` gives the item id (and charges). On the right list (first
  word 0) a non-item node with `FUN_006450f0(node) > 0` and record `+8`
  holding that same 0x10 mask (scroll, bit 0x24) counts as an item entry
  (0x4aa4da). Categories 0..3 take non-item nodes whose SkillDesc byte `+5`
  (sign-extended, 0x4aa513) equals the category, so a ListRow of -1 is
  absent. Category 4 takes the item entries. 1.14d's ListRow -1 rows are
  Kick and Left Hand Swing. ListRow 0 is Attack, Throw, Unsummon, Left Hand
  Throw and Delerium Change. ListRow 4, and the scroll bit, are Scroll of
  Identify, Book of Identify, Scroll of Townportal and Book of Townportal
  (books.txt `+8` / `+0xc`: `isc`/`ibk`, `tsc`/`tbk`). A SkillDesc byte
  `+6` (1..255) already seen is skipped (a 256-byte `seen` table), so two
  skills sharing it show once. Status colour: `FUN_004d9fc0`: 0 -> 0, 6 -> 4,
  other -> 1. The row's y starts at `[0x711470] - 0x56` and drops 0x30 for each
  new category reached; the y of rows 1..4 is saved at `0x7c070c..0x7c0718`.
  The icon is drawn by `FUN_004a9870`, an item entry by `FUN_004a8d50`
  (level) or `FUN_004aa1f0` (count). The count `FUN_0055c110` adds is stat
  0x46; a scroll (ItemTypes 0x12) whose stat reads 0 is not added, and a
  book (0x16) whose stat reads 0 is added as 1. d2d: `skills/bar.hpp`
  `listed` (ListRow -1 off; a ListRow 4 skill when the carried quantity is
  above 0, on inventory, cube, stash, belt, cursor or worn). The SkillDesc
  `+6` de-duplication is not ported. Nor is the book that comes in with
  quantity stat 0 (d2d treats a stored 0 as none left). Flag bit 8 needs no
  port: `FUN_004c6140` (the skill start, from `FUN_004c6eb0` /
  `FUN_004c6f40` / `FUN_004c6660`) sets it only on a node it
  has just added (`FUN_006439b0` found none, `FUN_00647110` made one) for
  the local player (`FUN_00463dd0`) with no item (owner -1), so the picker
  never lists a skill the player only started. d2d's start adds no skill:
  the picker's level comes from the save and the stats alone.
- **FUN_004aa1f0** (`picker_count_line`, 0x4aa1f0..0x4aa399, `ret 0xc`): the count
  an item entry keeps. ECX a record whose first word goes to `FUN_004e6ce0` (its +8
  then its +0xa string id), EDX a state word, and three stack words a number, a box's
  left edge and that box's bottom edge. It reads the cursor twice — `FUN_00468730` /
  `FUN_00468740`, the rounds at 0x4aa202 and 0x4aa23e — against the 0x30 x 0x30 box
  `[left, left + 0x30] x [bottom - 0x30, bottom]`: the state keeps 1 when the cursor is
  outside that box or came in as 1, and inside the box it becomes 0 unless it was already
  1. The second round ending outside returns keeping nothing, so this only ever hands a
  hover text over while the cursor sits on the entry's own square. Otherwise
  `FUN_00524a30` resolves id 0xf9e (the line break) into EBX, `FUN_004e6ce0` reads the
  record's two ids, `FUN_005267e0` copies the second one's text into a 0x200-byte local
  at -0x228 and `FUN_00526700` appends that break, the texts of 0x105c and 0xf9d, then
  the number written `%i` (0x6d6454) by wsprintfA into a scratch at -0x28 and decoded by
  `FUN_00526320` from there — handed nine on the stack it keeps eight units, so a
  nine-character count arrives with its last character dropped — then the break again and
  the first id's text. That string goes to `FUN_00502280`, which keeps the hover text and
  its place (char-panel.md): the box's left edge in EDX, `bottom - 0x32` and the state
  word on the stack, then 1. d2d lists such an entry (`skills/bar.hpp`) with no counterpart
  of this draw yet; nothing else cites the function. Run:
  `cd tools/emu && .venv/bin/python picker_count_line.py --exe /path/to/game.exe --mutation-check`.
- **FUN_004aa7e0**(): the picker rebuild. Zeroes `0x7c0300` (0x3c5 bytes),
  sets the 60 ints at `0x7c05d0` to -1, zeroes `0x7c06c0`, then calls
  `FUN_004aa3a0` twice on one side (the asm in the paragraph above).
  Only caller `FUN_00456ee0` (panel draw). d2d: **agrees** in outline with
  `skills/bar.hpp` (two lists).
- **FUN_004aa0c0**(stdcall, `ret 8`): writes the three hotkey-slot words of slot ECX: `[ECX*4 + 0x7c06c8] := EDX`, `[ECX*4 + 0x7c07b8] := arg1`, `[ECX*4 + 0x7c0768] := arg2`. The scanner's only call site is `0x45e908`, a tail block after INT3 padding that no branch or call reaches (nothing references onto it), so the function is dead code; `Ghidra XrefsTo` lists none either. d2d: **not ported** (`skills/bar.hpp` stores the three fields on its own entry).
- **FUN_004aa160**(): with the list asserted non-empty (line `0x524`), for each
  of the 60 picker slots whose entry lookup (`FUN_006439f0`, registers not
  read) is non-null and whose record has `+4 & 0x10` clear (not a passive),
  while fewer than 16 were bound, `FUN_004aa0f0` binds it to the next hotkey
  slot (a free `0x7c06c8[k] == -1`; skill from `0x7c04e0[i]`, item from
  `0x7c05d0[i]`, left flag from `[0x7c07fc]`). It looks like the default
  hotkey fill. No caller in `game-calls.tsv` (called through a pointer, or
  dead: not decided). d2d: **not ported**.
- Each skill's own srvstfunc / srvdofunc body beyond Attack, [2] and Bash's
  start (Dragon Talon's kicks, sentries, missiles, auras): trace them per
  phase.
- Which `FUN_` reads stat 105 into the SC animation's `frames_shown` (the
  formula and inputs above are traced; the exact call site isn't). A hunt
  for `imul 0x78` (120) around PlrModes.cpp (FUN_0057eec0..LAB_00581050)
  would land it.
- Per-class animation tables for FHR / FBR (same animdata.d2 file, GH /
  BL modes; the formula is the same as FCR).
- The skill bar and picker layout (SkillsBar.cpp / SkillsPal.cpp).

## Skills.cpp accessors and helpers (SKILLS gap batch)

Forty-three small D2Common routines in `SKILLS\Skills.cpp`, each run for real
in the emulator against a Python model (`skill_accessors.py` 23,
`skill_table_rows.py` 14, `skill_corpse.py` 6; random records incl. null,
sign and width edges, and a `--mutation-check` that must catch each planted
defect). Offsets are the skill record's (Redivivus `D2SkillStrc`) and the
skill list's (`D2SkillListStrc`); the calling conventions below are what the
bytes show (several older notes called the stdcall ones fastcall).

**Skill list** (a unit's `+0xa8`): `+4` first skill, `+8` left skill
(FUN_00643930; a null list asserts, Skills.cpp line 0x3e9), `+0xc` right skill
(FUN_00643960, 0x40e), `+0x10` current skill (fastcall set FUN_00643990 and get
FUN_006439a0: a null list is ignored / answers 0), `+0x14` the light
(FUN_00643a00 swaps it and answers the old one, FUN_00643a30 reads it; 0 with no
unit or list). FUN_00643a60 frees each skill (the free call at 0x40b480 gets
line 0x505 and a pool from FUN_004dc0b0) then the list (line 0x508, the unit's
own pool at `+8`) and clears
the unit's `+0xa8`.

**Skill record** accessors (stdcall, `ret 4` / `ret 8`; a null record asserts
with the line in brackets, the same halt as the rest of D2Common, and exits):
`+0xc` flags get (0 for null, FUN_006446a0) / set (0xa9a, FUN_00644660);
`+0x10` target info get / set (0xa23 / 0xa2c); `+0x14` target type
(0xa35 / 0xa3e); FUN_00644460 clears both (0xa47); `+0x18..+0x24` params 1-4
(get 0xa52 / 0xa5b / 0xa64 / 0xa6d; set 0xa76 / 0xa7f / 0xa88 / 0xa91);
FUN_00645120 sets `+0x30` (0xdad). FUN_00643b70 turns a skill into an item
skill: a skill whose owner (`+0x34`) is -1 answers 0 and is left alone; else
`+0x3c = 1`, `+0x38 = value`, answers 1 (0x657 on null).

**Skills.txt row readers** (sgptDataTable `0x744304`, rows of 0x23c at `+0xb98`,
count `+0xba0`; each tests `0 <= id < count` signed and the row address
for null): FUN_00645fb0 answers byte `+6` & gadwBitMasks[1] (`0x6ce26c`);
FUN_00645080 stores the signed charclass byte `+0xc` through its out pointer
(7 for a bad id or a negative class) and answers `class != 7`, asserting 0xd79 on
a null out pointer; FUN_00645b70 / FUN_00645bc0 (level, id) answer 0 for
level <= 0 or a bad id, else FUN_00645b20(level, par1, par2) / (level, par3,
par4) (diminishing returns); FUN_00644750 answers the signed short `+0x174`
(reqlevel) plus the unit's own level in the skill, `0x7fffffff` for a bad id.
FUN_00644750 has no null-unit check, unlike FUN_006447b0.
FUN_006447d0(unit, id), the level half of the server's skill-point check
(FUN_00549490: FUN_0056c700, FUN_006447d0, FUN_00644920; the max level
after it, FUN_0054bd90 with FUN_004aa8b0), answers 0 when the character
level (stat 0xc) is under FUN_00644750's sum, so a skill takes one point a
level past its reqlevel; then each reqskill (+0x17e, +0x180, +0x182, negative
for none) must be a row, in the unit's list (FUN_006446c0) and at base level
1 or more. tools/emu/skill_point_gate.py runs it; d2d `rules::can_learn`
(which tested reqlevel alone before).
`FUN_00645c10(level, id)` is the same shape as FUN_00645b70 / FUN_00645bc0:
0 for level <= 0, an id outside `0 <= id < count` or a null row, else
FUN_00645b20(level, dword `+0x158`, dword `+0x15c`) (which Skills.txt
columns those are was not traced). Run with
FUN_00645b20 hooked and its arguments logged, 15 cases:
`tools/emu/skills_combat_helpers.py`. The interpolation and d2d are not compared.

**A unit's skill levels**: FUN_006447b0 (fastcall unit, id) the level `+0x28` of
FUN_006439b0(unit, id, -1), 0 for none. FUN_00644300 adds FUN_00644180's
bonus levels (ESI the unit) only when the skill's owner is -1. FUN_00644aa0
takes FUN_00643810's skill (EAX unit, ESI id), adds the bonus the same way,
floors at 0 and caps at the experience table's last level (FUN_00611830(0),
called twice when it caps).
FUN_00644180 for a player: the node's +0x2c, FUN_00644150 (2 under state
0x86), stat 127; for a skill of the unit's class stats 83, 188 (class x 8 +
SkillDesc page - 1) and 97 up to 3, else 97 in full; then 126 by the row's
EType and 107 by id. `rules::item_skill_bonus` agrees on the item stats
(`tools/emu/item_skill_bonus.py`, `tests/test_item_skill_bonus.cpp`).

**Other helpers**: FUN_00643d00 (fastcall unit, skill): a player (type 0) gets
the record's seqnum (byte `+0x13`); any other unit type takes the MonStats path:
`aSkSeq` (`+0x188`) at the slot whose `aSkill` (`+0x170`, 8 signed shorts)
equals the skill id; skill 0xc7 and no slot give 0. FUN_00644c20 (ESI unit, stack type):
a player's Strength + Dexterity - 20, any other unit 3 x its level, at least 1,
then /3 (type 0) or /4 (rounded toward zero), x 256, wrapping in 32 bits.
FUN_00646170: a shapeshifted player's attack frames, `(+0x48 & ~0xff) / speed`
with speed from FUN_0062a710 for the weapon FUN_00623990 gives, 19 with no
weapon, 0 when the speed is below 1. FUN_00645160 (EAX mode, stack class)
maps a mode through the table at `0x6eb308`, 12 for (class 6, mode 4); the
index has no bound check (the table is 16 entries; the oracle draws modes up to
23, reading past it into `0x6eb348`).
FUN_00645a70 is (n + 1) * 100 / (n + 8) in 32 bits and has no caller; n = -8
would divide by zero (the emulator faults), so nothing may pass it.

**Corpse tests** (a monster, type 1, in mode 12 = corpse, or mode 0 = dying
where the flag allows; no passive state from FUN_0063a770; the class has
corpse-select, FUN_004638a0 with flag 7): FUN_006455e0 and FUN_006456d0 are two
identical copies answering 1 when the gate passes, else 0; FUN_00645590 and FUN_00645630 are two identical
copies that also need FUN_00621f60 (soft monster); FUN_006454c0 (ESI unit, stack
bCheckDead) and FUN_00645510 (stdcall) also take mode 0 when the flag is set,
and FUN_00645510 then answers the class's Velocity (MonStats word `+0x32`) != 0.
FUN_00645510 reads `+0x32` of a null row for a class outside the table; the
class flag is 0 for such a class, so that path is not reached.

Labels such as "soft monster" (FUN_00621f60), "shapeshifted" (FUN_0063a400),
"the experience table's last level" (FUN_00611830), "Diablo's prison" (skill
0xc7) and the `D2SkillStrc` / `D2SkillListStrc` field names come from
Redivivus names or from callers; those callees are hooked, so the oracle checks
how the code uses their results, not what they mean.

No bug found in this batch; the oracles are the evidence (bugs.md unchanged).

## Plan (phases, each shippable)

0. ~~Combat corrections~~ — done (combat.md, "Corrections applied").
1. ~~**Skill data + selection + calcs**~~ — done: `skills.hpp` + `test_skills`
   (every calc compiles as game.exe's does; Bone Wall's `par34` reads `par3`),
   `skills/bar.hpp` (buttons at game.exe's positions, picker, F1–F8, the
   save's skills), skill levels with item bonuses. Using any skill but
   Attack still swings a plain attack (logged once). Not done here: mana
   is spent by skills from phase 2 on; the picker's layout isn't traced.
   Was: Skills.txt records; a calc compiler
   (Skills.txt text → the same ops) and evaluator over skillcalc.txt's
   operands; the save's left/right skills and hotkeys (F1–F8); the HUD
   buttons and picker; mana cost. Attack (srvdofunc 1) as today's swing.
   Files: `components/rules/combat/skills.hpp` + `tests/test_skills.cpp` (records,
   calc compiler/VM, level brackets, mana cost); `load.hpp` (Skills.txt,
   skillcalc.txt); `apps/d2d/skills/bar.hpp` (buttons, picker, hotkeys, from
   the save's +0x38..0x87); `fight.hpp` (casting through `Fight`).
2. ~~**Weapon skills**~~ — **done 2026-09-26**: every melee skill game.exe
   resolves with a hit is built, except Double Throw (a missile, phase 4)
   and the Druid's shape-shifted ones (Fire Claws, ...: shapeshifting).
   History: the Bash family (32 / 2: Bash, Stun,
   Concentrate) and Dragon Talon (24 / 42) are built (`fight.hpp`
   `start_swing` / `swing`, `combat.hpp` `Swing`); mana is paid per swing,
   AttackNoMana skills fall back to a plain attack. The charge-ups (23 /
   34, 35) and Dragon Tail (27 / 50) too: charges on the player
   (`Fight::charges`, `rules::charge_bonus`), released by Attack, Talon or
   Tail; Tail's fire splash. Not in them yet: the srvprgfunc release
   missiles (logged), progressive_tohit, prgdam 4's freeze and calc1
   share, fire mastery on Tail, the SQ animation of Fists / Claws /
   Blades (they swing A1). Stun (stands the monster, `Monster::stun_until`)
   and Concentrate (defense while swinging, calc4 conversion) too; not in
   them: the stun guards (special monsters, immunity, the boss cap), gear
   stun length, when the self state really ends. Power Strike, Berserk
   (all-magic, defense 0 for calc2 ticks) and Vengeance (elements as % of
   its own roll of stats 21 / 22, the masteries in) too. Zeal
   (chained hits, the next target the nearest), Sacrifice (the life
   price) and Smite (S1, the shield, sure hit, stun) too; not in them:
   FUN_0056bd10's target pick, Holy Shield's damage on Smite. SQ
   sequences play from the traced table (`sequences.hpp`), a hit on each
   event frame: Jab, Dragon Claw, Frenzy (its speed state), Double Swing,
   and the claws' charge-ups; not in them: the sequence's own rate (taken
   as the class's A1 through attack_ticks), seqtrans, a skill
   refused for a weapon with no sequence (it swings once), attackrate
   taken as IAS. Fend (round the enemies in reach), Impale (its wear on
   the weapon) and Holy Shield (a right-click self cast: SC, mana, its
   state; block; Smite's extra damage) too; self states' aurastats join
   the player's stats (make_fighter reads toblock, damageresist, ...).
   Zeal and the second hands now go round by unit id (FUN_0056bd10).
   Not in them: a broken weapon, cast rate, Holy Shield's aura events and
   passive part, the shield requirement. Not yet: Whirlwind, Leap Attack,
   Charge (they move), Double Throw (missiles). Then Whirlwind, Leap
   Attack and Charge (moving the player through their sequences); not in
   them: Whirlwind's pathing (a straight line), velocitypercent (its base
   100), Leap Attack's range and its leap's height, Charge's knockback
   distance, Leap (not an attack). Was:
   **Weapon skills** (srvstfunc builds the record, srvdofunc[2] resolves it:
   Bash, Jab, Sacrifice, the Assassin kicks): calc1 damage %, calc2
   post-damage add, toht, ResultFlags (knockback, stun), SrcDam,
   `UseAttackRate` timing, all through `rules::player_blow`. Files: the
   skill's damage % / flat / to-hit into `Fighter` in `combat.hpp`; the
   srvstfunc/srvdofunc dispatch as a table in `fight.hpp`.
3. ~~**Passives and masteries**~~ — **done 2026-09-26** (see "Passives and
   masteries" above). Was: (`passivestat*`): Claw Mastery, Weapon Block,
   Critical Strike, Dodge / Avoid / Evade: they feed `Fighter`
   (`skills.hpp` computes the stats, `make_fighter` adds them).
4. ~~**Missile spells**~~ — **done 2026-09-26** (see "Missile skills"
   above; Poison Dagger: st 16 FUN_005c30a0 builds Bash's way with its
   poison, do 32 FUN_005c4cd0 resolves; melee skill elements take the
   mastery too, FUN_0056e0c0 passes flag 1). Was: (Fire Bolt, Magic Arrow, Poison Dagger): EMin/EMax by
   level, synergies, cast rate (FCR), the missile system that already flies
   quill spikes (`ai.hpp` Missile; friendly missiles like the merc's).
5. ~~**Auras, summons, charge-ups, sentries**~~ — **done 2026-09-26**
   (see "Auras", "Charge-up releases", "Summons", "Traps" above, each with
   what isn't built). Was: auras as states on units in
   range, summons as monsters on the player's side (the merc code), the
   Assassin charges (srvprgfunc through srvdofunc), traps.

### Skill HUD (SkillsBar / SkillsPal)

The `.\\SKILLS\\SkillsBar.cpp` / `.\\SKILLS\\SkillsPal.cpp` asserts sit in
the CLIENT's skill starts and dos (004c83c0..004c9b40: Barbarian,
Paladin), not the HUD: FUN_004c83c0 and FUN_004c8d90 compare the unit
with the client's own player (d2d_client_player). An earlier reading
here called them the server's. Line numbers seen: Bar 0x1ba (FUN_004c83c0), 0x237
(FUN_004c85b0), 0x3a2 (FUN_004c8d90), 0x469 / 0x499 / 0x49f (FUN_004c9120);
Pal 0x176 / 0x1ca (FUN_004c9b40). None of them draws icons.

The client HUD (D2Client) lives at 004a8xxx..004aaxxx. Init page:
FUN_00453d90 calls FUN_004a8a30 (loads `Spells\\Skillicon` into
DAT_007c07f8 — the generic 48-cel file) and FUN_004aa920 (loads
`Spells\\skltree_<class>_back` into DAT_00724bf0 + class*0x22). Per-class
skill sprites are lazy: FUN_004a8c80 loads `Spells\\<CC>Skillicon` on
first use into DAT_00724ac0 + class*0x22 (class table has 7 entries × 0x22
bytes: Am So Ne Pa Ba Dr As); FUN_004a8c00 frees the lot.

Icon draw is FUN_004a9870(short\* sid, ctx, arg3, hover_mode, x, y,
panel_first): class from FUN_00645040(sid) → 0..6 (or generic if ≥7),
IconCel byte from SkillDesc.txt at `[0xb8c] + row*0x120 + 7` where the row
is Skills.txt `+0x194 SkillDesc`, cel then blitted with FUN_004f64b0.
Hit-rect is `[x, x+0x30] × [y-0x30, y]` — **icons are 48×48, anchored
bottom-left**, exactly what our `SkillBar::draw` at
`apps/d2d/skills/bar.hpp:126` does.

SkillDesc.txt columns: `iconcel` (string @ 006e77f4) and `ListRow` (@
006e7808) are loaded in FUN_00613f80 (the excel loader). ListRow drives
per-class picker rows; game.exe reads the value from the SkillDesc record
(0x120 bytes) alongside iconcel. Pass to trace the offset next.

Our picker vs game.exe (`apps/d2d/skills/bar.hpp`):
- ✅ icon size 48, bottom-left anchor: match FUN_004a9870.
- ✅ generic-vs-class icon fallback: match (via `scene->generic_skill_icons`).
- ✅ ±48 column step: match.
- ❌ `kLeftX = 117`: game.exe uses **80** (`MOV EDX, 0x50` at 0x004aa820).
- ❌ `kRightX = kScreenWidth - 165`: game.exe uses **screen_width - 128**
  (`LEA ESI, [EAX - 0x80]; MOV EDX, ESI` at 0x004aa847 / 0x004aa88d).
- ❌ row categorisation: our `rows(on_left)` groups general first then
  class pages 1..3. Game.exe reads **SkillDesc byte at offset +5** (0..4)
  and iterates 0..4 outer-first (`if (local_c == *(char*)(iVar2 + 5))`
  in FUN_004aa3a0). 0 is general, 1..4 are class categories — five rows
  max, not four.
- ✅ hotkey label (corrected 2026-10-02: it is drawn). FUN_004aa3a0's
  icon draw FUN_004a9870 ends in FUN_004a8ed0 (left) / FUN_004a9300
  (right): for each of the 16 hotkey slots (skill 0x7c06c8 + 4k, item
  0x7c0768 + 4k, left flag 0x7c07b8 + 4k) bound to this icon,
  FUN_004a8df0(ECX = key action 0x0e + k, EDX = x + 0x22, y − 0x23,
  colour 4). That fetches the bound key's name (FUN_00469aa0 /
  FUN_0046a530; none → nothing), cuts it to 40 px, right-aligns it at
  x + 47 when wider than 13 px and draws it (FUN_00502320). FUN_004a9260
  then draws a number at the icon's bottom (an item skill's charges).

### Traced 2026-09-29 (2nd HUD pass)

Picker top-level: **FUN_004aa7e0** (`.\\UI\\spellsel.cpp`) calls picker draw
**FUN_004aa3a0** for each side. ECX and EDX are fastcall. The three stack
words are real (`ret 0xc`): the first is the left list. See the
FUN_004aa3a0 paragraph above for the filter. X in EDX:

| call | button | initial X (EDX)          | notes                          |
|---:|---|---|---|
| 1  | left  | `0x50 = 80`              | (`MOV EDX, 0x50` @ 0x004aa820) |
| 2  | right | `[0x0071146c] - 0x80`    | screen width − 128             |
| 3  | left  | `0x50`                   | second pass, current-class     |
| 4  | right | screen width − 128       | second pass                    |

Inside **FUN_004aa3a0**:
- `local_8 = DAT_00711470 + -0x56` — row-0 (general) Y anchor is
  `screen_height − 86`. Icons draw bottom-left anchored, so the general
  row occupies `[y − 48, y]`, i.e. `[screen_height − 134, screen_height − 86]`.
- Outer loop `local_c = 0..4` — five categories. On first hit in a category,
  `local_8 -= 0x30` (48). Row N (N≥1) sits at `screen_height − 86 − N * 48`.
- Row selector: `local_c == *(char *)(iVar2 + 5)`, where `iVar2` is the
  SkillDesc record base. **SkillDesc byte @ +5 is `ListRow`**, values 0..4.
- Column X step for the picker is `±48` (via **FUN_004a9a00**: `return
  in_EAX ± 0x30`). Left picker grows rightward from `X = 80`, right picker
  grows leftward from `X = screen_width − 128`.
- Duplicate suppression: `local_134[uVar3]` masked by `*(byte*)(iVar2 + 6)`
  (SkillDesc byte @ +6 — a "listcolumn" / group id). A second skill with
  the same group id is skipped so both hands of a stat-shared pair only
  show once.
- Per-row Y is cached at `DAT_007c070c` (row 1), `_0710` (2), `_0714` (3),
  `_0718` (4) for later hover math.

Picker state block layout (DAT_007c0300..):
- `0x0300` — x-coord table (int32 × 240)
- `0x03f0` — y-coord table (int32 × 240) — but note `+0x3c` offset within
  loop: actually stride is 0xf0 = 240 entries in each of x/y/tooltip/id.
- `0x04e0` — tooltip string handle (FUN_00643ce0 from spellsel.cpp line 573)
- `0x05d0` — skill id table (int32 × 240, initialised to 0xffffffff)
- `0x06c0` — count (byte), `0x06c1` — panel_first flag
- `0x06c8` / `0x0768` / `0x07b8` — per-button (left/right) currently
  hovered slot indices; `0x07fc` — "picker is on second pass" flag.

Hit rect (**FUN_004a9bd0** and **FUN_004a9e60**): `[x, x+0x30] × [y-0x30, y]`.

**SkillDesc.txt record (0x120 bytes each) — offsets seen so far:**
- `+5` — `ListRow` (byte, 0..4)
- `+6` — `ListPos` / column group (byte, dup-suppression key)
- `+7` — `IconCel` (byte, cel index into class Skillicon DC6)

The Assassin's charge indicator lives in a different `.\\SKILLS\\SkillBar.cpp`
(singular, 006e32cc → FUN_005da120 / FUN_005d9f70 / FUN_005d8f50, all in
the 005dxxxx SkillAss range).

### Hit-recovery (FHR) and block-rate (FBR)

Same shape as FCR / IAS: an effective rate on the stat, then the animation
plays that much faster. Formula in `components/rules/combat/combat.cpp:103`
(`effective_speed`, cap 120): `E = 120 * v / (120 + v)`. Applied at
`components/game/fight/` for kModeGH / kModeBL / kModeSC:
`len = base_ms * 100 / (100 + E)`. Stats read at `combat.cpp:81` are 99
(FHR), 102 (FBR), 105 (FCR).

Base frames come from `animdata.d2` (loaded `gamedata_load.cpp:850`),
keyed by `<class token><weapon><mode>` (e.g. `BAHTHGH` = Barb + HTH + GH).
`player_anim(mode)` returns the frame count and rate; the reduction is
applied on top.

Game.exe anchors: PlrModes.cpp source string @ 0x006e17e0 (16 xrefs into
0x0057eec0..0x00581050 handling each mode transition); the FHR / FBR table
lookup is not in these functions — the setmode path calls the same
effective-speed reducer used for IAS / FCR (grep confirms no `0x78` /
`* 120` constant in the PlrModes range).

Second pass (2026-09-29): FHR / FBR do **not** share FCR's formula.
The port's `rules::speed_frames` (which matches Sorc SC exactly) is off
by 1 – 4 frames against community FHR breakpoints:

| Stat | Base | Value | speed_frames | Published |
|---|---:|---:|---:|---:|
| Barb 1H FHR | 9 | 86 | 6 | 4 |
| Sorc FHR | 15 | 117 | 10 | 8 |
| Paladin FHR | 7 | 200 | 4 | 1 |
| Necro FHR | 10 | 152 | 6 | 2 |

Game.exe evidence supports the "not a formula" reading: `imul r, r, 0x78`
(the fingerprint of `120 * v / (120 + v)` inline) has **zero hits** in the
whole `.text` — so FCR is not computed that way either, community's
"emergent from formula" story notwithstanding. But raw byte scans for
per-class breakpoint tables also failed:

- `07 0f 1b 30 56 c8` (Barb 1H breakpoints as u8s) — 0 hits.
- `07 00 00 00 0f 00 00 00 …` (as u32s) — 0 hits.
- `09 08 07 06 05 04 03` (Barb 1H frame counts, descending) — 0 hits.
- `0f 0e 0d 0c 0b 0a 09 08` (Sorc frame counts) — 0 hits.

So neither the FCR-shape formula nor the raw-byte breakpoint tables are
in game.exe as expected. The mechanism is one of:

1. A packed / interleaved table (e.g. per-`(class, mode)` struct at a
   fixed offset), reached indirectly — needs a decompile of the setmode
   path that reads stat 99 / 102.
2. A different formula shape (e.g. `frames_left = base - lookup(E)` with
   a single shared lookup) that FCR's Sorc-SC verification happened to
   satisfy by coincidence.

Follow-on hunt: decompile the call chain from `set_pmode(kModeGH)` (client
FUN_004a???? or server 0x0057???? PlrModes range) all the way to the
frame-count assignment. `LAB_0057d28e` reads stat 0x66 (FBR) and does an
arithmetic `(FBR + sign) >> 3` (FBR / 8), which is a hit-in-the-dark clue:
the 8-way divide might index a packed byte per class.

Port state: `rules::speed_frames` is correct for FCR / Sorc SC (verified),
close but slow for FHR / FBR at high stat values (players get hit for
1 – 4 more frames than in game.exe). Ship as-is until the real mechanism
lands; the ponytail note in `combat.hpp` next to `speed_frames` should
call out the FHR / FBR imprecision.

### Act 4's monster skills (2026-10-14 traced; 2026-10-16 cast in `ai.cpp`)

New srvstfunc / srvdofunc rows Act 4's monsters cast (tables 0x732140 /
0x7322b0; skill record offsets as above: +0x48 srvmissilea, +0x4e its
overlay, +0x12e / +0x130 / +0x134 hit flags, +0x138.. calc refs, +0x148..
the Run sequence's numbers):

| skill (Id) | srvst | srvdo | does |
|---|---|---|---|
| Nest (167: the vile mother's, Blood Raven's, the crow nests') | 49 FUN_005cbd10 | 91 FUN_005cbe00 | start: the point it was cast at is not used (FUN_0056e620 → FUN_0063ea70): the caster's spot plus MonStats spawnx / spawny, class from MonStats spawn and its spawnmode, stored in the skill's record (+0x18 class, +0x1c x, +0x20 y, +0x24 mode) and stamped (mask 0x100), no free-spot search; do: events cleared, a unit of that class within 1 of that spot (FUN_005b2f20), flags 0x4020000, the skill's overlay (+0xe6) |
| MegademonInferno (319), DiabLight (193) | 53 FUN_005cc240 | — | the breath's end frame (+ calc +0x13c, at least 1) in the skill record, state 0xc on |
| DiabRun (198) | 54 FUN_005cd2c0 | 103 FUN_005cd380 | start: the target's id / type in the record, path to its spot; do (Params at +0x148..+0x15c): record flag 2 (the run over) → anim length Param1 (8) << 8, frame Param2 (14); at frame Param3 (5) runs (path type 1, velocity max(calc1 << 8, 0x100) × stat 0x43 / 100 via FUN_00483360 into the path's +0x7c, the unit a MonStats Velocity's; calc1 = 20); at frame Param4 (13): length Param5 (16) << 8, back to frame Param6 (6); else, with unit +0x4e 1 (the frame's event, FUN_00623e..: event 1, row 18), one hit with the skill's damage (FUN_0056e680, hit flags +0x130 \| 0x20) on the record's unit when in reach (FUN_00622c40), +0x4e cleared. Its sequence is MonSeq seq_diablorun (Sk5mode): 22 RN rows, event 2 on 5..13, event 1 on 18. The do also sets the skill instance's flags to 1 (FUN_00644660 at 0x5cd498), so FUN_006214a0 counts SQ as a moving mode (the mode tables 0x6e8b90 / 0x6e8cd0: SQ's word 0) and FUN_00623f50 rates it walk base × walk % from then on (`tools/emu/mode_rates.py` with the flags field). d2d: `monster_update`'s DiabRun phases (2026-10-16), `ModeRateIn::skill_flags` past the wind-up |
| DiabLight (193) | — | 152 FUN_005cc690 | a missile (srvmissilea diablight, range from Missiles +0x9a / +0x9b × level / 8) at the target; while the record's end frame is ahead and state 0xc is on, events 0 / 1 cleared and event 0 at frame + calc +0x140; else ends (FUN_005cc3b0) |
| DiabCold (194) | — | 100 FUN_005cce80 | the caster flag 0x40; one hit at the unit (flags +0x12e | 1, +0x130, +0x134), no block when stat 6 is 0; the overlay +0x4e |
| FingerMageSpider (196) | — | 101 FUN_005ccfa0 | one srvmissilea (type 3) from the caster to the target (or its path's end); at the skill's level (calc +0x138 goes to record +0x34, read only under flag 8: no effect; [monster-skills-verified.md](monster-skills-verified.md)) |
| DiabWall (197) | — | 102 FUN_005cd1c0 | calc +0x138 missiles (diabwallmaker, flags 0x21) from him at the target's spot (FUN_0056d2c0), each with FUN_005cd110 and its index: range capped at 77, its seed {target x + index, 666} (FUN_00650e40), one draw; at 20+ of 100 Charged Bolt's wiggle (path type 10, steps = range), else straight. d2d: Missile::wall_maker (2026-10-16) |
| DiabPrison (199) | — | 104 FUN_005cd5d0 | at the point's unit (or the path's target unit, type 2): FUN_005b34c0 makes the bone prison round it when its room isn't a town (FUN_0061ab00): FUN_005b3270 with 0x73d4f0 {4 pieces; (1, 1) kind 1, (1, −1), (−1, −1), (−1, 1) kind 3: only after a piece stood}, class 0x154 boneprison1 (AI Idle), radius 8 |
| RegurgitatorEat (214) | — | 108 FUN_005cdc10 | the target a monster corpse (mode 12): its corpse removed (FUN_0061a270, FUN_00555600); heals its life (stat 6) by MulDiv(the corpse's max life, calc1 (+0x138), 100) (FUN_00483360: ECX, EDX, the 100 on the stack; 0x5cdcdc), in 256ths, capped at its own max, at least 1 |
| MonCurseCast (212) | — | 112 FUN_005ce2b0 | `rand(5)` on the caster's unit seed picks a curse from 0x6e3228 {Amplify Damage, Weaken, Life Tap, Decrepify, Lower Resist}; its state's stat list built per pick (the decompile's case labels don't line up with the five rows: read the jump table when porting), cast through FUN_0056e780 / FUN_005c35c0 at the target's area (calc +0x64 radius, +0x60 length) |
| DoomKnightMissile (335) | — | 148 FUN_005cdfb0 | srvmissilea + the caster's variant (unit +0x14 +0xe) when that row exists; FUN_0056ee90 when the skill's +4 flag (& 0x6ce26c), else FUN_0056ecb0 |

Already in d2d's table: 22 Nova (Frost Nova, DiabFire), 24 wall
(PrimeFirewall), 18 self state (MonBoneArmor), 10 guided (MonBoneSpirit),
30 curse (Decrepify), 96 Bestow, 95 breath (MegademonInferno's do).

### Act 5's imp skills (2026-10-24, monster-ai.md "The imps' ride and skills")

| skill (Id) | srvst | srvdo | does |
|---|---|---|---|
| Imp Inferno (282) | 59 FUN_005d1280 | 126 FUN_005d1350 | start: end frame + calc1 (rand(par3, par4)), state 0xc; do: a flame (srvmissilea) at the target every 3 frames till the end, its range calc2 + Missiles Param2 |
| Imp Teleport (330) | — | 129 FUN_005d1ab0 | riding: off at the free spot nearest the point (FUN_005d19d0); at an unbound live unit: onto it and mount (FUN_005d18e0, special 16); else MonTeleport (FUN_005ccc80) |
| Imp Fire Missile (299) | — | 132 FUN_005d2090 | caster flag 0x40; srvmissilea + TransLvl (MonStats +0x4b) at the target (FUN_0056ecb0), the imp's A1 damage by SrcDamage |

### The skill target point (FUN_0056d2c0; Blade Sentinel, do 44)
Cited from the decompile (no oracle run); re-check with
`python3 tools/ghidra/fn.py 0056d2c0`.

- **FUN_0056d2c0**(ECX game, EDX caster, out x, out y) -> 1 when both are
  non-zero. FUN_00553540 gives the target unit of the caster's path
  (`+0x2c`; FUN_00648bf0 reads path `+0x58`), or 0 when that unit is the
  caster itself. With a unit: its x / y (unit types 2, 4, 5 read `+0xc` /
  `+0x10` of the unit's `+0x2c` struct; other types the path's x / y
  getters, 0 with no path). Without one: the caster path's target words
  (FUN_00648a00 / FUN_00648a10, `+0x10` / `+0x12`).
  Callers: FUN_0056d940, FUN_0056dbc0, FUN_0056e450, FUN_0056e780,
  FUN_0056ecb0 and others (game-calls.tsv). d2d: reads the same, cited from the
  decompile, no oracle run (ai.cpp:2036, ai.cpp:2813, missiles.cpp:552 and
  strike.cpp:925 cite it); d2d's `to_x` / `to_y` stand for the point.
- **Do 44** (FUN_005d6020, Blade Sentinel), read from the decompile: it
  needs the skill id in range of `[0x744304]+0xba0` and a non-null record;
  FUN_0056e620 non-negative; the caster's `+0xc4 |= 0x40`; FUN_0056d2c0's
  point; then FUN_005d5e10 (the summon do 45 uses) makes a monster, and
  FUN_00554ea0 and FUN_0058ef40 are called with the caster's and the
  point's coordinates; FUN_005417d0(2, `+0xa8` + 1) is called, and the new
  monster's `+0xc4` loses bit 3. d2d runs the missile row instead
  (`missiles.cpp`, `kBladeSentinel`). Not closed: the monster's walk out
  and back and its hits are not traced (the helpers above are named, not
  read) and d2d has no moving trap monster (`summons.cpp` places them at
  rest), so the `ponytail:` stays. Re-read 2026-11-18: the walk is the pet AI's (pet-ai.md "BladeCreeper", `0x5ea540`), not the do's; porting it means dispatching `blade_sentinel_think` in `pets_turn` and writing the line record FUN_0058ef40 makes (not read), which is outside missiles.cpp.

## Keyboard assignment ownership and hotkey packet follow-up

The keyboard picker wrote the display character's hotkeys, but ClientSession::publish
then copied the World's stale header over them. The client now retains its
binding array when applying gameplay state and updates the local save owner
immediately when a binding changes, including clearing the former duplicate.
This is a d2d ownership fix, not a new original-game algorithm claim.

`FUN_0054c870` (read in local 1.14d) requires a nine-byte C->S 0x51 packet.
It reads the slot from the high word of +1 (0..15), skill from low 15 bits,
left from bit 15 and item ID from +5; an out-of-range skill becomes -1.
It checks the skill entry with `FUN_006439b0`, then calls `FUN_005356b0`
with slot, skill, left and item. The joined client sends changed bindings
using this existing connection. A real-host save/reconnect remains untested.

```sh
tools/emu/.venv/bin/python -c 'import sys; sys.path.insert(0,"tools/emu"); import hotkey_packet; hotkey_packet.main()' /path/to/Game.exe
```

The real packet handler decodes four cases (normal, left, item and clear);
skill lookup and the metadata setter are stubbed. The oracle asserts the
decoded fields. `test_retail_keyboard` checks the matching packet bytes;
`keyboard_bindings_d2d` tests actual picker/key input, updates and local reload.

Adding `--wire` to the oracle command emits the four verified wire cases.
Compare them with `build/tests/test_retail_keyboard --dump-packets`; the local
four-row diff was empty. This checks encoding against the real handler's
decode contract, not a real-host save/reconnect.

An identical local UI probe assigned Fire Bolt to F1, waited 40 frames,
closed the picker, selected Attack and pressed F1. The saved pre-fix executable
reported the binding lost; the changed executable selected Fire Bolt. The
committed keyboard test additionally reassigns a duplicate to F3 and reloads
the actual saved character. These are d2d regression tests, not retail oracles.

## `UNIT/PlrSkills.cpp`: skill-state maintenance helpers (static trace)

The functions below are the remaining untouched entries assigned to this
source file by `game-srcfiles.tsv`. These are static readings of the 1.14d
binary; the table-data semantics are unresolved where noted, and no runtime
parity is claimed. Recheck the bodies with
`python3 tools/ghidra/fn.py 004d8a60 004d8b90 004d8d60 004d8d90 004d8e60 004d90f0 004d93b0 004d9480 004d9630 004d96b0`.

| Address | Observed operation |
| --- | --- |
| `FUN_004d8a60` | Bounds-checks a skill-tree index against the global tree-row count, reads five signed 16-bit values from the row at stride `0x3c`, and calls `FUN_004d8660` three times for nonnegative fields at offsets `+0x0a`, `+2`, and `+4`, then once for nonnegative fields at `+6` and `+8`. The helper removes overlay rows; exact meaning of the five fields is not established here. |
| `FUN_004d8b90` | Bone Armor's client setfunc (States setfunc 6; the row in the States table at `0x744304 +0xbc`, 0x3c bytes: overlay1..4 at `+2..+8`, castoverlay `+0xa`). Reads stats `0x84` / `0x85` (the pool, its max) and the old tier `0x163` off the state's list; the tier is 3, one less under (max / 3) x 2, one less again under max / 3 (signed division), written as `0x163`. A higher tier clears (`FUN_004d8a60`), adds overlay3 at tier 3 and overlay4 at tier 2 or more as kind 7, then castoverlay as kind 4 with overlay1 / overlay2; a lower one removes one overlay1 and one overlay2 per tier lost (`FUN_004d8660`: 1ofN rows, `FUN_0046f0c0`); equal, nothing. `rules::armor_calls`, `tools/emu/armor_overlays.py` (`test_armor_overlays`). |
| `FUN_004d8d60` | Computes the same three-tier result from two values: starts at 3, drops to 2 when the second value is below one third of the first, and drops again below two thirds. The decompiler's register recovery leaves one input in ESI, so its full calling convention needs disassembly before reuse. |
| `FUN_004d8d90` | For a validated skill-tree row, invokes overlay cleanup twice for each nonnegative field at offsets `+2`, `+4`, and `+6`. |
| `FUN_004d8e60` | Cyclone Armor's (setfunc 8): the same tier. A higher one clears (`FUN_004d8d90`: each of overlay1..3 and the row after it) and adds overlay3's pair at tier 3, overlay2's at 2 or more, overlay1's always, kind 3. An equal or lower one (`jle` at 0x4d8f5b) removes overlay3's pair under tier 3 and overlay2's under 2; each row is tested against 0, not -1 (0x4d9028), so a missing one removes row 0; overlay1's test compares its row, not the tier, with 1 (0x4d906e). `rules::armor_calls`. |
| `FUN_004d90f0` | Reads stat `0x15e` from the unit's stat list, validates it as a skill-row index, checks the row's signed field at `+0x10e`, then calls `FUN_004ba790(1)` only if `FUN_004ca900` also succeeds. The purpose of that row field and gate is not identified by this trace. |
| `FUN_004d93b0` | Selects a unit's path coordinates (for path types 2 and 4–5, the stored target at path `+0xc/+0x10`; otherwise the path's current x/y), passes them to `FUN_00480c10`, then calls `d2d_ai_facing16` on the unit's path. |
| `FUN_004d9480` | Setfunc 16 (Maul, Feral Rage): shows one row of each of the state's two overlay runs by the charges (stat `0xa9`) against the skill's `calc2`; see plrskills-verified.md, "Maul's and Feral Rage's charges". |
| `FUN_004d9630` | Removes every overlay row in the two inclusive intervals stored at skill-tree row offsets `+2..+4` and `+6..+8`. |
| `FUN_004d96b0` | Validates the row's skill index and initializes a zeroed `0x5c`-byte argument record for `FUN_004cd540`, storing that skill index at local offset `+0x10`, the row's `+0x38` value (or 0 if negative) at `+0x2c`, and flag 1 at `+0x30`. The consumer's record semantics are not established here. |

### The calc compiler's tag-to-arity lookup: `FUN_006c1820` (batch 31)

`tools/emu/calc_tag_arity.py` verifies this function against game.exe. It is
the arity lookup the shunting-yard compiler runs when an operator is popped
("The calc-text compiler" above). Inputs: the token class byte in AL, a
callback pointer in EDX and one stack pointer; `RET 4`. The index is
`(tag - 1)` unsigned and only the low byte of the tag reaches it; past 21 the
answer is 0. The 22 class bytes at `0x6c1880` map tags through the five-entry
jump table at `0x6c186c`:

| tags | answer |
|---|---|
| 1 | null callback: 2; otherwise the callback's EAX |
| 2..9 | 0 |
| 10..20 | 2 |
| 21 | 1 |
| 22 | 3 |

Callers (XrefsTo): `FUN_006c18a0` (the emitter, `006c18f2`) and `FUN_006c1ae0`
(the compiler's pop path, `006c1be5`); both pass the tag in AL with a callback
in EDX. The oracle supplies a stub callback whose answer comes from a scratch
dword it writes, so the dynamic answer is covered per case as well; the clear
path (a null callback) yields 2 rather than faulting.

Re-check: `python3 tools/ghidra/fn.py 006c1820`; disassemble `006c1820`..
`006c1867` and read the table bytes at `0x6c186c` (five dwords) and `0x6c1880`
(22 bytes); oracle with
`cd tools/emu && .venv/bin/python calc_tag_arity.py --exe <game.exe> --mutation-check`.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_005c6bf0`, `FUN_005c6c50` | a shape's end gives the skill node of stat 0x15e its human mode back (FUN_00645270 of a player's own mode) | keeps a character's skill levels in an array (d2s::Stats::skills), its item skills on the items and a cast's own words on the player or monster: no skill node list |
| `FUN_00643860`, `FUN_00643ad0`, `FUN_00644340`, `FUN_006444d0`, `FUN_00644500`, `FUN_00644530`, `FUN_00647530` | skill node list access: find by id (the best item-given one), first, next, left, right, current, the node's scratch words +0x18..+0x24, flags, owner item +0x34 | keeps a character's skill levels in an array (d2s::Stats::skills), its item skills on the items and a cast's own words on the player or monster: no skill node list |
| `FUN_00647b20` | the client adds S->C 0x21's bonus to its node +0x2c, floor 0, a node made when missing, for rows with Skills +6 bit 1 | keeps a character's skill levels in an array (d2s::Stats::skills), its item skills on the items and a cast's own words on the player or monster: no skill node list |

## The state 0x26 hit: `FUN_005c8980` (`skill_state_26_blast`)

Read 2026-12-28 from `Disasm 0x5c8980 0x5c8ac4` (118 instructions) with Ghidra
headless, and run by `tools/emu/skill_state_26_blast.py`. The function takes
**ECX** the game record, **EDX** the unit and one stack word the level, and
returns with `RET 0x4`.

`FUN_00553540(game, unit)` gives the unit's target; a null answer returns 0 at
once, before the disguise walk. Otherwise the body walks the disguise list of
the record behind `[0x744304]` — the id words at `+0x17c` with a short count at
`+0x180`, the pair compcode.md:198 and unit-strip-disguise-states.md describe —
and for each sign-extended id:

- `FUN_00639df0(unit, id)` must answer non-zero, and the id must be below the
  state count at `[0x744304]+0xc4`; either failure skips to the next id.
- The state's own row pointer comes out of the record before the list is asked
  for: `[0x744304]+0xbc + id * 0x3c`, the `states_row` shape of datatbls.md, and
  a null one skips to the next id.
- The state's stat list comes from `FUN_006256b0(unit, id)`; a null list skips
  to the next id.
- Stat `0x15e` off that list (`FUN_00625d00(list, 0x15e, 0)`) names a skill. A
  negative answer or one at or past `[0x744304]+0xba0` skips to the next id.
- `FUN_006449f0(unit, skill, level)` — the skill's to-hit, the "To-hit" bullet
  above — adds into a running total, and `skill_row(skill)` (`FUN_0045c4b0`)
  gives the row whose `+0x1a5` SrcDam byte replaces the `0x80` default the
  function started with when that byte is non-zero; a zero byte leaves whatever
  the default or an earlier row put there.

The walk's end zero-fills a `0x70`-byte record through `FUN_00681ef0`, rolls
`FUN_0057ec10(game, unit, target, total, 0)` — the to-hit roll of combat.md
"To hit" — stores the answer's low word at record `+4` and `1` at record `+0x60`,
and hands the record to `FUN_0057dbf0` with the SrcDam byte. The answer is 1 on
the walk path and 0 only on the null-target path.

The record's `+4` word is the flags word the rest of the strike family reads
(skill-damage-apply.md: "a flags word at +4 whose bit 0 is the hit"), and `+0x60`
is the word skill_damage_apply fills from the row's `+0x134`; here it takes a
flat 1. The SrcDam byte is the `+0x1a5` of the Skills.txt field table above,
which notes it reads 0 as 128 — the `0x80` this function starts with.

Callers (XrefsTo, measured 2026-12-28, two sites): the state 0x26 branch of
`FUN_0056ca40` at `0x56ca69` — the srvstfunc 1 start the "Attack at a spot"
paragraph above describes, which reaches the call when `FUN_0063a7b0(unit, 0x26)`
(the meleeonly set of combat.md:997) answers non-zero and passes its own stack
word with the unit — and `FUN_005c8ad0` at `0x5c8b5a`, the Rabies do that
skills-frontier.md:115 names, which reaches the call after the unit's current
skill (`FUN_00620250`) answers a node whose id (`FUN_00643ce0`) matches the skill
id its own stack word carries.

Re-check: `python3 tools/ghidra/fn.py 005c8980`; oracle with
`cd tools/emu && .venv/bin/python skill_state_26_blast.py --exe <game.exe> --mutation-check`.
