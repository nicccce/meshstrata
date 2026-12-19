"""关联一个已开启月流量监测的节点。只读示例，按十进制 GB 展示。"""

import json
import os
import sys
from datetime import datetime


def report():
    quota = json.loads(os.getenv("MS_QUOTA") or "{}")
    usage = quota.get("usage") or {}
    if not quota:
        return {"status": "warning", "summary": "请关联已开启月流量监测的节点"}
    if usage.get("used_bytes") is None:
        return {"status": "warning", "summary": "暂无流量读数，请等待采样或用运营商账单校准"}

    limit = int(quota["policy"]["limit_bytes"])
    used = int(usage["used_bytes"])
    remaining = max(0, limit - used)
    start, now, reset = (datetime.fromisoformat(usage[key]) for key in ("starts_at", "as_of", "resets_at"))
    seconds_left = (reset - now).total_seconds()
    if not start <= now < reset:
        return {"status": "warning", "summary": "账期与读数时间不一致，请核对重置日"}

    incomplete = usage["sample_count"] < usage["expected_samples"]
    print(f'有效采样 {usage["sample_count"]} / {usage["expected_samples"]} 分钟', file=sys.stderr)
    status = "ok"
    summary = "用量正常"
    if used >= limit:
        status, summary = "error", "已用完本期额度"
    elif usage["status"] == "warning":
        status, summary = "warning", "已达到预警线"
    if incomplete:
        status = "error" if status == "error" else "warning"
        summary = "采样不完整，请先核对运营商账单" if used < limit else summary + "，采样不完整"

    metrics = [
        {"label": "已用比例", "value": round(100 * used / limit, 2), "unit": "%", "max": 100},
        {"label": "剩余额度", "value": round(remaining / 1e9, 3), "unit": "GB"},
    ]
    if not incomplete:
        # For the final fraction of a day, show only the actual remaining allowance.
        daily = remaining / max(1, seconds_left / 86400)
        metrics.append({"label": "未来 24 小时可用" if seconds_left >= 86400 else "重置前可用",
                        "value": round(daily / 1e9, 3), "unit": "GB"})
    return {
        "status": status,
        "summary": summary,
        "metrics": metrics,
        "rows": [{"已用 GB": round(used / 1e9, 3), "额度 GB": round(limit / 1e9, 3),
                  "重置时间 (UTC)": reset.strftime("%Y-%m-%d %H:%M")}],
    }


print(json.dumps(report(), ensure_ascii=False))
