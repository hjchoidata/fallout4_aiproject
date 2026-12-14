#include "EventLog.h"

#include <F4SE/F4SE.h>
#include <REX/LOG.h>
#include <REX/W32/OLE32.h>
#include <REX/W32/SHELL32.h>

#include <chrono>
#include <filesystem>
#include <format>
#include <fstream>
#include <mutex>

namespace EventLog
{
	namespace
	{
		std::mutex    g_lock;
		std::ofstream g_file;

		std::filesystem::path GetLogPath()
		{
			return GetF4SEDir() / "FalloutAICompanion_events.jsonl";
		}

		// JSON 문자열 안에 넣을 수 있게 따옴표·역슬래시·줄바꿈을 이스케이프한다
		std::string Escape(std::string_view a_in)
		{
			std::string out;
			out.reserve(a_in.size());
			for (const char c : a_in) {
				switch (c) {
				case '"':
					out += "\\\"";
					break;
				case '\\':
					out += "\\\\";
					break;
				case '\n':
					out += "\\n";
					break;
				case '\r':
					out += "\\r";
					break;
				case '\t':
					out += "\\t";
					break;
				default:
					if (static_cast<unsigned char>(c) < 0x20) {
						out += std::format("\\u{:04x}", static_cast<int>(c));
					} else {
						out += c;
					}
					break;
				}
			}
			return out;
		}

		std::string Now()
		{
			const auto now = std::chrono::floor<std::chrono::seconds>(std::chrono::system_clock::now());
			try {
				const std::chrono::zoned_time local{ std::chrono::current_zone(), now };
				return std::format("{:%Y-%m-%d %H:%M:%S}", local);
			} catch (...) {
				return std::format("{:%Y-%m-%d %H:%M:%S}", now);
			}
		}
	}

	std::filesystem::path GetF4SEDir()
	{
		wchar_t* docs = nullptr;
		const auto hr = REX::W32::SHGetKnownFolderPath(REX::W32::FOLDERID_Documents, REX::W32::KF_FLAG_DEFAULT, nullptr, &docs);
		std::filesystem::path path;
		if (hr >= 0 && docs) {
			path = docs;
		}
		if (docs) {
			REX::W32::CoTaskMemFree(docs);
		}
		return path / "My Games" / "Fallout4" / "F4SE";
	}

	void Init()
	{
		const auto path = GetLogPath();
		std::error_code ec;
		std::filesystem::create_directories(path.parent_path(), ec);

		const std::lock_guard lock(g_lock);
		g_file.open(path, std::ios::out | std::ios::app | std::ios::binary);
		if (g_file.is_open()) {
			REX::INFO("Event log: {}", path.string());
		} else {
			REX::INFO("Event log: failed to open file");
		}
	}

	void Write(std::string_view a_type, const std::vector<std::pair<std::string, std::string>>& a_fields)
	{
		std::string line = std::format(R"({{"time":"{}","type":"{}")", Now(), Escape(a_type));
		for (const auto& [key, value] : a_fields) {
			line += std::format(R"(,"{}":"{}")", Escape(key), Escape(value));
		}
		line += "}\n";

		const std::lock_guard lock(g_lock);
		if (g_file.is_open()) {
			g_file << line;
			g_file.flush();
		}
	}
}
