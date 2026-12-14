#include <F4SE/F4SE.h>
#include <RE/Fallout.h>

#include "Bridge.h"
#include "EventLog.h"
#include "Events.h"

namespace
{
	// F4SE가 보내는 게임 상태 알림을 받는 함수
	void OnF4SEMessage(F4SE::MessagingInterface::Message* a_msg)
	{
		switch (a_msg->type) {
		case F4SE::MessagingInterface::kGameDataReady:
			REX::INFO("Game data ready");
			Events::Register();
			Bridge::Start();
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
