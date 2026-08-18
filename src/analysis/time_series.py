"""
时序异常检测引擎 (Time Series Anomaly Detection)

使用滚动窗口统计方法自动标注趋势数据中的异常点。
输入: get_view_trend() / get_sentiment_trend() 的输出
输出: 带 anomaly 标记的数据
"""
import math
from typing import Any


def detect_anomalies(
    data: list[dict],
    value_key: str = "views",
    window: int = 7,
    sigma: float = 2.0,
    min_values: int = 5,
) -> list[dict]:
    """
    滚动窗口异常检测。对每个点，用前 window 个点的均值±sigma*std 判定。

    Args:
        data: 按时间有序的 dict 列表，每个 dict 含 value_key
        value_key: 要检测的数值字段名
        window: 滚动窗口大小
        sigma: 标准差倍数（越大越不敏感）
        min_values: 最少需要多少个值才开始检测

    Returns:
        每个 dict 新增字段:
        - anomaly: bool
        - anomaly_direction: "up" | "down" | None
        - expected: float (窗口均值)
        - std: float (窗口标准差)
    """
    values = []
    result = []

    for i, point in enumerate(data):
        val = point.get(value_key)
        if val is None:
            result.append({
                **point,
                "anomaly": False,
                "anomaly_direction": None,
                "expected": None,
                "std": None,
            })
            continue

        values.append(val)

        if i < window or len(values) < min_values:
            result.append({
                **point,
                "anomaly": False,
                "anomaly_direction": None,
                "expected": None,
                "std": None,
            })
            continue

        # 用前 window 个值计算均值/标准差（不包括当前点）
        lookback = values[-window - 1:-1]
        if not lookback:
            result.append({
                **point,
                "anomaly": False,
                "anomaly_direction": None,
                "expected": None,
                "std": None,
            })
            continue

        mean = sum(lookback) / len(lookback)
        variance = sum((x - mean) ** 2 for x in lookback) / len(lookback)
        std = math.sqrt(variance) if variance > 0 else 0

        if std == 0:
            is_anomaly = False
            direction = None
        elif val > mean + sigma * std:
            is_anomaly = True
            direction = "up"
        elif val < mean - sigma * std:
            is_anomaly = True
            direction = "down"
        else:
            is_anomaly = False
            direction = None

        result.append({
            **point,
            "anomaly": is_anomaly,
            "anomaly_direction": direction,
            "expected": round(mean, 1) if not isinstance(val, int) else int(round(mean)),
            "std": round(std, 1) if not isinstance(val, int) else int(round(std)),
        })

    return result


def detect_sentiment_anomalies(
    data: list[dict],
    value_key: str = "avg_score",
    window: int = 7,
    sigma: float = 2.0,
) -> list[dict]:
    """
    情感数据异常检测。对 sentiment trend 数据特殊处理：
    只标记有值的点，跳过 None 值。
    """
    # 过滤掉 None 值计算统计，但保留原始序列
    valid_indices = []
    valid_values = []
    for i, point in enumerate(data):
        val = point.get(value_key)
        if val is not None:
            valid_indices.append(i)
            valid_values.append(val)

    if len(valid_values) < window + 1:
        return [{**p, "anomaly": False, "anomaly_direction": None,
                 "expected": None, "std": None} for p in data]

    # 用有效值做滚动检测
    anomaly_map = {}
    for idx_pos, i in enumerate(valid_indices):
        if idx_pos < window:
            anomaly_map[i] = (False, None, None, None)
            continue
        lookback = valid_values[idx_pos - window:idx_pos]
        mean = sum(lookback) / len(lookback)
        variance = sum((x - mean) ** 2 for x in lookback) / len(lookback)
        std = math.sqrt(variance) if variance > 0 else 0
        val = valid_values[idx_pos]

        if std == 0:
            anomaly_map[i] = (False, None, round(mean, 3), 0)
        elif val > mean + sigma * std:
            anomaly_map[i] = (True, "up", round(mean, 3), round(std, 3))
        elif val < mean - sigma * std:
            anomaly_map[i] = (True, "down", round(mean, 3), round(std, 3))
        else:
            anomaly_map[i] = (False, None, round(mean, 3), round(std, 3))

    result = []
    for i, point in enumerate(data):
        if i in anomaly_map:
            is_ano, direction, exp, stdev = anomaly_map[i]
            result.append({**point, "anomaly": is_ano, "anomaly_direction": direction,
                          "expected": exp, "std": stdev})
        else:
            result.append({**point, "anomaly": False, "anomaly_direction": None,
                          "expected": None, "std": None})
    return result
