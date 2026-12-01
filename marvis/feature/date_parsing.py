"""Explicit date parsing for reviewed recipes, also used during parameter replay."""

from datetime import date, datetime
import re

import numpy as np
import pandas as pd

from marvis.feature.errors import FeatureError


AVERAGE_MONTH_DAYS = 30.436875


def parse_dates(values, date_format, invalid_dates):
    """Parse without inference, numeric timestamps, whitespace repair or local time."""
    if not isinstance(date_format, str) or not date_format or invalid_dates not in {"reject", "missing"}:
        raise FeatureError("日期解析需要明确格式和无效日期处理。")
    # Locale-dependent names and incomplete dates are deliberately unsupported.
    if date_format != "native":
        directives = re.findall(r"%([A-Za-z%])", date_format)
        if (not {"Y", "m", "d"}.issubset(directives)
                or set(directives) - set("YmdHMSfz%") or len(directives) != len(set(directives))):
            raise FeatureError("日期格式须包含四位年、月、日，只支持明确数字日期与时间。")
    parsed, invalid, missing, zones = [], 0, 0, set()
    for value in values:
        if pd.isna(value):
            parsed.append(pd.NaT)
            missing += 1
            continue
        try:
            if date_format == "native":
                if not isinstance(value, (date, datetime, pd.Timestamp, np.datetime64)):
                    raise ValueError("native date required")
                stamp = pd.Timestamp(value)
            else:
                if not isinstance(value, str):
                    raise ValueError("text date required")
                parsed_value = datetime.strptime(value, date_format)
                # strptime accepts under-padded fields. Require the exact format.
                if parsed_value.strftime(date_format) != value:
                    raise ValueError("date format mismatch")
                stamp = pd.Timestamp(parsed_value)
            # Guarantee the representation used by pandas subtraction is lossless.
            stamp = stamp.as_unit("ns", round_ok=False)
            zones.add(str(stamp.tz) if stamp.tz is not None else None)
            parsed.append(stamp)
        except (ValueError, TypeError, OverflowError):
            invalid += 1
            parsed.append(pd.NaT)
    if len(zones) > 1:
        raise FeatureError("日期时区混用，请先提供同一时区的日期；不会转换为本机时区。")
    if invalid and invalid_dates == "reject":
        raise FeatureError(f"存在 {invalid} 个不符合声明格式的日期，请修复或明确转为缺失。")
    zone = next(iter(zones), None)
    dtype = pd.DatetimeTZDtype(tz=zone, unit="ns") if zone is not None else "datetime64[ns]"
    result = pd.Series(parsed, index=values.index, dtype=dtype)
    return result, {"original_missing": missing, "parse_failures": invalid, "valid_dates": len(values) - missing - invalid}


def explicit_anchor(frame, item):
    anchor = item.get("anchor")
    if item.get("anchor_kind") == "column":
        if anchor not in frame.columns:
            raise FeatureError("参考日期字段不存在。")
        dates, counts = parse_dates(frame[anchor], item.get("anchor_format"), item.get("anchor_invalid_dates"))
        return dates, str(anchor), counts
    if item.get("anchor_kind") != "literal" or not isinstance(anchor, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", anchor):
        raise FeatureError("请明确参考日期为字段或固定 ISO 日期。")
    dates, counts = parse_dates(pd.Series([anchor] * len(frame), index=frame.index), "%Y-%m-%d", "reject")
    return dates, "ref", counts
