# 偷练云服务 API

所有 `/api/me`、好友和记录接口只信任微信云托管注入的 `X-WX-OPENID`。

成功响应：

```json
{
  "code": 0,
  "data": {}
}
```

失败响应：

```json
{
  "code": 401,
  "errorMsg": "无法识别微信用户身份"
}
```

## 健康与账号

- `GET /api/health`：检查服务和数据库状态
- `GET /api/me`：首次访问自动创建待完善用户
- `PUT /api/me`：设置昵称、偷练号和个人资料
- `DELETE /api/me`：注销当前云端账号并删除关联数据
- `GET /api/handles/check?value=xxx`：检查偷练号是否可用

偷练号规则：

- 6–20 位
- 仅允许字母、数字和下划线
- 忽略大小写后保持唯一
- 首次创建后由服务端锁定，不允许修改
- 昵称允许重复

## 好友

- `GET /api/friends/overview`：一次返回当前账号、好友和好友申请，用于好友页快速加载
- `GET /api/friends`：好友列表和训练摘要
- `POST /api/friend-requests`：通过偷练号发送好友申请
- `GET /api/friend-requests`：收到和发出的待处理申请
- `POST /api/friend-requests/<id>/accept`：接受申请
- `POST /api/friend-requests/<id>/reject`：拒绝申请
- `DELETE /api/friends/<user_id>`：删除好友
- `POST /api/blocks/<user_id>`：屏蔽用户
- `DELETE /api/blocks/<user_id>`：取消屏蔽

好友可见信息只包括：

- 今天是否训练
- 本周训练天数
- 本周训练分钟
- 当前连续记录天数

## 记录同步

- `GET /api/records?from=YYYY-MM-DD&to=YYYY-MM-DD`：查询云端记录
- `PUT /api/records`：按日期合并或替换记录
- `GET /api/sync`：获取完整用户数据
- `PUT /api/sync`：同步完整数据
- `POST /api/import`：导入小程序“复制导出数据”生成的 JSON

默认合并导入。只有明确传入 `"replace": true` 才会替换该用户的云端记录。
同步数据中包含用户自定义记录项目 `customTrackers`；每日自定义记录保存在对应日期的 `customLogs` 中。
自定义项目颜色通过 `colorKey` 同步，服务端会在旧表缺少字段时自动增加 `color_key`。
