# Bombadil 集成手册（给 agent 与其他维护者）

属性测试工具，随机操作系统直到某条不变式被打破。用来抓**你没写过用例的路径**：奇怪的点击顺序、
异常输入、加载中途的第二次点击。它不是 e2e 用例的替代，是补充。

官方手册：<https://antithesishq.github.io/bombadil/browser/>
纯文本版（给 agent 读）：<https://antithesishq.github.io/bombadil/browser/bombadil-manual.txt>

## 1. 仓库里的位置

| 文件 | 作用 |
|---|---|
| `dashboard/bombadil/specification.ts` | 规格与属性，顶层只导出 property 和 action generator |
| `dashboard/package.json` → `scripts.test:ui` | 跑一次 60 秒的无头测试 |
| `docs/UI-SPEC.md` | 属性对应的 UI 规范 |
| `.bombadil/` | 本地 trace 输出，已 gitignore |

依赖：`@antithesishq/bombadil`（devDependency，同时提供 TypeScript 类型）。

## 2. 跑一次

```bash
cd dashboard
npm run test:ui
# 覆盖被测地址
BOMBADIL_ORIGIN=http://127.0.0.1:8089 npm run test:ui
```

脚本展开后等价于：

```bash
bombadil browser test --headless --time-limit 60s \
  --output-path .bombadil/last \
  ${BOMBADIL_ORIGIN:-http://127.0.0.1:8089} \
  bombadil/specification.ts
```

参数顺序是 `[OPTIONS] <ORIGIN> [SPECIFICATION_FILE]`，**地址在规格文件前面**。

退出码：`0` 正常结束，`1` 其他错误，`2` 发现属性违规。CI 里判 `2` 为失败。

## 3. 平台限制（重要）

npm 包能装，但**跑不起来**。`npm install` 只负责两件事：提供 TypeScript 类型，和一个包在
真正二进制外面的启动脚本。脚本按平台查表：

```js
// node_modules/@antithesishq/bombadil/bin/bombadil.js
const binaries = {
  "linux-x64":    "bombadil-linux-x64",
  "linux-arm64":  "bombadil-linux-arm64",
  "darwin-arm64": "bombadil-darwin-arm64",
};
```

`binaries/` 目录里也只有这三个文件，没有 win32。所以 `npx bombadil` 与 `npm run` 都会在启动前退出：

```
bombadil: unsupported platform win32-x64
```

这不是用法问题，`npx` 换不来一个不存在的构建产物。官方安装章节列了六种方式（npm、macOS、
Linux、Nix、GitHub Actions、Docker），可执行产物只有 `aarch64-darwin`、`x86_64-linux`、
`aarch64-linux`；手册里连 "Windows" 这个词都没出现过。发布页也是同样三种。

### 三条可选路径

| 路径 | 代价 | 适用 |
|---|---|---|
| Docker | 安装 Docker Desktop；镜像 `antithesishq/bombadil:0.7.10`（发布页给的归档 684 MB） | Windows 上最省事，宿主系统无关 |
| WSL + 系统依赖 | 一次性 apt 安装浏览器与库，需要 sudo 密码 | 已经有 WSL，愿意装依赖 |
| GitHub Actions | 推送后由 `bombadil-action` 跑 | 本地没有可用环境时，唯一能真跑的路 |

### 路径 A：Docker

```bash
docker run --rm --network host \
  -v "$PWD/dashboard/bombadil:/spec:ro" \
  -v "$PWD/dashboard/.bombadil:/out" \
  antithesishq/bombadil:0.7.10 \
  browser test --headless --time-limit 60s \
  --output-path /out/last http://host.docker.internal:8089 /spec/specification.ts
```

### 路径 B：WSL（Linux 二进制，不是源码）

```bash
# 1. 下载官方预编译二进制（11–17 MB，无需编译）
cd ~ && curl -fsSL -o bombadil \
  https://github.com/antithesishq/bombadil/releases/download/v0.7.10/bombadil-x86_64-linux
chmod +x bombadil && ~/bombadil --version

# 2. 浏览器与依赖库（需要 sudo 密码，由机器主人执行）
sudo apt-get update && sudo apt-get install -y chromium-browser
# Ubuntu 24.04 的 chromium 是 snap；装不上就用 Google Chrome 的 .deb，并补：
# libnss3 libnspr4 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 libxkbcommon0
# libxcomposite1 libxdamage1 libxfixes3 libxrandr2 libgbm1 libpango-1.0-0
# libcairo2 libasound2t64

# 3. 被测应用必须能从 WSL 访问。宿主服务要绑 0.0.0.0，不能用 127.0.0.1
ip route | awk '/default/ {print $3}'    # 宿主地址，例如 172.17.208.1
curl -s -o /dev/null -w '%{http_code}\n' http://172.17.208.1:8089/api/health
```

实测记录（2026-11-16）：二进制在 WSL 里能跑（`bombadil 0.7.10`），WSL 也能访问绑
`0.0.0.0` 的 8089。卡在第二步：WSL 缺 `libnss3.so`，而 `sudo` 需要密码。
**所以本机还没跑过一次测试。**

不要用 `--no-sandbox` 绕过依赖缺失，那是另一条安全债。

## 4. 写规格

顶层模块**只能导出 property 和 action generator**，其他逻辑放同目录模块里导入。

```ts
import { always, eventually, now } from "@antithesishq/bombadil";
import { extract } from "@antithesishq/bombadil/browser";

export * from "@antithesishq/bombadil/browser/defaults"; // 控制台错误、异常、4xx/5xx

const overflowPx = extract((state) => {
  const el = state.document.documentElement;
  return el ? el.scrollWidth - el.clientWidth : 0;
});

export const noHorizontalOverflow = always(() => overflowPx.current <= 1);
```

要点：

- `extract` 从 `@antithesishq/bombadil/browser` 导入，它把 `state` 绑成浏览器状态；从主入口导入会得到 `unknown`。
- `always` / `eventually` / `now` / `next` 从主入口导入。
- 属性名会出现在报告里，写成能读的英文短句。
- 时序：`always(x)` 现在及未来都成立；`eventually(x)` 现在或未来成立，可 `.within(5, "seconds")`。
- 状态机类断言用 `now(...).implies(next(...))`，不要用「值没变」硬编码。

新增属性前先问一句：这条断言在我们的 UI 规范里有对应条款吗？没有就先补规范。

## 5. 违规之后

```bash
# 看时间线、截图、每个状态的快照值
bombadil browser inspect .bombadil/last

# 回放（尽力而为，会因环境差异失败）
bombadil browser test --reproduce .bombadil/last http://127.0.0.1:8089 bombadil/specification.ts

# 把长 trace 缩到最短复现路径
bombadil browser shrink --headless --trace .bombadil/last \
  http://127.0.0.1:8089 bombadil/specification.ts
```

`--output-path` 目录里是 `trace.jsonl` 与截图。目标目录已有 `trace.jsonl` 时必须加
`--output-path-overwrite`，否则直接拒绝写入。手册没有 seed 参数，复现靠 trace 回放。

修完再跑一次同样的命令，并**在报告里贴命令与退出码**。

## 6. 登录态的限制（未解决）

`bombadil browser test` 自己拉起浏览器，应用里靠 `localStorage.auth_token` 鉴权，
命令行只能传 `--header` 和 `--cookie`，没法预置 localStorage。所以默认只能测登录前的页面。

已经验证可行的两条路，都还没实现：

1. 写一个 custom action：`registerCustomAction` 里 `localStorage.setItem("auth_token", ...)` 再
   `location.href = "/chat"`，spec 里只导出这一个 action 加属性。
2. `bombadil browser test-external --remote-debugger http://host:9222` 接管一个已登录的 Chromium。

不要把 token 硬编码进仓库。

## 7. 结论怎么写

报告里必须分开写三件事：**跑了什么命令**、**退出码是多少**、**看到什么**。
没跑起来就写没跑起来，卡在哪一步。类型检查通过不等于测试通过。
