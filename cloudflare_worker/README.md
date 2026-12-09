# Cloudflare Worker 私有题库网关部署指南

本目录提供无状态 Cloudflare Worker 网关，用于实现：
1. **GitHub Star 一次性验证**：通过 GitHub OAuth 校验用户是否已给 `2270164571/etc4-load-system` 点亮 Star；
2. **AES-256-GCM 加密密钥签发**：签发有效期 **30 天** 的设备绑定密钥（同一 GitHub 账号允许在多台设备上分别验证并绑定各自的 `client_id`）；
3. **私有题库代理**：`etc46-exam-data` 保持 Private，仅由 Worker 在服务端附带只读 Token 转发数据，客户端无法直接访问或泄露私有仓库 Token。

---

## 一、在 GitHub 准备两项凭据

### 1. 创建私有库只读 Fine-grained PAT（`GITHUB_DATA_TOKEN`）
1. 打开 GitHub → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**。
2. **Repository access** 选择 **Only select repositories**，仅勾选 `etc46-exam-data`。
3. **Permissions → Repository permissions → Contents** 设为 **Read-only**，其余全部保持 No access。
4. 生成后妥善保存该 Token（作为 `GITHUB_DATA_TOKEN`）。

### 2. 创建 GitHub OAuth App（`GITHUB_OAUTH_CLIENT_ID` / `GITHUB_OAUTH_CLIENT_SECRET`）
1. 打开 GitHub → **Settings → Developer settings → OAuth Apps → New OAuth App**。
2. 填写：
   - **Application name**：`四六级试卷工作台`（任意名称）
   - **Homepage URL**：`https://github.com/2270164571/etc4-load-system`
   - **Authorization callback URL**：`https://<你的Worker域名>/auth/callback`（先填占位地址，部署完 Worker 拿到域名后再回来改成真实地址）
3. 创建后记下 **Client ID**，并点击 **Generate a new client secret** 记下 **Client Secret**。

---

## 二、部署到 Cloudflare Workers

1. 注册/登录 Cloudflare，进入 **Workers & Pages → Create → Create Worker**（或在本地使用 `npx wrangler deploy`）。
2. 将 `worker.js` 的内容粘贴进去并部署（或在 `cloudflare_worker/` 目录运行 `npx wrangler deploy`）。
3. 在 Worker 的 **Settings → Variables and Secrets** 中配置以下 4 个加密环境变量（Secret）：
   - `GITHUB_OAUTH_CLIENT_ID`：你的 OAuth App Client ID
   - `GITHUB_OAUTH_CLIENT_SECRET`：你的 OAuth App Client Secret
   - `GITHUB_DATA_TOKEN`：上面的私有库只读 Fine-grained PAT
   - `AES_KEY`：64 位十六进制随机密钥（可在本地 PowerShell 运行以下命令生成）：
     ```powershell
     -join ((1..32) | ForEach-Object { "{0:x2}" -f (Get-Random -Minimum 0 -Maximum 256) })
     ```
4. 确认常规环境变量（已在 `wrangler.toml` 中预设）：
   - `STAR_REPO_OWNER = "2270164571"`
   - `STAR_REPO_NAME = "etc4-load-system"`
   - `DATA_REPO_OWNER = "2270164571"`
   - `DATA_REPO_NAME = "etc46-exam-data"`
   - `DATA_REPO_BRANCH = "main"`
   - `TOKEN_TTL_DAYS = "30"`
5. 部署后拿到 Worker 地址（例如 `https://etc46-exam-gateway.xxx.workers.dev`），回到 GitHub OAuth App 把 **Authorization callback URL** 更新为 `https://etc46-exam-gateway.xxx.workers.dev/auth/callback`。

---

## 三、接入工作台

在工作台「设置 → 同步通道与匿名统计」中：
1. 传输模式选择 **云端开源分发（`remote_http`）**；
2. 远端发布清单基址 URL 填写你的 Worker 地址（如 `https://etc46-exam-gateway.xxx.workers.dev`）；
3. 点击 **「使用 GitHub 验证并获取密钥」**，在浏览器完成授权并点亮 Star 后，密钥会自动回传并保存到本地配置。

---

## 四、管理端永久密钥管理（可选：启用 / 禁用 / 删除）

如果需要由管理端签发**永不过期**的密钥，并支持随时手动**启用、禁用、删除**：

1. 在 Cloudflare 控制台创建一个 KV Namespace（例如 `etc46_admin_keys`），并在 Worker 的 **Settings → Bindings** 中绑定为变量名 `ADMIN_KEYS`（或在 `wrangler.toml` 中取消 `[[kv_namespaces]]` 注释并填入 `id`）。
2. 在 Worker 的 **Settings → Variables and Secrets** 新增一个加密环境变量：
   - `ADMIN_API_SECRET`：管理端调用接口时使用的管理员口令（随机高强度字符串）。
3. 管理端可通过以下接口管理永久密钥（请求头均需携带 `X-Admin-Secret: <ADMIN_API_SECRET>`）：
   - **生成永久密钥**：`POST /admin/keys`，Body：`{"label": "内部测试机", "enabled": true}` → 返回 `etc46.adm.v1....` 密钥。
   - **查看密钥列表**：`GET /admin/keys`。
   - **手动启用 / 禁用**：`PATCH /admin/keys/{kid}`，Body：`{"enabled": false}`（禁用）或 `{"enabled": true}`（启用）。
   - **永久删除密钥**：`DELETE /admin/keys/{kid}`（删除后该密钥立即失效）。

---

## 五、用户端上行收件箱（独立私有 GitHub 仓库）

用户端提交的报错、社区补丁、匿名统计与补充投稿不会写入只读的 `etc46-exam-data`，而是由 Worker 写入一个**独立的私有收件箱仓库**：

1. 在 GitHub 新建一个私有仓库（例如 `etc46-community-inbox`，建议创建时勾选初始化一个 `README.md` 以便存在 `main` 分支）。
2. 在 GitHub → **Fine-grained tokens → Generate new token**：
   - **Repository access**：**Only select repositories** → 仅勾选 `etc46-community-inbox`（千万不要选 `etc46-exam-data`）。
   - **Repository permissions → Contents**：设为 **Read and write**。
3. 在 Cloudflare Worker 的 **Settings → Variables and Secrets** 中：
   - 新增 Secret：**`GITHUB_INBOX_TOKEN`**（填入上面生成的收件箱读写 Token）。
   - 确认环境变量：`INBOX_REPO_OWNER = "2270164571"`、`INBOX_REPO_NAME = "etc46-community-inbox"`、`INBOX_REPO_BRANCH = "main"`。
4. 用户端上行的数据会自动分类存放在收件箱仓库的 `events/<category>/` 和 `files/<category>/` 下，管理端可以直接通过 `git pull` 或 Worker 的 `/admin/inbox` 接口拉取审核。
