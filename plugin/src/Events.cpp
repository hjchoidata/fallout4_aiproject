#include "Events.h"

#include "EventLog.h"

#include <F4SE/F4SE.h>
#include <RE/Fallout.h>

#include <chrono>
#include <mutex>
#include <string>
#include <unordered_map>

namespace Events
{
	namespace
	{
		using Fields = std::vector<std::pair<std::string, std::string>>;

		std::mutex  g_stateLock;
		std::string g_lastWeapon;  // 플레이어가 마지막으로 든 무기 이름

		std::string NameOf(RE::TESObjectREFR* a_ref)
		{
			if (!a_ref) {
				return "";
			}
			const char* name = a_ref->GetDisplayFullName();
			return name ? name : "";
		}

		std::string NameOf(const RE::TESForm* a_form)
		{
			if (!a_form) {
				return "";
			}
			return std::string(RE::TESFullName::GetFullName(*a_form));
		}

		std::string PlayerLocation()
		{
			auto* player = RE::PlayerCharacter::GetSingleton();
			if (!player) {
				return "";
			}
			return NameOf(player->GetCurrentLocation());
		}

		// 처치: 플레이어가 죽였거나 플레이어가 죽었을 때만 기록
		class DeathSink final : public RE::BSTEventSink<RE::TESDeathEvent>
		{
		public:
			RE::BSEventNotifyControl ProcessEvent(const RE::TESDeathEvent& a_event, RE::BSTEventSource<RE::TESDeathEvent>*) override
			{
				if (!a_event.dead) {
					return RE::BSEventNotifyControl::kContinue;
				}

				auto* dying = a_event.actorDying.get();
				auto* killer = a_event.actorKiller.get();
				const bool playerKilled = killer && killer->IsPlayerRef();
				const bool playerDied = dying && dying->IsPlayerRef();
				if (!playerKilled && !playerDied) {
					return RE::BSEventNotifyControl::kContinue;
				}

				std::string weapon;
				{
					const std::lock_guard lock(g_stateLock);
					weapon = g_lastWeapon;
				}

				if (playerKilled) {
					EventLog::Write("kill", {
						{ "target", NameOf(dying) },
						{ "weapon", weapon },
						{ "location", PlayerLocation() },
					});
				} else {
					EventLog::Write("player_death", {
						{ "killer", NameOf(killer) },
						{ "location", PlayerLocation() },
					});
				}
				return RE::BSEventNotifyControl::kContinue;
			}
		};

		// 장비: 플레이어가 무기·방어구를 착용/해제할 때 기록
		class EquipSink final : public RE::BSTEventSink<RE::TESEquipEvent>
		{
		public:
			RE::BSEventNotifyControl ProcessEvent(const RE::TESEquipEvent& a_event, RE::BSTEventSource<RE::TESEquipEvent>*) override
			{
				auto* actor = a_event.actor.get();
				if (!actor || !actor->IsPlayerRef()) {
					return RE::BSEventNotifyControl::kContinue;
				}

				const auto* form = RE::TESForm::GetFormByID(a_event.baseObject);
				if (!form) {
					return RE::BSEventNotifyControl::kContinue;
				}

				std::string slot;
				if (form->Is(RE::ENUM_FORM_ID::kWEAP)) {
					slot = "weapon";
				} else if (form->Is(RE::ENUM_FORM_ID::kARMO)) {
					slot = "armor";
				} else {
					return RE::BSEventNotifyControl::kContinue;  // 음식·약 등은 기록하지 않음
				}

				const auto name = NameOf(form);
				if (slot == "weapon" && a_event.equipped) {
					const std::lock_guard lock(g_stateLock);
					g_lastWeapon = name;
				}

				EventLog::Write(a_event.equipped ? "equip" : "unequip", {
					{ "slot", slot },
					{ "item", name },
				});
				return RE::BSEventNotifyControl::kContinue;
			}
		};

		// 대화: 플레이어가 NPC와 실제로 대화 중일 때(대화 메뉴가 열려 있을 때)만 기록.
		// - 라디오 방송·신호(사람이 아닌 화자)는 제외
		// - 전투 중 외침, 개 짖는 소리 같은 혼잣말(bark)은 대화 메뉴가 닫혀 있으므로 제외
		// - 같은 상대와의 연속 대사는 60초에 한 번만 남긴다
		class TopicSink final : public RE::BSTEventSink<RE::TESTopicInfoEvent>
		{
		public:
			RE::BSEventNotifyControl ProcessEvent(const RE::TESTopicInfoEvent& a_event, RE::BSTEventSource<RE::TESTopicInfoEvent>*) override
			{
				if (a_event.eventType.get() != RE::TESTopicInfoEvent::EventType::kBegin) {
					return RE::BSEventNotifyControl::kContinue;
				}

				auto* speaker = a_event.speakerRef.get();
				if (!speaker || speaker->IsPlayerRef()) {
					return RE::BSEventNotifyControl::kContinue;
				}

				// 사람(액터)만: 라디오 송신기 같은 물체는 kACHR가 아니다
				if (!speaker->Is(RE::ENUM_FORM_ID::kACHR)) {
					return RE::BSEventNotifyControl::kContinue;
				}

				// 실제 대화 중일 때만
				const auto* ui = RE::UI::GetSingleton();
				if (!ui || !ui->GetMenuOpen<RE::DialogueMenu>()) {
					return RE::BSEventNotifyControl::kContinue;
				}

				const auto name = NameOf(speaker);
				if (name.empty()) {
					return RE::BSEventNotifyControl::kContinue;
				}

				const auto now = std::chrono::steady_clock::now();
				{
					const std::lock_guard lock(_lock);
					auto& last = _lastSeen[speaker->GetFormID()];
					if (last.time_since_epoch().count() != 0 && now - last < std::chrono::seconds(60)) {
						return RE::BSEventNotifyControl::kContinue;
					}
					last = now;
				}

				EventLog::Write("conversation", {
					{ "speaker", name },
					{ "location", PlayerLocation() },
				});
				return RE::BSEventNotifyControl::kContinue;
			}

		private:
			std::mutex                                                              _lock;
			std::unordered_map<RE::TESFormID, std::chrono::steady_clock::time_point> _lastSeen;
		};

		DeathSink g_deathSink;
		EquipSink g_equipSink;
		TopicSink g_topicSink;
		bool      g_registered = false;
	}

	void Register()
	{
		if (g_registered) {
			return;
		}

		if (auto* source = RE::TESDeathEvent::GetEventSource()) {
			source->RegisterSink(&g_deathSink);
			REX::INFO("Registered death events");
		}
		if (auto* source = RE::TESEquipEvent::GetEventSource()) {
			source->RegisterSink(&g_equipSink);
			REX::INFO("Registered equip events");
		}
		if (auto* source = RE::TESTopicInfoEvent::GetEventSource()) {
			source->RegisterSink(&g_topicSink);
			REX::INFO("Registered dialogue events");
		}

		g_registered = true;
	}
}
