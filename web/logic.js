(function (root) {
  "use strict";

  const LEVELS = ["high", "mid", "pending", "normal"];
  const LEVEL_LABELS = {
    high: "高",
    mid: "中",
    pending: "待确认",
    normal: "正常",
  };

  const REASONS = {
    double_source_matched: { rule: "R2", label: "双源命中且位置重合" },
    double_source_misaligned: { rule: "R3", label: "双源命中但位置不一致" },
    single_source_fused: { rule: "R4", label: "单源命中，存在融合派生" },
    single_source_unfused: { rule: "R5", label: "单源命中，无融合派生" },
    vlm_confirmed: { rule: "R6", label: "已确认，等级升一级" },
    vlm_denied: { rule: "R7", label: "已否认，等级降一级" },
    quality_degraded: { rule: "R1", label: "配对质量降级，封顶待确认" },
  };

  const VLM_LABELS = {
    confirm: "已确认",
    deny: "已否认",
    not_run: "未运行",
    unknown: "看不清",
    skipped_budget: "超出复核预算",
  };

  const JOB_STATUS_LABELS = {
    queued: "排队",
    running: "执行中",
    done: "完成",
    partial: "部分失败",
    failed: "失败",
  };

  const ITEM_STATUS_LABELS = {
    pending: "待执行",
    ok: "成功",
    degraded: "降级",
    skipped: "跳过",
    failed: "失败",
  };

  const VERDICT_LABELS = {
    confirm: "确认",
    reject: "驳回",
    note: "仅备注",
  };

  function levelLabel(level) {
    return LEVEL_LABELS[level] || level || "";
  }

  function levelClass(level) {
    return LEVELS.indexOf(level) >= 0 ? "level-" + level : "level-unknown";
  }

  function reasonLabel(code) {
    const known = REASONS[code];
    if (!known) {
      return { rule: "—", label: String(code) };
    }
    return { rule: known.rule, label: known.label };
  }

  function vlmLabel(status) {
    return VLM_LABELS[status] || String(status || "未提供");
  }

  function jobStatusLabel(status) {
    return JOB_STATUS_LABELS[status] || String(status || "");
  }

  function itemStatusLabel(status) {
    return ITEM_STATUS_LABELS[status] || String(status || "");
  }

  function verdictLabel(verdict) {
    return VERDICT_LABELS[verdict] || String(verdict || "");
  }

  function countRows(counts) {
    const source = counts || {};
    return LEVELS.map(function (level) {
      return {
        key: level,
        label: levelLabel(level),
        value: Number.isFinite(source[level]) ? source[level] : 0,
      };
    });
  }

  function formatTime(value) {
    if (!value) {
      return "—";
    }
    const raw = String(value);
    return raw.replace("T", " ").replace(/\+00:00$/, " UTC").slice(0, 26);
  }

  function isOverBudget(rank, budget) {
    return Number.isFinite(rank) && Number.isFinite(budget) && budget > 0 && rank > budget;
  }

  function deferredNote(report) {
    const source = report || {};
    const deferred = Number(source.deferred_count);
    if (!Number.isFinite(deferred) || deferred <= 0) {
      return "";
    }
    const budget = Number(source.review_budget);
    const suffix =
      Number.isFinite(budget) && budget > 0 ? "（预算 " + budget + " 条）" : "";
    return "另有 " + deferred + " 条因复核预算推迟" + suffix + "。";
  }

  function evidenceUrl(batchId, evidenceId) {
    return (
      "/api/v1/batches/" +
      encodeURIComponent(batchId) +
      "/evidence/" +
      encodeURIComponent(evidenceId)
    );
  }

  function agentBadge(data) {
    if (!data) {
      return "";
    }
    if (data.degraded && data.fallback === "fixed") {
      return "已降级为固定问答";
    }
    if (data.degraded) {
      return "研判助手不可用";
    }
    if (data.refused) {
      const missing = Array.isArray(data.missing) ? data.missing : [];
      if (missing.indexOf("supported_questions") >= 0) {
        return "不在支持范围";
      }
      if (missing.indexOf("insufficient_evidence") >= 0) {
        return "证据不足";
      }
      return "已拒答";
    }
    return "由研判助手生成";
  }

  function agentStepLabel(step) {
    if (!step) {
      return "";
    }
    if (step.ok) {
      return String(step.tool || "") + " · 成功";
    }
    return String(step.tool || "") + " · 失败：" + String(step.error || "unknown");
  }

  function parseRoute(pathname) {
    if (pathname === "/" || pathname === "") {
      return { name: "batches", params: {} };
    }
    let match = pathname.match(/^\/batch\/([^/]+)$/);
    if (match) {
      return { name: "report", params: { batch_id: decodeURIComponent(match[1]) } };
    }
    match = pathname.match(/^\/batch\/([^/]+)\/reviews$/);
    if (match) {
      return { name: "reviews", params: { batch_id: decodeURIComponent(match[1]) } };
    }
    match = pathname.match(/^\/alarm\/([^/]+)$/);
    if (match) {
      return { name: "alarm", params: { alarm_id: decodeURIComponent(match[1]) } };
    }
    match = pathname.match(/^\/job\/([^/]+)$/);
    if (match) {
      return { name: "job", params: { job_id: decodeURIComponent(match[1]) } };
    }
    return { name: "not-found", params: {} };
  }

  const api = {
    LEVELS: LEVELS,
    levelLabel: levelLabel,
    levelClass: levelClass,
    reasonLabel: reasonLabel,
    vlmLabel: vlmLabel,
    jobStatusLabel: jobStatusLabel,
    itemStatusLabel: itemStatusLabel,
    verdictLabel: verdictLabel,
    countRows: countRows,
    formatTime: formatTime,
    isOverBudget: isOverBudget,
    deferredNote: deferredNote,
    evidenceUrl: evidenceUrl,
    agentBadge: agentBadge,
    agentStepLabel: agentStepLabel,
    parseRoute: parseRoute,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  root.NightLensLogic = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
