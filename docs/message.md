# 消息发送

通过机器人向用户或群组发送飞书消息（文本 / 富文本 / 卡片等）。

> 与表格操作无关，是独立能力。需要应用开启**机器人能力**，并对接收者有可用性。

## 快速开始

```python
from fastfeishu.core import FeiShuMessage

if __name__ == '__main__':
    msg = FeiShuMessage()

    # 发纯文本给用户
    result = msg.send_text('ou_xxx', '这是一条消息')
    print(result['message_id'])

    # 发给群组（用 chat_id）
    msg.send_text('oc_xxx', '群里通知', receive_id_type='chat_id')

    # 发富文本
    msg.send_post('ou_xxx', '标题', ['第一行', '第二行'])
```

## 自定义应用凭证

默认使用环境变量 `FS_APP_ID` / `FS_APP_SECRET`。也可以在构造时直接指定：

```python
msg = FeiShuMessage(app_id='cli_xxx', app_secret='xxx')
```

表格侧同样支持：

```python
from fastfeishu.core import FeiShuSheet

s = FeiShuSheet('飞书链接', app_id='cli_xxx', app_secret='xxx')
```

## 方法

### `send(receive_id, msg_type, content, receive_id_type='open_id', uuid=None)`

通用发送方法。

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `receive_id` | str | 必填 | 接收者 ID，类型需与 `receive_id_type` 对应 |
| `msg_type` | str | 必填 | 消息类型，见下表 |
| `content` | dict / list / str | 必填 | 消息内容。传 dict / list 会自动序列化成 JSON 字符串；传 str 视为已序列化，原样发送 |
| `receive_id_type` | str | `open_id` | 接收者 ID 类型，见下表 |
| `uuid` | str | 自动生成 | 去重标识，最长 50 字符。相同 uuid 的请求 1 小时内至多成功发送一条 |

返回飞书的消息体：`message_id` / `chat_id` / `create_time` 等。

### `send_text(receive_id, text, receive_id_type='open_id', uuid=None)`

纯文本消息的快捷方法，内容等价于 `{"text": text}`。

### `send_post(receive_id, title, lines, receive_id_type='open_id', uuid=None)`

富文本消息（`post`），`lines` 是正文段落列表。

## 消息类型

| msg_type | 说明 |
| --- | --- |
| `text` | 纯文本 |
| `post` | 富文本 |
| `image` | 图片 |
| `file` | 文件 |
| `audio` | 音频 |
| `media` | 视频 |
| `sticker` | 表情包 |
| `interactive` | 消息卡片 |
| `share_chat` | 分享群聊 |
| `share_user` | 分享个人名片 |

## 接收者 ID 类型

| receive_id_type | 说明 |
| --- | --- |
| `open_id` | 用户在某个应用中的身份（默认，推荐） |
| `user_id` | 用户在租户内的身份 |
| `union_id` | 用户在应用开发商下的身份 |
| `email` | 用户真实邮箱 |
| `chat_id` | 群聊 ID |

## @ 人

文本消息里直接写飞书的 @ 标签即可：

```python
msg.send_text('ou_xxx', '<at user_id="ou_yyy">Tom</at> 帮忙看下这个')
```

## 限制与常见错误

| 限制 | 值 |
| --- | --- |
| 文本消息请求体大小 | 最大 150KB |
| 卡片 / 富文本请求体大小 | 最大 30KB |
| 发送频率 | 同一用户 5 QPS，同一群组内机器人共享 5 QPS |
| 接口频率 | 1000 次/分钟、50 次/秒 |

| 错误码 | 含义 |
| --- | --- |
| `230006` | 机器人能力未启用（开发者后台 → 应用能力 → 添加机器人） |
| `230013` | 机器人对该用户没有可用性（应用发布 → 可用范围） |
| `230002` | 机器人不在对应群组中 |
| `230020` | 触发限频 |
| `230025` | 消息体超长 |
| `230027` | 缺少相应权限（`im:message:send_as_bot` 等） |
| `230034` | `receive_id` 不合法 |
| `230035` | 没有发送消息的权限（群禁言 / 被屏蔽 / 租户管控） |

## 权限要求

调用该接口需开启以下任一权限：

- 获取与发送单聊、群组消息 `im:message`
- 以应用的身份发消息 `im:message:send_as_bot`
- 发送消息 V2 `im:message:send`
