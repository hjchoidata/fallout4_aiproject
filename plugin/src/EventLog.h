#pragma once

#include <filesystem>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace EventLog
{
	// 문서\My Games\Fallout4\F4SE 폴더 경로
	std::filesystem::path GetF4SEDir();

	// 기록 파일을 연다: 문서\My Games\Fallout4\F4SE\FalloutAICompanion_events.jsonl
	void Init();

	// 한 줄짜리 JSON 기록을 남긴다. a_fields는 (키, 값) 목록이며 값은 모두 문자열로 저장한다.
	void Write(std::string_view a_type, const std::vector<std::pair<std::string, std::string>>& a_fields);
}
