# Windows 12-08 一次性任务单

> 目标：把 D-018 新规则在**真实 LLVIP 批次**上跑一遍，带回「真实批次到底出几条高危」这个唯一还缺的数字，并做一次人工走查。
> 只做本单列出的事。**不要调阈值、不要改规则、不要优化性能、不要动算法**——任何一处改动都会让这组数据失去对照价值。

- 基线 commit：`f280b31`（含 D-018 之前的全部工程改动）
- 拉取后先执行：`git pull --ff-only`，确认 `nightlens/grade.py` 里存在 `IOU_MATCH = 0.5`
- 预计耗时：40 分钟（不含模型加载）

---

## A. 必做：新规则下的真实批次重跑（15 分钟）

环境：与 12-07 同一台机器，权重用 `weights\v1`，数据用 `data\llvip10`。

```powershell
# 1) 门禁先绿
powershell -File scripts\check.ps1

# 2) 用已有候选表重新出简报（不需要重跑检测）
python -m nightlens.pipeline --pairs data\llvip10\out-classical\pairs.jsonl `
  --candidates data\llvip10\cand\candidates.jsonl `
  --out data\llvip10\run-graded --batch-id llvip10

# 3) 双源框重合度分布（新脚本，只读）
python scripts\iou_report.py --pairs data\llvip10\out-classical\pairs.jsonl `
  --candidates data\llvip10\cand\candidates.jsonl `
  --csv data\llvip10\iou.csv
```

**必须原样贴回以下两项：**

1. 第 3 步打印的那一行 JSON（`dual_source` / `matched` / `min` / `p25` / `median` / `p75` / `max`）
2. `data\llvip10\run-graded\report.json` 里的 `counts`

**判定（不要自行调整）**

| 结果 | 含义 | 你该做的 |
|---|---|---|
| `counts.high > 0` | 新规则在真实数据上生效 | 记录数字，继续 B |
| `counts.high == 0` 且 `median ≥ 0.5` | 有双源但被 `degraded` 封顶 | 贴出被封顶的 clip 列表 |
| `counts.high == 0` 且 `median < 0.5` | 框普遍不重合，阈值偏严 | 只贴数据，**不要改阈值** |

> 如果是第三种，说明「双源重合」在这个数据集上不成立，我们要重新讨论规则，而不是偷偷把 0.5 改成 0.3。

---

## B. 必做：补记 IoU 明细（5 分钟）

- 把 `data\llvip10\iou.csv` 全文贴进 `WINDOWS_REPORT.md` 新增的「## 9. D-018 复查」一节。
- 行数应与候选表里的双源候选数一致（12-07 记录是 9 条）。不一致要先说明差在哪。

---

## C. 必做：四页人工走查（15 分钟）

启动：`python -m nightlens.api --state data\llvip10\state.db --batch-root "llvip10=data\llvip10\run\evidence" --port 8765`

按 `specs/005-web-workbench.md` 的 7.4 清单逐项点，10 项全部勾选，并截图（列表 / 简报 / 详情 / 复核记录）。

**只要有一项不过，就停下并记录现象**（URL、预期、实际、控制台报错），不要顺手改代码。

---

## D. 可选：VLM 单条耗时（有 Ollama 才做，10 分钟）

只记录，不评判，不调参。

```powershell
# 若已安装 ollama，对 10 条裁剪图各跑一次固定问句，记录单条耗时
```

输出：10 个秒数 + 中位数。**不通过也照记**——S-002 现在只影响描述文案，不影响等级。

---

## E. 交付

1. 更新 `WINDOWS_REPORT.md`：新增「## 9. D-018 复查」，含 A 的 JSON、`counts`、B 的 CSV、C 的截图清单与勾选结果。
2. `git commit -m "test: D-018 规则在真实 LLVIP 批次上的复查"` 并推送。
3. 回复时只贴三样：`counts`、IoU 汇总那一行、走查 10 项里未通过的是哪几项（全过就写「10/10」）。

## 明确不做

- 不改 `IOU_MATCH`、不改 R0–R7、不改 `degraded` 封顶逻辑
- 不优化 Torch/CUDA 安装方式（已知 uv.lock 是 CPU 版，允许现状）
- 不动 TarDAL 的 device 参数
- 不重跑检测、不重算候选表（用 12-07 的产物即可）
- 不清理 `data\llvip10` 下的任何文件
