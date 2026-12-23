# Doubao Work connector / 豆包工作连接器

## 配置

在「连接器」中新建 doubao-work，填写：

- **豆包 Cookie（sessionid）**：在浏览器打开 <https://www.doubao.com/chat/> 并登录，在开发者工具的「网络」面板里任选一个请求，复制 `Cookie` 请求头，粘贴到此处。至少要包含 `sessionid`；连接器也会一并带上 `ttwid`、`s_v_web_id`、`odin_tt`、`uid_tt`、`sid_tt`。

Cookie 通过 Octop 现有凭证存储加密保存，编辑时留空会保留原值。

保存前可点击「测试连接」。测试会请求一次账号信息，能识别 Cookie 失效、网络错误，以及豆包返回的业务错误。

**每个用户各填各的。** 凭证按用户隔离存储，调用消耗的是该用户自己豆包工作账号的额度。用户在连接器列表里停用它之后，前端的划词解释和 Agent 调用都不再走它。

提供这些工具：

| 工具 | 用途 |
|------|------|
| `explain_text` | 解释一段文字的含义 |
| `summarize_text` | 总结一段较长内容 |
| `translate_text` | 翻译成目标语言 |
| `ask_doubao` | 用豆包工作提问 |
| `list_doubao_models` | 列出该账号可用的模型 |

## 划词解释 / Selection explain

在 Octop 页面里选中一段文字，会出现解释面板，结果来自该用户自己的豆包工作连接器。

前端在选区稳定后（鼠标松开，或 Shift+方向键选择结束）弹出面板，贴着选区显示；选区消失或按 Esc 时关闭。面板每次请求只建一个临时会话，请求结束即止，不会在豆包网页端留下聊天记录。

面板走 `POST /api/connectors/call-tool`，`kind` 为 `doubao-work`、`tool` 为 `explain_text`。该接口按调用者自己的连接器实例路由，因此消耗的是调用者自己的豆包额度。

## 实现说明

豆包工作没有公开的模型 API。本连接器直接讲豆包网页端的协议，因此**不需要安装或启动桌面客户端**：

- `POST https://www.doubao.com/chat/completion`：一次对话。请求体是网页端的形状（`client_meta` + `content_block`），不是普通的 `messages` 数组——后者会被上游判为参数非法。
- `POST https://www.doubao.com/alice/user/launch`：取账号信息，同时拿到服务端认可��� `assistant_bot_id`。

设备标识（`aid`、`version_code`、`web_platform` 等）用的是网页端的固定值；`assistant_bot_id` 优先取服务端返回值，取不到才用兜底值。

每次请求 `need_create_conversation` 为真，即请求即建会话、用完即弃，不复用会话 ID。

豆包会做风控。`710022004` 表示该账号需要人工验证（滑块），此时应提示用户在豆包网页端过掉验证再试，而不是重试请求——重试只会把解除时间往后推。`710012004` 一般是普通限流，但如果错误里带了 `decision`，同样表示需要人工验证。

## Configuration

Create a **doubao-work** connector and paste the `Cookie` request header from a signed-in <https://www.doubao.com/chat/> session. It must contain at least `sessionid`; the connector also keeps `ttwid`, `s_v_web_id`, `odin_tt`, `uid_tt` and `sid_tt`.

The cookie is stored in Octop's encrypted credential store. Test the connection before saving. Each user fills in their own, and the connector is per-user: calls are charged to that user's Doubao Work allowance, and disabling the connector stops both the agent calls and the selection explain panel.

Tools: `explain_text`, `summarize_text`, `translate_text`, `ask_doubao`, `list_doubao_models`.

Selecting text in an Octop page opens an explain panel over the selection. It uses the caller's own connector instance, creates one temporary conversation per request, and leaves no chat history behind. Escape or losing the selection closes it.

## References / 参考

- [豆包网页版](https://www.doubao.com/chat/) — 登录与 Cookie 来源。
