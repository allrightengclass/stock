# -*- coding: utf-8 -*-
"""
갱신할 차례인지 판단한다. GitHub 예약 실행은 3~9시간씩 밀리므로 여러 번 예약해 두고,
아침(06~12시)과 저녁(16~24시) 시간대마다 처음 도착한 실행만 통과시킨다.
AI 분석이 실패한 채 저장됐으면 같은 시간대의 다음 실행이 다시 시도한다.
"""
import datetime
import json
import os

KST = datetime.timezone(datetime.timedelta(hours=9))


def _parse(s):
    try:
        return datetime.datetime.strptime(s.replace(" KST", ""), "%Y-%m-%d %H:%M").replace(tzinfo=KST)
    except (ValueError, AttributeError):
        return None


def slot_of(when):
    t = _parse(when) if isinstance(when, str) else when
    if not t:
        return None
    if 6 <= t.hour < 12 and t.weekday() < 6:                 # 월~토 아침 (토요일은 미국 금요일 마감)
        return f"{t.date()} 아침"
    if t.hour >= 16 and t.weekday() < 5:                     # 월~금 저녁
        return f"{t.date()} 저녁"
    return None


def should_run(now, data):
    last = _parse(data.get("updated_at"))
    if not last:
        return True, "이전 기록 없음"
    age = (now - last).total_seconds() / 3600
    if age < 0.75:
        return False, "방금 갱신됨"
    slot = slot_of(now)
    if not slot:
        idle = 52 if now.weekday() in (6, 0) else 20         # 예약이 통째로 누락됐을 때만 시간대 밖에서 실행
        return age > idle, f"시간대 밖, 마지막 갱신 {age:.1f}시간 전"
    if slot_of(last) != slot:
        return True, f"{slot} 첫 실행"
    if (data.get("brief") or {}).get("error"):
        return True, f"{slot} AI 분석 재시도"
    return False, f"{slot} 이미 갱신됨"


if __name__ == "__main__":
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "data.json"), encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    go, why = should_run(datetime.datetime.now(KST), data)
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        go, why = True, "수동 실행"
    print("실행" if go else "건너뜀", "·", why)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"run={'true' if go else 'false'}\n")
