// SPDX-License-Identifier: GPL-3.0-or-later
// Units and objects by the numbers game.exe and the data files use: the
// unit types (a DS1's and a room's unit lists), objects.txt OperateFn (what
// operating an object does) and the objects.txt rows (Id) the code names.
// Only the ones in use; the rest come from the tables at run time.
#pragma once

namespace d2d::rules {

// A unit's type (unit +0x00; a DS1 object's type): players, monsters,
// objects, missiles, items and warp tiles (LvlWarp rows).
namespace unit_type {
inline constexpr int kPlayer = 0;
inline constexpr int kMonster = 1;
inline constexpr int kObject = 2;
inline constexpr int kMissile = 3;
inline constexpr int kItem = 4;
inline constexpr int kWarp = 5;
}  // namespace unit_type

// Not drawn bright under the cursor (FUN_00464370): objects.txt SubClass 0x80, the doors, beds, dummies and a trap.
constexpr bool stays_dim(int object_id) {
    switch (object_id) {
        case 129: case 247: case 248: case 250: case 256: case 257: case 258: case 289: case 364: return true;
        default: return false;
    }
}

// objects.txt OperateFn: what operating the object does (docs/research/re/objects.md).
namespace operate_fn {
inline constexpr int kCasket = 1;           // FUN_00586410: opens only when its round drops
inline constexpr int kShrine = 2;           // FUN_00583c70
inline constexpr int kUrn = 3;              // FUN_005866c0
inline constexpr int kChest = 4;            // FUN_00585f60
inline constexpr int kBarrel = 5;           // FUN_005868a0
inline constexpr int kMoldyTome = 6;        // FUN_00594e70: the Forgotten Tower's
inline constexpr int kExplodingBarrel = 7;
inline constexpr int kDoor = 8;             // FUN_00581d40
inline constexpr int kCairnStone = 9;
inline constexpr int kGibbet = 10;          // Cain's cage in Tristram
inline constexpr int kInifussTree = 12;
inline constexpr int kCorpse = 14;          // FUN_005867a0
inline constexpr int kTrapDoor = 16;        // FUN_00581eb0
inline constexpr int kSecretDoor = 18;      // FUN_00583ff0
inline constexpr int kArmorStand = 19;
inline constexpr int kWeaponRack = 20;
inline constexpr int kMalusStand = 21;      // the Horadric Malus' stand
inline constexpr int kWell = 22;            // FUN_005858a0
inline constexpr int kWaypoint = 23;        // FUN_00584e30
inline constexpr int kBookshelf = 26;       // FUN_00584060
inline constexpr int kTrapObject = 30;      // FUN_00581cd0: the exploding chest
inline constexpr int kSunAltar = 24;
inline constexpr int kTeleportPad = 27;     // FUN_00581bf0: the Arcane Sanctuary's pads
inline constexpr int kSanctuaryPortal = 34; // FUN_005846b0: Palace Cellar 3 <-> the Arcane Sanctuary
inline constexpr int kJournal = 42;         // FUN_0059b970: Horazon's Journal
inline constexpr int kOrifice = 25;         // FUN_0059dc70: where the Horadric Staff goes        // FUN_0059a7e0: the Tainted Sun's altar
inline constexpr int kStash = 32;
inline constexpr int kSewerStairs = 44;     // FUN_005b84e0: the sewers' way down, open (mode 2) by the lever (a3q2, object 366)
inline constexpr int kSewerLever = 45;      // FUN_005b8530 (object 367)
inline constexpr int kCompellingOrb = 53;   // FUN_005bb980: hit with Khalim's Will (a3q5, object 404)
inline constexpr int kKhalimHeart = 57, kKhalimEye = 58, kKhalimBrain = 59;   // the Khalim chests (a3q2: FUN_005b8860 / 005b8940 / 005b8a20)
inline constexpr int kGidbinnAltar = 31;    // FUN_005b9b40: the Gidbinn's altar (a3q3, object 252)
inline constexpr int kLamTome = 28;         // FUN_005b7a60: Lam Esen's tome on its stand (a3q1)
inline constexpr int kHellgate = 46;        // the red portal to the Pandemonium Fortress (a3q6)
// Act 4's (quests-act4.md): the burning souls' (FUN_005869f0), the Hellforge
// (FUN_005b5c10), the seals (52 FUN_005b5630; 54 / 55 / 56 each with its
// boss, FUN_005b6b70..), Tyrael's last portal to Harrogath (FUN_005b5880).
inline constexpr int kBurningSoul = 48, kHellforge = 49, kSeal = 52, kSealInfector = 54, kSealDeSeis = 55, kSealVizier = 56, kLastPortal = 73;
inline constexpr int kCubeChest = 39, kScrollChest = 40, kShaftChest = 41;   // the Horadric Staff's chests (FUN_00599df0 / FUN_00599c10 / FUN_00599cf0)
// More that queue event 1 themselves (objects.md, the table at 0x732d18).
inline constexpr int kPortal = 15;          // FUN_00584870: the town portals (objects 59 / 60)
inline constexpr int kSlimeDoor = 29;       // FUN_005821a0: objects 229 / 230
inline constexpr int kWirtBody = 33;        // FUN_00583e70: object 268
inline constexpr int kStairs = 47;          // FUN_00581f60: objects 194 / 195
inline constexpr int kDuranceStairs = 50;   // FUN_00582180: open (mode 2), 47's way through; the way down to the Durance (386)
inline constexpr int kGate = 61;            // FUN_00582080: the town gate (449), the pen door (508)
inline constexpr int kJungleStash = 51;     // LAB_00583f10: Act 3's stashes, objects 185..188
inline constexpr int kAncientsAltar = 65;   // FUN_0058d310: the Summit's altar (546)
inline constexpr int kAncientsDoor = 66;    // FUN_0058d400: to the Worldstone Keep (547)
inline constexpr int kFrozenAnya = 67;      // FUN_0058abc0: object 558
inline constexpr int kBaalsPortal = 70;     // FUN_0058e6a0: the Throne's and the Chamber's (563 / 569)
inline constexpr int kHomePortal = 72;      // FUN_0058e740: the last portal home (565)
inline constexpr int kEvilUrn = 68;         // FUN_00586520: object 466
}  // namespace operate_fn

// objects.txt rows (Id).
namespace object_ids {
inline constexpr int kTyraelDoor = 153;        // InitFn 38, FUN_0059dad0
inline constexpr int kArcaneSpikes = 196, kTombSpikes = 261;   // InitFn 24's
inline constexpr int kExplodingBarrel = 11;   // Barrel (BarrelExploding)
inline constexpr int kStoneAlpha = 17;        // the Cairn stone the portal opens by
inline constexpr int kGibbet = 26;
inline constexpr int kRiver1 = 40, kRiver2 = 41, kRiver3 = 42;   // the river's drawn water (drlg river_rows)
inline constexpr int kRiverSound = 65;        // "invisible river sound1"
inline constexpr int kMephistoBridge = 341;   // InitFn 45: rises over the lava once he's dead (a3q6)
inline constexpr int kHellgate = 342;         // InitFn 44: the red portal to Act 4 (a3q6)
inline constexpr int kGidbinnStand = 251;     // InitFn 39 (FUN_005b9d40): the Docks' stand Ormus puts the Gidbinn on (a3q3)
inline constexpr int kDiabloStart = 255;      // InitFn 55: where Diablo comes (a4q2)
inline constexpr int kCainStart = 385;        // InitFn 54 (FUN_005940e0): where camp Cain is made (a1q4)
inline constexpr int kLastPortal = 566;       // OperateFn 73: Tyrael's portal to Harrogath (a4q2, LoD)
inline constexpr int kLargeChestR = 371;      // the Countess' treasure chests
inline constexpr int kSparklyChest = 397;     // rolls its own table (open_container)
inline constexpr int kTownPortal = 59;        // a cyan automap mark (FUN_00459bc0)
inline constexpr int kPermanentPortal = 60;   // cyan too, but on levels 111, 112, 117, 125..127
inline constexpr int kBank = 267;             // the stash: an automap icon only in Acts 3 and 4 (FUN_00458dc0)
inline constexpr int kSewerStairs = 366;      // its automap icon only open (mode 2)
inline constexpr int kSanctuaryWaypoint = 402;   // its automap icon only in the Arcane Sanctuary
inline constexpr int kSubclassWaypoint = 0x40;   // objects.txt SubClass bit: a waypoint
// A red portal's InitFn 12 (FUN_0054fe70) on the Frigid Highlands, the Arreat Plateau or the Frozen Tundra
// (0x6f, 0x70, 0x75): its data byte +4 0x7d, 0x7e, 0x7f (Abaddon, the Pit of Acheron, the Infernal Pit) and
// event 11 next frame (FUN_00581410 -> FUN_0056cf40), its twin there. 0 for any other level: there it opens no
// pair of its own (its quest or its twin's maker does).
[[nodiscard]] constexpr int red_portal_destination(int level) {
    switch (level) {
    case 0x6f: return 0x7d;
    case 0x70: return 0x7e;
    case 0x75: return 0x7f;
    default: return 0;
    }
}
}  // namespace object_ids

}  // namespace d2d::rules
