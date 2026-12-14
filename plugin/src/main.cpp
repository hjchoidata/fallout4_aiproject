#include <F4SE/F4SE.h>
#include <RE/Fallout.h>

namespace
{
	// F4SE가 보내는 게임 상태 알림을 받는 함수
	void OnF4SEMessage(F4SE::MessagingInterface::Message* a_msg)
	{
		switch (a_msg->type) {
		case F4SE::MessagingInterface::kGameDataReady:
			REX::INFO("Game data ready");
			break;
		case F4SE::MessagingInterface::kNewGame:
		case F4SE::MessagingInterface::kPostLoadGame:
			REX::INFO("Save loaded or new game started");
			// 게임 기본 폰트가 한글을 못 그릴 수 있어서 화면 알림은 영어로 둔다
			RE::SendHUDMessage::ShowHUDMessage("AI Companion: ready", "", true, false);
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

	if (const auto* messaging = F4SE::GetMessagingInterface()) {
		messaging->RegisterListener(OnF4SEMessage);
	} else {
		REX::INFO("Messaging interface not available");
		return false;
	}

	return true;
}
