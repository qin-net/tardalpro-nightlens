(function () {
  "use strict";

  const L = globalThis.NightLensLogic;
  const view = document.getElementById("view");
  const errorBar = document.getElementById("error-bar");
  const errorText = document.getElementById("error-text");
  const errorClose = document.getElementById("error-close");
  const status = document.getElementById("status");
  let flash = null;
  let jobsPoll = null;
  let accessToken = readToken();

  function readToken() {
    try {
      return sessionStorage.getItem("nightlens_token") || "";
    } catch (error) {
      return "";
    }
  }

  function saveToken(value) {
    try {
      if (value) {
        sessionStorage.setItem("nightlens_token", value);
      } else {
        sessionStorage.removeItem("nightlens_token");
      }
    } catch (error) {
      /* 隐私模式下 sessionStorage 可能不可写，仍允许本次页面使用。 */
    }
  }

  function stopJobsPolling() {
    if (jobsPoll !== null) {
      clearInterval(jobsPoll);
      jobsPoll = null;
    }
  }

  class ApiError extends Error {
    constructor(httpStatus, detail) {
      super(httpStatus + " " + detail);
      this.httpStatus = httpStatus;
      this.detail = detail;
    }
  }

  async function api(path, options) {
    const config = { ...(options || {}) };
    config.headers = {
      Accept: "application/json",
      ...(config.headers || {}),
    };
    if (accessToken) {
      config.headers.Authorization = "Bearer " + accessToken;
    }
    const response = await fetch(path, config);
    let body = null;
    const contentType = response.headers.get("content-type") || "";
    if (contentType.indexOf("application/json") >= 0) {
      body = await response.json();
    }
    if (!response.ok) {
      const detail = body && body.detail ? body.detail : response.statusText;
      if (response.status === 401) {
        accessToken = "";
        saveToken("");
      }
      throw new ApiError(response.status, detail);
    }
    return body;
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (text !== undefined) {
      node.textContent = String(text);
    }
    return node;
  }

  function link(href, text, className) {
    const node = el("a", className, text);
    node.href = href;
    node.setAttribute("data-link", "");
    return node;
  }

  function setStatus(text) {
    status.textContent = text;
  }

  function showError(error) {
    const message =
      error instanceof ApiError
        ? error.httpStatus + " " + error.detail
        : String(error && error.message ? error.message : error);
    errorText.textContent = message;
    errorBar.hidden = false;
  }

  function clearError() {
    errorText.textContent = "";
    errorBar.hidden = true;
  }

  function empty(message) {
    view.replaceChildren(el("p", "empty", message));
  }

  function tokenGate(message) {
    stopJobsPolling();
    setStatus("需要访问码");
    document.title = "需要访问码 · 夜瞳 NightLens";
    const form = el("form", "token-form");
    const label = el("label", undefined, "访问码");
    const input = el("input");
    input.type = "password";
    input.name = "token";
    input.autocomplete = "off";
    input.required = true;
    input.placeholder = "输入演示机启动时打印的访问码";
    label.append(input);
    const submit = el("button", "primary", "进入");
    submit.type = "submit";
    const result = el("p", "review-result", message || "");
    form.append(label, submit, result);
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      const value = input.value.trim();
      if (!value) {
        return;
      }
      accessToken = value;
      saveToken(value);
      render();
    });
    view.replaceChildren(
      heading("需要访问码"),
      el("p", "muted", "手机与演示机需在同一局域网。访问码由演示机启动时打印。"),
      form
    );
  }

  function heading(text) {
    return el("h1", "page-title", text);
  }

  function breadcrumb(parts) {
    const nav = el("nav", "breadcrumb");
    parts.forEach(function (part, index) {
      if (index > 0) {
        nav.append(el("span", "sep", " / "));
      }
      nav.append(link(part.href, part.label));
    });
    return nav;
  }

  function table(headers, rows) {
    const node = el("table", "grid");
    const head = el("thead");
    const headRow = el("tr");
    headers.forEach(function (header) {
      headRow.append(el("th", undefined, header));
    });
    head.append(headRow);
    node.append(head);
    const body = el("tbody");
    rows.forEach(function (cells) {
      const row = el("tr");
      cells.forEach(function (cell) {
        const td = el("td");
        if (cell instanceof Node) {
          td.append(cell);
        } else {
          td.textContent = cell === null || cell === undefined ? "—" : String(cell);
        }
        row.append(td);
      });
      body.append(row);
    });
    node.append(body);
    const scroll = el("div", "table-scroll");
    scroll.append(node);
    return scroll;
  }

  function countStrip(counts) {
    const wrap = el("section", "counts");
    L.countRows(counts).forEach(function (item) {
      const card = el("div", "count " + L.levelClass(item.key));
      card.append(el("span", "count-label", item.label));
      card.append(el("strong", "count-value", item.value));
      wrap.append(card);
    });
    return wrap;
  }

  function progressCell(progress) {
    const data = progress || {};
    const percent = Math.max(0, Math.min(100, Number(data.percent) || 0));
    const cell = el("div", "progress-cell");
    const bar = el("div", "progress-bar");
    const fill = el("div", "progress-fill");
    fill.style.width = percent + "%";
    bar.append(fill);
    cell.append(
      bar,
      el(
        "span",
        "muted",
        (data.completed || 0) + "/" + (data.total || 0) + " · " + percent + "%"
      )
    );
    return cell;
  }

  function jobsTable(jobs) {
    if (!jobs.length) {
      return el("p", "empty", "暂无任务。");
    }
    return table(
      ["任务", "批次", "状态", "进度", "创建时间"],
      jobs.map(function (job) {
        return [
          link("/job/" + encodeURIComponent(job.job_id), job.job_id),
          job.batch_id,
          el(
            "span",
            "job-status job-" + job.status,
            L.jobStatusLabel(job.status)
          ),
          progressCell(job.progress),
          L.formatTime(job.created_at),
        ];
      })
    );
  }

  async function fetchJobsOptional() {
    try {
      return await api("/api/v1/jobs");
    } catch (error) {
      if (error instanceof ApiError && error.httpStatus === 404) {
        return null;
      }
      throw error;
    }
  }

  async function renderBatches() {
    const data = await api("/api/v1/batches");
    const batches = data.batches || [];
    setStatus(batches.length + " 个批次");
    document.title = "任务列表 · 夜瞳 NightLens";
    const nodes = [heading("任务列表")];
    if (!batches.length) {
      nodes.push(el("p", "empty", "还没有批次。先运行 nightlens.batch 生成批次，再刷新本页。"));
    } else {
      const rows = batches.map(function (batch) {
        return [
          link("/batch/" + encodeURIComponent(batch.batch_id), batch.batch_id),
          L.formatTime(batch.created_at),
          batch.graded ? "已定级" : "未定级",
          batch.latest_version === null ? "—" : "v" + batch.latest_version,
          batch.counts.high,
          batch.counts.mid,
          batch.counts.pending,
          batch.counts.normal,
        ];
      });
      nodes.push(
        table(
          ["批次", "创建时间", "状态", "版本", "高", "中", "待确认", "正常"],
          rows
        )
      );
    }

    const jobs = await fetchJobsOptional();
    nodes.push(el("h2", undefined, "任务"));
    const section = el("section", "jobs");
    nodes.push(section);
    view.replaceChildren.apply(view, nodes);

    if (jobs === null) {
      section.append(
        el("p", "muted", "任务队列未启用（服务启动时未配置 job store）。")
      );
      return;
    }

    const update = function (items) {
      section.replaceChildren(jobsTable(Array.isArray(items) ? items : []));
    };
    update(jobs);
    jobsPoll = setInterval(async function () {
      if (document.hidden) {
        return;
      }
      try {
        update(await api("/api/v1/jobs"));
      } catch (error) {
        showError(error);
      }
    }, 2000);
  }

  function versionLinks(report) {
    const versions = Array.isArray(report.versions) ? report.versions : [report.version];
    const nav = el("nav", "versions");
    nav.append(el("span", "muted", "版本："));
    versions.forEach(function (version) {
      const href =
        "/batch/" +
        encodeURIComponent(report.batch_id) +
        (version === report.version ? "" : "?version=" + version);
      const anchor = link(href, "v" + version, "version");
      if (version === report.version) {
        anchor.classList.add("current");
        anchor.setAttribute("aria-current", "page");
      }
      nav.append(anchor);
    });
    return nav;
  }

  async function renderUngraded(batchId) {
    setStatus("批次 " + batchId + " 未定级");
    document.title = "未定级 · " + batchId;
    const button = el("button", "primary", "立即定级");
    button.type = "button";
    button.addEventListener("click", async function () {
      button.disabled = true;
      button.textContent = "定级中…";
      try {
        await api("/api/v1/batches/" + encodeURIComponent(batchId) + "/grade", {
          method: "POST",
        });
        await render();
      } catch (error) {
        showError(error);
        button.disabled = false;
        button.textContent = "立即定级";
      }
    });
    view.replaceChildren(
      breadcrumb([{ href: "/", label: "任务列表" }]),
      heading("批次 " + batchId),
      el("p", "empty", "该批次尚未定级。"),
      button
    );
  }

  async function renderReport(params) {
    const batchId = params.batch_id;
    const versionParam = new URLSearchParams(location.search).get("version");
    const query = versionParam && /^\d+$/.test(versionParam) ? "?version=" + versionParam : "";
    let report;
    try {
      report = await api(
        "/api/v1/batches/" + encodeURIComponent(batchId) + "/report" + query
      );
    } catch (error) {
      if (error instanceof ApiError && error.detail === "report_not_found") {
        await renderUngraded(batchId);
        return;
      }
      throw error;
    }

    setStatus("批次 " + batchId + " · v" + report.version);
    document.title = "简报 " + batchId + " · 夜瞳 NightLens";
    const queue = Array.isArray(report.queue) ? report.queue : [];

    const nodes = [
      breadcrumb([
        { href: "/", label: "任务列表" },
        { href: "/batch/" + encodeURIComponent(batchId), label: batchId },
      ]),
      heading("批次 " + batchId + " 简报"),
      versionLinks(report),
    ];

    if (report.status === "degraded") {
      nodes.push(
        el(
          "p",
          "degraded",
          "模板渲染失败，仅 JSON 可用；以下计数与队列仍来自 report.json。"
        )
      );
    }

    nodes.push(countStrip(report.counts));

    if (report.over_budget && report.suggestion) {
      nodes.push(el("p", "warning", report.suggestion));
    }

    const deferredNote = L.deferredNote(report);
    if (deferredNote) {
      nodes.push(el("p", "muted", deferredNote));
    }

    if (!queue.length) {
      nodes.push(el("p", "empty", "本批无可疑目标。"));
    } else {
      nodes.push(el("h2", undefined, "告警队列"));
      const rows = queue.map(function (card) {
        const reasons = (card.reason_codes || [])
          .map(function (code) {
            const info = L.reasonLabel(code);
            return info.rule + " " + code;
          })
          .join("；");
        const cells = [
          card.rank,
          link(
            "/alarm/" + encodeURIComponent(card.id),
            L.levelLabel(card.level),
            "badge " + L.levelClass(card.level)
          ),
          link("/alarm/" + encodeURIComponent(card.id), card.id),
          reasons,
          (card.evidence_ids || []).length,
        ];
        if (L.isOverBudget(card.rank, report.review_budget)) {
          cells.push(el("span", "tag over", "超预算"));
        } else {
          cells.push("");
        }
        return cells;
      });
      nodes.push(
        table(["#", "等级", "告警", "理由", "证据数", "预算"], rows)
      );
    }

    const anomalies = Array.isArray(report.anomalies) ? report.anomalies : [];
    nodes.push(el("h2", undefined, "输入异常"));
    if (!anomalies.length) {
      nodes.push(el("p", "muted", "无输入异常。"));
    } else {
      nodes.push(
        table(
          ["片段", "原因", "路径"],
          anomalies.map(function (anomaly) {
            return [
              anomaly.clip_id || "—",
              (anomaly.reasons || []).join("；") || "—",
              (anomaly.paths || []).join("；") || "—",
            ];
          })
        )
      );
    }

    const exportRow = el("p", "exports");
    exportRow.append(el("span", "muted", "导出："));
    const json = el("a", undefined, "report.json");
    json.href =
      "/api/v1/batches/" +
      encodeURIComponent(batchId) +
      "/report" +
      (query || "?version=" + report.version);
    const markdown = el("a", undefined, "report.md");
    markdown.href =
      "/api/v1/batches/" +
      encodeURIComponent(batchId) +
      "/report.md" +
      (query || "?version=" + report.version);
    exportRow.append(json, el("span", "sep", " "), markdown);
    nodes.push(exportRow);

    if (report.manifest_ref) {
      nodes.push(el("p", "muted", "manifest：" + report.manifest_ref));
    }

    view.replaceChildren.apply(view, nodes);
  }

  function drawBox(canvas, image, box) {
    if (!Array.isArray(box) || box.length !== 4 || !image.naturalWidth) {
      return;
    }
    canvas.width = image.naturalWidth;
    canvas.height = image.naturalHeight;
    const context = canvas.getContext("2d");
    if (!context) {
      return;
    }
    context.lineWidth = Math.max(2, Math.round(image.naturalWidth / 400));
    context.strokeStyle = "#ffb020";
    context.strokeRect(box[0], box[1], box[2] - box[0], box[3] - box[1]);
  }

  function evidenceFigure(batchId, kind, evidenceId, box) {
    const figure = el("figure", "evidence");
    figure.append(el("figcaption", undefined, kind.toUpperCase()));
    if (!evidenceId) {
      figure.append(el("div", "missing", "无证据图（id 未记录）"));
      return figure;
    }
    const image = el("img");
    image.alt = kind + " 证据 " + evidenceId;
    image.src = L.evidenceUrl(batchId, evidenceId);
    const media = el("div", "media");
    image.addEventListener("error", function () {
      figure.replaceChildren(
        el("figcaption", undefined, kind.toUpperCase()),
        el("div", "missing", "证据缺失（id 已记录：" + evidenceId + "）")
      );
    });
    const canvas = el("canvas");
    image.addEventListener("load", function () {
      drawBox(canvas, image, box);
    });
    media.append(image, canvas);
    figure.append(media);
    return figure;
  }

  function reviewHistory(reviews) {
    if (!reviews.length) {
      return el("p", "muted", "还没有复核记录。");
    }
    const ordered = reviews.slice().sort(function (a, b) {
      return String(b.created_at).localeCompare(String(a.created_at));
    });
    return table(
      ["时间", "判定", "备注", "复核人", "报告版本"],
      ordered.map(function (review) {
        return [
          L.formatTime(review.created_at),
          L.verdictLabel(review.verdict),
          review.note || "—",
          review.reviewer || "—",
          "v" + review.report_version,
        ];
      })
    );
  }

  function reviewForm(alarmId) {
    const form = el("form", "review-form");
    const verdict = el("select");
    verdict.name = "verdict";
    const placeholder = el("option", undefined, "请选择判定");
    placeholder.value = "";
    verdict.append(placeholder);
    ["confirm", "reject", "note"].forEach(function (value) {
      const option = el("option", undefined, L.verdictLabel(value));
      option.value = value;
      verdict.append(option);
    });
    const note = el("textarea");
    note.name = "note";
    note.rows = 3;
    note.placeholder = "备注（可选）";
    const reviewer = el("input");
    reviewer.name = "reviewer";
    reviewer.placeholder = "复核人";
    const submit = el("button", "primary", "提交复核");
    submit.type = "submit";
    submit.disabled = true;
    const result = el("p", "review-result");
    verdict.addEventListener("change", function () {
      submit.disabled = !verdict.value;
    });

    const verdictLabel = el("label", undefined, "判定");
    verdictLabel.append(verdict);
    const noteLabel = el("label", undefined, "备注");
    noteLabel.append(note);
    const reviewerLabel = el("label", undefined, "复核人");
    reviewerLabel.append(reviewer);
    form.append(verdictLabel, noteLabel, reviewerLabel, submit, result);

    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (submit.disabled) {
        return;
      }
      if (!verdict.value) {
        result.textContent = "请先选择判定。";
        return;
      }
      submit.disabled = true;
      submit.textContent = "提交中…";
      try {
        const outcome = await api(
          "/api/v1/alarms/" + encodeURIComponent(alarmId) + "/review",
          {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "application/json" },
            body: JSON.stringify({
              verdict: verdict.value,
              note: note.value,
              reviewer: reviewer.value,
            }),
          }
        );
        result.textContent =
          "已提交：报告版本 v" +
          outcome.report_version +
          "，最新等级 " +
          L.levelLabel(outcome.level_after);
        flash = {
          path: location.pathname + location.search,
          text: result.textContent,
        };
        setStatus("复核已写入 · 报告 v" + outcome.report_version);
        await render();
      } catch (error) {
        if (error instanceof ApiError && error.httpStatus === 401) {
          tokenGate("访问码已失效，请重新输入。");
          return;
        }
        showError(error);
        result.textContent = "未提交，请重试";
        submit.disabled = false;
        submit.textContent = "提交复核";
      }
    });
    return form;
  }

  function renderAgentResult(output, data) {
    const nodes = [];
    const badge = L.agentBadge(data);
    if (badge) {
      nodes.push(el("p", "muted", badge));
    }
    nodes.push(el("p", data.refused ? "warning" : "", data.answer));
    if (data.missing && data.missing.length && !data.refused) {
      nodes.push(el("p", "muted", "缺少：" + data.missing.join("、")));
    }
    if (data.refs && data.refs.length) {
      const refs = el("ul", "refs");
      data.refs.forEach(function (ref) {
        refs.append(el("li", undefined, ref.type + " · " + ref.id));
      });
      nodes.push(refs);
    }
    if (data.steps && data.steps.length) {
      const details = el("details", "agent-steps");
      details.append(
        el("summary", undefined, "工具调用（" + data.steps.length + "）")
      );
      const list = el("ul", "refs");
      data.steps.forEach(function (step) {
        list.append(el("li", undefined, L.agentStepLabel(step)));
      });
      details.append(list);
      nodes.push(details);
    }
    output.replaceChildren.apply(output, nodes);
  }

  function followupPanel(batchId, alarmId) {
    const wrap = el("div", "followup");
    const buttons = el("div", "followup-actions");
    const form = el("form", "followup-form");
    const input = el("input", "followup-input");
    input.type = "text";
    input.maxLength = 200;
    input.placeholder = "用一句话提问，例如：这条为什么是高？";
    input.setAttribute("aria-label", "自由提问");
    const ask = el("button", "primary", "提问");
    ask.type = "submit";
    form.append(input, ask);
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      const question = input.value.trim();
      if (!question) {
        return;
      }
      ask.disabled = true;
      output.replaceChildren(el("p", "muted", "研判中…"));
      api(
        "/api/v1/batches/" +
          encodeURIComponent(batchId) +
          "/alarms/" +
          encodeURIComponent(alarmId) +
          "/agent",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question: question }),
        }
      )
        .then(function (data) {
          renderAgentResult(output, data);
        })
        .catch(function (error) {
          output.replaceChildren(
            el("p", "warning", "未获取到回答，请重试。")
          );
          showError(error);
        })
        .finally(function () {
          ask.disabled = false;
        });
    });
    const output = el("div", "followup-answer");
    const kinds = [
      ["grade_reason", "为什么是这个等级"],
      ["evidence_location", "证据在哪"],
      ["priority", "今晚先看哪几条"],
    ];
    kinds.forEach(function (entry) {
      const button = el("button", "primary", entry[1]);
      button.type = "button";
      button.addEventListener("click", function () {
        button.disabled = true;
        api(
          "/api/v1/batches/" +
            encodeURIComponent(batchId) +
            "/alarms/" +
            encodeURIComponent(alarmId) +
            "/ask",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ question: entry[0] }),
          }
        )
          .then(function (data) {
            const answer = el(
              "p",
              data.refused ? "warning" : "",
              data.answer
            );
            const nodes = [answer];
            if (data.missing && data.missing.length) {
              nodes.push(el("p", "muted", "缺少：" + data.missing.join("、")));
            }
            if (data.refs && data.refs.length) {
              const refs = el("ul", "refs");
              data.refs.forEach(function (ref) {
                refs.append(el("li", undefined, ref.type + " · " + ref.id));
              });
              nodes.push(refs);
            }
            output.replaceChildren.apply(output, nodes);
          })
          .catch(function (error) {
            output.replaceChildren(
              el("p", "warning", "未获取到回答，请重试。")
            );
            showError(error);
          })
          .finally(function () {
            button.disabled = false;
          });
      });
      buttons.append(button);
    });
    wrap.append(buttons, form, output);
    return wrap;
  }

  async function renderAlarm(params) {
    const alarmId = params.alarm_id;
    const detail = await api("/api/v1/alarms/" + encodeURIComponent(alarmId));
    const alarm = detail.alarm;
    const batchId = alarm.batch_id;
    const candidate = (detail.candidates || [])[0] || {};
    const reviews = await api(
      "/api/v1/alarms/" + encodeURIComponent(alarmId) + "/reviews"
    );
    const history = reviews.reviews || [];

    setStatus("告警 " + alarmId + " · " + L.levelLabel(alarm.level));
    document.title = "告警 " + alarmId + " · 夜瞳 NightLens";

    const nodes = [
      breadcrumb([
        { href: "/", label: "任务列表" },
        { href: "/batch/" + encodeURIComponent(batchId), label: batchId },
        {
          href: "/batch/" + encodeURIComponent(batchId) + "/reviews",
          label: "复核记录",
        },
        { href: "/alarm/" + encodeURIComponent(alarmId), label: alarmId },
      ]),
      heading("告警 " + alarmId),
    ];
    if (flash && flash.path === location.pathname + location.search) {
      nodes.push(el("p", "flash", flash.text));
    }

    const summary = el("p", "alarm-summary");
    summary.append(
      el("span", "badge " + L.levelClass(alarm.level), L.levelLabel(alarm.level)),
      el("span", "muted", " 排名 #" + alarm.rank)
    );
    nodes.push(summary);

    nodes.push(el("h2", undefined, "理由"));
    const reasonList = el("ul", "reasons");
    (alarm.reason_codes || []).forEach(function (code) {
      const info = L.reasonLabel(code);
      reasonList.append(
        el("li", undefined, info.rule + " · " + code + " — " + info.label)
      );
    });
    if (!alarm.reason_codes || !alarm.reason_codes.length) {
      reasonList.append(el("li", "muted", "无理由码。"));
    }
    nodes.push(reasonList);

    const supports = candidate.support || {};
    const sourceNames = Object.keys(supports).filter(function (key) {
      return supports[key];
    });
    nodes.push(el("h2", undefined, "候选来源"));
    nodes.push(
      el(
        "p",
        "muted",
        "独立源：" +
          (candidate.n_independent === undefined ? "—" : candidate.n_independent) +
          "；来源：" +
          (sourceNames.length ? sourceNames.join(" / ") : "仅融合派生") +
          "；融合派生：" +
          (candidate.derived && candidate.derived.fused ? "是" : "否")
      )
    );
    nodes.push(el("h2", undefined, "VLM"));
    nodes.push(
      el(
        "p",
        candidate.vlm && candidate.vlm.status === "not_run" ? "muted" : "",
        L.vlmLabel(candidate.vlm && candidate.vlm.status)
      )
    );

    nodes.push(el("h2", undefined, "追问"));
    nodes.push(followupPanel(batchId, alarmId));

    nodes.push(el("h2", undefined, "证据图"));
    const grid = el("div", "evidence-grid");
    const evidence = candidate.evidence || {};
    ["vi", "ir", "crop"].forEach(function (kind) {
      const evidenceId = evidence[kind];
      if (!evidenceId) {
        return;
      }
      const sourceSupport = supports[kind];
      const box = sourceSupport && sourceSupport.box ? sourceSupport.box : null;
      grid.append(evidenceFigure(batchId, kind, evidenceId, box));
    });
    if (!grid.children.length) {
      grid.append(el("p", "muted", "无证据图。"));
    }
    nodes.push(grid);

    nodes.push(el("h2", undefined, "复核"));
    nodes.push(reviewForm(alarmId));
    nodes.push(el("h2", undefined, "复核历史"));
    nodes.push(reviewHistory(history));

    view.replaceChildren.apply(view, nodes);
  }

  async function renderReviews(params) {
    const batchId = params.batch_id;
    const data = await api(
      "/api/v1/batches/" + encodeURIComponent(batchId) + "/reviews"
    );
    const reviews = data.reviews || [];
    setStatus("批次 " + batchId + " · " + reviews.length + " 条复核");
    document.title = "复核记录 " + batchId + " · 夜瞳 NightLens";
    const nodes = [
      breadcrumb([
        { href: "/", label: "任务列表" },
        { href: "/batch/" + encodeURIComponent(batchId), label: batchId },
      ]),
      heading("批次 " + batchId + " 复核记录"),
    ];
    if (!reviews.length) {
      nodes.push(el("p", "empty", "还没有复核记录。"));
    } else {
      const ordered = reviews.slice().sort(function (a, b) {
        return String(b.created_at).localeCompare(String(a.created_at));
      });
      nodes.push(
        table(
          ["时间", "告警", "判定", "备注", "复核人", "报告版本"],
          ordered.map(function (review) {
            return [
              L.formatTime(review.created_at),
              link(
                "/alarm/" + encodeURIComponent(review.alarm_id),
                review.alarm_id
              ),
              L.verdictLabel(review.verdict),
              review.note || "—",
              review.reviewer || "—",
              "v" + review.report_version,
            ];
          })
        )
      );
    }
    view.replaceChildren.apply(view, nodes);
  }

  function jobCounts(counts) {
    const source = counts || {};
    const labels = {
      pending: "待执行",
      ok: "成功",
      degraded: "降级",
      skipped: "跳过",
      failed: "失败",
    };
    const wrap = el("section", "counts");
    Object.keys(labels).forEach(function (key) {
      const card = el("div", "count");
      card.append(el("span", "count-label", labels[key]));
      card.append(el("strong", "count-value", source[key] || 0));
      wrap.append(card);
    });
    return wrap;
  }

  function jobItemsTable(items) {
    if (!items.length) {
      return el("p", "empty", "暂无条目。");
    }
    return table(
      ["片段", "节点", "状态", "尝试", "证据", "错误"],
      items.map(function (item) {
        return [
          item.clip_id,
          item.node,
          el(
            "span",
            "item-status item-" + item.status,
            L.itemStatusLabel(item.status)
          ),
          item.attempt,
          (item.evidence_ids || []).join("、") || "—",
          item.error || "—",
        ];
      })
    );
  }

  async function renderJob(params) {
    const jobId = params.job_id;
    let initial;
    try {
      initial = await Promise.all([
        api("/api/v1/jobs/" + encodeURIComponent(jobId)),
        api("/api/v1/jobs/" + encodeURIComponent(jobId) + "/items"),
      ]);
    } catch (error) {
      if (error instanceof ApiError && error.httpStatus === 404) {
        setStatus("任务不存在");
        document.title = "任务不存在 · 夜瞳 NightLens";
        view.replaceChildren(
          breadcrumb([{ href: "/", label: "任务列表" }]),
          heading("任务 " + jobId),
          el("p", "empty", "任务不存在或任务队列未启用。")
        );
        return;
      }
      throw error;
    }

    const detail = el("section", "job-detail");

    function paint(job, items) {
      setStatus(
        "任务 " + job.job_id + " · " + L.jobStatusLabel(job.status)
      );
      document.title = "任务 " + job.job_id + " · 夜瞳 NightLens";
      const summary = el("p", "alarm-summary");
      summary.append(
        el(
          "span",
          "job-status job-" + job.status,
          L.jobStatusLabel(job.status)
        ),
        el("span", "muted", " 批次 "),
        link("/batch/" + encodeURIComponent(job.batch_id), job.batch_id)
      );
      summary.append(progressCell(job.progress));

      const maxAttempts =
        job.config && job.config.max_attempts !== undefined
          ? job.config.max_attempts
          : "—";
      const meta = el("p", "muted");
      meta.textContent =
        "输入 " +
        (job.input_dir || "—") +
        " · 最大尝试 " +
        maxAttempts +
        " · 创建 " +
        L.formatTime(job.created_at) +
        " · 开始 " +
        L.formatTime(job.started_at) +
        " · 结束 " +
        L.formatTime(job.finished_at);

      detail.replaceChildren(
        summary,
        meta,
        jobCounts(job.counts),
        el("h2", undefined, "条目"),
        jobItemsTable(Array.isArray(items) ? items : [])
      );
    }

    const job = initial[0];
    paint(job, initial[1]);
    view.replaceChildren(
      breadcrumb([
        { href: "/", label: "任务列表" },
        { href: "/job/" + encodeURIComponent(jobId), label: jobId },
      ]),
      heading("任务 " + jobId),
      detail
    );

    if (job.status === "queued" || job.status === "running") {
      jobsPoll = setInterval(async function () {
        if (document.hidden) {
          return;
        }
        try {
          const [nextJob, nextItems] = await Promise.all([
            api("/api/v1/jobs/" + encodeURIComponent(jobId)),
            api("/api/v1/jobs/" + encodeURIComponent(jobId) + "/items"),
          ]);
          paint(nextJob, nextItems);
          if (nextJob.status !== "queued" && nextJob.status !== "running") {
            stopJobsPolling();
          }
        } catch (error) {
          showError(error);
        }
      }, 2000);
    }
  }

  async function render() {
    clearError();
    stopJobsPolling();
    const currentPath = location.pathname + location.search;
    if (flash && flash.path !== currentPath) {
      flash = null;
    }
    view.replaceChildren(el("p", "loading", "加载中…"));
    setStatus("加载中…");
    const route = L.parseRoute(location.pathname);
    try {
      if (route.name === "batches") {
        await renderBatches();
      } else if (route.name === "report") {
        await renderReport(route.params);
      } else if (route.name === "alarm") {
        await renderAlarm(route.params);
      } else if (route.name === "reviews") {
        await renderReviews(route.params);
      } else if (route.name === "job") {
        await renderJob(route.params);
      } else {
        setStatus("页面不存在");
        empty("页面不存在。返回任务列表。");
      }
    } catch (error) {
      if (error instanceof ApiError && error.httpStatus === 401) {
        tokenGate("需要访问码或访问码不正确，请重试。");
        return;
      }
      setStatus("请求失败");
      showError(error);
      view.replaceChildren();
      empty("请求失败，请检查服务状态后重试。");
    }
  }

  document.addEventListener("click", function (event) {
    if (
      event.defaultPrevented ||
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.shiftKey ||
      event.altKey
    ) {
      return;
    }
    const anchor = event.target.closest("a[data-link]");
    if (!anchor) {
      return;
    }
    event.preventDefault();
    history.pushState({}, "", anchor.getAttribute("href"));
    render();
  });

  errorClose.addEventListener("click", clearError);
  window.addEventListener("popstate", render);
  render();
})();
