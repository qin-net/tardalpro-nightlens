"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");

const L = require("../../web/logic.js");
const fs = require("node:fs");
const path = require("node:path");

test("parseRoute maps the four pages and the job drill-down", () => {
  assert.deepEqual(L.parseRoute("/"), { name: "batches", params: {} });
  assert.deepEqual(L.parseRoute("/batch/B1"), {
    name: "report",
    params: { batch_id: "B1" },
  });
  assert.deepEqual(L.parseRoute("/batch/B1/reviews"), {
    name: "reviews",
    params: { batch_id: "B1" },
  });
  assert.deepEqual(L.parseRoute("/alarm/AL-c1"), {
    name: "alarm",
    params: { alarm_id: "AL-c1" },
  });
  assert.deepEqual(L.parseRoute("/job/J-1"), {
    name: "job",
    params: { job_id: "J-1" },
  });
  assert.equal(L.parseRoute("/nope").name, "not-found");
});

test("parseRoute decodes ids instead of evaluating them", () => {
  const route = L.parseRoute("/alarm/AL-%3Cscript%3E");

  assert.equal(route.params.alarm_id, "AL-<script>");
});

test("level labels and classes cover every level", () => {
  assert.deepEqual(
    L.LEVELS.map((level) => L.levelLabel(level)),
    ["高", "中", "待确认", "正常"]
  );
  assert.equal(L.levelClass("high"), "level-high");
  assert.equal(L.levelClass("bogus"), "level-unknown");
});

test("reason codes keep their rule number", () => {
  assert.deepEqual(L.reasonLabel("double_source_matched"), {
    rule: "R2",
    label: "双源命中且位置重合",
  });
  assert.deepEqual(L.reasonLabel("vlm_confirmed"), {
    rule: "R6",
    label: "已确认，等级升一级",
  });
  assert.deepEqual(L.reasonLabel("quality_degraded"), {
    rule: "R1",
    label: "配对质量降级，封顶待确认",
  });
  assert.deepEqual(L.reasonLabel("vlm_denied"), {
    rule: "R7",
    label: "已否认，等级降一级",
  });
  assert.deepEqual(L.reasonLabel("custom_code"), {
    rule: "—",
    label: "custom_code",
  });
});

test("hidden error bar is actually hidden by CSS", () => {
  const css = fs.readFileSync(
    path.join(__dirname, "../../web/style.css"),
    "utf8"
  );
  assert.match(css, /\.error-bar\[hidden\]\s*\{[^}]*display:\s*none/);
});

test("mobile layout is single column with 44px touch targets", () => {
  const css = fs.readFileSync(
    path.join(__dirname, "../../web/style.css"),
    "utf8"
  );
  const mobile = css.slice(css.indexOf("@media (max-width: 720px)"));

  assert.ok(mobile.length > 0);
  assert.match(
    mobile,
    /\.review-form[^{]*\{[^}]*grid-template-columns:\s*1fr/
  );
  assert.match(
    mobile,
    /\.evidence-grid[^{]*\{[^}]*grid-template-columns:\s*1fr/
  );
  assert.match(mobile, /min-height:\s*44px/);
});

test("app sends the access token and offers a token gate", () => {
  const app = fs.readFileSync(
    path.join(__dirname, "../../web/app.js"),
    "utf8"
  );

  assert.match(
    app,
    /config\.headers\.Authorization\s*=\s*"Bearer "\s*\+\s*accessToken/
  );
  assert.match(app, /sessionStorage/);
  assert.match(app, /需要访问码/);
});

test("detail page offers exactly the three fixed follow-up questions", () => {
  const app = fs.readFileSync(
    path.join(__dirname, "../../web/app.js"),
    "utf8"
  );

  assert.match(app, /\/ask/);
  assert.match(app, /"grade_reason"/);
  assert.match(app, /"evidence_location"/);
  assert.match(app, /"priority"/);
  assert.match(app, /未获取到回答/);
});

test("vlm states use three distinct texts", () => {
  const labels = ["not_run", "unknown", "skipped_budget"].map(L.vlmLabel);

  assert.deepEqual(labels, ["未运行", "看不清", "超出复核预算"]);
  assert.equal(new Set(labels).size, 3);
  assert.equal(L.vlmLabel("weird"), "weird");
});

test("verdict labels are Chinese and keep unknown values visible", () => {
  assert.deepEqual(
    ["confirm", "reject", "note"].map(L.verdictLabel),
    ["确认", "驳回", "仅备注"]
  );
  assert.equal(L.verdictLabel("odd"), "odd");
});

test("review form requires an explicit verdict choice", () => {
  const app = fs.readFileSync(
    path.join(__dirname, "../../web/app.js"),
    "utf8"
  );

  assert.match(app, /请选择判定/);
  assert.match(app, /verdict\.addEventListener\("change"/);
});

test("job status labels cover every status", () => {
  assert.deepEqual(
    ["queued", "running", "done", "partial", "failed"].map(L.jobStatusLabel),
    ["排队", "执行中", "完成", "部分失败", "失败"]
  );
  assert.equal(L.jobStatusLabel("odd"), "odd");
});

test("item status labels cover every status", () => {
  assert.deepEqual(
    ["pending", "ok", "degraded", "skipped", "failed"].map(L.itemStatusLabel),
    ["待执行", "成功", "降级", "跳过", "失败"]
  );
  assert.equal(L.itemStatusLabel("odd"), "odd");
});

test("counts always render four rows without inventing values", () => {
  assert.deepEqual(
    L.countRows({ high: 2, mid: 0, pending: 1, normal: 3 }).map((row) => row.value),
    [2, 0, 1, 3]
  );
  assert.deepEqual(
    L.countRows({ high: 2 }).map((row) => row.value),
    [2, 0, 0, 0]
  );
});

test("budget boundary marks only rows after the budget", () => {
  assert.equal(L.isOverBudget(20, 20), false);
  assert.equal(L.isOverBudget(21, 20), true);
  assert.equal(L.isOverBudget(0, 20), false);
  assert.equal(L.isOverBudget(5, 0), false);
});

test("deferred note states the count and never invents one", () => {
  assert.equal(
    L.deferredNote({ deferred_count: 30, review_budget: 20 }),
    "另有 30 条因复核预算推迟（预算 20 条）。"
  );
  assert.equal(L.deferredNote({ deferred_count: 0, review_budget: 20 }), "");
  assert.equal(L.deferredNote({ review_budget: 20 }), "");
});

test("evidence URLs encode ids and contain no filesystem paths", () => {
  const url = L.evidenceUrl("B 1", "E../x");

  assert.equal(url, "/api/v1/batches/B%201/evidence/E..%2Fx");
});

test("formatTime keeps unknown values visible", () => {
  assert.equal(L.formatTime(""), "—");
  assert.equal(L.formatTime(null), "—");
  assert.equal(L.formatTime("2026-12-07T10:00:00+00:00"), "2026-12-07 10:00:00 UTC");
});

test("agent badge distinguishes generated, degraded, and refused answers", () => {
  assert.equal(L.agentBadge({ degraded: false, refused: false }), "由研判助手生成");
  assert.equal(
    L.agentBadge({ degraded: true, fallback: "fixed", refused: false }),
    "已降级为固定问答"
  );
  assert.equal(
    L.agentBadge({ degraded: true, fallback: null, refused: true }),
    "研判助手不可用"
  );
  assert.equal(
    L.agentBadge({ refused: true, missing: ["supported_questions"] }),
    "不在支持范围"
  );
  assert.equal(
    L.agentBadge({ refused: true, missing: ["insufficient_evidence"] }),
    "证据不足"
  );
  assert.equal(L.agentBadge(null), "");
});

test("agent step label shows tool outcome without hiding failures", () => {
  assert.equal(
    L.agentStepLabel({ tool: "get_alarm", ok: true, error: null }),
    "get_alarm · 成功"
  );
  assert.equal(
    L.agentStepLabel({ tool: "list_queue", ok: false, error: "invalid_limit" }),
    "list_queue · 失败：invalid_limit"
  );
  assert.equal(L.agentStepLabel(null), "");
});
