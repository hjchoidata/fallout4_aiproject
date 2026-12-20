#include <F4SE/F4SE.h>
#include <RE/Fallout.h>

#include <format>
#include <string>

#include "Bridge.h"
#include "EventLog.h"
#include "Events.h"

namespace
{
	constexpr std::string_view kCompanionPlugin = "FalloutAICompanion.esp";
	std::string                g_pluginStatus = "동료 데이터 파일이 켜져 있지 않음";

	// 우리 .esp가 게임에 불러와졌는지, 그 안의 NPC 소환 번호가 무엇인지 찾아서 기록한다.
	// (게임 콘솔의 help 명령은 에디터 ID로는 찾지 못해서, 소환 번호를 직접 알려 주기 위함)
	void CheckCompanionPlugin()
	{
		auto* data = RE::TESDataHandler::GetSingleton();
		const auto* file = data ? data->LookupLoadedModByName(kCompanionPlugin) : nullptr;
		if (!file) {
			REX::INFO("{} is NOT loaded (check plugins.txt)", kCompanionPlugin);
			EventLog::Write("plugin_check", { { "loaded", "false" } });
			return;
		}

		const bool light = file->IsLight();
		REX::INFO("{} loaded (index {:02X}{})", kCompanionPlugin,
			light ? file->GetSmallFileCompileIndex() : file->GetCompileIndex(), light ? ", light" : "");

		std::string firstId;
		for (auto* npc : data->GetFormArray<RE::TESNPC>()) {
			if (!npc || npc->GetFile(0) != file) {
				continue;
			}
			const auto id = std::format("{:08X}", npc->GetFormID());
			const std::string name(RE::TESFullName::GetFullName(*npc));
			REX::INFO("NPC from {}: {} '{}'", kCompanionPlugin, id, name);
			EventLog::Write("plugin_npc", { { "form_id", id }, { "name", name } });
			if (firstId.empty()) {
				firstId = id;
			}
		}
		g_pluginStatus = firstId.empty() ? "동료 데이터 켜짐 (NPC 없음)" : "동료 소환 번호: " + firstId;
	}
	// F4SE가 보내는 게임 상태 알림을 받는 함수
	void OnF4SEMessage(F4SE::MessagingInterface::Message* a_msg)
	{
		switch (a_msg->type) {
		case F4SE::MessagingInterface::kGameDataReady:
			REX::INFO("Game data ready");
			Events::Register();
			Bridge::Start();
			CheckCompanionPlugin();
			break;
		case F4SE::MessagingInterface::kNewGame:
		case F4SE::MessagingInterface::kPostLoadGame:
			REX::INFO("Save loaded or new game started");
			Events::OnSessionStart();
			EventLog::Write("session_start", {
				{ "kind", a_msg->type == F4SE::MessagingInterface::kNewGame ? "new_game" : "load_game" },
			});
			// 한글 패치 환경에서 UTF-8 한글이 정상 표시됨을 확인 (2026-12-14)
			RE::SendHUDMessage::ShowHUDMessage("AI 동료: 기록 시작", "", true, false);
			RE::SendHUDMessage::ShowHUDMessage(g_pluginStatus.c_str(), "", true, false);
			break;
		default:
			break;
		}
	}
}

F4SE_PLUGIN_LOAD(const F4SE::LoadInterface* a_f4se)
{
	F4SE::Init(a_f4se);

	REX::INFO(
		"FalloutAICompanion loaded (runtime {}, F4SE {})",
		F4SE::GetRuntimeVersion().string(),
		F4SE::GetF4SEVersion().string());

	EventLog::Init();

	if (const auto* messaging = F4SE::GetMessagingInterface()) {
		messaging->RegisterListener(OnF4SEMessage);
	} else {
		REX::INFO("Messaging interface not available");
		return false;
	}

	return true;
}
