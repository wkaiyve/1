import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import jsonify, request
from sqlalchemy.exc import IntegrityError

import config
from wxcloudrun import db
from wxcloudrun.model import CustomTracker, DailyRecord, User, UserCustomData, UserProfile


HANDLE_RE = re.compile(r"^[A-Za-z0-9_]{6,20}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def ok(data, status=200):
    return jsonify({"code": 0, "data": data}), status


def fail(message, status=400, code=None):
    return jsonify({"code": code if code is not None else status, "errorMsg": message}), status


def request_identity():
    openid = (request.headers.get("X-WX-OPENID") or "").strip()
    if not openid and config.ALLOW_TEST_AUTH:
        openid = (request.headers.get("X-Test-OpenID") or "").strip()
    unionid = (request.headers.get("X-WX-UNIONID") or "").strip() or None
    return openid, unionid


def get_or_create_current_user():
    openid, unionid = request_identity()
    if not openid:
        return None, fail("无法识别微信用户身份", 401, 401)

    user = User.query.filter_by(openid=openid).first()
    if user:
        if unionid and user.unionid != unionid:
            user.unionid = unionid
            db.session.commit()
        return user, None

    user = User(openid=openid, unionid=unionid)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        user = User.query.filter_by(openid=openid).first()
        if not user:
            return None, fail("创建用户失败", 500)
    return user, None


def get_current_user_only():
    openid, _unionid = request_identity()
    if not openid:
        return None, fail("无法识别微信用户身份", 401, 401)
    user = User.query.filter_by(openid=openid).first()
    if not user:
        return None, fail("用户尚未初始化", 401, 401)
    return user, None


def normalize_handle(value):
    return str(value or "").strip().lower()


def validate_handle(value):
    text = str(value or "").strip()
    if not HANDLE_RE.fullmatch(text):
        return "偷练号需为 6–20 位字母、数字或下划线"
    if not re.search(r"[A-Za-z]", text):
        return "偷练号至少需要包含一个英文字母"
    return None


def validate_nickname(value):
    text = str(value or "").strip()
    if not 1 <= len(text) <= 30:
        return "昵称需为 1–30 个字符"
    return None


def serialize_user(user):
    profile = db.session.get(UserProfile, user.id)
    return {
        "id": str(user.id),
        "toulianId": user.toulian_id,
        "nickname": user.nickname,
        "status": user.status,
        "profile": serialize_profile(profile),
        "createdAt": user.created_at.isoformat() + "Z",
    }


def serialize_profile(profile):
    if not profile:
        return None
    return {
        "goal": profile.goal,
        "sex": profile.sex,
        "age": profile.age,
        "height": float(profile.height_cm) if profile.height_cm is not None else None,
        "weight": float(profile.weight_kg) if profile.weight_kg is not None else None,
        "daysPerWeek": profile.days_per_week,
        "friendVisibility": profile.friend_visibility,
    }


def serialize_public_user(user):
    return {
        "id": str(user.id),
        "toulianId": user.toulian_id,
        "nickname": user.nickname,
    }


def local_today():
    return datetime.now(ZoneInfo(config.APP_TIMEZONE)).date()


def has_effective_record(payload):
    if not isinstance(payload, dict):
        return False
    water = payload.get("water") or {}
    period = payload.get("period") or {}
    rest = payload.get("rest") or {}
    return bool(
        payload.get("training")
        or payload.get("meals")
        or payload.get("mood")
        or (payload.get("body") and payload.get("body", {}).get("weight"))
        or NumberLike(water.get("totalMl")) > 0
        or period.get("active")
        or (payload.get("sleep") and NumberLike(payload.get("sleep", {}).get("durationMinutes")) > 0)
        or payload.get("customLogs")
        or rest.get("active")
    )


def NumberLike(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0


def training_minutes(payload):
    training = payload.get("training") if isinstance(payload, dict) else None
    if not training:
        return 0
    total = 0
    for item in training:
        try:
            total += max(0, int(round(float(item.get("minutes") or 0))))
        except (TypeError, ValueError):
            continue
    return total


def training_summary(user_id):
    today = local_today()
    week_start = today - timedelta(days=today.weekday())
    records = DailyRecord.query.filter(
        DailyRecord.user_id == user_id,
        DailyRecord.record_date >= week_start,
        DailyRecord.record_date <= today,
    ).all()

    training_days = 0
    weekly_minutes = 0
    today_trained = False
    for record in records:
        count = len(record.payload.get("training") or [])
        if count:
            training_days += 1
            weekly_minutes += training_minutes(record.payload)
            if record.record_date == today:
                today_trained = True

    all_records = DailyRecord.query.filter_by(user_id=user_id).order_by(
        DailyRecord.record_date.desc()
    ).all()
    effective_dates = {
        record.record_date for record in all_records if has_effective_record(record.payload)
    }
    cursor = today if today in effective_dates else today - timedelta(days=1)
    streak = 0
    while cursor in effective_dates:
        streak += 1
        cursor -= timedelta(days=1)

    return {
        "todayTrained": today_trained,
        "weeklyTrainingDays": training_days,
        "weeklyTrainingMinutes": weekly_minutes,
        "currentStreak": streak,
    }


def parse_record_date(value):
    text = str(value or "")
    if not DATE_RE.fullmatch(text):
        raise ValueError(f"无效日期：{text}")
    return date.fromisoformat(text)


def upsert_records(user_id, records, replace=False):
    if not isinstance(records, dict):
        raise ValueError("records 必须是日期到记录的映射")
    if len(records) > config.MAX_IMPORT_RECORDS:
        raise ValueError(f"单次最多同步 {config.MAX_IMPORT_RECORDS} 天记录")

    parsed = []
    for date_key, payload in records.items():
        if not isinstance(payload, dict):
            raise ValueError(f"{date_key} 的记录格式无效")
        parsed.append((parse_record_date(date_key), payload))

    if replace:
        DailyRecord.query.filter_by(user_id=user_id).delete()
    existing = {
        item.record_date: item
        for item in DailyRecord.query.filter_by(user_id=user_id).all()
    }
    for record_date, payload in sorted(parsed, key=lambda item: item[0]):
        record = existing.get(record_date)
        if record:
            record.payload = payload
        else:
            db.session.add(DailyRecord(
                user_id=user_id,
                record_date=record_date,
                payload=payload,
            ))
    return len(parsed)


def get_custom_data(user_id):
    return db.session.get(UserCustomData, user_id)


def ensure_custom_data(user_id):
    data = get_custom_data(user_id)
    if not data:
        data = UserCustomData(user_id=user_id)
        db.session.add(data)
        db.session.flush()
    return data


def get_sync_bundle(user_id):
    records = DailyRecord.query.filter_by(user_id=user_id).order_by(
        DailyRecord.record_date.asc()
    ).all()
    custom = get_custom_data(user_id)
    trackers = CustomTracker.query.filter_by(user_id=user_id).order_by(
        CustomTracker.sort_order.asc()
    ).all()
    return {
        "schemaVersion": 1,
        "records": {
            record.record_date.isoformat(): record.payload for record in records
        },
        "customFoods": (custom.custom_foods if custom else []) or [],
        "recentFoods": (custom.recent_foods if custom else []) or [],
        "customStrengthExercises": (custom.custom_strength if custom else []) or [],
        "customBodyParts": (custom.custom_body_parts if custom else []) or [],
        "adviceState": custom.advice_state if custom else None,
        "customTrackers": [
            {
                "id": tracker.tracker_key,
                "name": tracker.name,
                "type": tracker.tracker_type,
                "unit": tracker.unit or "",
                "defaultValue": tracker.default_value,
                "targetValue": tracker.target_value,
                "logMode": tracker.log_mode,
                "colorKey": tracker.color_key or "green",
                "homeVisible": tracker.home_visible,
                "sortOrder": tracker.sort_order,
                "status": tracker.status,
            }
            for tracker in trackers
        ],
    }
