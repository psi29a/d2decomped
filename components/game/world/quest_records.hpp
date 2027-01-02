// SPDX-License-Identifier: GPL-3.0-or-later
// One game's quest records, behind World::quest_records: World names each
// by reference, so only a file that reads a quest includes that quest.
#pragma once

#include <act1/andariel.hpp>
#include <act1/burial_grounds.hpp>
#include <act1/cain.hpp>
#include <act1/den.hpp>
#include <act1/tools.hpp>
#include <act1/tower.hpp>
#include <act2/arcane.hpp>
#include <act2/horadric_staff.hpp>
#include <act2/opening.hpp>
#include <act2/radament.hpp>
#include <act2/seven_tombs.hpp>
#include <act2/summoner.hpp>
#include <act2/tainted_sun.hpp>
#include <act3/blackened_temple.hpp>
#include <act3/blade.hpp>
#include <act3/golden_bird.hpp>
#include <act3/guardian.hpp>
#include <act3/khalim.hpp>
#include <act3/lam_esen.hpp>
#include <act4/hellforge.hpp>
#include <act4/izual.hpp>
#include <act4/terror.hpp>
#include <act5/betrayal.hpp>
#include <act5/eve.hpp>
#include <act5/prison.hpp>
#include <act5/rescue.hpp>
#include <act5/rite.hpp>
#include <act5/siege.hpp>

namespace d2d::game {

struct World;

struct QuestRecords {
    d2d::rules::DenQuest den;
    d2d::rules::AndyQuest andy;
    d2d::rules::BurialQuest burial;
    d2d::rules::TowerQuest tower;
    d2d::rules::ToolsQuest tools;
    d2d::rules::CainQuest cain;
    d2d::rules::ActTwoOpening opening2;
    d2d::rules::RadamentQuest radament;
    d2d::rules::LamEsenQuest lam_esen;
    d2d::rules::GoldenBirdQuest golden_bird;
    d2d::rules::BladeQuest blade;
    d2d::rules::KhalimQuest khalim;
    d2d::rules::BlackenedTempleQuest temple;
    d2d::rules::GuardianQuest guardian;
    d2d::rules::IzualQuest izual;
    d2d::rules::HellforgeQuest hellforge;
    d2d::rules::TerrorQuest terror;
    d2d::rules::SiegeQuest siege;
    d2d::rules::RescueQuest rescue;
    d2d::rules::PrisonQuest prison;
    d2d::rules::BetrayalQuest betrayal;
    d2d::rules::RiteQuest rite;
    d2d::rules::EveQuest eve;
    d2d::rules::TaintedSunQuest tainted;
    d2d::rules::HoradricStaffQuest staff;
    d2d::rules::ArcaneQuest arcane;
    d2d::rules::SummonerQuest summoner;
    d2d::rules::SevenTombsQuest tombs;
};

// What of Khalim's parts and of the Horadric Staff the acting player carries.
[[nodiscard]] d2d::rules::KhalimQuest::Parts khalim_parts(const World& world);
[[nodiscard]] d2d::rules::HoradricStaffQuest::Items staff_items(const World& world);

}  // namespace d2d::game
