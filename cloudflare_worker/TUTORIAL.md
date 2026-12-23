# 30 分钟准点自动更新 · 可视化教程

手机无法安装 wrangler：改用 [TUTORIAL_WEB.md](./TUTORIAL_WEB.md) 的网页控制台教程，三步操作一一对应。

## 一张图看懂

```
┌────────────────────┐   每 30 分钟    ┌────────────────────────┐
│ Cloudflare         │ ─────────────▶ │ GitHub Actions         │
│ Cron Worker        │  workflow_     │ Get Hot News           │
│ trendradar-cron    │  dispatch      │ crawler.yml            │
└────────────────────┘                └───────────┬────────────┘
        ▲                                         │ 抓取 / 报告 / 通知
        │ 定时器 */30 * * * *                     ▼
   Cloudflare 账号                      ┌────────────────────────┐
                                        │ 通知渠道 / Cloudflare  │
                                        │ Pages（可选）          │
                                        └────────────────────────┘
```

| 部件 | 角色 |
|---|---|
| Cloudflare Cron Worker | 闹钟，每半小时醒来调一次 GitHub API |
| GitHub Actions | 真正干活的：抓取热榜、RSS、搜索，生成报告并推送 |
| Cloudflare Pages | 可选，配置了 Secrets 时自动部署网页报告 |

## 需要准备

| 项目 | 说明 | 状态 |
|---|---|---|
| GitHub 账号 | `conice/TrendRadar` | 已有 |
| 手动 Run workflow 成功 | 说明抓取链路正常 | 待确认 |
| Node.js 18+ | 本机已装 | 待确认 |
| Cloudflare 账号 | 免费注册 | 待办 |

## 第 1 步 生成 GitHub Token

打开 `https://github.com/settings/personal-access-tokens/new`

| 字段 | 填什么 |
|---|---|
| Token name | `trendradar-cron` |
| Expiration | `90 days` |
| Resource owner | `conice` |
| Repository access | Only select repositories → `conice/TrendRadar` |
| Permissions | Repository permissions → Actions → Read and write |

点 Generate token，复制保存，只显示一次。

## 第 2 步 部署 Worker

在仓库根目录依次执行：

```
cd cloudflare_worker
npx wrangler login              # ① 浏览器授权 Cloudflare
npx wrangler secret put GH_PAT  # ② 粘贴第 1 步的 Token
npx wrangler deploy             # ③ 上传 Worker 并注册定时器
```

| 命令 | 发生了什么 |
|---|---|
| `wrangler login` | 浏览器弹出授权页，点 Allow |
| `secret put GH_PAT` | Token 加密存到 Worker，代码里用 `env.GH_PAT` 读取 |
| `wrangler deploy` | Cloudflare 上出现 `trendradar-cron`，cron = `*/30 * * * *` |

如果 `secret put` 提示找不到 Worker：先 `npx wrangler deploy`，再 `secret put`，最后再 `deploy` 一次。

## 第 3 步 验证

打开 `https://trendradar-cron.<你的子域>.workers.dev/health`

期望返回：

```json
{"service":"trendradar-cron","ok":true,"has_pat":true,"schedule":"*/30 * * * *"}
```

## 每半小时发生什么

```
:00:00  Cloudflare 定时器触发 Worker
:00:01  Worker 调 GitHub API workflow_dispatch
:00:02  Actions 出现新运行记录（event = workflow_dispatch）
:01-02  抓取热榜、RSS、搜索并写入数据库
:02-03  生成报告、推送通知
:30:00  重复
```

## 完成检查清单

- [ ] PAT 已生成并保存
- [ ] `npx wrangler login` 成功
- [ ] `npx wrangler secret put GH_PAT` 成功
- [ ] `npx wrangler deploy` 成功
- [ ] `/health` 返回 `ok:true` 且 `has_pat:true`
- [ ] 下一个 :00 或 :30 后 Actions 出现 `workflow_dispatch` 记录
- [ ] 通知或报告正常更新

## 常见问题

| 现象 | 原因 | 解决 |
|---|---|---|
| `has_pat: false` | Secret 没存上或名字不对 | 重跑 `secret put GH_PAT` |
| 到点没运行 | Token 权限不对或已过期 | 重新生成 PAT 替换 |
| `secret put` 报找不到 Worker | Worker 还没部署 | 先 deploy 再 secret put |
| Worker 日志 status 401/403 | Token 无权访问仓库 | 检查 Actions: Read and write 与仓库勾选 |
| 想立即测试 | 不用等整点 | 去 Actions 页点 Run workflow 手动触发 |
