# Octop Dashboard UI 规范

这份文件是**可检查的约定**，不是审美偏好。每一条都对应一个能被自动化或人工复核的判据。
改动 UI 前先读这里；改完后跑 `npm run test:ui`（见 `docs/agent-notes/bombadil.md`）。

## 1. 视口

| 项 | 值 | 判据 |
|---|---|---|
| 主视口 | 1440 × 900 | 所有页面在此尺寸无横向滚动 |
| 最窄支持 | 1024 × 768 | 同上；低于此尺寸只保证可用，不保证美观 |
| 横向溢出 | 禁止 | `documentElement.scrollWidth - clientWidth <= 1` |

横向溢出的常见来源是长文件名、长路径、长 URL、未设 `min-width: 0` 的 flex 子项。
修法是给容器 `min-width: 0` 并让文本 `overflow-wrap: anywhere`，不要用 `overflow-x: hidden` 掩盖。

## 2. 文本

- 文件名、标题这类**用户用来辨认对象**的文本，至少给两行（`-webkit-line-clamp: 2`）。
  单行省略只允许出现在表格单元格和面包屑。
- 不允许把操作按钮挤进标题行。操作放在悬停浮层或独立一行，标题优先拿宽度。
- 中文不靠 `word-break: break-all` 断行，用 `overflow-wrap: anywhere`。
- 数字与单位之间留空格（`76 KB`、`4 分钟`）。

## 3. 颜色与间距

- 只用 `--fn-*` 语义变量。硬编码 hex 仅允许状态色（成功/警告/错误），且必须来自已有常量。
- 圆角：卡片 8，chip 999，输入框 8。间距基数 4。
- chip 高度统一 26px，图标 11–14px。

## 4. 状态

- 任何异步区域必须有三种状态：加载（骨架占最终尺寸）、空（给出下一步动作）、失败（人话 + 可重试）。
- 骨架尺寸必须等于最终尺寸，避免数据到达时跳动。
- 破坏性操作要么可撤销，要么二次确认。

## 5. 交互

- 只有图标的按钮必须有 `aria-label`，文案用动词（`撤下 运维工程师`，不是 `关闭`）。
- 悬停才出现的操作，必须在 `:focus-within` 同样出现。
- 乐观更新失败要回滚，并明确告诉用户已回滚。

## 6. 失败文案

- 一类错误一句话，不合并成「操作失败」。
- 可重试的错误必须带按钮。
- 不出现「积分」「套餐」「余额」这类与自托管现实不符的词。

## 7. 自动化判据

`dashboard/bombadil/specification.ts` 目前断言：

| 属性 | 含义 |
|---|---|
| `noConsoleErrors` / `noUncaughtExceptions` / `noUnhandledPromiseRejections` / `noHttpErrorCodes` | 来自默认规格 |
| `appNeverStaysBlank` | 根节点为空不得超过 2 秒（白屏） |
| `neverLandsOnMissingPage` | 随机点击不得落进 404 壳 |
| `noHorizontalOverflow` | 横向溢出不超过 1px |

新增规范条目时，能写成属性的就写成属性，写不成的再写进这份文档。
