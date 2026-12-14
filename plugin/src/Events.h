#pragma once

namespace Events
{
	// 게임 이벤트(처치, 장비 착용, 대화)에 기록기를 연결한다. 게임 데이터가 준비된 뒤 한 번만 부른다.
	void Register();

	// 세이브를 불러오거나 새 게임을 시작할 때 부른다. 파워아머·무기 상태 기억을 초기화한다.
	void OnSessionStart();
}
