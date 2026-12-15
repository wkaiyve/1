from flask import render_template, request
from sqlalchemy import and_, or_, text
from sqlalchemy.exc import IntegrityError

from wxcloudrun import app, db
from wxcloudrun.api_helpers import (
    ensure_custom_data,
    fail,
    get_current_user_only,
    get_or_create_current_user,
    get_sync_bundle,
    local_today,
    normalize_handle,
    ok,
    parse_record_date,
    request_identity,
    serialize_public_user,
    serialize_user,
    training_summaries,
    upsert_records,
    validate_handle,
    validate_nickname,
)
from wxcloudrun.model import (
    Counters,
    CustomTracker,
    DailyRecord,
    FriendRequest,
    Friendship,
    User,
    UserBlock,
    UserCustomData,
    UserProfile,
    utcnow,
)


def _json_body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else None


def _pair_ids(first_id, second_id):
    return min(first_id, second_id), max(first_id, second_id)


def _friendship_between(first_id, second_id):
    low, high = _pair_ids(first_id, second_id)
    return Friendship.query.filter_by(user_low_id=low, user_high_id=high).first()


def _is_blocked(first_id, second_id):
    return UserBlock.query.filter(
        or_(
            and_(UserBlock.blocker_id == first_id, UserBlock.blocked_id == second_id),
            and_(UserBlock.blocker_id == second_id, UserBlock.blocked_id == first_id),
        )
    ).first() is not None


def _apply_bundle(user, body, replace=False):
    records = body.get("records", {})
    count = upsert_records(user.id, records, replace=replace)

    custom = ensure_custom_data(user.id)
    custom.custom_foods = body.get("customFoods") or custom.custom_foods or []
    custom.recent_foods = body.get("recentFoods") or custom.recent_foods or []
    custom.custom_strength = (
        body.get("customStrengthExercises") or custom.custom_strength or []
    )
    custom.custom_body_parts = (
        body.get("customBodyParts") or custom.custom_body_parts or []
    )
    custom.advice_state = body.get("adviceState", custom.advice_state)

    if "customTrackers" in body:
        trackers = body.get("customTrackers") or []
        if not isinstance(trackers, list) or len(trackers) > 50:
            raise ValueError("自定义记录项目必须是不超过 50 项的列表")
        CustomTracker.query.filter_by(user_id=user.id).delete()
        for index, tracker in enumerate(trackers):
            if not isinstance(tracker, dict) or not tracker.get("id") or not tracker.get("name"):
                raise ValueError("自定义记录项目格式无效")
            db.session.add(CustomTracker(
                user_id=user.id,
                tracker_key=str(tracker["id"])[:64],
                name=str(tracker["name"])[:30],
                tracker_type=str(tracker.get("type") or "count")[:20],
                unit=str(tracker.get("unit") or "")[:12] or None,
                default_value=tracker.get("defaultValue"),
                target_value=tracker.get("targetValue"),
                log_mode=str(tracker.get("logMode") or "as_needed")[:20],
                color_key=str(tracker.get("colorKey") or "green")[:20],
                home_visible=bool(tracker.get("homeVisible")),
                sort_order=max(0, min(int(tracker.get("sortOrder", index) or index), 1000000)),
                status=str(tracker.get("status") or "active")[:20],
            ))

    imported_profile = body.get("profile")
    if isinstance(imported_profile, dict):
        profile = db.session.get(UserProfile, user.id)
        if not profile:
            profile = UserProfile(user_id=user.id)
            db.session.add(profile)
        for source, target in (
            ("goal", "goal"),
            ("sex", "sex"),
            ("age", "age"),
            ("height", "height_cm"),
            ("weight", "weight_kg"),
            ("daysPerWeek", "days_per_week"),
        ):
            if imported_profile.get(source) is not None and getattr(profile, target) is None:
                setattr(profile, target, imported_profile[source])

    return count


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/health")
def health():
    db_ok = True
    db_error = None
    try:
        db.session.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        db_ok = False
        db_error = type(exc).__name__
    openid, _unionid = request_identity()
    return ok({
        "version": "1.1.5",
        "service": "toulian-api",
        "database": "ok" if db_ok else "error",
        "databaseError": db_error,
        "identityHeaderPresent": bool(openid),
        "serverDate": local_today().isoformat(),
    })


@app.get("/api/me")
def me():
    user, error = get_or_create_current_user()
    if error:
        return error
    return ok({
        "user": serialize_user(user),
        "needsSetup": user.status != "active",
    })


@app.put("/api/me")
def update_me():
    user, error = get_or_create_current_user()
    if error:
        return error
    body = _json_body()
    if body is None:
        return fail("请求体必须是 JSON 对象")

    toulian_id = str(body.get("toulianId", user.toulian_id or "")).strip()
    nickname = str(body.get("nickname", user.nickname or "")).strip()
    handle_error = validate_handle(toulian_id)
    if handle_error:
        return fail(handle_error)
    nickname_error = validate_nickname(nickname)
    if nickname_error:
        return fail(nickname_error)

    normalized = normalize_handle(toulian_id)
    if user.toulian_id and toulian_id != user.toulian_id:
        return fail("偷练号创建后不能修改", 409)
    duplicate = User.query.filter(
        User.toulian_id_normalized == normalized,
        User.id != user.id,
    ).first()
    if duplicate:
        return fail("这个偷练号已经被使用", 409)

    goal = body.get("goal")
    sex = body.get("sex")
    if goal not in {None, "fat-loss", "muscle", "health", "habit"}:
        return fail("健身目标无效")
    if sex not in {None, "male", "female", "unspecified"}:
        return fail("生理性别选项无效")

    user.toulian_id = toulian_id
    user.toulian_id_normalized = normalized
    user.nickname = nickname
    user.status = "active"
    profile = db.session.get(UserProfile, user.id)
    if not profile:
        profile = UserProfile(user_id=user.id)
        db.session.add(profile)
    profile.goal = goal or profile.goal
    profile.sex = sex or profile.sex
    if body.get("age") is not None:
        try:
            profile.age = int(body["age"])
        except (TypeError, ValueError):
            return fail("年龄格式无效")
    if body.get("height") is not None:
        try:
            profile.height_cm = float(body["height"])
        except (TypeError, ValueError):
            return fail("身高格式无效")
    if body.get("weight") is not None:
        try:
            profile.weight_kg = float(body["weight"])
        except (TypeError, ValueError):
            return fail("体重格式无效")
    if body.get("daysPerWeek") is not None:
        try:
            profile.days_per_week = int(body["daysPerWeek"])
        except (TypeError, ValueError):
            return fail("训练频率格式无效")

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return fail("这个偷练号已经被使用", 409)
    return ok({"user": serialize_user(user)})


@app.delete("/api/me")
def delete_me():
    user, error = get_current_user_only()
    if error:
        return error

    FriendRequest.query.filter(
        or_(
            FriendRequest.requester_id == user.id,
            FriendRequest.recipient_id == user.id,
        )
    ).delete(synchronize_session=False)
    Friendship.query.filter(
        or_(
            Friendship.user_low_id == user.id,
            Friendship.user_high_id == user.id,
        )
    ).delete(synchronize_session=False)
    UserBlock.query.filter(
        or_(
            UserBlock.blocker_id == user.id,
            UserBlock.blocked_id == user.id,
        )
    ).delete(synchronize_session=False)
    DailyRecord.query.filter_by(user_id=user.id).delete(synchronize_session=False)
    CustomTracker.query.filter_by(user_id=user.id).delete(synchronize_session=False)
    UserCustomData.query.filter_by(user_id=user.id).delete(synchronize_session=False)
    UserProfile.query.filter_by(user_id=user.id).delete(synchronize_session=False)
    db.session.delete(user)
    db.session.commit()
    return ok({"deleted": True})


@app.get("/api/handles/check")
def check_handle():
    value = request.args.get("value", "")
    handle_error = validate_handle(value)
    if handle_error:
        return ok({"available": False, "reason": handle_error})
    exists = User.query.filter_by(
        toulian_id_normalized=normalize_handle(value)
    ).first() is not None
    return ok({"available": not exists})


def _friend_list_payload(user):
    friendships = Friendship.query.filter(
        or_(Friendship.user_low_id == user.id, Friendship.user_high_id == user.id)
    ).all()
    friend_ids = [
        item.user_high_id if item.user_low_id == user.id else item.user_low_id
        for item in friendships
    ]
    users = User.query.filter(User.id.in_(friend_ids)).all() if friend_ids else []
    summaries = training_summaries(friend_ids)
    result = []
    for friend in users:
        item = serialize_public_user(friend)
        item["trainingSummary"] = summaries[friend.id]
        result.append(item)
    result.sort(key=lambda item: ((item["nickname"] or ""), item["toulianId"] or ""))
    return result


def _friend_request_payload(user):
    incoming = FriendRequest.query.filter_by(
        recipient_id=user.id, status="pending"
    ).order_by(FriendRequest.created_at.desc()).all()
    outgoing = FriendRequest.query.filter_by(
        requester_id=user.id, status="pending"
    ).order_by(FriendRequest.created_at.desc()).all()

    incoming_users = {
        item.id: item for item in User.query.filter(
            User.id.in_([request.requester_id for request in incoming])
        ).all()
    } if incoming else {}
    outgoing_users = {
        item.id: item for item in User.query.filter(
            User.id.in_([request.recipient_id for request in outgoing])
        ).all()
    } if outgoing else {}

    return {
        "incoming": [
            {
                "id": str(item.id),
                "message": item.message,
                "createdAt": item.created_at.isoformat() + "Z",
                "user": serialize_public_user(incoming_users.get(item.requester_id)),
            }
            for item in incoming
            if incoming_users.get(item.requester_id)
        ],
        "outgoing": [
            {
                "id": str(item.id),
                "createdAt": item.created_at.isoformat() + "Z",
                "user": serialize_public_user(outgoing_users.get(item.recipient_id)),
            }
            for item in outgoing
            if outgoing_users.get(item.recipient_id)
        ],
    }


@app.get("/api/friends")
def list_friends():
    user, error = get_current_user_only()
    if error:
        return error
    return ok({"friends": _friend_list_payload(user)})


@app.get("/api/friends/overview")
def friends_overview():
    user, error = get_current_user_only()
    if error:
        return error
    needs_setup = user.status != "active"
    if needs_setup:
        return ok({
            "user": serialize_user(user),
            "needsSetup": True,
            "friends": [],
            "incoming": [],
            "outgoing": [],
        })
    requests = _friend_request_payload(user)
    return ok({
        "user": serialize_user(user),
        "needsSetup": False,
        "friends": _friend_list_payload(user),
        **requests,
    })


@app.post("/api/friend-requests")
def create_friend_request():
    user, error = get_current_user_only()
    if error:
        return error
    body = _json_body()
    if body is None:
        return fail("请求体必须是 JSON 对象")
    normalized = normalize_handle(body.get("toulianId"))
    target = User.query.filter_by(toulian_id_normalized=normalized).first()
    if not target:
        return fail("没有找到这个偷练号", 404)
    if target.id == user.id:
        return fail("不能添加自己")
    if _is_blocked(user.id, target.id):
        return fail("当前无法向该用户发送申请", 403)
    if _friendship_between(user.id, target.id):
        return fail("你们已经是好友", 409)

    reverse = FriendRequest.query.filter_by(
        requester_id=target.id,
        recipient_id=user.id,
        status="pending",
    ).first()
    if reverse:
        return fail("对方已经向你发送过申请，请直接处理", 409)
    pending = FriendRequest.query.filter_by(
        requester_id=user.id,
        recipient_id=target.id,
        status="pending",
    ).first()
    if pending:
        return ok({"requestId": str(pending.id), "status": "pending"})

    message = str(body.get("message", "") or "").strip()[:80]
    friend_request = FriendRequest(
        requester_id=user.id,
        recipient_id=target.id,
        message=message or None,
    )
    db.session.add(friend_request)
    db.session.commit()
    return ok({"requestId": str(friend_request.id), "status": "pending"}, 201)


@app.get("/api/friend-requests")
def list_friend_requests():
    user, error = get_current_user_only()
    if error:
        return error
    return ok(_friend_request_payload(user))


def _respond_to_request(request_id, user, status):
    friend_request = db.session.get(FriendRequest, request_id)
    if not friend_request or friend_request.recipient_id != user.id:
        return fail("好友申请不存在", 404)
    if friend_request.status != "pending":
        return fail("好友申请已经处理", 409)
    friend_request.status = status
    friend_request.responded_at = utcnow()
    if status == "accepted":
        low, high = _pair_ids(friend_request.requester_id, friend_request.recipient_id)
        if not _friendship_between(low, high):
            db.session.add(Friendship(user_low_id=low, user_high_id=high))
    db.session.commit()
    return ok({"status": status})


@app.post("/api/friend-requests/<int:request_id>/accept")
def accept_friend_request(request_id):
    user, error = get_current_user_only()
    if error:
        return error
    return _respond_to_request(request_id, user, "accepted")


@app.post("/api/friend-requests/<int:request_id>/reject")
def reject_friend_request(request_id):
    user, error = get_current_user_only()
    if error:
        return error
    return _respond_to_request(request_id, user, "rejected")


@app.delete("/api/friends/<int:friend_id>")
def delete_friend(friend_id):
    user, error = get_current_user_only()
    if error:
        return error
    friendship = _friendship_between(user.id, friend_id)
    if friendship:
        db.session.delete(friendship)
        db.session.commit()
    return ok({"removed": bool(friendship)})


@app.post("/api/blocks/<int:target_id>")
def block_user(target_id):
    user, error = get_current_user_only()
    if error:
        return error
    if target_id == user.id:
        return fail("不能屏蔽自己")
    if not UserBlock.query.filter_by(blocker_id=user.id, blocked_id=target_id).first():
        db.session.add(UserBlock(blocker_id=user.id, blocked_id=target_id))
    friendship = _friendship_between(user.id, target_id)
    if friendship:
        db.session.delete(friendship)
    FriendRequest.query.filter(
        FriendRequest.status == "pending",
        or_(
            and_(
                FriendRequest.requester_id == user.id,
                FriendRequest.recipient_id == target_id,
            ),
            and_(
                FriendRequest.requester_id == target_id,
                FriendRequest.recipient_id == user.id,
            ),
        ),
    ).update({"status": "rejected", "responded_at": utcnow()})
    db.session.commit()
    return ok({"blocked": True})


@app.delete("/api/blocks/<int:target_id>")
def unblock_user(target_id):
    user, error = get_current_user_only()
    if error:
        return error
    block = UserBlock.query.filter_by(blocker_id=user.id, blocked_id=target_id).first()
    if block:
        db.session.delete(block)
        db.session.commit()
    return ok({"blocked": False})


@app.put("/api/records")
def put_records():
    user, error = get_current_user_only()
    if error:
        return error
    body = _json_body()
    if body is None:
        return fail("请求体必须是 JSON 对象")
    try:
        count = upsert_records(
            user.id,
            body.get("records", {}),
            replace=bool(body.get("replace")),
        )
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return fail(str(exc))
    return ok({"recordCount": count})


@app.get("/api/records")
def get_records():
    user, error = get_current_user_only()
    if error:
        return error
    try:
        from_date = parse_record_date(request.args.get("from")) if request.args.get("from") else None
        to_date = parse_record_date(request.args.get("to")) if request.args.get("to") else None
    except ValueError as exc:
        return fail(str(exc))

    query = DailyRecord.query.filter_by(user_id=user.id)
    if from_date:
        query = query.filter(DailyRecord.record_date >= from_date)
    if to_date:
        query = query.filter(DailyRecord.record_date <= to_date)
    records = query.order_by(DailyRecord.record_date.asc()).all()
    return ok({
        "records": {
            record.record_date.isoformat(): record.payload for record in records
        }
    })


@app.get("/api/sync")
def get_sync():
    user, error = get_current_user_only()
    if error:
        return error
    return ok(get_sync_bundle(user.id))


@app.put("/api/sync")
def put_sync():
    user, error = get_current_user_only()
    if error:
        return error
    body = _json_body()
    if body is None:
        return fail("请求体必须是 JSON 对象")
    try:
        count = _apply_bundle(user, body, replace=bool(body.get("replace")))
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return fail(str(exc))
    return ok({"recordCount": count})


@app.post("/api/import")
def import_export():
    user, error = get_current_user_only()
    if error:
        return error
    body = _json_body()
    if body is None:
        return fail("请求体必须是 JSON 对象")
    if not isinstance(body.get("records"), dict):
        return fail("导入文件缺少 records 数据")
    try:
        count = _apply_bundle(
            user,
            body,
            replace=bool(body.get("replace")),
        )
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        return fail(str(exc))
    return ok({"recordCount": count})


@app.get("/api/count")
def get_count():
    """Keep the template counter endpoint for deployment health compatibility."""
    counter = db.session.get(Counters, 1)
    return ok(0 if counter is None else counter.count)


@app.post("/api/count")
def update_count():
    """Keep the template counter endpoint for deployment health compatibility."""
    body = _json_body()
    if body is None or body.get("action") not in {"inc", "clear"}:
        return fail("action 参数必须为 inc 或 clear")
    counter = db.session.get(Counters, 1)
    if body["action"] == "clear":
        if counter:
            db.session.delete(counter)
            db.session.commit()
        return ok({})
    if not counter:
        counter = Counters(id=1, count=1)
        db.session.add(counter)
    else:
        counter.count += 1
    db.session.commit()
    return ok(counter.count)
