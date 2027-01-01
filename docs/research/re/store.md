# Vendor store (trade) — game.exe 1.14d

## Opening

NPC menu "trade" (`0x4b42b0`) → panel 0xc. The store shares the left
panel slot; the player's inventory opens on the right.

## Stock data (server side, `UNIT\sunitproxy.cpp`)

Item records (`0x1a8` bytes) carry 17-entry byte arrays indexed by
vendor:

| offset | field |
|---|---|
| 0x146 | Min |
| 0x157 | Max |
| 0x168 | MagicMin |
| 0x179 | MagicMax |
| 0x18a | MagicLvl |
| 0x1a4 | PermStoreItem |

These come from the armor/weapons/misc.txt columns `<Vendor>Min` … (the
field table in `FUN_006315d0`).

Vendor index by NPC hcIdx (`FUN_00536f80`):

| index | vendor | hcIdx |
|---|---|---|
| 0 | Akara | 0x94 |
| 1 | Gheed | 0x93 |
| 2 | Charsi | 0x9a |
| 3 | Fara | 0xb2 |
| 4 | Lysander | 0xca |
| 5 | Drognan | 0xb1 |
| 6 | Hratli | 0xfd |
| 7 | Alkor | 0xfe |
| 8 | Ormus | 0xff |
| 9 | Elzix | 199 |
| 10 | Asheara | 0xfc |
| 11 | (Cain) | — |
| 12 | Halbu | 0x101 |
| 13 | Jamella | 0x195 |
| 14 | Malah | 0x201 |
| 15 | Larzuk | 0x1ff |
| 16 | Drehya | 0x200 / 0x202 |

- `FUN_00536d50(vendor)` builds the vendor's candidate list: items with
  the spawnable flag (+0x133) and Max or MagicMax > 0. Each ordinary
  entry is 12 bytes `{min, max, magicMin, magicMax, code, magicLvl}`;
  permanent items only store their code.
- `FUN_00536070` copies those lists to each vendor NPC
  (NPC record +0x1d24).
- `FUN_00537230(game, act, empty)` restocks a town's vendors. It runs
  from `FUN_00537340(from, to)` when a player's level changes
  (`FUN_005380d0`) and `from` is a town (1, 0x28, 0x4b, 0x67, 0x6d).
  `empty` means no player is left in `from` (`FUN_005538d0` with the
  callback `FUN_00536820` counts the players there). A player leaving
  the game runs it as well (`FUN_00537580`). The records are 0x44
  bytes. It takes only those of the act (+0x22) that are vendors
  (+0x23), have had a trade opened (+0x1c, set by `FUN_00579430`) and
  are stocked (+0x20):
  - empty, the NPC gone: everything goes (`FUN_00536580`) and +0x20 is
    cleared;
  - empty, nobody at the NPC (`FUN_00572da0` of `FUN_00535e80`'s list
    is 0): `FUN_00536d10`, the same and a new empty inventory;
  - empty, someone at the NPC: +0x27 (restock at the next trade);
  - not empty: +0x27 once 240 000 ms (4 minutes) have passed since
    +0x28 (the fill's `GetTickCount`).

  So leaving town empty restocks the vendors that were traded with: at
  once, or at the next trade when someone is at the NPC. `FUN_00536580`
  also frees any gamble lists left at the vendor (+8, "Gambling"
  below).
- "Everything goes" above is `FUN_00536510(unit, game)`: EAX the unit
  (fastcall-style, no ECX/EDX), stack `game`. It walks the unit's
  inventory list (`FUN_0063b2c0` the head, `FUN_0063dfa0` each next),
  checking each node is really an item (`FUN_0063dfd0`; 0 there is fatal,
  `FUN_00408090(0x1c6)`) and reading its `+0x69` flag byte
  (`FUN_0063e020`, result unused), then destroys it
  (`FUN_00555600(game, item)`). `ret 4`.
- The fill is FUN_00576980 (SUNITNPC.CPP), from the trade deal
  (FUN_00579430: when the NPC's proxy record +0x27 says restock, the old
  stock goes (FUN_00536d10) and it fills; Kashya, Greiz and Larzuk's
  records don't). On the proxy seed (game +0x1d24 +8, FUN_00536b40: a game
  seed step at game start, FUN_00536070):
  - the store level (FUN_00576890): clvl + 5, in Normal at most 12, 20,
    28, 36, 45 by the act (proxy record +0x22);
  - each candidate (Items order: weapons, armor, misc) whose level
    (Items +0xfd) is reached: normal copies min + rand(max + 1 − min)
    (FUN_004bc500; none from store level 25); an expansion base (+0xf6
    version 100) only in an expansion game; each copy's quality
    (FUN_00576900: rand(100), store level < 5: > 90 low; < 10: > 85
    superior; else > 74 superior; else normal); then, when the base can
    be magic (bitfield1 bit 0, FUN_00629c80) and MagicLvl is reached,
    magicMin + rand(magicMax + e − magicMin) magic copies, e = 1, or 1 +
    rand(2) + 1 from store level 25;
  - each permanent item once, normal; a quiver (cqv / aqv) filled to its
    max stack (stat 0x46, FUN_006295b0);
  - each copy is FUN_00576330; over 32 that don't take end the fill.
- FUN_00576330 (the maker): in Nightmare above clvl 25, rand(100000) on
  the proxy seed under ilvl·64 + 4000 takes the ubercode, else the
  NightmareUpgrade; in Hell, an expansion game's roll under ilvl·16 +
  1000 the ultracode, else under ilvl·128 + 5000 the ubercode, then the
  HellUpgrade wins. FUN_00559ce0 → FUN_00558d90 makes it (unit seeds off
  the game seed, as a drop); a low one named "Cracked" is thrown away and
  made again (5 tries); one that came out another base is made again
  normal; then its store page (FUN_0062e880: ItemTypes +0x22) and a spot
  in the NPC's grid (FUN_00560200; page 1 full: page 2).
- Checked: `tools/emu/store.py 1-100` (FUN_00576980 native, the maker
  hooked) against `drlg-dump ... store` (`rules::store_fill`): 10200 /
  10200 lines, every vendor, Normal to Hell, clvl 1 to 90.

## Panel (`FUN_00488400`)

The base y is 539 (= 60 + 255 + 224):

- **Background**: `ui\panel\buysell` frames 0..3 as 2×2 at (80, 60),
  like the stash.
- **Tabs**: `ui\panel\buyselltabs`, 79×31, frame i if active else i+4.
  - Position: x `80 + 80*i`, bottom `539 - 0x1c1 = 90`.
  - Labels (records at `0x722110`, 18 bytes each): x 42/121/201/281
    (+80), baseline `20 + 539 - 480 = 79`, font16, colour 4 (gold) when
    active.
  - Strings: 0xfc4 Armor, 0xfc5 Weapons, 0xfc5 Weapons, 0xfc7 Misc.
- **Buttons**: `ui\panel\buysellbtn` (32×32), frame = base + pressed.
  - Position: x `80 - 1 + table[mode*4 + i]` (`0x722168`; mode 3 → 116,
    169, 221, 273), bottom `539 - 0x3f = 476`.
  - Frames (`FUN_00487ed0` / `FUN_00487e20` / `FUN_00487e60`):
    - buy: 2 ("Buy", 0xd07);
    - sell: 4 (0xd08);
    - repair vendors (Charsi, Fara, Hratli, Halbu, Larzuk): repair 6
      (0xd0a) and repair all 18 (0x276f);
    - everyone else: an empty slot (0) and close 10 (0x1030).
- **Stock grid**: inventory.txt `Monster2`, 10×10 at (96, 123), 29 px.

### The opening tab (`FUN_00491940`)

The UI switch `FUN_00455720` opens the store (case 0xc) with
`FUN_0046aa20`, **`FUN_00491940`**, `FUN_00453640` and window control 8.
Read from the decompile and the switch at `0x4919d5`:

- It clears `0x7bce30`, `0x7bcc04` (the page byte), `0x7bcaf0` and each
  tab record's two flags (`0x72211a`, `0x72211e`, 18 bytes a record, count
  `0x722158`), sets `0x7bcc40` to −1, `0x7bcbec` to 0 and the panel mode
  `0x7bcbf0` to 1, then runs `FUN_00487ed0` (the buttons and the last
  page `0x7bcc05`: 3, or 1 in a gamble window).
- With the vendor (`FUN_004b3230`, `d2d_client_unit_find`), its class
  (unit `+4`, the MonStats hcIdx) picks the page: Gheed (0x93) and Drehya
  (0x200) 0; Charsi (0x9a) and Larzuk (0x1ff) 1; Akara (0x94), Drognan
  (0xb1), Fara (0xb2), Lysander (0xca), Asheara (0xfc), Hratli (0xfd),
  Ormus (0xff), Halbu (0x101), Jamella (0x195) and Malah (0x201) 3. Any
  other unit leaves 0 and skips the rest.
- `inv_item_flags_scan` (`FUN_00487a10`) then counts the vendor's items
  by page (`FUN_00628250`), marks each tab that has any, and when the
  picked page has none steps up to four times to the next one, from the
  last page back to 0, stopping at one with items; that page is the open
  tab. An empty store's four steps come back where they started.
- `0x7bcc08` = `GetTickCount()` + 500: the panel's draw (`FUN_0048edf0`)
  clears it once passed and, when `0x7bcc0c` is 1, scans again with the
  page byte as it stands.

### A press on the tabs (`FUN_00491d20`), traced 2026-12-26

A left press on the strip (y 61..91 at 800x600) opens the tab under it (x to
160, 240, 320, 399) only when that tab has stock (the record's second flag,
`0x72211e`) and isn't the open one, with Sounds.txt 6 (cursor_switch); an empty
tab stays shut, in silence. `tools/emu/store_tab_click.py --mutation-check` runs
it with the page scan. d2d's mouse: `store_tab_press` (apps/d2d/panels/store_clicks.hpp), the
oracle's cases in `test_store_clicks`; a finger still opens an empty tab, in silence.

The same handler plays Sounds.txt 1 (cursor_pass, `0x49214f`) for a press on any of
the four buttons, toggled on or not: Buy, Sell, Repair, Repair all, and Close (frame
10); the empty slot of a vendor who repairs nothing makes none.
`tools/emu/store_button_press.py --mutation-check` runs it for every vendor, with
`FUN_00487ed0`'s buttons. d2d's mouse: `store_button_live`. **Not ported:** Sounds.txt
4 on a press on the inventory's close button beside the store (`FUN_00486e10`,
`0x491d98`; read, not run), and the empty slot's press turning Buy or Sell off
(`0x4921c9`).

## d2d

- Panel, tabs, buttons, grid and hover text are as above.
- The store opens on its vendor's page, a gamble window too, else the next with stock, as
  above (`rules::Store::first_tab`, `tests/test_store_opening_tab.cpp`).
- Clicking a tab with stock switches to it; Close and Esc close the store.
- Stock:
  - each listed item Min..Max times, plus PermStoreItems once;
  - packed first-fit: armour → tab 0, weapons → 1 (spilling into 2),
    misc → 3;
  - rolled at the first opening and kept (the vendor's own inventory on
    the server), what a trade leaves in it included, until the party
    leaves town (`World::leave_town`, `FUN_00537230` above).
- The hire lists (`FUN_00576070`, npc-menu.md "Hire"): game.exe's, on
  the game seed, ten of the seller's names offered; an empty list is
  rolled anew (`FUN_00577010`).
- Cain's identify fee and other payments take the purse first, then the
  stash (`FUN_00576d90`).
- Prices (hover: "Cost: " 0xd01 in the store, "Sell value: " 0xd03 on
  your own items while it is open, the inventory's and the belt's). The
  line (`FUN_004b2ad0`) goes after the name in the bottom-up hover string
  (`FUN_0048dd90` -> `FUN_0048cea0` at `0x48ec27`; the belt's
  `FUN_00497a40` at `0x497bf1`), so it shows on top, and it carries no
  colour code, so it keeps the name's: blue over a magic item, gold over
  a unique (d2d `add_price_line`). Per FUN_0062efb0:
  1. base = the item's cost column (armor/weapons/misc.txt); an armor
     (ItemTypes armo, `0062f0f2`) is cost x its own defence (stat 31)
     / maxac, for buy, sell and repair alike. Two kinds
     read the quantity (stat 70, at least 1) here, before every
     multiplier: a tome (ItemTypes Book) is cost + books.txt
     CostPerCharge x quantity (Tome of Town Portal 250 + 50 each, Tome of
     Identify 200 + 40 each; the record is picked by the item's book id,
     BaseCost isn't used); an arrow or bolt quiver (ItemTypes Quiver set)
     is cost x quantity / 1024 (arrows cost 256: 350 of them 87);
  2. plus quality extras, only when the item is identified (`0062f182`):
     low quality −base/2; magic prefix + suffix,
     set, unique, rare/crafted affixes, each `mul·base/1024 + add`
     from the affix/set/unique cost columns; superior, magic, rare and
     crafted also add each magic stat's cost (`FUN_00628e70`: the full
     stat list less the base one, ItemStatCost Multiply·base·value/1024 +
     Add; a skill stat, Encode 1 by its value or 2/3 by its level, takes
     Skills.txt cost mult / cost add, a sale's / 4096; value 0 skipped).
     The full list is the stat list's `+0x48` array (`FUN_00625c30`), each
     value `FUN_00625420` (full) less `FUN_00625350` (`+0x24`, base). A
     filled socket's stats hang on that list (`FUN_00627910` ->
     `FUN_00626e10`, as stat 91 is read through `FUN_00625500`), so a gem,
     rune or jewel's stats are priced with the item's own, summed by stat.
     Staff mods (`FUN_0062edd0`: each stat 107, (2·level − 1)·(skill cost
     mult·price/1024 + cost add), a sale's / 4096) count on the base below
     magic, identified or not, and on the price with its extras from magic
     up when identified. Its ItemTypes StaffMods check (+0x1f != 7) never
     fails: an empty column loads as 0xff, so every type pays. Above
     0xffff each term divides the price first; the buy side's price picks
     that branch for a sale and a repair too. `rules::item_price`,
     `stat_costs`, `staff_mod_costs`; `tools/emu/price_oracle.py` cases
     carry magic stats and filled sockets; `test_price_wrap` replays them. The
     npc.txt and quest mults are 32-bit products (`0062fb1d`): a price or repair
     cost past 2^31 wraps, and a wrapped one can come back positive.
     A stackable (ItemsTxt +0x132, `FUN_006289f0`) that isn't a tome or a
     quiver is priced one: its quality extras, its stat costs and its
     staff mods are each divided by its most (`local_1c`: Items.txt
     maxstack plus item_extra_stack, stat 0xfe, at most 0x1ff:
     `FUN_006295b0`; 1 below 2), the latter two unsigned;
     `rules::stack_divisor`;
  3. plus half of each socketed item's cost; ethereal sells for ¼, and a
     class item (ItemTypes Class, `FUN_0062c060`) for ¼ again; an
     ethereal item with durability worn to 0 sells for nothing (the
     minimum 1, `0062fa60`);
  4. × npc.txt mult / 1024, then × the quest mult / 1024 for each quest
     flag done on the active difficulty. The columns are the vendor's
     side: a buy takes "sell mult" and "questsellmult", a sale "buy mult"
     and "questbuymult";
  5. × quantity for every other item that isn't a tome or a quiver
     (stackable or not: buy `0062fc75`, sell `0062fcd0`; a 32-bit
     product, so one past 2^31 goes negative and takes the minimum 1). A stackable
     whose repair gate passes (`FUN_0062e660`: identified, not ethereal,
     a Repair type, e.g. javelins) sells instead as a full stack less the
     repair of what it lacks: most × sale − rep-scaled repair unit ×
     (most − quantity) (`0062fcaf`); full, or replenishing itself
     (item_replenish_quantity, stat 0xfd, `0062fca4`), most × sale
     (`0062fcc0`). A sale is capped at the NPC's max buy for the
     difficulty;
  6. a buy, gamble or repair takes the player's item_reducedprices
     (stat 87, at most 99) off: price − price × r / 100; the minimum is 1.
  Checked live on a 1.14d host: Tome of Town Portal 450 at Akara (the scroll count wasn't read; 4 fits:
  250 + 4 x 50); a full quiver of 350 arrows 81 at Charsi
  (350 x 256 / 1024 = 87, x 960 / 1024). d2d: tomes and quivers follow
  the rules above (`rules::item_price`, test_rules).
  d2d: every other item × its quantity (buy `0062fc75`, sell `0062fcd0`), its extras shared
  by its most (`rules::stack_divisor`, test_stack_prices); the oracle's
  buy prices of stacks all match; the restocking sale is
  `rules::item_price` with `rules::stack_missing` and
  `rules::repair_each`.
  Checked live on a 1.14d host (2026-10-05; Akara, Den of Evil done, a
  14% Gheed's Fortune): mp1 47, hp1 24, isc 62, tsc 78, vps 19, yps 31 =
  cost × 922 / 1024 − 14%. d2d had the columns swapped (buying at half,
  selling at full) and no stat 87.
- Gold (FUN_00488100, font16 white; 800x600 offsets 0x7a2858 = 80,
  0x7a285c = −60):
  - inventory: goldcoinbtn at bottom-left (484, 469), carried gold
    (stat 14) at x 508, baseline 468;
  - store open (0x7bcbf0 in 1..9): "Stash" (0xcf3) at x 101, baseline
    434, stash gold (stat 15) right-aligned to x 278.
- Buying and selling:
  - right-click stock buys, but not with Sell or Repair toggled on;
    Buy or Sell toggled on makes a left click buy the stock item or
    sell the clicked inventory item;
  - a right-click turns Buy, Sell or Repair off (`FUN_00491ad0`, panel
    mode `0x7bcbf0` 2, 3, 4 -> `FUN_00487be0`, mode 1). Sell or Repair:
    anywhere but the belt, stock included (nothing is bought). Buy: on
    the vendor's half off the stock items; on an item it buys and stays
    on. On the inventory grid (`FUN_004917c0`) all three go off, and the
    item under it is used as well. With an item in hand, anywhere but the
    belt. d2d's mouse: `store_right_press` (apps/d2d/panels/store_clicks.hpp),
    the cases of `tools/emu/store_right_click.py --mutation-check` in
    `test_store_clicks`; a pad's right-click buys in every mode and leaves the
    button on;
  - Ctrl + left click on a grid item, the hand empty, sells it
    (`FUN_0048ffe0`: `GetAsyncKeyState(VK_CONTROL)` at `0x4901f4`, before
    Shift's belt at `0x49029d`). A store open (`FUN_004b3230`, its NPC
    `FUN_00463990`): if `FUN_0062a130` takes the item, C->S 0x33 at
    `FUN_0062fdc0`'s price (`0x490261`); if not, the hero's "impossible"
    (`FUN_004cb9c0` message 0x13, `0x490283`), nothing sent. No store: the
    click is taken and nothing happens (`0x4902f8`), so Ctrl + click picks
    up nothing. The branch reads no page; `FUN_004912a0` calls it from
    three sites (`0x49144d`, `0x4916e7`, `0x491750`), so d2d applies it on
    each open grid. d2d: `ctrl_click.hpp`;
  - buying needs a free 10×4 inventory spot (column-major first fit) and
    enough carried + stash gold (carried first, a guess); perm items
    stay in stock;
  - selling adds the sell value to carried gold (capped at clvl × 10000)
    and puts the item into the vendor's stock.
  - All in memory; the save isn't written.
- The World's stores are game.exe's (2026-10-11): `game::open_store`
  runs `rules::store_fill` on the proxy seed and makes each ask with
  `rules::make_store_item` (the upgrades, the item off the game seed as a
  drop, magic affixes as drops.md "Magic", the Cracked retry), on its
  type's StorePage. Not yet: FUN_00560200's own spot search (first fit by
  column). The stock is dropped when the party leaves town (FUN_00537230,
  `World::leave_town`). The 4-minute restock never comes up, because the
  party moves together and always leaves the town empty.

## Refusals (S->C 0x2a results)

- A buy (FUN_00577830, gamble included): price over carried + stash gold
  sends 12, no spot for it 10, a cursor item 7, a failed copy 9.
- A sale (FUN_00579510): FUN_0062a130 refuses flag 0x1000, an Items.txt
  quest item (+0x12a: Wirt's leg too) and type 0x27 (ques) with 9.
- The sold item's mode (unit +0x10) must be the one the packet carries
  (else 9). Mode 0, stored, leaves its grid; mode 4, the cursor's, leaves
  by `FUN_0055eea0`. Any other mode comes off its body slot
  (`FUN_00627d40` → `FUN_00560cd0`, which needs nothing else on the
  cursor). A belt item has no body slot, so that fails and the sale
  returns with nothing paid and no message (the vendor's copy, made
  first, is freed: `FUN_00557fd0` at `0x579a2f`). A worn belt sold spills
  its boxes (`FUN_005608c0`). d2d: the World's `cmd::Sell`.
- The client never asks to sell a belt item: the belt's clicks don't
  look at the store. A left click (`FUN_00498870`) sends C->S 0x24 with
  an empty hand (`0x498918`), 0x23 or 0x25 with a Beltable item held
  (`0x4988d4` / `0x4988c8`); a use (`FUN_00499d10` -> `FUN_00498a90`)
  sends 0x26 (`0x498b4d`). Neither calls the sell click `FUN_004b3870`
  (the only caller of the 0x32 / 0x33 sender `FUN_004b2650`) nor goes
  through the grids' Ctrl + click sale (`FUN_0048ffe0`, `0x490261`). A
  belt potion is sold by lifting it (its column drops, `FUN_0055edc0`)
  and selling it from the cursor. d2d's belt clicks don't sell either,
  and its World refuses a belt item's sale as above. One lifted into the
  hand sells as the cursor's (mode 4): d2d's held item keeps the belt
  box it came from, so the World's `cmd::Sell` takes the hand's item
  before its belt and body-slot checks.
- The answers' sounds (`FUN_004b53f0`, both through `FUN_004b9a00`):
  result 1 (sold) plays Sounds.txt 0xdd, item_gold (`0x4b5426`); result
  0 (bought) plays the row in `0x7c0d5b` (`0x4b545c`), then clears it.
  The buy's sender `FUN_004b2650` stores there the stock item's
  dropsound (`FUN_004c1d60`, `0x4b27bf`), so every buy, a Shift + right
  click's included, plays the bought item's dropsound; the 0x9c item
  that follows into the belt (action 0xe, `FUN_004c4130`) plays nothing
  more. d2d: the World's `cmd::Buy` and `cmd::Sell` cue them.
- The client (FUN_004b6390 -> FUN_004b53f0) answers 7..0x10 with an
  NPC-menu box at the mouse (FUN_00468730 / 40): the text in colour 1
  (red), line height 0x15, over "Continue" (0xd4b, height 0xf, handler
  0x4b4cf0). Texts: 7 / 8 0xd1e, 9 / 0xd / 0xe 0xd21, 10 0xd1c, 11 0xd20,
  12 0xd22, 15 0xd23, 16 0xd1d (string.tbl "TransactionResults4".."11").
  Before the box (dialog state `0x7c0c6b` 5 -> 6) the store panel goes to
  mode 7 (`FUN_00487d30`: `0x7bcbf0`): no button drawn down, no clicks
  taken (`FUN_00486b30` refuses 7). A refused sale whose item is still
  in the cursor (`0x7c0d31` 2, `0x7c0d3f` 1) gets the hand cursor
  (`FUN_00468070`). Continue (`LAB_004b4cf0`): `FUN_00466fe0`, the click
  (`FUN_004b9a00(1)`), the box freed, then state 3 (the store open) and
  `FUN_00487d40`: mode 7 -> 1 (it asserts 7), four panel words cleared
  (`0x7bc9e4`, `0x7bc9f8`, `0x7bca0c`, `0x7bca20`), the hand cursor. Mode
  1 is the plain store, so a buy, sell or repair button toggled on is off
  after a refusal. A refusal at state 0xc (the NPC's service box, not
  the store) goes back to the NPC's menu (`FUN_004b4830`), or the
  repair panel when `0x7c0d31` is 5. d2d: `rules::Store::refused`.
- d2d: `rules::Trade`, `rules::sellable`, `ev::TradeRefused`,
  `open_trade_refused`.

## Repair (FUN_0062efb0 mode 3)

The price function computes buy, sell and repair together. Repair:

1. base = the buy base with its quality extras (no ethereal ¼), plus
   half of each socketed item's cost: `FUN_006292f0` (`0062f86c`) adds
   it to the repair total as well as to buy and sell;
2. nothing for ethereal or unidentified items (`FUN_0062e660`), nor,
   unless charges are missing, for an item whose ItemTypes row has no
   Repair or that neither restocks nor has durability
   (`FUN_00629930`: nodurability 0, a durability column, max != 0, not
   indestructible). In vanilla data the 186 bases of the 66 types without
   Repair (bows, throwing potions, potions, ...) all have nodurability 1,
   as do crossbows, so the Repair test never decides alone there; it is
   kept for fidelity (mods). The gate doesn't ask whether the item is
   worn: a whole one passes, comes to 0 and takes the minimum, 1
   (`0062fd5c`; 2,103 whole items in 20,000 oracle cases, all 1). With charges missing
   the gate passes and the base is scaled by durability only when
   `FUN_00629930` holds (`0062f9e7`): an item without durability pays its
   whole base, a durable one its missing share. Confidence: high (the
   gate and the scaling read in the disassembly; the gate against game.exe's own code
   on 7,908 cases, the scaling on 3,000 more, 0 differ);
   a throwable (FUN_0062ba80, ItemTypes Throwable) skips the durability
   term;
3. × (max − current) / max, where max is the maxdurability stat (73)
   with item_maxdurability_percent (75) — the save stores the base max;
   an item that replenishes its durability (item_replenish_durability,
   stat 0xfc, `0062fa13`) pays (max − 1) / max while below max − 1
   (`0062fa35`), else nothing (`0062fa2c`), however worn
   (`rules::repair_each`, test_repair_replenish);
   a stackable (ItemsTxt +0x132, FUN_006289f0) that isn't a tome or a
   quiver skips this: its extras are shared by its most, as a price's;
4. × npc.txt rep mult and the quest rep mults / 1024; a stackable's
   then × what it lacks of its most (`0062fcb6`; 0 when full or with
   stat 0xfd, `0062fcc0`); minimum 1;
5. plus the charge recharge cost (FUN_00628d30): `rules::charges_repair_cost`.

The repair itself (`FUN_005761c0`): a stacking throwable's quantity back
to its most (`FUN_006295b0`: maxstack + stat 0xfe; `rules::stack_most`); a broken item (flag 0x100) unbroken
(`FUN_0055f900`), else its durability to max.

## Wear (`FUN_0057d4f0` → `FUN_0057d3d0` → `FUN_00559e30`)

Each landed hit: a player attacker wears its weapon; a player defender
wears one armour piece, picked by weight from the table at 0x732b90
(7 pairs: head 3, torso 5, right / left arm 4, belt 2, feet 2, gloves 2)
among the slots holding armour (ItemTypes 50): a random start slot, a
random point in the total weight, walked round the slots.

`FUN_00559e30` on an armour (50) or weapon (45) with durability
(`FUN_00629930`, so no nodurability base): a roll
on the unit's seed under 10 (armour, a throwable: ItemTypes Throwable,
`FUN_0062ba80`) or 4 (other weapons)
takes 1 durability. In a classic game (`game+0x70` 0) a throwing weapon
returns at `0x559e88` with no roll. `tools/emu/wear_hit.py` runs it against
`Fight::wear`. At 0: armour breaks (`FUN_0055f850`: flag 0x100, its
stats off the owner); a stack loses one of its quantity and comes back
whole, its last running out as ammo does; any other weapon stays at 0.

Ammo run out (`FUN_00580310` → `FUN_00580030`): a magic or better weapon
(quality 4..9, `FUN_0062a0f0`) breaks and stays in hand; anything else
is destroyed and the inventory's next of the same class (not broken)
moves into the slot (`FUN_00562a30`).

Buttons at repair vendors: repair (frame 6) toggles like buy/sell and a
click repairs the worn or carried item; repair all (18) repairs the
worn items only: the 13 body slots, not the inventory grid or the stash
(below). `components/rules` `repair_cost` / `store_repair` /
`store_repair_all`.

## Gambling (FUN_0062efb0 mode 2 → FUN_00629370)

Menu entry 0xd46. The price is the item's normal version's: FUN_00629370
looks up FUN_006287d0(item), the Items record's normcode (+0x84) when it
is non-zero, else its code (+0x80) (`0x629379..0x62938b`), so an
exceptional or elite base on the tab costs what its normal one does
(`tools/emu/gamble_price.py`, 73,062 cases). Mode 2 takes this path when
the item's version (item data +0x30, FUN_0062a670) is at least 1; with 0
it is the normal record's +0xd4 (`0x62f09d..0x62f0af`, read, not run).
Rings and amulets cost their "gamble cost" column. Everything else, with
C = max(clvl, 5), qlvl the normal base's level and its uber / ultra codes:

    pb  = max(0, (clvl − exceptional qlvl) × 100 / 2 + 1)    (of 10000)
    pu  = max(0, (clvl − elite qlvl)       × 100 / 4 + 1)
    mix = ((10000 − pu − pb) × cost × avg stack + elite cost × pu
           + exceptional cost × pb) / 10000
    price = ((max(qlvl − 45, 0) − qlvl/2 + C) × 250 / 3 + mix)
            × ((2C + 1) / 3 + 20) / 15

(ItemsTxt fields: +0xd4 gamble cost, +0xe0 cost, +0xe4/+0xe8 min/max
stack, +0xfd level, +0x88/+0x8c uber/ultra codes.)

Stock (`FUN_00578790`, from the trade open `FUN_00578b30` →
`FUN_00578ae0`, once per player per talk, below): 14 items, all on the
proxy seed (`FUN_00536b40`):

- level = clvl − 5 + (seed % 10), under 6 → 5, over 98 → 99;
- base = rand(count) of the gamble table (`FUN_00638cc0`: gamble.txt
  sorted by Items +0xfd with game.exe's qsort, `FUN_00638ac0`, not
  stable; count = the bases up to that level); a classic game skips an
  expansion base (version ≥ 100) and rolls again;
- the first two are a ring and an amulet instead ("rin " / "amu ");
- upgrade (`FUN_005786a0`, expansion only): rand(10000) <
  (level − ubercode's level) × GambleUber + 1 takes the ubercode, else
  the same with the ultracode and GambleUltra; a weight under 1 rolls
  nothing (and skips the ultracode);
- quality: rand(100000) < rare + set + unique (DifficultyLevels +0x44,
  +0x48, +0x4c): < unique 7, < unique + set 5, else 6; otherwise magic;
- made as a drop (`FUN_00559ce0`), unidentified, put in the vendor's
  grid; one that doesn't fit ends the roll.

Buying one pays the gamble price of its code; the client's C->S 37
names it and the server identifies it (`FUN_00578640`). d2d:
`rules::open_gamble`, `gamble_upgrade_code`, `msvc_qsort` (the gamble
table's order checked against the emulator's), `store_gamble`.

The list is the player's own, and it lasts one talk with the vendor:

- `FUN_00578ae0` walks the vendor record's list at +8. It rolls only
  when no node holds the player's unit id.
- Each node is 12 bytes, allocated in `FUN_00578790`: `{inventory, unit
  id, next}`.
- `FUN_00536c50(game, player, npc)` is the same lookup, generalised: ECX
  `game` (passed straight through, unread, to `FUN_00535ea0`),
  EDX `player`, stack `npc`. It finds the NPC's 0x44-byte proxy record
  by `npc`'s id (`FUN_00535ea0`, the 0x40-slot pool at `game+0x1d24`; -1
  when `npc` is null) and, if it has a list (`+0xc` the count, `+8` the
  head), walks it for the node whose id (`+4`) is `player`'s id (`+0xc`,
  or -1 when `player` is null), returning its `+0`. 0 for no pool, no
  list or no match. Called at `FUN_00537680`, `FUN_00576650`,
  `FUN_00577830`, `FUN_00579430`, not `FUN_00578ae0` above, which inlines
  the same walk.
- Ending the talk (C->S 0x30, `54b9f0`) runs `FUN_00572f20`. It takes
  the player out of the NPC's list of talkers (the NPC's data +0x30).
  When that list is then empty, it frees the player's node
  (`FUN_00537190`).
- Once the node is freed, the next talk rolls a new list. While another
  player is still talking to the vendor, the closing player's node stays,
  and their next talk shows the same list.
- An interaction cut short (`FUN_00555500` → `FUN_00536b50`) frees the
  node whether or not anyone else is talking.

d2d (`World::deal`): CloseTrade with another player still talking to
the vendor (their `talking[0]`, on the same level) keeps the closer's
list in `World::kept_gambles`, and their next opening takes it back
instead of rolling; else the list is dropped and the next talk rolls a
new one. Leaving town drops the kept lists with the stocks
(`FUN_00536580` frees the record's +8 list too).

## Item generation (d2d, `components/rules` `generate_item`)

Affix level `ilvl − qlvl/2` below `99 − qlvl/2`, else `2·ilvl − 99`;
MagicPrefix/MagicSuffix rows (raw rows = the save's IDs) by spawnable,
level, maxlevel, rare, itype/etype and group, weighted by frequency;
mods → stats through Properties.txt funcs (1/2/3/5/6/7/8/10/11/15/16/17/
19/20/21/22). Uniques and sets by code and level, weighted by rarity,
else rare.


## Stash gold, button hovers

- The stash's gold (`FUN_00488100` with 0, LoD): goldcoinbtn frame 0 (1
  held) at x 155, bottom 100; the stash gold (stat 15) at x 245,
  baseline 100. Over the coin's box (`FUN_00486820`: 20x18 up from
  (153, 102)) string 0x101c "Withdraw" at x 133, baseline 82. The
  inventory's coin box is (483, 471) the same way. In a classic game
  (`FUN_0044dcc0` 0) all of the stash's sit 0xc4 lower (coin bottom foot -
  0xf4 against - 0x1b8, box foot - 0xf2 against - 0x1b6, Withdraw foot -
  0x106 against - 0x1ca), its grid is inventory.txt "Bank Page2" (record 8
  + 0x10, `FUN_004835b0`) and its `bank` art goes where `TradeStash`'s does
  (`FUN_0048edf0`: quarters at x, x + 0x100, bottoms foot - 0xe0 / - 0x30).
  d2d: `stash_gold_drop`, `stash_art_spot` (storage_close.hpp).
- The stash's most (`FUN_0048edf0` states 0xc / 0xd, 0x48f271..0x48f2e4):
  string 0xfd3 through swprintf (100 characters) with `FUN_00623460`'s
  answer, 2,500,000 for any unit (`MOV EAX,0x2625a0; RET 4`), colour 0, at
  x + 0x4e, baseline foot - 0x19f (classic foot - 0xdb, 0xc4 lower). No
  font is set for it; which one is current there is not traced. d2d:
  `stash_max_line`, `kStashGoldMax` (storage_close.hpp), drawn in Font16 by
  `draw_stash_gold`; `tools/emu/close_all_table.py` runs `FUN_00623460`.
- The server's 0x4f buttons with a stash open (`FUN_00564d50`): 0x13
  withdraws `n` (n <= stash gold, carried + n <= clvl x 10000
  (`FUN_00622e70`), else nothing moves and a message); 0x14 deposits
  `n` <= carried, up to the stash's 2,500,000 (`FUN_00623460`).
- The coins open the gold box (`0x454150`, mode in `0x7a279c`): 1 drop
  (the inventory's coin), 2 a trade's offer, 3 deposit (the inventory's
  coin with the stash open), 4 withdraw (the stash's). Prompts 0xfc1 /
  0xfce / 0xfd1 / 0xfd2 wrapped to 200 px, 24 down; `menu\dialogbackground`
  (210x158) top-left at (215, 140); `menu\spinner` (`0x4bc340`) bottom
  219 / 232 at x 224; the amount, an edit box (`0x4bbd80`) up to the gold
  it's from (stat 14, 15 to withdraw), 10 digits, bottom 228 from x 258,
  100 wide; a deposit's (mode 3) starts at all the gold carried (the
  opener ends by handing stat 14 to the box's slot +0x38, the number
  setter, ui-editbox.md; modes 6 and 7 too, but its five calls set ECX
  to 1, 2, 3, ESI + 4 and ESI + 1 at 0x486fa8..0x48a2ee), the others empty
  (d2d: `gold_box_starts_full`); while the box is up the grids hover
  nothing: its window (`FUN_004b7cd0`) first calls `FUN_004898d0` with 0
  (0x4b7ce8), clearing `0x721e34` (which the inventory's mouse-move
  handler `FUN_004873a0` needs) and the item under the cursor (`0x7bcbf4`),
  so no item tip and no green cell (d2d: `Hud::gold_box`);
  `panel\buysellbtn` OK (frame 16, 0xd49) / Cancel (10, 0x102e)
  bottom 287 at x 250 / 355 (`0x4baf20`, table `0x7275a8`). OK
  (`0x454080`): 0/1 C->S 0x50 (u32 player id, u32 amount; `FUN_00535510`
  drops it), 2 `FUN_004b9110` (0x4f 8), 3 0x4f 0x14, 4 0x4f 0x13; an
  amount of 0 sends nothing but a trade's.
- The box's fonts: the amount's edit box takes font 1 (Font16) as its
  last argument (+0x4e, `set_font` at 0x4bb246 / 0x4bb7fa). A button's
  string shows only while the mouse is over its art, x .. x + width by
  bottom - height .. bottom, edges in (ButtonImplementation's draw
  0x4bb000, slot 1 of vtable 0x6da6f4): Font16 (ECX 1 at 0x4bb088),
  colour 0, at x + (width - text) / 2, baseline bottom - height - 5
  (`FUN_00502320`), then the old font back. d2d: `draw_gold_box`.
- The spinner (`SpinnerImplementation`, vtable 0x6da83c; the box's
  callback 0x453fe0 adds the step, at most the gold it's from, or takes
  it, not below 0): a click on an arrow (`FUN_004bc0a0`) notes the tick
  and steps 1. While held, each draw (`FUN_004bbe70`) counts one more
  (+0x40, cleared on release) and asks `FUN_004bbfb0` for a step: none
  if under 70 ms (0x46) since the last, else 1 for the first second, the
  count >> 5 past 1000 ms, >> 4 past 2000, >> 2 past 3000, and (ms held
  >> 11) x the count past 4096. d2d counts its frames drawn the same
  (`GoldBox::draws`, `ClientSession::update`).
- Hover words are drawn last: `FUN_004886c0` only keeps them
  (`FUN_00502280`), and `FUN_00503000` paints them near the frame's end
  (char-panel.md "Hover texts"), over the gold line and the close buttons.
  The refusal box is drawn with the panels' NPC menu, over the panels'
  buttons. d2d: `KeptHover`; it leaves the hover out while the mouse is on
  a menu's box (whether game.exe does is not traced).
- A button's hover (`FUN_004886c0`): box x .. x + 0x2d by 432..474, the
  string centred on x = 80 + the button table's x, bottom 440. Repair
  all's string 0x276f ("Repair all equipment: %d") takes the total
  repair cost (`FUN_0062fe60`). It counts an item by its own test, not
  its price: one that passes `FUN_0062e660`, has durability
  (`FUN_00629930`) and isn't at its max (durability != max); a
  restocking stack (`FUN_0062e5d0`) under its max stack; or one with a
  charge missing (`FUN_0062a840`). So a whole item, priced 1, adds
  nothing. d2d: `rules::needs_repair`, used by `repair_all_cost` and
  `store_repair`. FUN_0062fe60 walks the 13 body slots only
  (`FUN_0063bde0(inventory, 0..0xc)` reads the body-location array, slot
  < 0xd), so an item in the inventory grid is neither priced nor
  repaired: the server's Repair All (`FUN_00578050`, flag 0x80000000)
  repairs what a second FUN_0062fe60 pass counts, through its callback
  `FUN_005762b0` → `FUN_005761c0`, a single repair's mend. d2d:
  `rules::repair_all_takes`. The sum is paid at once (`FUN_00576d90`,
  purse then stash) before anything is mended: short of it, nothing is
  repaired and the client is told it hasn't the gold (12, line 0x9e4);
  a sum of 0 does nothing (0x9dd). The sum is a 32-bit int: past 2^31
  (modded costs only) it wraps negative, and paying it empties a purse
  that the credit would push past its cap (bugs.md 50). An item counted at price 0 (an
  unidentified one with a charge missing) is left as it is: the mend
  asks the gate (`FUN_0062e660`) again. d2d: `rules::store_repair_all`
  → `rules::mend`.
- A bought scroll goes into a carried tome with room (`FUN_00577830` →
  `FUN_0055f640`), as one picked up does. 0x29 (`FUN_0054b710` →
  `FUN_0055ef20`) puts the held scroll into a stored tome of the same
  spell, quantity (stat 70) under its max.
- Anything else bought is a copy of the stock item (`FUN_0055a2a0`),
  its stack and all, offered to the belt first, as a pickup is
  (`FUN_0055e9b0` → `FUN_0063c790`; `FUN_00628ba0` lets every item
  through): a 1×1 Beltable potion to its matching column, else, autobelt,
  a free bottom box. Else the inventory's first free spot
  (`FUN_00560200` → `FUN_0063b950`); no room refunds it and answers 10
  (line 0x91c). d2d: `rules::store_buy` (`rules::belt_box`).
- Before the inventory, the item is offered to a body slot (from
  `LAB_00577d10`: `FUN_00562e00` → `FUN_0055d710` mode 0, as a pickup's
  `auto_equip_slot`). The buy's own gates come first:
  - With a weapon in hand (`FUN_0063bef0`, either arm, ItemTypes 0x2d),
    a bought weapon isn't offered (`FUN_00629bb0(item, 0x2d)`).
  - Bolts (`0x883e9c`, "cqv", set in `FUN_00536070`) only with a weapon
    in hand whose wclass (`FUN_00623c60` → `FUN_00629fe0`, Items +0xc0)
    is 7, xbw. Arrows (`0x883ea0`, "aqv") only with wclass 1, bow.
    Neither with no weapon in hand.

  In vanilla data every bow's wclass is bow and every crossbow's xbw, so
  `auto_equip_slot`'s own test (a weapon in hand that shoots the
  quiver's type) is the same one. d2d: `rules::store_buy`, given the
  World's wearer.
- Shift + right click fills (`FUN_004b2650`: mouse flag 4 and Items
  +0x1a5, Misc.txt multibuy: the potions, scrolls and keys, set C->S
  0x32's 0x80000000; the server, `FUN_0054bac0` → `FUN_00577830`, takes
  it for a perm item only, `FUN_00576ed0`: PermStoreItems, and hp4/5,
  mp4/5 in an expansion game):
  - a scroll fills its tome: purse / price of them, at most its room;
  - an AutoStack type (`FUN_0062e790`, the item's own ItemTypes row
    +0x13), priced at a quantity of 1, tops up the first carried stack
    of it with room, worn then backpack (`FUN_00577700`), with as many
    as the gold buys (none: 12, line 0x89a); with none carried, one
    stack of that many, at most its most (`FUN_006295b0`);
  - anything else is bought again while the belt takes it (upper rows too:
    `FUN_0055e9b0`, a column's lowest free box). The first copy the belt
    doesn't take, after one was bought, is offered to a body slot
    (`FUN_00562e00`), else dropped: 0x577d9c tests the bought flag
    (`[EBP-0x10]`) and jumps to `LAB_00577e68`, which puts the gold back
    (`FUN_0053ff00`), frees the copy (`FUN_00557fd0`) and returns with
    nothing said. Only a first copy goes to the inventory
    (`FUN_00560200`), so a fill doesn't spill there. Gold running out
    after one answers 12 (0x8d4).
  d2d: `rules::store_buy`'s `fill`, `cmd::Buy::fill`.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00486ae0` | the x of the inventory's hint line: panel + 0x110, or + 0x113 classic | lays the text out from its panel's left edge (panels.cpp draw_inventory) |
| `FUN_00487ea0` | fills one of the four 20-byte button records: string 0xd07 Buy / 0xd08 Sell, mode, frame, or empties it | works the four store buttons out from the vendor as it draws (store_button_frames) |
| `FUN_00489920` | in the gold button: PX+0x49..0x96, y H+PY-0x1c7..-0x1b6, classic -0x103..-0xf2 | opens the gold box from its own button test (update.cpp:112) |
| `FUN_00535f10`, `FUN_00536b20` | finds a vendor record by hcIdx, or reads / empties one of its lists | keeps the vendors' stock, gamble lists and talkers in maps by NPC (World::stocks, kept_gambles, npc_talkers): no vendor records |
| `FUN_00535f30`, `FUN_00536850` | puts a node on the record's queue (+0x14); only FUN_005367b0 / FUN_005368f0 act on it, both orphans, and FUN_00536580 frees it | keeps the vendors' stock, gamble lists and talkers in maps by NPC (World::stocks, kept_gambles, npc_talkers): no vendor records |
| `FUN_005762c0`, `FUN_005766d0`, `FUN_00576c30`, `FUN_00579360` | moves an item between the vendor's inventory and its proxy, sets item flag 0x10 / 1 and queues it for the update pass; a gamble item shows only to its list's owner (Hero::store, one a player) | keeps the vendors' stock, gamble lists and talkers in maps by NPC (World::stocks, kept_gambles, npc_talkers): no vendor records, no proxy inventory, no per-item store flags |
| `FUN_00577f30`, `FUN_00577fe0` | the NPC of the packet must be the one the player interacts with, else S->C 0x2a result 9; then FUN_00577830 / FUN_005770e0 | its Buy and Hire deal with the NPC the player's store or hire list is open at (Hero::store.npc): no NPC id in the command to refuse |
