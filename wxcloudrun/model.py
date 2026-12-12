from datetime import datetime, timezone

from wxcloudrun import db


TABLE_OPTIONS = {
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}
ID_TYPE = db.BigInteger().with_variant(db.Integer, "sqlite")


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Counters(db.Model):
    __tablename__ = "Counters"
    __table_args__ = TABLE_OPTIONS

    id = db.Column(db.Integer, primary_key=True)
    count = db.Column(db.Integer, default=1)
    created_at = db.Column("createdAt", db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column("updatedAt", db.DateTime, nullable=False, default=utcnow)


class User(db.Model):
    __tablename__ = "tl_users"
    __table_args__ = (
        db.UniqueConstraint("openid", name="uq_tl_users_openid"),
        db.UniqueConstraint("toulian_id_normalized", name="uq_tl_users_handle"),
        TABLE_OPTIONS,
    )

    id = db.Column(ID_TYPE, primary_key=True, autoincrement=True)
    openid = db.Column(db.String(64), nullable=False)
    unionid = db.Column(db.String(64), nullable=True)
    toulian_id = db.Column(db.String(20), nullable=True)
    toulian_id_normalized = db.Column(db.String(20), nullable=True)
    nickname = db.Column(db.String(30), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="pending_profile")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )


class UserProfile(db.Model):
    __tablename__ = "tl_user_profiles"
    __table_args__ = TABLE_OPTIONS

    user_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    goal = db.Column(db.String(20), nullable=True)
    sex = db.Column(db.String(20), nullable=True)
    age = db.Column(db.Integer, nullable=True)
    height_cm = db.Column(db.Numeric(5, 2), nullable=True)
    weight_kg = db.Column(db.Numeric(5, 2), nullable=True)
    days_per_week = db.Column(db.Integer, nullable=True)
    friend_visibility = db.Column(db.String(20), nullable=False, default="summary")
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )


class DailyRecord(db.Model):
    __tablename__ = "tl_daily_records"
    __table_args__ = (
        db.UniqueConstraint("user_id", "record_date", name="uq_tl_daily_user_date"),
        TABLE_OPTIONS,
    )

    id = db.Column(ID_TYPE, primary_key=True, autoincrement=True)
    user_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    record_date = db.Column(db.Date, nullable=False, index=True)
    payload = db.Column(db.JSON, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )


class UserCustomData(db.Model):
    __tablename__ = "tl_user_custom_data"
    __table_args__ = TABLE_OPTIONS

    user_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    custom_foods = db.Column(db.JSON, nullable=False, default=list)
    recent_foods = db.Column(db.JSON, nullable=False, default=list)
    custom_strength = db.Column(db.JSON, nullable=False, default=list)
    custom_body_parts = db.Column(db.JSON, nullable=False, default=list)
    advice_state = db.Column(db.JSON, nullable=True)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )


class CustomTracker(db.Model):
    __tablename__ = "tl_custom_trackers"
    __table_args__ = (
        db.UniqueConstraint("user_id", "tracker_key", name="uq_tl_custom_tracker_key"),
        db.Index("ix_tl_custom_tracker_user_status", "user_id", "status"),
        TABLE_OPTIONS,
    )

    id = db.Column(ID_TYPE, primary_key=True, autoincrement=True)
    user_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    tracker_key = db.Column(db.String(64), nullable=False)
    name = db.Column(db.String(30), nullable=False)
    tracker_type = db.Column(db.String(20), nullable=False)
    unit = db.Column(db.String(12), nullable=True)
    default_value = db.Column(db.Float, nullable=True)
    target_value = db.Column(db.Float, nullable=True)
    log_mode = db.Column(db.String(20), nullable=False, default="as_needed")
    color_key = db.Column(db.String(20), nullable=True)
    home_visible = db.Column(db.Boolean, nullable=False, default=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(20), nullable=False, default="active")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )


class FriendRequest(db.Model):
    __tablename__ = "tl_friend_requests"
    __table_args__ = (
        db.Index("ix_tl_friend_request_recipient_status", "recipient_id", "status"),
        db.Index("ix_tl_friend_request_requester_status", "requester_id", "status"),
        TABLE_OPTIONS,
    )

    id = db.Column(ID_TYPE, primary_key=True, autoincrement=True)
    requester_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    recipient_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    status = db.Column(db.String(20), nullable=False, default="pending")
    message = db.Column(db.String(80), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    responded_at = db.Column(db.DateTime, nullable=True)


class Friendship(db.Model):
    __tablename__ = "tl_friendships"
    __table_args__ = (
        db.UniqueConstraint("user_low_id", "user_high_id", name="uq_tl_friendship_pair"),
        TABLE_OPTIONS,
    )

    id = db.Column(ID_TYPE, primary_key=True, autoincrement=True)
    user_low_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_high_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class UserBlock(db.Model):
    __tablename__ = "tl_user_blocks"
    __table_args__ = (
        db.UniqueConstraint("blocker_id", "blocked_id", name="uq_tl_user_block"),
        TABLE_OPTIONS,
    )

    id = db.Column(ID_TYPE, primary_key=True, autoincrement=True)
    blocker_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    blocked_id = db.Column(
        ID_TYPE,
        db.ForeignKey("tl_users.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
