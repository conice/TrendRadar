# 手机网页版部署教程（不装 wrangler、不装 Node.js）

手机上装不了 wrangler 也能完成部署。Cloudflare 网页控制台（Dashboard）支持直接在线编辑 Worker 代码、保存 Secret、添加 Cron 定时器，三步对应原本的三条命令：

| wrangler 命令 | 网页版替代位置 |
|---|---|
| `npx wrangler deploy` | 在线编辑器里粘贴代码后点 **Deploy** |
| `npx wrangler secret put GH_PAT` | 设置 → 变量和机密 → 添加 **机密** |
| `npx wrangler deploy` 注册定时器 | 设置 → 触发器 → **Cron 触发器** 填 `*/30 * * * *` |

`wrangler.toml` 里的 `[observability]`、`[vars]`、`[triggers]` 在网页版里分别对应开关和表单，不用管这个文件；代码里的 `env.GH_OWNER` 等变量都有内置默认值（`conice` / `TrendRadar` / `crawler.yml` / `master`），不填也能跑。

## 准备

| 项目 | 说明 |
|---|---|
| Cloudflare 账号 | 手机浏览器登录 https://dash.cloudflare.com |
| GitHub PAT | 按 [TUTORIAL.md](./TUTORIAL.md) 第 1 步生成，仓库权限 Actions: Read and write |
| Worker 代码 | 手机打开 `cloudflare_worker/src/index.js` 的 GitHub 页面，点右上角 **Copy raw file** 复制全文 |
| 浏览器建议 | 手机 Chrome / Edge 开启「桌面版网站」模式，菜单更完整、编辑器更好用 |

## 第 1 步 打开 Workers 并设置子域

1. 手机浏览器打开 `https://dash.cloudflare.com` 并登录。
2. 展开左上角菜单（手机端是汉堡按钮），点 **Workers & Pages**（中文界面：Workers 和 Pages）。
3. 首次使用会提示设置子域，点 **Set up / 设置**，填一个英文子域，例如 `conice`，保存后得到 `https://conice.workers.dev`。
   这个子域决定了后面 Worker 的访问地址。

## 第 2 步 创建 Worker

1. 点 **Create / 创建** → 选择 **Create Worker**。
2. 名称填 `trendradar-cron`，模板保持默认的 **Hello World!**。
3. 点 **Deploy / 部署**，等几秒出现成功页面。

## 第 3 步 粘贴代码

1. 进入刚创建的 `trendradar-cron` 页面，点右上角 **Edit code / 编辑代码**。
2. 左侧文件列表里打开默认代码文件（`src/index.js` 或 `worker.js`）。
3. 在编辑器内全选、删除默认内容，粘贴第 0 步复制好的 `src/index.js` 全文。
4. 点右上角 **Deploy / 部署**。

手机端粘贴提示：先长按编辑器 → 全选 → 删除，再长按 → 粘贴；如果输入法自动改大小写或把 `*/30` 改掉，粘贴后检查首行 `/**` 和末行 `};` 是否完整。

## 第 4 步 保存 Secret

1. 回到 `trendradar-cron` 页面，点 **Settings / 设置**。
2. 找到 **Variables and Secrets / 变量和机密**，点 **Add / 添加**。
3. 类型选 **Secret / 机密**，变量名填 `GH_PAT`，值粘贴第 1 步生成的 PAT。
4. 点 **Deploy / 保存**。

变量名必须全大写 `GH_PAT`，多一个空格或小写都会导致 `has_pat: false`。

可选：同一位置可以加 **Text** 类型变量 `GH_OWNER=conice`、`GH_REPO=TrendRadar`、`GH_WORKFLOW=crawler.yml`、`GH_REF=master`，不填也能用代码默认值。

## 第 5 步 添加 Cron 定时器

1. 在 **Settings / 设置** 里找到 **Triggers / 触发器**。
2. **Cron Triggers / Cron 触发器** → **Add Cron Trigger / 添加**。
3. 表达式填 `*/30 * * * *`，保存。

网页版保存后立即生效，不需要再点部署。

## 第 6 步 验证

1. 手机浏览器打开 `https://trendradar-cron.<你的子域>.workers.dev/health`。
2. 期望返回：

```json
{"service":"trendradar-cron","ok":true,"has_pat":true,"schedule":"*/30 * * * *"}
```

3. 等到下一个整点或半点（或去 GitHub 仓库 Actions 页点 Run workflow 手动触发），Actions 页应出现一条 `workflow_dispatch` 触发的 `Get Hot News` 记录。

免费套餐每天 10 万次请求，这个定时器一天只触发 48 次，余量充足。

## 手机端常见问题

| 现象 | 原因 | 解决 |
|---|---|---|
| 菜单里找不到 Workers & Pages | 移动版页面折叠了入口 | 浏览器切「桌面版网站」或横屏 |
| 找不到 Edit code 按钮 | 停在列表页而非 Worker 详情页 | 点进 `trendradar-cron` 再找右上角 |
| 部署后报语法错误 | 代码没粘全或被输入法改字 | 重新全选粘贴，检查首末行 |
| `/health` 返回 404 | 子域或 Worker 名写错 | 在 Worker 详情页复制官方访问地址 |
| `has_pat: false` | Secret 名字不对或没保存 | 回到变量和机密，删掉重建 `GH_PAT` |
| 到点不触发 | Cron 表达式没保存成功 | 触发器页面确认列表里有 `*/30 * * * *` |
| 触发后 Actions 报 401/403 | PAT 权限或仓库勾选不对 | 重新生成 PAT，勾选 Actions: Read and write |

## 备选方案 全程不碰代码

如果手机上连粘贴代码都不方便，可以改用 Git 连接自动构建，与上面的方案二选一（不要同时用，会创建同名 Worker 冲突）：

1. 先把仓库 fork 到自己账号下。
2. Workers & Pages → **Create / 创建** → **Import a repository / 导入仓库**，授权 GitHub 并选中该仓库。
3. Root directory 填 `cloudflare_worker`，其余保持默认，点部署。
   Cloudflare 会读取仓库里的 `wrangler.toml`，自动完成 Worker 名称、定时器 `*/30 * * * *` 和环境变量的配置。
4. 部署完成后到 Worker 的 **Settings → Variables and Secrets** 添加机密 `GH_PAT`。
5. 打开 `https://trendradar-cron.<你的子域>.workers.dev/health` 验证。
