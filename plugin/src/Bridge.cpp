#include "Bridge.h"

#include "EventLog.h"

#include <F4SE/F4SE.h>
#include <RE/Fallout.h>

#include <atomic>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <string>
#include <thread>
#include <vector>

namespace Bridge
{
	namespace
	{
		std::atomic_bool g_started{ false };

		std::vector<std::string> ReadLines(const std::filesystem::path& a_path)
		{
			std::vector<std::string> lines;
			std::ifstream            file(a_path, std::ios::binary);
			std::string              line;
			while (std::getline(file, line)) {
				if (!line.empty() && line.back() == '\r') {
					line.pop_back();
				}
				// UTF-8 BOM 제거
				if (lines.empty() && line.starts_with("\xEF\xBB\xBF")) {
					line.erase(0, 3);
				}
				if (!line.empty()) {
					lines.push_back(line);
				}
			}
			return lines;
		}

		void ShowOnScreen(const std::string& a_text)
		{
			// 화면 알림은 게임 UI 스레드에서 띄워야 안전하다
			if (const auto* task = F4SE::GetTaskInterface()) {
				task->AddUITask([text = a_text]() {
					RE::SendHUDMessage::ShowHUDMessage(text.c_str(), "", false, false);
				});
			}
		}

		void Watch()
		{
			const auto path = EventLog::GetF4SEDir() / "FalloutAICompanion_say.txt";
			REX::INFO("Bridge: watching {}", path.string());

			while (true) {
				std::error_code ec;
				if (std::filesystem::exists(path, ec)) {
					const auto lines = ReadLines(path);
					std::filesystem::remove(path, ec);

					for (const auto& line : lines) {
						ShowOnScreen(line);
						EventLog::Write("companion_said", { { "text", line } });

						// 한 줄을 읽을 시간을 준 뒤 다음 줄을 띄운다 (글자 수에 비례)
						const auto wait = std::chrono::milliseconds(1500 + 60 * static_cast<int>(line.size() / 3));
						std::this_thread::sleep_for(wait);
					}
				}
				std::this_thread::sleep_for(std::chrono::milliseconds(300));
			}
		}
	}

	void Start()
	{
		if (g_started.exchange(true)) {
			return;
		}
		std::thread(Watch).detach();
	}
}
