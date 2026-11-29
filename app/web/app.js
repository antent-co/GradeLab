// GradeLab 局域网批改（Beta）· 与桌面端同一套流程
const state = {
  user: "",
  mode: "engineering",
  files: [],
  archive: null,
  roster: null,
  templates: [],
  templateId: "",
  shareKey: true,
  hostApiReady: false,
  keyMode: "host",
  hasOwnKey: false,
  gateRequired: false,
  gateOk: true,
  polling: null,
};

const PRESETS = {
  engineering: ["按 40 / 40 / 20 标准评分", "重点检查异常处理", "对比功能与 UI 完成度"],
  teaching: ["按题号逐项评分", "严格参照参考答案给分", "主观题按要点给分"],
};

const MODE_TEXT = {
  engineering: {
    title: "工程批改",
    sub: "选择学生提交 → 描述要求 → 生成批改结果",
    hero: "开始一次工程批改",
    heroSub: "每位学生一个文件，或直接上传 zip 压缩包（自动解压识别）",
    placeholder:
      "描述批改要求，例如：按功能完整性 40 分、实用性 40 分、UI 设计 20 分评分，重点关注异常处理",
  },
  teaching: {
    title: "教学批改",
    sub: "上传学生作答 → 可选名单与参考答案 → 逐项评分",
    hero: "开始一次教学批改",
    heroSub: "语数英、理化生、史地政作业或试卷，支持多选文件或 zip 压缩包",
    placeholder: "描述批改要求，例如：按题号逐项评分，严格参照参考答案，主观题按要点给分",
  },
};

// 手机屏幕窄，占位文案换成短句，避免被截断
const MOBILE_PLACEHOLDER = {
  engineering: "描述批改要求，例如评分标准、重点检查项",
  teaching: "描述批改要求，例如按题号逐项评分",
};

const narrowQuery = window.matchMedia("(max-width: 720px)");

const $ = (id) => document.getElementById(id);

async function api(path, options) {
  const res = await fetch(path, Object.assign({ headers: { "Content-Type": "application/json" } }, options || {}));
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "请求失败：" + res.status);
  return data;
}

/* ------------------------------------------------------------ 登录 */
let authMode = "login";

function setAuthTab(mode) {
  authMode = mode;
  $("tabLogin").classList.toggle("on", mode === "login");
  $("tabRegister").classList.toggle("on", mode === "register");
  $("authBtn").textContent = mode === "login" ? "登录" : "注册并登录";
}

async function submitAuth() {
  const username = $("username").value.trim();
  const password = $("password").value;
  $("authErr").textContent = "";
  try {
    await api(authMode === "login" ? "/api/login" : "/api/register", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    $("password").value = "";
    await boot();
  } catch (error) {
    $("authErr").textContent = error.message;
  }
}

async function submitGate() {
  const code = $("gateCode").value.trim();
  $("gateErr").textContent = "";
  if (!code) {
    $("gateErr").textContent = "请输入访问口令";
    return;
  }
  try {
    await api("/api/gate", { method: "POST", body: JSON.stringify({ code }) });
    $("gateCode").value = "";
    await boot();
  } catch (error) {
    $("gateErr").textContent = error.message;
  }
}

async function logout() {
  await api("/api/logout", { method: "POST", body: "{}" });
  state.user = "";
  stopPolling();
  $("shell").classList.add("hidden");
  $("loginView").classList.remove("hidden");
}

/* ------------------------------------------------------------ 启动 */
async function boot() {
  let me = {};
  try {
    me = await api("/api/me");
  } catch (error) {
    console.error(error);
  }
  state.gateRequired = !!me.gate_required;
  state.gateOk = !state.gateRequired || !!me.gate_ok;
  const blocked = !state.gateOk;
  $("gateBox").classList.toggle("hidden", !blocked);
  $("authBox").classList.toggle("hidden", blocked);

  const logged = !!me.user && !blocked;
  $("loginView").classList.toggle("hidden", logged);
  $("shell").classList.toggle("hidden", !logged);
  if (blocked) {
    $("gateCode").focus();
    return;
  }
  if (!logged) return;

  state.user = me.user;
  state.shareKey = !!me.share_key;
  state.hostApiReady = !!me.host_api_ready;
  state.keyMode = me.key_mode || "host";
  state.hasOwnKey = !!me.has_own_key;
  $("who2").textContent = me.user;
  updateKeyUI();
  updateApiStatus();
  applyMode(state.mode);
  loadTemplates();
  loadHistory();
}

function updateKeyUI() {
  document.querySelectorAll("input[name=keymode]").forEach((el) => {
    el.checked = el.value === state.keyMode;
  });
  $("keyHint").textContent = state.shareKey
    ? "主机已共享自己的 API Key（只在服务端使用）；也可以改成使用你自己的。"
    : "主机未共享 Key，请填写你自己的 API Key。";
  if (!state.shareKey) {
    state.keyMode = "own";
    document.querySelector("input[value=own]").checked = true;
  }
  $("ownKey").placeholder = state.hasOwnKey ? "已保存（重新填写可覆盖）" : "sk-...";
  syncKeyMode();
}

function syncKeyMode() {
  const own = (document.querySelector("input[name=keymode]:checked") || {}).value === "own";
  $("ownKeyBox").classList.toggle("hidden", !own);
}

function updateApiStatus() {
  const ready = state.keyMode === "own" ? state.hasOwnKey : state.hostApiReady;
  $("apiDot").classList.toggle("ok", ready);
  $("apiStatus").textContent = ready ? "API 已配置" : "API 未配置";
}

async function saveKey() {
  const mode = (document.querySelector("input[name=keymode]:checked") || {}).value || "host";
  const key = $("ownKey").value.trim();
  try {
    await api("/api/key", { method: "POST", body: JSON.stringify({ mode, key }) });
    state.keyMode = mode;
    if (key) state.hasOwnKey = true;
    $("ownKey").value = "";
    $("keyStatus").textContent = "已保存（加密存储）";
    updateApiStatus();
    updateKeyUI();
  } catch (error) {
    $("keyStatus").textContent = error.message;
  }
}

/* ------------------------------------------------------------ 页面切换 */
function go(page) {
  ["work", "templates", "files", "history", "settings"].forEach((name) => {
    $("page-" + name).classList.toggle("hidden", name !== page);
  });
  document.querySelectorAll(".nav button").forEach((btn) => {
    btn.classList.toggle("on", btn.dataset.page === page);
  });
  const pageEl = $("page-" + page);
  if (pageEl) pageEl.scrollTop = 0;
  if (page === "templates") loadTemplates();
  if (page === "files") loadFiles();
  if (page === "history") loadHistory();
}

function newTask() {
  $("prompt").value = "";
  state.files = [];
  state.archive = null;
  state.roster = null;
  $("filePicker").value = "";
  $("zipPicker").value = "";
  $("rosterPicker").value = "";
  $("resultsCard").classList.add("hidden");
  $("stats").classList.add("hidden");
  $("bar").style.width = "0";
  $("workStatus").textContent = "准备就绪（不选文件时，直接批改「文件管理」里的目录）";
  refreshChips();
  go("work");
}

/* ------------------------------------------------------------ 工作台 */
function applyMode(mode) {
  state.mode = mode === "teaching" ? "teaching" : "engineering";
  const text = MODE_TEXT[state.mode];
  $("modeTitle").textContent = text.title;
  $("modeSub").textContent = text.sub;
  $("heroTitle").textContent = text.hero;
  $("heroSub").textContent = text.heroSub;
  $("prompt").placeholder = narrowQuery.matches
    ? MOBILE_PLACEHOLDER[state.mode]
    : text.placeholder;
  document.querySelectorAll("#modePill button").forEach((btn) => {
    btn.classList.toggle("on", btn.dataset.mode === state.mode);
  });
  const presets = $("presets");
  presets.innerHTML = "";
  PRESETS[state.mode].forEach((text2) => {
    const btn = document.createElement("button");
    btn.textContent = text2;
    btn.onclick = () => {
      $("prompt").value = text2;
    };
    presets.appendChild(btn);
  });
}

function setMode(mode) {
  applyMode(mode);
}

function pickFiles() {
  $("filePicker").click();
}

function onFilesPicked() {
  state.files = Array.from($("filePicker").files || []);
  if (state.files.length) {
    state.archive = null;
    $("zipPicker").value = "";
  }
  refreshChips();
}

function pickZip() {
  $("zipPicker").click();
}

function onZipPicked() {
  const list = $("zipPicker").files;
  state.archive = list && list.length ? list[0] : null;
  if (state.archive) {
    state.files = [];
    $("filePicker").value = "";
  }
  refreshChips();
}

function pickRoster() {
  $("rosterPicker").click();
}

function onRosterPicked() {
  const list = $("rosterPicker").files;
  state.roster = list && list.length ? list[0] : null;
  refreshChips();
}

function refreshChips() {
  const filesChip = $("chipFiles");
  filesChip.textContent = state.files.length ? `学生文件：${state.files.length} 个` : "学生文件：未选";
  filesChip.classList.toggle("on", state.files.length > 0);
  const zipChip = $("chipZip");
  zipChip.textContent = state.archive ? `压缩包：${state.archive.name}` : "压缩包：未选";
  zipChip.classList.toggle("on", !!state.archive);
  const rosterChip = $("chipRoster");
  rosterChip.textContent = state.roster ? `名单：${state.roster.name}` : "名单：未导入";
  rosterChip.classList.toggle("on", !!state.roster);
}

function onTemplateChange() {
  state.templateId = $("tplSelect").value;
  $("tplSelect").classList.toggle("on", !!state.templateId);
}

/* ------------------------------------------------------------ 模板 */
const MODE_LABEL = { engineering: "工程批改", teaching: "教学批改" };

async function loadTemplates() {
  try {
    const data = await api("/api/templates");
    state.templates = data.items || [];
    const select = $("tplSelect");
    const current = state.templateId;
    select.innerHTML = '<option value="">报告单模板：系统默认</option>';
    state.templates.forEach((item) => {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = "报告单模板：" + (item.name || "未命名");
      select.appendChild(option);
    });
    if (state.templates.some((item) => item.id === current)) select.value = current;
    else state.templateId = "";

    const grid = $("tplGrid");
    grid.innerHTML = "";
    if (!state.templates.length) {
      grid.innerHTML = '<p class="muted">还没有模板，请先在本机 App 的「模板」页创建。</p>';
      return;
    }
    state.templates.forEach((item) => {
      const card = document.createElement("div");
      card.className = "tpl";
      const thumb = document.createElement("div");
      thumb.className = "thumb";
      if (item.has_preview) {
        const img = document.createElement("img");
        img.loading = "lazy";
        img.src = "/api/template-preview/" + encodeURIComponent(item.id);
        img.alt = item.name || "模板预览";
        thumb.appendChild(img);
      } else {
        const span = document.createElement("span");
        span.textContent = "暂无预览";
        thumb.appendChild(span);
      }
      const body = document.createElement("div");
      body.className = "body";
      body.innerHTML = `<b></b><div class="meta"><span class="tag"></span></div><p></p>`;
      body.querySelector("b").textContent = item.name || "未命名";
      body.querySelector(".tag").textContent = MODE_LABEL[item.mode] || "工程批改";
      body.querySelector("p").textContent = item.summary || "";
      const link = document.createElement("a");
      link.href = "/api/template-preview/" + encodeURIComponent(item.id);
      link.target = "_blank";
      link.textContent = item.has_preview ? "查看大图" : "";
      if (item.has_preview) body.appendChild(link);
      card.appendChild(thumb);
      card.appendChild(body);
      grid.appendChild(card);
    });
  } catch (error) {
    $("tplGrid").innerHTML = '<p class="muted"></p>';
    $("tplGrid").querySelector("p").textContent = error.message;
  }
}

/* ------------------------------------------------------------ 批改 */
async function startGrade() {
  const prompt = $("prompt").value.trim();
  const status = $("workStatus");
  if (!prompt) {
    status.textContent = "请先填写批改要求";
    $("prompt").focus();
    return;
  }
  if (!state.files.length && !state.archive) {
    status.textContent = "未选新文件，将直接批改「文件管理」里的文件…";
  }

  const form = new FormData();
  form.append("prompt", prompt);
  form.append("mode", state.mode);
  if (state.templateId) form.append("template_id", state.templateId);
  if (state.roster) form.append("roster", state.roster, state.roster.name);
  if (state.archive) form.append("archive", state.archive, state.archive.name);
  state.files.forEach((file) => form.append("files", file, file.name));

  $("sendBtn").disabled = true;
  $("resultsCard").classList.add("hidden");
  $("stats").classList.add("hidden");
  $("bar").style.width = "0";
  status.textContent = "正在上传…";

  try {
    const res = await fetch("/api/grade", { method: "POST", body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "上传失败");
    pollJob(data.job);
  } catch (error) {
    $("sendBtn").disabled = false;
    status.textContent = error.message;
  }
}

function stopPolling() {
  if (state.polling) {
    clearInterval(state.polling);
    state.polling = null;
  }
}

function pollJob(jobId) {
  stopPolling();
  const status = $("workStatus");
  state.polling = setInterval(async () => {
    try {
      const job = await api("/api/job/" + encodeURIComponent(jobId));
      const total = job.total || 1;
      $("bar").style.width = Math.round((100 * (job.done || 0)) / total) + "%";
      status.textContent = (job.message || "批改中…") + `（${job.done || 0}/${job.total || 0}）`;
      if (job.status === "done") {
        stopPolling();
        $("sendBtn").disabled = false;
        status.textContent = "批改完成";
        $("bar").style.width = "100%";
        renderResults(job.results || []);
        loadHistory();
      } else if (job.status === "failed") {
        stopPolling();
        $("sendBtn").disabled = false;
        status.textContent = "批改失败：" + (job.error || "未知错误");
      }
    } catch (error) {
      stopPolling();
      $("sendBtn").disabled = false;
      status.textContent = error.message;
    }
  }, 1200);
}

function scoreText(value) {
  if (value === null || value === undefined || value === "") return "—";
  const number = Number(value);
  if (Number.isNaN(number)) return String(value);
  return Number.isInteger(number) ? String(number) : number.toFixed(1);
}

function resultText(item) {
  if (item.error) return "失败：" + item.error;
  const flag = item.status && item.status !== "正常" ? "【" + item.status + "】 " : "";
  return flag + (item.comment || "");
}

function renderResults(items) {
  const box = $("results");
  box.innerHTML = "";
  const scores = items.map((item) => Number(item.score)).filter((n) => !Number.isNaN(n));
  $("resultsCard").classList.remove("hidden");
  $("resultsMeta").textContent = `${items.length} 份`;
  $("stats").classList.remove("hidden");
  $("statCount").textContent = String(items.length);
  if (scores.length) {
    const avg = scores.reduce((a, b) => a + b, 0) / scores.length;
    $("statAvg").textContent = scoreText(avg);
    $("statMax").textContent = scoreText(Math.max(...scores));
    $("statPass").textContent = Math.round((100 * scores.filter((n) => n >= 60).length) / scores.length) + "%";
  } else {
    $("statAvg").textContent = "—";
    $("statMax").textContent = "—";
    $("statPass").textContent = "—";
  }

  items.forEach((item) => {
    const row = document.createElement("div");
    row.className = "res";
    row.innerHTML = `
      <div class="res-top"><span class="name"></span><span class="level"></span><span class="score"></span></div>
      <p></p>`;
    row.querySelector(".name").textContent = item.name || "未命名";
    const level = row.querySelector(".level");
    level.textContent = item.level || "";
    level.style.display = item.level ? "" : "none";
    row.querySelector(".score").textContent = scoreText(item.score);
    row.querySelector("p").textContent = resultText(item);

    const details = item.details || [];
    if (details.length) {
      const wrap = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = `评分明细（${details.length} 项）`;
      wrap.appendChild(summary);
      details.forEach((detail) => {
        const line = document.createElement("div");
        line.className = "detail-row";
        line.innerHTML = "<span></span><span></span>";
        line.children[0].textContent = detail.item || "评分项";
        line.children[1].textContent = [scoreText(detail.score), detail.note || ""]
          .filter(Boolean)
          .join(" · ");
        wrap.appendChild(line);
      });
      row.appendChild(wrap);
    }
    box.appendChild(row);
  });
}

/* ------------------------------------------------------------ 文件管理 */
const fileState = { path: "" };

function humanSize(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return (index === 0 ? value : value.toFixed(1)) + " " + units[index];
}

async function loadFiles(path) {
  const target = path === undefined ? fileState.path : path;
  try {
    const data = await api("/api/files?path=" + encodeURIComponent(target || ""));
    fileState.path = data.path || "";
    renderCrumbs(data.crumbs || []);
    renderFileList(data.items || []);
    $("fileStatus").textContent = data.items && data.items.length ? "" : "这个文件夹还是空的";
  } catch (error) {
    $("fileStatus").textContent = error.message;
  }
}

function renderCrumbs(crumbs) {
  const box = $("fileCrumbs");
  box.innerHTML = "";
  crumbs.forEach((crumb, index) => {
    if (index) {
      const sep = document.createElement("span");
      sep.className = "crumb-sep";
      sep.textContent = "/";
      box.appendChild(sep);
    }
    const button = document.createElement("button");
    button.className = "crumb" + (index === crumbs.length - 1 ? " here" : "");
    button.textContent = crumb.name;
    button.onclick = () => loadFiles(crumb.path || "");
    box.appendChild(button);
  });
}

function renderFileList(items) {
  const box = $("fileList");
  box.innerHTML = "";
  items.forEach((item) => {
    const row = document.createElement("div");
    row.className = "frow";
    row.innerHTML = `
      <span class="fico"></span>
      <div class="fmain"><b></b><span></span></div>
      <button class="fdel">删除</button>`;
    row.querySelector(".fico").classList.toggle("dir", !!item.dir);
    row.querySelector("b").textContent = item.name;
    row.querySelector(".fmain span").textContent = item.dir
      ? "文件夹 · " + item.mtime
      : humanSize(item.size) + " · " + item.mtime;
    row.querySelector(".fmain").onclick = () => {
      if (item.dir) loadFiles(item.path);
    };
    row.querySelector(".fmain").classList.toggle("clickable", !!item.dir);
    row.querySelector(".fdel").onclick = () => deleteEntry(item);
    box.appendChild(row);
  });
}

async function deleteEntry(item) {
  const label = item.dir ? "文件夹" : "文件";
  if (!window.confirm(`确定删除${label}「${item.name}」吗？${item.dir ? "里面的内容会一并删除。" : ""}`)) {
    return;
  }
  try {
    await api("/api/files/delete", { method: "POST", body: JSON.stringify({ path: item.path }) });
    $("fileStatus").textContent = "已删除 " + item.name;
    loadFiles();
  } catch (error) {
    $("fileStatus").textContent = error.message;
  }
}

function openMkdir() {
  const name = window.prompt("新建文件夹名称");
  if (!name || !name.trim()) return;
  api("/api/files/mkdir", {
    method: "POST",
    body: JSON.stringify({ path: fileState.path, name: name.trim() }),
  })
    .then(() => {
      $("fileStatus").textContent = "已创建文件夹";
      loadFiles();
    })
    .catch((error) => {
      $("fileStatus").textContent = error.message;
    });
}

function pickUploads() {
  $("uploadPicker").value = "";
  $("uploadPicker").click();
}

async function onUploadsPicked() {
  const list = Array.from($("uploadPicker").files || []);
  if (!list.length) return;
  const form = new FormData();
  form.append("path", fileState.path);
  list.forEach((file) => form.append("files", file, file.name));
  $("fileStatus").textContent = "正在上传…";
  try {
    const res = await fetch("/api/files/upload", { method: "POST", body: form });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "上传失败");
    $("fileStatus").textContent = `已上传 ${data.count || list.length} 个文件`;
    loadFiles();
  } catch (error) {
    $("fileStatus").textContent = error.message;
  }
}

/* ------------------------------------------------------------ 历史 */
async function loadHistory() {
  const box = $("history");
  try {
    const data = await api("/api/history");
    box.innerHTML = "";
    if (!data.items.length) {
      box.innerHTML = '<p class="muted">还没有记录。</p>';
      return;
    }
    data.items.forEach((entry) => {
      const card = document.createElement("details");
      card.className = "hist";
      const summary = document.createElement("summary");
      summary.textContent = `${entry.time}　·　${MODE_LABEL[entry.mode] || "工程批改"}　·　${entry.count} 份　·　平均 ${scoreText(entry.average)}`;
      card.appendChild(summary);

      const body = document.createElement("div");
      body.className = "hist-body";
      const prompt = document.createElement("p");
      prompt.className = "muted";
      prompt.textContent = entry.prompt || "";
      body.appendChild(prompt);

      (entry.results || []).forEach((item) => {
        const row = document.createElement("div");
        row.className = "res";
        row.style.marginTop = "8px";
        row.innerHTML = `
          <div class="res-top"><span class="name"></span><span class="level"></span><span class="score"></span></div>
          <p></p>`;
        row.querySelector(".name").textContent = item.name || "未命名";
        const level = row.querySelector(".level");
        level.textContent = item.level || "";
        level.style.display = item.level ? "" : "none";
        row.querySelector(".score").textContent = scoreText(item.score);
        row.querySelector("p").textContent = resultText(item);
        body.appendChild(row);
      });
      card.appendChild(body);
      box.appendChild(card);
    });
  } catch (error) {
    box.innerHTML = '<p class="muted"></p>';
    box.querySelector("p").textContent = error.message;
  }
}

/* ------------------------------------------------------------ 主题 */
function setTheme(mode) {
  document.body.classList.toggle("dark", mode === "dark");
  localStorage.setItem("gradelab_theme", mode);
}

function restoreTheme() {
  const saved = localStorage.getItem("gradelab_theme") || "light";
  document.body.classList.toggle("dark", saved === "dark");
  const radio = document.querySelector(`input[name=theme][value="${saved}"]`);
  if (radio) radio.checked = true;
}

restoreTheme();
narrowQuery.addEventListener("change", () => applyMode(state.mode));
boot();
setInterval(() => {
  if (state.user) {
    api("/api/me")
      .then((me) => {
        state.hostApiReady = !!me.host_api_ready;
        state.shareKey = !!me.share_key;
        updateApiStatus();
      })
      .catch(() => {});
  }
}, 30000);
