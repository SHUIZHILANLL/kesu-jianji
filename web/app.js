/* 可溯剪辑 · 最小闭环前端（P8）。禁止文案「系统识别出镜」。 */

const $ = (id) => document.getElementById(id);
const logEl = $("log");

function log(msg) {
  const line = typeof msg === "string" ? msg : JSON.stringify(msg, null, 2);
  logEl.textContent += line + "\n";
  logEl.scrollTop = logEl.scrollHeight;
}

function pid() {
  return $("project_id").value.trim();
}

async function api(method, path, body, isForm) {
  const opts = { method };
  if (isForm) {
    opts.body = body;
  } else if (body !== undefined) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  const text = await res.text();
  let data;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    const err = data.detail || data.error || text || res.statusText;
    throw new Error(typeof err === "string" ? err : JSON.stringify(err));
  }
  return data;
}

async function pollJob(projectId, jobId, boxId) {
  const box = $(boxId);
  for (;;) {
    const j = await api("GET", `/projects/${projectId}/render/${jobId}`);
    box.textContent = `job ${j.job_id} · ${j.kind} · ${j.status}` +
      (j.error ? `\nerror: ${j.error}` : "") +
      (j.result ? `\n${JSON.stringify(j.result, null, 2)}` : "");
    if (j.status === "done") return j;
    if (j.status === "error") throw new Error(j.error || "job error");
    await new Promise((r) => setTimeout(r, 400));
  }
}

function renderCoverage(cov) {
  const rows = (cov && cov.coverage) || [];
  if (!rows.length) return "<p>暂无覆盖</p>";
  let html = "<table class='cov'><thead><tr><th>代号</th><th>贡献秒</th><th>出镜秒（已标注）</th><th>片段</th></tr></thead><tbody>";
  for (const r of rows) {
    const ap =
      r.appeared_seconds === null || r.appeared_seconds === undefined
        ? "（未标注）"
        : r.appeared_seconds;
    html += `<tr><td>${r.person_id}</td><td>${r.contributed_seconds}</td><td>${ap}</td><td>${(r.contributed_clip_ids || []).join(", ")}</td></tr>`;
  }
  html += "</tbody></table>";
  html += "<p class='hint'>出镜秒仅在已有标注时显示；不是自动辨认。</p>";
  return html;
}

function renderTimeline(tl) {
  if (!tl) return "<p>暂无时间线</p>";
  const clips = (tl.timeline && tl.timeline.video) || [];
  let html = `<p>rev=${tl.rev} · engine=${tl.engine || "?"} · ${clips.length} 段</p>`;
  for (const c of clips) {
    const why = c.why || {};
    html += `<div class="why"><strong>${c.clip_id}</strong> ${c.shot_id} [${c.in}–${c.out}]<br/>why: ${why.role || ""}<br/>based_on: ${(why.based_on || []).join(", ")}</div>`;
  }
  return html;
}

function renderReport(report) {
  if (!report) return "<p>暂无报告</p>";
  let html = `<p><strong>建议</strong>：${report.advice || ""}</p>`;
  if (report.missing_people && report.missing_people.length) {
    html += `<p class="warn">尚无可用贡献镜头：${report.missing_people.join("、")}</p>`;
  }
  if (report.underrepresented && report.underrepresented.length) {
    html += `<p class="warn">贡献偏少：${report.underrepresented.join("、")}</p>`;
  }
  if (report.appearance_note) {
    html += `<p class="hint">${report.appearance_note}</p>`;
  }
  html += "<table class='cov'><thead><tr><th>代号</th><th>可用镜数</th><th>可用秒</th><th>已标注出镜秒</th></tr></thead><tbody>";
  for (const r of report.per_person || []) {
    html += `<tr><td>${r.person_id}</td><td>${r.usable_shot_count}</td><td>${r.usable_seconds}</td><td>${r.appeared_seconds}</td></tr>`;
  }
  html += "</tbody></table>";
  return html;
}

async function refreshProject() {
  const id = pid();
  const data = await api("GET", `/projects/${id}`);
  $("report-box").innerHTML = renderReport(data.report);
  $("coverage-box").innerHTML = renderCoverage(data.coverage);
  $("timeline-box").innerHTML = renderTimeline(data.timeline);
  $("btn-export").href = `/projects/${id}/export`;
  if (data.rev) {
    $("player").src = `/projects/${id}/media/out/rev${data.rev}.mp4?t=${Date.now()}`;
    try {
      const rights = await fetch(`/projects/${id}/media/out/rights_rev${data.rev}.md`);
      if (rights.ok) $("rights-box").textContent = await rights.text();
    } catch (_) { /* ignore */ }
  }
  // 默认补丁：删 PersonC 唯一段（若存在 c3）
  if (!$("patch-json").value.trim()) {
    $("patch-json").value = JSON.stringify(
      {
        version: 2,
        project_id: id,
        ops: [
          {
            op: "delete_clip",
            target_id: "c3",
            target_kind: "clip",
            reason: "演示预告：删除 PersonC 贡献段",
          },
        ],
      },
      null,
      2
    );
  }
  return data;
}

$("btn-create").onclick = async () => {
  try {
    const body = {
      project_id: pid(),
      scene: $("scene").value,
      mode: $("mode").value,
    };
    const r = await api("POST", "/projects", body);
    log(r);
    await refreshProject();
  } catch (e) {
    log("创建失败: " + e.message);
  }
};

$("btn-media").onclick = async () => {
  try {
    const fd = new FormData();
    fd.append("from_manifest", $("from_manifest").value.trim());
    const r = await api("POST", `/projects/${pid()}/media`, fd, true);
    log(r);
  } catch (e) {
    log("导入失败: " + e.message);
  }
};

$("btn-media-files").onclick = async () => {
  try {
    const input = $("media_files");
    const files = input && input.files;
    if (!files || !files.length) {
      log("未选择文件");
      return;
    }
    const fd = new FormData();
    for (let i = 0; i < files.length; i++) {
      fd.append("files", files[i], files[i].name);
    }
    const r = await api("POST", `/projects/${pid()}/media`, fd, true);
    log(r);
  } catch (e) {
    log("上传失败: " + e.message + "（大文件请改用电脑上传）");
    alert("上传未成功。文件可能过大或网络不稳定，请改用电脑端上传。");
  }
};

$("btn-analyze").onclick = async () => {
  try {
    const r = await api("POST", `/projects/${pid()}/analyze`, { tagger: "stub" });
    log(r);
    await pollJob(pid(), r.job_id, "job-analyze");
    await refreshProject();
  } catch (e) {
    log("分析失败: " + e.message);
  }
};

$("btn-storyboard").onclick = async () => {
  try {
    const r = await api("POST", `/projects/${pid()}/storyboard`, {
      engine: $("engine").value,
    });
    log(r);
    await refreshProject();
  } catch (e) {
    log("粗剪失败: " + e.message);
  }
};

async function runPatch(confirm) {
  const patch = JSON.parse($("patch-json").value);
  const r = await api("PATCH", `/projects/${pid()}/timeline`, { patch, confirm });
  $("preview-box").textContent = JSON.stringify(r, null, 2);
  log(confirm ? "已应用" : "预告完成");
  if (confirm) await refreshProject();
}

$("btn-preview").onclick = async () => {
  try {
    await runPatch(false);
  } catch (e) {
    log("预告失败: " + e.message);
  }
};
$("btn-apply").onclick = async () => {
  try {
    await runPatch(true);
  } catch (e) {
    log("应用失败: " + e.message);
  }
};

async function runNlp(confirm) {
  const r = await api("POST", `/projects/${pid()}/timeline/nlp`, {
    text: $("nlp-text").value,
    confirm,
  });
  $("preview-box").textContent = JSON.stringify(r, null, 2);
  if (confirm) await refreshProject();
}
$("btn-nlp-preview").onclick = async () => {
  try {
    await runNlp(false);
  } catch (e) {
    log("NLP 失败: " + e.message);
  }
};
$("btn-nlp-apply").onclick = async () => {
  try {
    await runNlp(true);
  } catch (e) {
    log("NLP 失败: " + e.message);
  }
};

async function runRender(mode) {
  const r = await api("POST", `/projects/${pid()}/render`, { mode });
  log(r);
  const done = await pollJob(pid(), r.job_id, "job-render");
  const out = done.result && done.result.output && done.result.output.path;
  if (out) {
    const name = out.split("/").pop();
    $("player").src = `/projects/${pid()}/media/out/${name}?t=${Date.now()}`;
  }
  await refreshProject();
}
$("btn-render-partial").onclick = async () => {
  try {
    await runRender("partial");
  } catch (e) {
    log("渲染失败: " + e.message);
  }
};
$("btn-render-full").onclick = async () => {
  try {
    await runRender("full");
  } catch (e) {
    log("渲染失败: " + e.message);
  }
};

$("btn-rollback").onclick = async () => {
  try {
    const r = await api("POST", `/projects/${pid()}/rollback`, { to_rev: 1 });
    log(r);
    await refreshProject();
  } catch (e) {
    log("回滚失败: " + e.message);
  }
};

log("就绪。按步骤走完闭环。");
