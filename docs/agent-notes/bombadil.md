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

依赖：**本机不装** `@antithesishq/bombadil`。Windows 上它只能提供类型、跑不了，
已从 devDependencies 移除。跑测试的环境（云盒 / Docker / CI）里临时安装即可。

## 2. 跑一次

```bash
# 只在 macOS / Linux 上有意义；Windows 上会在启动脚本处退出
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

| 路径 | 代价 | 状态 |
|---|---|---|
| box-simular 云盒（Ubuntu 24.04，自带 Chrome） | 一条 `curl` 装二进制 | **已跑通，见下** |
| Docker | 安装 Docker Desktop；镜像 `antithesishq/bombadil:0.7.10` | 未验证 |
| WSL + 系统依赖 | 一次性 apt 装浏览器与库，需要 sudo 密码 | 卡在缺 `libnss3` |

### 路径 A：box-simular（当前可用）

云盒是 Ubuntu 24.04 + `google-chrome`，无需 sudo、无需装依赖：

```bash
# box 内
cd ~ && curl -fsSL -o bombadil \
  https://github.com/antithesishq/bombadil/releases/download/v0.7.10/bombadil-x86_64-linux
chmod +x bombadil && ./bombadil --version    # bombadil 0.7.10

# 规格要能 import 到包：在 box 里装一份（约 12 MB，含类型）
mkdir -p ~/bd && cd ~/bd && npm init -y >/dev/null && npm i @antithesishq/bombadil
cp /path/to/specification.ts .

# 被测地址：公网隧道或宿主地址都行
./../bombadil browser test --headless --time-limit 60s \
  --output-path /tmp/bd3 \
  https://<your-tunnel>.trycloudflare.com spec.ts
```

2026-11-16 实测：60 秒完整探索登录页（输入模糊字符串、点击、刷新），**退出码 0，无属性违规**。

注意两个只有真跑才会暴露的坑：

1. **`no actions available`**。控制台先画启动屏，一两秒后才渲染登录表单。启动瞬间动作集为空，
   Bombadil 直接退出（退出码 1）。规格里要有一个永远可用的动作，仓库的 `settleAction`
   就是干这个的：等 1.5 秒，让页面渲染出来。
2. **Cloudflare 临时隧道会过期**。换地址后重跑即可；不要把它写进 CI 配置。

### 路径 B：Docker

```bash
docker run --rm --network host \
  -v "$PWD/dashboard/bombadil:/spec:ro" \
  -v "$PWD/dashboard/.bombadil:/out" \
  antithesishq/bombadil:0.7.10 \
  browser test --headless --time-limit 60s \
  --output-path /out/last http://host.docker.internal:8089 /spec/specification.ts
```

### 路径 C：WSL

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
```

WSL 上二进制能跑，但缺 `libnss3.so`，`sudo` 要密码，所以这条路没走完。既然云盒可用，
本机不再保留 WSL 方案，相关文件已删除。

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

## 6. 登录后的页面（已跑通）

命令行只有 `--header` / `--cookie`，应用却用 `localStorage.auth_token`。解法是一个 custom action：

```ts
import token from "./token.txt" with { type: "text" };
const signIn = registerCustomAction("signIn", async (_document, window) => {
  window.localStorage.setItem("auth_token", token.trim());
  window.location.href = "/chat";
  await new Promise((resolve) => setTimeout(resolve, 2000));
});
export const signInAction = actions(() => [signIn()]);
```

仓库里的 `dashboard/bombadil/specification.auth.ts` 就是这套。使用步骤：

1. 在测试环境本地生成 `dashboard/bombadil/token.txt`。内容是一个有效期有限的 access token。
2. 这个文件已 gitignore，不要提交，也不要贴进报告。
3. 用它替换运行命令里的规格文件名。

2026-11-16 实测（云盒 + 隧道，`spec-auth.ts`）：60 秒，**exit 0**。trace 里 29 个 `/chat`
状态、11 个具体会话状态、12 个 `/login` 状态；61 处 `violations` 字段全是空数组。
这条路径覆盖了登录后页面，不是只在登录页空跑。

另一条还没走的路是 `test-external --remote-debugger` 接管已登录浏览器。

## 7. 结论怎么写

报告里必须分开写三件事：**跑了什么命令**、**退出码是多少**、**看到什么**。
没跑起来就写没跑起来，卡在哪一步。类型检查通过不等于测试通过。
