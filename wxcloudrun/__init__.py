from urllib.parse import quote_plus

import pymysql
from flask import Flask, jsonify
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text

import config

pymysql.install_as_MySQLdb()

app = Flask(__name__, instance_relative_config=True)
app.config["DEBUG"] = config.DEBUG
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = config.SQLALCHEMY_ENGINE_OPTIONS
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

if config.DATABASE_URL:
    database_uri = config.DATABASE_URL
else:
    database_uri = "mysql+pymysql://{}:{}@{}:{}/{}?charset=utf8mb4".format(
        quote_plus(config.DB_USER),
        quote_plus(config.DB_PASSWORD),
        config.DB_HOST,
        config.DB_PORT,
        quote_plus(config.DB_NAME),
    )

app.config["SQLALCHEMY_DATABASE_URI"] = database_uri
app.json.ensure_ascii = False

db = SQLAlchemy(app)

# Import models before creating tables.
from wxcloudrun import model  # noqa: E402,F401

if config.AUTO_CREATE_TABLES:
    with app.app_context():
        db.create_all()
        if db.engine.dialect.name == "mysql":
            inspector = inspect(db.engine)
            if "tl_custom_trackers" in inspector.get_table_names():
                columns = {
                    column["name"]
                    for column in inspector.get_columns("tl_custom_trackers")
                }
                if "color_key" not in columns:
                    db.session.execute(text(
                        "ALTER TABLE tl_custom_trackers "
                        "ADD COLUMN color_key VARCHAR(20) NULL AFTER log_mode"
                    ))
                    db.session.commit()

# Import routes after the extension is initialized.
from wxcloudrun import views  # noqa: E402,F401


@app.errorhandler(413)
def payload_too_large(_error):
    return jsonify({"code": 413, "errorMsg": "请求数据过大"}), 413
