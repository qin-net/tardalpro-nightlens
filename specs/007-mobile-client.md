# 007 手机复核端

- 状态：**进行中**（#30–#32 完成并自动化验证；#33 真实手机热点待测，需演示机 + 手机）
- 需求映射：`NL-15`
- 依赖：005（工作台与七接口）、D-016
- 本切片新增对象：`auth token`、`mobile 布局断点`

## 1. 问题、目标、范围

**问题**：`NL-15` 要求「手机完成一次复核并同步」，但后端 `validate_host()` 硬拒回环以外的地址（`nightlens/api.py:68`）。也就是说**手机在物理上打不开这个服务**，不是"没做 App"的问题。先把这一层解决，App 才有意义。

**目标**：手机与演示机在同一网络内，打开页面即可看队列、看三图、确认/驳回，结果写回同一个 `report`，版本号递增。

**范围内**

- 后端可切换为「局域网监听 + 一次性 token」
- 手机视口下的四个页面（单列布局、44px 触控目标）
- 复核写操作必须带 token；证据读取必须带 token
- 断网/掉线时的明确提示，不静默丢提交

**非目标**

| 不做 | 原因与去向 |
|---|---|
| 公网部署 | 推理依赖演示机 GPU（D-007）；公网会让原图出本机，与「全部本地」冲突；现场断网即挂 |
| 手机端本地推理 | 3B VLM 约 2 GB，手机跑不动，也没有融合权重 |
| 独立 App Store 分发 | 赛事不要求上架；`NL-15` 只要求完成一次复核 |
| 离线证据包导入 | 见 5.3，P1 备选，先不做 |
| 账号体系 | 单操作员 + 一次性 token 足够；多用户无对应需求 |

## 2. 用户场景与行为

### 2.1 网络拓扑（三者只能选一个）

| 拓扑 | 做法 | 断网可用 | 代价 |
|---|---|---|---|
| **T1 局域网 + token**（默认） | 演示机 `--host 0.0.0.0 --token <一次性>`，手机连同一热点 | 是（热点由手机或笔记本开） | 材料必须声明「演示时同一局域网内传输」 |
| T2 离线证据包 | 演示机导出 zip，手机 App 导入 | 是 | 需 Capacitor 读文件 + 第二套数据格式，约 2 周 |
| T3 公网 | 云服务器 + 域名 + 证书 | 否 | 无 GPU、原图出本机、运维成本，**拒绝** |

**选定 T1。** 演示现场由团队自己开热点，不依赖赛区 WiFi。

### 2.2 权限

- 启动时打印 token（8 位，随机），扫码或手输一次，存 `sessionStorage`。
- 无 token / token 错 → 页面 401，显示「需要访问码」，不泄露批次是否存在。
- token 只授予：读批次、读证据、提交复核。**不授予** `POST /grade`（定级只在演示机上跑）。

### 2.3 状态

- 掉线：提交时网络失败 → 按钮恢复可点 + 顶部「未提交，请重试」，**不假装成功**。
- 重复提交：同一告警在途请求置灰，与 005 一致。
- 图片慢：先渲染理由与按钮，图片位占位。
- 横竖屏：竖屏单列；横屏两图并排、第三图下方。

## 3. 数据与接口

复用 005 的七个接口，仅新增鉴权与监听方式：

```
启动：python -m nightlens.api --state … --host 0.0.0.0 --token <8位> [--allow-lan]
所有 /api/v1/* 请求头：Authorization: Bearer <token>
未带 token：401 {"detail": "unauthorized"}
```

约束：

- `--host 0.0.0.0` 必须与 `--token` 同时出现，缺一即拒绝启动（防止误暴露）。
- 默认仍是 `127.0.0.1` 且不需要 token —— **本机行为不变**，现有 193 个测试不受影响。
- 证据路由仍只允许白名单目录；token 不改变路径校验。

### 3.1 形态

| 形态 | 工作量（C 一人） | 需要什么 |
|---|---|---|
| 响应式 Web（默认） | 2–3 天 | 无 |
| PWA（service worker 缓存证据） | 3–4 天 | 无构建链，手写 sw.js |
| Capacitor 壳 | 5–7 天 | Node + Android SDK + Gradle，首次构建需联网 |

**选定：先做响应式 Web。** Capacitor 只在「官方明确要求可安装 App」时才加壳——它包的还是同一份 `web/`，加壳不改变任何业务逻辑，随时可补。

## 4. 验收标准

- Given 默认启动（无 `--token`），When `GET /api/v1/batches` 不带鉴权头，Then 200（本机不受影响）。
- Given `--host 0.0.0.0` 但无 `--token`，When 启动，Then 退出码 2 且打印原因。
- Given 带 token 启动，When 手机不带 token 请求，Then 401；带正确 token，Then 200。
- Given 手机打开批次简报，When 竖屏 390×844，Then 队列单列、无横向滚动、按钮可点区域 ≥ 44px。
- Given 手机提交「确认」，When 成功，Then 演示机端 `report_version` +1，手机端同步显示。
- Given 提交过程中拔掉网络，Then 页面显示「未提交」，版本号不变，可重试。
- Given token 错误，Then 401 且页面不显示任何批次数据。
- 一致性：手机端与桌面端对同一告警的 level/rank 显示完全一致（同一接口，同一字段）。

## 5. 技术决策与风险

- **决策 D-016**：局域网拓扑，token 与 `0.0.0.0` 绑定启动，默认回环不变。拒绝公网。
- **风险：安全声明。** 「原图不出本机」在 T1 下变为「原图不出演示机与本团队手机之间的热点」。材料必须主动写这一句，不等评委问。这是本切片唯一的实质性妥协。
- **风险：Capacitor 的三个坑**（若以后加壳）：WebView 内 `fetch('/api/v1/…')` 解析到 `http://localhost`（App 自身）而非演示机，必须配置绝对 base URL 或 `server.url`；Android 默认禁明文 HTTP，需 `network_security_config.xml` 放行局域网 IP，否则白屏且无报错；首次 `npx cap sync android` 需联网拉 Gradle。
- **未验证假设**：赛区是否允许自建热点。G3 一起问，问不到就现场备 4G 热点 + 本地回环降级方案（手机不参与演示，改为录屏）。
- **未验证假设**：官方是否要求「可安装 App」。若是，Capacitor 壳 +1 周，且必须提前在演示机预热 Gradle 缓存。

## 6. 实施计划

1. `validate_host` 放宽：`0.0.0.0` 必须伴随 `--token`；补 3 条启动用例（默认回环、无 token 拒启动、token 生效）。
2. 鉴权中间件 + 401 用例；`POST /grade` 对 token 客户端返回 403。
3. 手机视口 CSS 断点 + 触控尺寸；四页走查。
4. 提交失败态与重试；版本号同步。
5. 演示机 + 手机热点实测一遍，记录耗时与断网表现。

**完成定义**：第 4 节全部通过；`check.sh` 退出 0；手机在热点下完成一次「打开 → 看三图 → 确认 → 演示机看到 v2」。

## 7. 验收证据

### 7.1 命令

```bash
bash scripts/check.sh
python -m nightlens.api --state build/state.db --host 0.0.0.0 --token 12345678 --allow-lan
```

### 7.2 结果

```
tests/test_api.py: 36 passed（当前全量；007 新增用例 3 条）
  回环默认：127.0.0.1 / ::1 / localhost 不需要 token
  0.0.0.0 无 token：validate_host 抛 ValueError，CLI 退出 2
  0.0.0.0 + token：启动通过；未带/带错 Bearer → 401 {"detail":"unauthorized"}
  带正确 Bearer：批次、简报、证据、告警、复核历史 200
  POST /api/v1/batches/{id}/grade：带 token 仍 403 {"detail":"forbidden"}
  静态壳 / 与 /static/app.js：token 模式下仍公开，页面本身不含批次数据
node --test tests/web/logic.test.js: 18 passed（当前全量；007 新增 3 条）
  新增：720px 断点下 review-form/evidence-grid 单列；44px 触控目标；
        app.js 发送 Bearer、使用 sessionStorage、提供「需要访问码」入口
bash scripts/check.sh: 356 passed，ruff 0，mypy 0，web 18 passed，model-load ok
curl 真实监听 0.0.0.0:8877（token=12345678）:
  no-token 401 / bad-token 401 / good-token 200 {"batches":[]} / grade 403
```

实现要点：

- `nightlens/api.py::validate_host()` 只在 `host == "0.0.0.0"` 且 token 非空时放行；其他非回环地址继续拒绝。
- 鉴权中间件只作用于 `/api/v1/*`；证据读取仍走原白名单与路径穿越防护，token 不改变路径校验。
- `web/app.js` 在 401 时弹出「需要访问码」，输入后写入 `sessionStorage` 并重试；提交失败显示「未提交，请重试」，不伪造成功。
- 手机布局使用 `@media (max-width: 720px)`：计数两列、证据与复核表单单列、表格内部横向滚动、按钮/输入 ≥44px。

### 7.3 未完成与已知限制

- 真实手机热点实测未做：自动化只覆盖接口、启动参数、CSS 规则与 token UI；尚未在手机上完成「打开 → 看三图 → 确认 → 演示机见 v2」。

#### 执行 #33 的照抄清单

```bash
# 1) 演示机上启动（笔记本开热点或连手机热点，二者其一）
python -m nightlens.api --state data/llvip10/state.db \
  --batch-root "llvip10=data/llvip10/run/evidence" \
  --host 0.0.0.0 --token 12345678 --allow-lan --port 8765

# 2) 查演示机的局域网地址
ipconfig            # Windows
ipconfig getifaddr en0   # macOS 无线
```

3. 手机连同一个热点，浏览器打开 `http://<演示机IP>:8765/`。
4. 首次进入输访问码 `12345678`（存 `sessionStorage`，关标签页即失效）。
5. 依次点：批次列表 → 简报 → 某条告警 → 看 VI / IR / 裁剪三图 → 点「确认」。
6. 回演示机刷新，确认该告警 `report_version` 从 N 变 N+1、等级按 R6 升一档。

**记录四项**：演示机 IP、手机型号与浏览器、每步耗时、失败截图。

**失败优先怀疑这三条**（按出现频率排）：

| 现象 | 原因 | 处置 |
|---|---|---|
| 手机打不开、一直转圈 | Windows 防火墙拦 8765 | 放行入站 TCP 8765，或临时关防火墙再测 |
| 首页能开、接口 401 循环 | 访问码输错 / `sessionStorage` 被无痕模式清掉 | 退出无痕，重新输入 |
| 首页能开、其他接口超时 | 热点开了客户端隔离（AP isolation），或校园网禁互访 | 换手机热点，别用赛区 WiFi |
- G3（官方细则）未拿到，仍无法确认是否要求可安装 App；当前只交付响应式 Web。
- 安全声明措辞待与团队确认后写入材料。T1 下原图会在演示机与本团队手机之间的热点内传输，这句话必须主动写。
- token 模式下 `POST /grade` 固定 403：未定级批次应在演示机本机先定级，手机只做复核。

