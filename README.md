# 偷练云服务

微信云托管后端，为“偷练”小程序提供微信身份、唯一偷练号、好友关系和云端记录同步。

## 运行环境

- Python 3.11
- Flask
- MySQL 5.7+
- 新表统一使用 `utf8mb4`

服务启动时通过 SQLAlchemy `create_all()` 只创建缺失的 `tl_*` 表，不删除或重建现有表。

## 环境变量

在微信云托管“服务设置 → 环境变量”中配置：

```text
DB_HOST
DB_PORT
DB_NAME
DB_USER
DB_PASSWORD
```

可选：

```text
APP_TIMEZONE=Asia/Shanghai
AUTO_CREATE_TABLES=1
MAX_IMPORT_RECORDS=1000
ALLOW_TEST_AUTH=0
```

不要提交真实数据库密码或访问密钥。

## 微信身份

服务只信任云托管请求头中的 `X-WX-OPENID`。客户端不能通过请求体指定用户身份。

本地测试只有在 `ALLOW_TEST_AUTH=1` 时才接受 `X-Test-OpenID`。生产环境必须保持关闭。

## 数据表

所有新表使用 `tl_` 前缀，避免与现有业务表冲突：

- `tl_users`
- `tl_user_profiles`
- `tl_daily_records`
- `tl_user_custom_data`
- `tl_friend_requests`
- `tl_friendships`
- `tl_user_blocks`

好友接口只返回训练摘要，不返回饮食、心情、体重或生理期数据。

## 本地测试

```powershell
python -m unittest discover -s tests -v
```

测试使用临时 SQLite 数据库，不连接生产 MySQL。

## API

健康检查：

```text
GET /api/health
```

详细接口见 [docs/API.md](docs/API.md)。
