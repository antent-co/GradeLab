(function () {
  "use strict";

  var ALLOWED = [".zip", ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".txt", ".md", ".png", ".jpg", ".jpeg"];
  var MAX_FILES = 10;
  var MAX_FILE = 80 * 1024 * 1024;
  var MAX_TOTAL = 200 * 1024 * 1024;
  var STEP_ORDER = ["token", "account", "files", "done"];

  var steps = document.getElementById("steps");
  var tokenBox = document.getElementById("tokenBox");
  var tokenInput = document.getElementById("tokenInput");
  var tokenBtn = document.getElementById("tokenBtn");
  var identityView = document.getElementById("identityView");
  var tabLogin = document.getElementById("tabLogin");
  var tabRegister = document.getElementById("tabRegister");
  var loginForm = document.getElementById("loginForm");
  var registerForm = document.getElementById("registerForm");
  var loginError = document.getElementById("loginError");
  var registerError = document.getElementById("registerError");
  var registerSidError = document.getElementById("registerSidError");
  var registerToLogin = document.getElementById("registerToLogin");
  var loginBtn = document.getElementById("loginBtn");
  var registerBtn = document.getElementById("registerBtn");
  var submitView = document.getElementById("submitView");
  var submitForm = document.getElementById("submitForm");
  var who = document.getElementById("who");
  var switchBtn = document.getElementById("switchBtn");
  var pickBtn = document.getElementById("pickBtn");
  var fileInput = document.getElementById("files");
  var fileList = document.getElementById("fileList");
  var fileEmpty = document.getElementById("fileEmpty");
  var fileSummary = document.getElementById("fileSummary");
  var submitBtn = document.getElementById("submitBtn");
  var formStatus = document.getElementById("formStatus");
  var formError = document.getElementById("formError");
  var pageError = document.getElementById("pageError");
  var progressBox = document.getElementById("upProgress");
  var progressBar = document.getElementById("upBar");
  var success = document.getElementById("success");
  var okName = document.getElementById("okName");
  var okSid = document.getElementById("okSid");
  var okClass = document.getElementById("okClass");
  var okCount = document.getElementById("okCount");
  var okTime = document.getElementById("okTime");
  var okReplaced = document.getElementById("okReplaced");
  var againBtn = document.getElementById("againBtn");
  var resumeBox = document.getElementById("resumeBox");
  var resumeMeta = document.getElementById("resumeMeta");
  var resumeBtn = document.getElementById("resumeBtn");
  var resumeDropBtn = document.getElementById("resumeDropBtn");
  var pausedBox = document.getElementById("pausedBox");
  var resumeUploadBtn = document.getElementById("resumeUploadBtn");
  var tabSubmit = document.getElementById("tabSubmit");
  var tabSubmissions = document.getElementById("tabSubmissions");
  var tabGrades = document.getElementById("tabGrades");
  var mySubmissionsPanel = document.getElementById("mySubmissionsPanel");
  var submissionsError = document.getElementById("submissionsError");
  var submissionsEmpty = document.getElementById("submissionsEmpty");
  var submissionsList = document.getElementById("submissionsList");
  var gradeEmptyTitle = document.getElementById("gradeEmptyTitle");
  var gradeEmptyText = document.getElementById("gradeEmptyText");
  var gradePanel = document.getElementById("gradePanel");
  var gradeEmpty = document.getElementById("gradeEmpty");
  var gradeError = document.getElementById("gradeError");
  var gradeContent = document.getElementById("gradeContent");
  var gradeTitle = document.getElementById("gradeTitle");
  var gradeTime = document.getElementById("gradeTime");
  var gradeValue = document.getElementById("gradeValue");
  var gradeLevel = document.getElementById("gradeLevel");
  var gradeComment = document.getElementById("gradeComment");
  var gradeDetails = document.getElementById("gradeDetails");
  var gradeNoReport = document.getElementById("gradeNoReport");
  var gradeReportBtn = document.getElementById("gradeReportBtn");
  var gradeReportImg = document.getElementById("gradeReportImg");
  var gradeReportActions = document.getElementById("gradeReportActions");
  var gradeDownload = document.getElementById("gradeDownload");
  var gradeCloseReport = document.getElementById("gradeCloseReport");

  var params = new URLSearchParams(window.location.search);
  var token = (params.get("t") || "").trim();
  var identity = null;
  var submitting = false;
  var requestId = "";
  var selectedFiles = [];
  var lastPercent = -1;

  var STORAGE_KEY = "gradelab_upload_v1";
  var PORTAL_TAB_KEY = "gradelab_portal_tab_v1";
  var CONCURRENCY = 2;
  var CHUNK_RETRY_DELAYS = [500, 1000, 2000];
  var upload = {
    session: 0,
    active: false,
    paused: false,
    uploading: false,
    finishing: false,
    uploadId: "",
    chunkSize: 0,
    queue: [],
    inFlight: 0,
    received: {},
    receivedBytes: 0,
    totalBytes: 0,
    fileStates: [],
    resumeRecord: null,
    resumeWanted: false,
    resynced: false,
    idRetried: false,
    lastPersist: 0
  };

  function tokenValue() {
    return token || (tokenInput ? tokenInput.value.trim() : "");
  }

  function show(el, visible) {
    if (!el) return;
    if (visible) el.classList.remove("hidden");
    else el.classList.add("hidden");
  }

  function setError(el, text) {
    if (!el) return;
    if (!text) {
      el.textContent = "";
      el.classList.add("hidden");
      return;
    }
    el.textContent = text;
    el.classList.remove("hidden");
  }

  function setStep(key) {
    if (!steps) return;
    var index = STEP_ORDER.indexOf(key);
    var chips = steps.querySelectorAll(".step");
    for (var i = 0; i < chips.length; i += 1) {
      var chip = chips[i];
      chip.classList.toggle("on", i === index);
      chip.classList.toggle("done", index >= 0 && i < index);
      if (i === index) chip.setAttribute("aria-current", "step");
      else chip.removeAttribute("aria-current");
    }
  }

  function fieldError(name, text) {
    var el = document.querySelector('.err[data-for="' + name + '"]');
    if (el) el.textContent = text || "";
    if (name === "files" && pickBtn) {
      pickBtn.classList.toggle("invalid", !!text);
    }
  }

  function fmtSize(bytes) {
    if (bytes >= 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + "MB";
    if (bytes >= 1024) return Math.round(bytes / 1024) + "KB";
    return bytes + "B";
  }

  function pad2(value) {
    return value < 10 ? "0" + value : String(value);
  }

  function fmtTime(date) {
    return (
      date.getFullYear() + "-" + pad2(date.getMonth() + 1) + "-" + pad2(date.getDate()) +
      " " + pad2(date.getHours()) + ":" + pad2(date.getMinutes())
    );
  }

  /* ------------------------------------------------------------ 本地续传记录 */
  function storageGet() {
    try {
      var raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      var data = JSON.parse(raw);
      return data && typeof data === "object" ? data : null;
    } catch (error) {
      return null;
    }
  }

  function storageSet(value) {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(value));
      return true;
    } catch (error) {
      return false;
    }
  }

  function storageClear() {
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch (error) {
      /* 隐私模式下忽略 */
    }
    try {
      if (window.sessionStorage) window.sessionStorage.removeItem(PORTAL_TAB_KEY);
    } catch (error) {
      /* 隐私模式下忽略 */
    }
  }

  function signatureOf(list) {
    return list
      .map(function (file) {
        return file.name + ":" + file.size + ":" + (file.lastModified || 0);
      })
      .join("|");
  }

  function matchesResumeRecord(list, record) {
    if (!record || !list || !list.length) return false;
    if (record.signature && record.signature === signatureOf(list)) return true;
    if (!Array.isArray(record.files) || record.files.length !== list.length) return false;
    for (var i = 0; i < list.length; i += 1) {
      var file = list[i];
      var saved = record.files[i];
      if (!saved || file.name !== saved.name || Number(file.size) !== Number(saved.size)) {
        return false;
      }
      if (saved.lastModified && file.lastModified && saved.lastModified !== file.lastModified) {
        return false;
      }
    }
    return true;
  }

  /* ------------------------------------------------------------ 请求与错误 */
  function delay(ms) {
    return new Promise(function (resolve) {
      setTimeout(resolve, ms);
    });
  }

  function postJson(url, body) {
    return fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    }).then(function (response) {
      return response
        .json()
        .catch(function () { return {}; })
        .then(function (payload) {
          return { status: response.status, ok: response.ok, payload: payload || {} };
        });
    });
  }

  function makeUploadError(payload, status) {
    var error = new Error((payload && payload.message) || "上传失败，请稍后重试。");
    error.code = (payload && payload.error) || (status ? "http_" + status : "network");
    error.status = status || 0;
    return error;
  }

  function isRetryable(error) {
    if (!error || !error.status) return true;      // 网络层失败
    if (error.status === 429) return true;
    return error.status >= 500;
  }

  /* ------------------------------------------------------------ 分片与进度 */
  function chunkLength(file, index) {
    var start = index * upload.chunkSize;
    return Math.max(0, Math.min(upload.chunkSize, file.size - start));
  }

  function chunkCountOf(file) {
    return Math.max(1, Math.ceil(file.size / upload.chunkSize));
  }

  function allChunksReceived(fileIndex) {
    var file = selectedFiles[fileIndex];
    if (!file) return false;
    var count = chunkCountOf(file);
    for (var i = 0; i < count; i += 1) {
      if (!upload.received[fileIndex] || !upload.received[fileIndex][i]) return false;
    }
    return true;
  }

  function setFileState(index, state) {
    if (upload.fileStates[index] === undefined) return;
    if (upload.fileStates[index] === "done" || upload.fileStates[index] === state) return;
    upload.fileStates[index] = state;
    renderFiles();
  }

  function uploadPercent() {
    if (!upload.totalBytes) return 0;
    var percent = Math.round((100 * upload.receivedBytes) / upload.totalBytes);
    return Math.max(0, Math.min(100, percent));
  }

  function setUploadBusy(percent) {
    submitting = true;
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = '<span class="spinner"></span>上传中 ' + percent + "%";
    }
    if (pickBtn) pickBtn.disabled = true;
    if (submitForm) submitForm.classList.add("busy");
    show(progressBox, true);
    setProgress(percent);
  }

  function setUploadIdle() {
    submitting = false;
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.textContent = "提交";
    }
    if (pickBtn) pickBtn.disabled = false;
    if (submitForm) submitForm.classList.remove("busy");
    show(progressBox, false);
    setProgress(0);
    if (formStatus) formStatus.textContent = "提交后请等待页面提示，不要重复点击。";
  }

  function updateProgress() {
    var percent = uploadPercent();
    if (upload.uploading && !upload.paused) {
      setUploadBusy(percent);
      if (formStatus) {
        formStatus.textContent = "正在分片上传（" + percent + "%），请不要关闭页面。";
      }
    } else {
      setProgress(percent);
    }
  }

  function applyReceived(map) {
    upload.received = {};
    upload.receivedBytes = 0;
    upload.totalBytes = 0;
    selectedFiles.forEach(function (file) { upload.totalBytes += file.size; });
    upload.fileStates = selectedFiles.map(function () { return "waiting"; });
    selectedFiles.forEach(function (file, fileIndex) {
      var set = {};
      var list = map[String(fileIndex)] || map[fileIndex] || [];
      for (var i = 0; i < list.length; i += 1) {
        var index = Number(list[i]);
        if (!(index >= 0)) continue;
        var length = chunkLength(file, index);
        if (length > 0 && !set[index]) {
          set[index] = true;
          upload.receivedBytes += length;
        }
      }
      upload.received[fileIndex] = set;
      if (allChunksReceived(fileIndex)) upload.fileStates[fileIndex] = "done";
    });
    if (upload.receivedBytes > upload.totalBytes) upload.receivedBytes = upload.totalBytes;
    updateProgress();
  }

  function buildQueue() {
    upload.queue = [];
    selectedFiles.forEach(function (file, fileIndex) {
      var count = chunkCountOf(file);
      for (var i = 0; i < count; i += 1) {
        if (!upload.received[fileIndex][i]) {
          upload.queue.push({ file: fileIndex, index: i });
        }
      }
    });
    if (!upload.queue.length) {
      finishChunks();
      return;
    }
    pump();
  }

  function pump() {
    if (!upload.active || upload.paused || !upload.uploading) return;
    if (!upload.queue.length) {
      if (upload.inFlight === 0) finishChunks();
      return;
    }
    while (upload.inFlight < CONCURRENCY && upload.queue.length) {
      var task = upload.queue.shift();
      upload.inFlight += 1;
      sendChunk(task, upload.session).then(
        function () {
          upload.inFlight = Math.max(0, upload.inFlight - 1);
          pump();
        },
        function (error) {
          upload.inFlight = Math.max(0, upload.inFlight - 1);
          handleChunkFailure(error);
        }
      );
    }
  }

  function sendChunk(task, session) {
    var file = selectedFiles[task.file];
    var start = task.index * upload.chunkSize;
    var end = Math.min(start + upload.chunkSize, file.size);
    var blob = file.slice(start, end);
    var url =
      "/api/upload/chunk?upload_id=" + encodeURIComponent(upload.uploadId) +
      "&file=" + task.file + "&index=" + task.index;
    var attempt = 0;

    setFileState(task.file, "uploading");

    function send() {
      return fetch(url, {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream" },
        body: blob
      }).then(function (response) {
        return response
          .json()
          .catch(function () { return {}; })
          .then(function (payload) {
            if (response.ok && payload && payload.ok) return payload;
            throw makeUploadError(payload, response.status);
          });
      });
    }

    function attemptSend() {
      return send().catch(function (error) {
        if (session !== upload.session) throw error;
        if (!isRetryable(error)) {
          error.fatal = true;
          throw error;
        }
        if (attempt >= CHUNK_RETRY_DELAYS.length) throw error;
        var wait = CHUNK_RETRY_DELAYS[attempt];
        attempt += 1;
        if (formStatus) formStatus.textContent = "分片上传失败，第 " + attempt + " 次重试…";
        return delay(wait).then(attemptSend);
      });
    }

    return attemptSend().then(function () {
      if (session !== upload.session) return;
      var length = end - start;
      if (!upload.received[task.file][task.index]) {
        upload.received[task.file][task.index] = true;
        upload.receivedBytes += length;
      }
      if (allChunksReceived(task.file)) setFileState(task.file, "done");
      updateProgress();
      persistProgress();
    });
  }

  function handleChunkFailure(error) {
    if (!upload.active || upload.paused) return;
    if (error && error.code === "identity_required") {
      upload.active = false;
      upload.uploading = false;
      identity = null;
      setUploadIdle();
      showIdentity();
      setError(pageError, "登录已失效，请重新登录。");
      return;
    }
    if (error && error.code === "bad_token") {
      upload.active = false;
      upload.uploading = false;
      setUploadIdle();
      showToken();
      setError(pageError, "访问口令不正确，请向老师重新获取链接。");
      return;
    }
    pauseUpload((error && error.message) || "网络或服务异常。");
  }

  function pauseUpload(reason) {
    if (!upload.active) return;
    upload.paused = true;
    upload.uploading = false;
    upload.queue = [];
    upload.inFlight = 0;
    submitting = true;
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = "已暂停";
    }
    if (pickBtn) pickBtn.disabled = true;
    if (submitForm) submitForm.classList.add("busy");
    show(progressBox, true);
    setProgress(uploadPercent());
    show(pausedBox, true);
    if (formStatus) formStatus.textContent = "已暂停：已传进度已保留。";
    setError(
      formError,
      "上传已暂停：" + reason + " 已保留进度，点「继续上传」接着传。"
    );
    persistProgress(true);
  }

  function completeUpload() {
    return postJson("/api/upload/complete", { upload_id: upload.uploadId }).then(
      function (res) {
        if (!res.ok || !res.payload || !res.payload.ok) {
          throw makeUploadError(res.payload, res.status);
        }
        return res.payload;
      }
    );
  }

  function finishChunks() {
    if (upload.finishing) return;
    var session = upload.session;
    upload.finishing = true;
    upload.uploading = false;
    submitting = true;
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.innerHTML = '<span class="spinner"></span>正在保存…';
    }
    if (formStatus) formStatus.textContent = "分片已传完，正在保存…";
    setProgress(100);
    completeUpload()
      .then(function (payload) {
        if (session !== upload.session) return;
        upload.finishing = false;
        onUploadSuccess(payload);
      })
      .catch(function (error) {
        if (session !== upload.session) return;
        upload.finishing = false;
        upload.uploading = false;
        if (error && error.code === "incomplete" && !upload.resynced && upload.active) {
          upload.resynced = true;
          upload.uploadId = "";
          submitting = false;
          beginUpload();
          return;
        }
        if (!upload.active) return;
        pauseUpload((error && error.message) || "保存失败，请稍后重试。");
      });
  }

  function onUploadSuccess(payload) {
    upload.active = false;
    upload.paused = false;
    upload.uploading = false;
    upload.finishing = false;
    upload.uploadId = "";
    upload.queue = [];
    upload.inFlight = 0;
    upload.resumeRecord = null;
    upload.resumeWanted = false;
    clearStoredUpload();
    requestId = "";
    hideResumePrompt();
    show(pausedBox, false);
    setUploadIdle();
    showSuccess(payload.file_count || selectedFiles.length || 0, !!payload.replaced);
  }

  function initUpload() {
    var query = tokenValue() ? "?t=" + encodeURIComponent(tokenValue()) : "";
    var body = {
      request_id: requestId,
      files: selectedFiles.map(function (file) {
        return { name: file.name, size: file.size };
      })
    };
    return postJson("/api/upload/init" + query, body).then(function (res) {
      if (res.status === 404 || res.status === 405) return { fallback: true };
      if (!res.ok || !res.payload || !res.payload.ok) {
        throw makeUploadError(res.payload, res.status);
      }
      return res.payload;
    });
  }

  function beginUpload() {
    if (submitting && !upload.paused) return;
    if (!identity) {
      showIdentity();
      return;
    }
    if (!validateFiles()) {
      if (pickBtn) pickBtn.scrollIntoView({ block: "center", behavior: "smooth" });
      return;
    }
    if (upload.resumeRecord && matchesResumeRecord(selectedFiles, upload.resumeRecord)) {
      requestId = upload.resumeRecord.request_id;
    }
    if (!requestId) requestId = newRequestId();

    upload.session += 1;
    var session = upload.session;
    upload.active = true;
    upload.paused = false;
    upload.uploading = true;
    upload.finishing = false;
    upload.uploadId = "";
    upload.queue = [];
    upload.inFlight = 0;
    hideResumePrompt();
    show(pausedBox, false);
    setError(formError, "");
    upload.fileStates = selectedFiles.map(function () { return "waiting"; });
    renderFiles();
    setUploadBusy(0);
    if (formStatus) formStatus.textContent = "正在分片上传（0%），请不要关闭页面。";

    initUpload()
      .then(function (info) {
        if (session !== upload.session) return;
        if (info && info.fallback) {
          upload.active = false;
          upload.uploading = false;
          setUploadIdle();
          submitLegacy();
          return;
        }
        upload.uploadId = info.upload_id;
        upload.chunkSize = Number(info.chunk_size) || 4 * 1024 * 1024;
        applyReceived(info.received || {});
        persistProgress(true);
        buildQueue();
      })
      .catch(function (error) {
        if (session !== upload.session) return;
        upload.uploading = false;
        if (error && error.code === "request_mismatch" && !upload.idRetried) {
          upload.idRetried = true;
          requestId = newRequestId();
          clearStoredUpload();
          return beginUpload();
        }
        if (error && error.code === "identity_required") {
          upload.active = false;
          identity = null;
          setUploadIdle();
          showIdentity();
          setError(pageError, "登录已失效，请重新登录。");
          return;
        }
        if (error && error.code === "bad_token") {
          upload.active = false;
          setUploadIdle();
          showToken();
          setError(pageError, "访问口令不正确，请向老师重新获取链接。");
          return;
        }
        pauseUpload((error && error.message) || "无法开始分片上传。");
      });
  }

  function persistProgress(force) {
    if (!upload.uploadId || !requestId || !identity) return;
    var now = Date.now();
    if (!force && now - upload.lastPersist < 400) return;
    upload.lastPersist = now;
    storageSet({
      request_id: requestId,
      upload_id: upload.uploadId,
      student_id: identity.student_id || "",
      signature: signatureOf(selectedFiles),
      files: selectedFiles.map(function (file) {
        return {
          name: file.name,
          size: file.size,
          lastModified: file.lastModified || 0
        };
      }),
      total_bytes: upload.totalBytes,
      received_bytes: upload.receivedBytes,
      updated_at: now
    });
  }

  function hideResumePrompt() {
    show(resumeBox, false);
  }

  function clearStoredUpload() {
    upload.resumeRecord = null;
    storageClear();
  }

  function checkResume() {
    var record = storageGet();
    hideResumePrompt();
    if (!record || !record.request_id || !Array.isArray(record.files) || !record.files.length) {
      upload.resumeRecord = null;
      return;
    }
    var savedSid = String(record.student_id || "").toUpperCase();
    var currentSid = identity ? String(identity.student_id || "").toUpperCase() : "";
    if (savedSid && currentSid && savedSid !== currentSid) {
      upload.resumeRecord = null;
      return;
    }
    upload.resumeRecord = record;
    var percent = record.total_bytes
      ? Math.max(0, Math.min(99, Math.round((100 * Number(record.received_bytes || 0)) / Number(record.total_bytes))))
      : 0;
    var when = record.updated_at ? fmtTime(new Date(record.updated_at)) : "";
    if (resumeMeta) {
      resumeMeta.textContent =
        record.files.length + " 个文件 · 已传 " + percent + "%" + (when ? " · " + when : "");
    }
    show(resumeBox, true);
  }

  function abandonResume() {
    var record = upload.resumeRecord;
    upload.resumeRecord = null;
    upload.resumeWanted = false;
    hideResumePrompt();
    storageClear();
    setError(formError, "");
    if (formStatus) formStatus.textContent = "已放弃上次未完成的提交。";
    if (record && record.upload_id) {
      postJson("/api/upload/abort", { upload_id: record.upload_id }).catch(function () {});
    }
  }

  function suffixOf(name) {
    var lower = String(name || "").toLowerCase();
    var dot = lower.lastIndexOf(".");
    return dot >= 0 ? lower.slice(dot) : "";
  }

  function fileKind(name) {
    var suffix = suffixOf(name);
    if (suffix === ".zip") return { key: "zip", label: "ZIP" };
    if (suffix === ".pdf") return { key: "pdf", label: "PDF" };
    if (suffix === ".png" || suffix === ".jpg" || suffix === ".jpeg") {
      return { key: "img", label: "图片" };
    }
    if (suffix === ".xls" || suffix === ".xlsx") return { key: "sheet", label: "表格" };
    return { key: "doc", label: "文档" };
  }

  function newRequestId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID().replace(/-/g, "");
    }
    var text = "";
    var chars = "0123456789abcdef";
    for (var i = 0; i < 32; i += 1) {
      text += chars.charAt(Math.floor(Math.random() * chars.length));
    }
    return text;
  }

  function setAuthTab(tab) {
    var login = tab !== "register";
    if (tabLogin) tabLogin.className = "auth-tab" + (login ? " on" : "");
    if (tabRegister) tabRegister.className = "auth-tab" + (login ? "" : " on");
    show(loginForm, login);
    show(registerForm, !login);
    show(registerToLogin, false);
    if (registerToLogin) registerToLogin.classList.remove("primary-action");
    if (registerBtn) registerBtn.classList.remove("ghost");
    setError(loginError, "");
    setError(registerError, "");
    setError(registerSidError, "");
  }

  function showToken() {
    setStep("token");
    show(tokenBox, true);
    show(identityView, false);
    show(submitView, false);
    show(success, false);
    if (tokenInput) tokenInput.focus();
  }

  function clearGradeDom() {
    // 只在服务端确认未下发/撤回/退出时清空，避免视觉隐藏但 DOM 中仍残留分数。
    if (gradeTitle) gradeTitle.textContent = "";
    if (gradeTime) gradeTime.textContent = "";
    if (gradeValue) gradeValue.textContent = "";
    if (gradeLevel) gradeLevel.textContent = "";
    if (gradeComment) gradeComment.textContent = "";
    if (gradeDetails) gradeDetails.innerHTML = "";
    if (gradeEmptyTitle) gradeEmptyTitle.textContent = "";
    if (gradeEmptyText) gradeEmptyText.textContent = "";
    if (gradeReportImg) {
      gradeReportImg.classList.remove("is-full");
      gradeReportImg.removeAttribute("src");
      show(gradeReportImg, false);
    }
    if (gradeDownload) {
      gradeDownload.removeAttribute("href");
      show(gradeDownload, false);
    }
    if (gradeReportBtn) {
      gradeReportBtn.textContent = "查看成绩报告单";
      gradeReportBtn.disabled = true;
      show(gradeReportBtn, false);
    }
    show(gradeReportActions, false);
    show(gradeNoReport, false);
    show(gradeContent, false);
  }

  function clearPortalTab() {
    try {
      if (window.sessionStorage) window.sessionStorage.removeItem(PORTAL_TAB_KEY);
    } catch (error) {
      /* 隐私模式下忽略 */
    }
  }

  function showIdentity() {
    // 所有进入身份入口的路径都从这里走：先清空上一位学生的提交态。
    resetSubmitState();
    clearGradeDom();
    clearPortalTab();
    setStep("account");
    setError(loginError, "");
    setError(registerError, "");
    setAuthTab("login");
    show(tokenBox, false);
    show(identityView, true);
    show(submitView, false);
    show(success, false);
  }

  function readPortalTab() {
    try {
      var value = window.sessionStorage ? window.sessionStorage.getItem(PORTAL_TAB_KEY) : "";
      return value === "submissions" || value === "grades" ? value : "submit";
    } catch (error) {
      return "submit";
    }
  }

  function writePortalTab(tab) {
    try {
      if (window.sessionStorage) window.sessionStorage.setItem(PORTAL_TAB_KEY, tab);
    } catch (error) {
      // 隐私模式下只是不持久化，不影响当前页切换
    }
  }

  function setGradeTab(tab) {
    var submitted = tab === "submit";
    var submissions = tab === "submissions";
    if (tabSubmit) tabSubmit.className = "auth-tab" + (submitted ? " on" : "");
    if (tabSubmissions) tabSubmissions.className = "auth-tab" + (submissions ? " on" : "");
    if (tabGrades) tabGrades.className = "auth-tab" + (!submitted && !submissions ? " on" : "");
  }

  function showSubmitTab(reset, remember) {
    if (!identity) {
      showIdentity();
      return;
    }
    if (reset) resetSubmitState();
    setGradeTab("submit");
    if (remember !== false) writePortalTab("submit");
    setStep("files");
    show(tokenBox, false);
    show(identityView, false);
    show(submitView, true);
    show(submitForm, true);
    show(mySubmissionsPanel, false);
    show(gradePanel, false);
    show(success, false);
    if (reset) checkResume();
    window.scrollTo(0, 0);
  }

  function showSubmit() {
    if (!identity) {
      showIdentity();
      return;
    }
    var savedTab = readPortalTab();
    resetSubmitState();
    var label = identity.name + "（" + identity.student_id + "）";
    if (who) who.textContent = label;
    setError(pageError, "");
    showSubmitTab(false, false);
    checkResume();
    if (savedTab === "grades") showGrade();
    else if (savedTab === "submissions") showMySubmissions();
  }

  function renderGrade(payload) {
    if (gradeTitle) gradeTitle.textContent = payload.title || "本次批改";
    if (gradeTime) gradeTime.textContent = payload.published_at || "";
    if (gradeValue) gradeValue.textContent = payload.score === null || payload.score === undefined ? "—" : String(payload.score);
    if (gradeLevel) gradeLevel.textContent = payload.level || "";
    if (gradeComment) gradeComment.textContent = payload.comment || "老师没有填写评语。";
    if (gradeDetails) {
      gradeDetails.innerHTML = "";
      var details = Array.isArray(payload.details) ? payload.details : [];
      if (!details.length) {
        var emptyLine = document.createElement("li");
        emptyLine.textContent = "老师没有填写分项得分。";
        gradeDetails.appendChild(emptyLine);
      } else {
        details.forEach(function (item) {
          if (!item || typeof item !== "object") return;
          var li = document.createElement("li");
          var name = document.createElement("span");
          name.textContent = item.item || "评分项";
          var score = document.createElement("b");
          score.textContent = item.score === null || item.score === undefined ? "—" : String(item.score);
          li.appendChild(name);
          li.appendChild(score);
          if (item.note) {
            var note = document.createElement("em");
            note.textContent = item.note;
            li.appendChild(note);
          }
          gradeDetails.appendChild(li);
        });
      }
    }
    var reportUrl = payload.report_url || "";
    var reportDisplayUrl = reportUrl
      ? reportUrl + (reportUrl.indexOf("?") >= 0 ? "&" : "?") + "_grade=" + Date.now()
      : "";
    show(gradeNoReport, !reportUrl);
    show(gradeReportBtn, !!reportUrl);
    show(gradeReportImg, false);
    show(gradeReportActions, false);
    if (gradeReportImg) {
      gradeReportImg.classList.remove("is-full");
      gradeReportImg.removeAttribute("src");
    }
    if (gradeReportBtn) {
      gradeReportBtn.textContent = "查看成绩报告单";
      gradeReportBtn.disabled = !reportUrl;
    }
    if (gradeDownload) {
      gradeDownload.href = reportDisplayUrl || "#";
      show(gradeDownload, !!reportUrl);
    }
    show(gradeContent, true);
  }

  function loadGrade() {
    setError(gradeError, "");
    clearGradeDom();
    show(gradeEmpty, false);
    fetch("/api/my/grade", {
      cache: "no-store",
      credentials: "same-origin",
      headers: { "Cache-Control": "no-cache" }
    })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        if (!payload || !payload.ok) {
          if (payload && payload.error === "identity_required") {
            identity = null;
            showIdentity();
          } else {
            setError(gradeError, (payload && payload.message) || "成绩暂时加载失败，请稍后重试。");
          }
          return;
        }
        if (!payload.published) {
          clearGradeDom();
          if (payload.state === "retracted") {
            if (gradeEmptyTitle) gradeEmptyTitle.textContent = "老师暂未公开成绩";
            if (gradeEmptyText) gradeEmptyText.textContent = "本次成绩已撤回，请等待老师重新下发。";
          } else {
            if (gradeEmptyTitle) gradeEmptyTitle.textContent = "老师尚未下发本次成绩";
            if (gradeEmptyText) gradeEmptyText.textContent = "下发后会显示在这里，请稍后再看。";
          }
          show(gradeEmpty, true);
          return;
        }
        renderGrade(payload);
      })
      .catch(function () {
        setError(gradeError, "成绩暂时加载失败，请确认在同一局域网后重试。");
      });
  }

  function renderSubmissions(items) {
    if (!submissionsList) return;
    submissionsList.innerHTML = "";
    var list = Array.isArray(items) ? items : [];
    show(submissionsEmpty, list.length === 0);
    list.forEach(function (item) {
      var li = document.createElement("li");
      li.className = "my-submission";
      var head = document.createElement("div");
      head.className = "my-submission-head";
      var time = document.createElement("b");
      time.textContent = item.created_at || "—";
      var status = document.createElement("span");
      status.className = "my-submission-status status-" + (item.status || "received");
      status.textContent = item.status_label || "已收到";
      head.appendChild(time);
      head.appendChild(status);
      li.appendChild(head);
      var meta = document.createElement("div");
      meta.className = "my-submission-meta";
      meta.textContent =
        (item.file_count || 0) + " 个文件 · " + (item.size_text || "0B");
      li.appendChild(meta);
      if (item.submit_id) {
        var sid = document.createElement("div");
        sid.className = "my-submission-id";
        sid.textContent = "提交 ID：" + item.submit_id;
        li.appendChild(sid);
      }
      submissionsList.appendChild(li);
    });
  }

  function loadSubmissions() {
    setError(submissionsError, "");
    show(submissionsEmpty, false);
    if (submissionsList) submissionsList.innerHTML = "";
    fetch("/api/my/submissions", {
      cache: "no-store",
      credentials: "same-origin",
      headers: { "Cache-Control": "no-cache" }
    })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        if (!payload || !payload.ok) {
          if (payload && payload.error === "identity_required") {
            identity = null;
            showIdentity();
          } else {
            setError(submissionsError, (payload && payload.message) || "提交记录加载失败，请稍后重试。");
          }
          return;
        }
        renderSubmissions(payload.items || []);
      })
      .catch(function () {
        setError(submissionsError, "提交记录加载失败，请确认在同一局域网后重试。");
      });
  }

  function showMySubmissions() {
    if (!identity) {
      showIdentity();
      return;
    }
    setGradeTab("submissions");
    writePortalTab("submissions");
    setStep("done");
    show(tokenBox, false);
    show(identityView, false);
    show(submitView, true);
    show(submitForm, false);
    show(gradePanel, false);
    show(mySubmissionsPanel, true);
    show(success, false);
    loadSubmissions();
    window.scrollTo(0, 0);
  }

  function showGrade() {
    if (!identity) {
      showIdentity();
      return;
    }
    setGradeTab("grades");
    writePortalTab("grades");
    setStep("done");
    show(tokenBox, false);
    show(identityView, false);
    show(submitView, true);
    show(submitForm, false);
    show(mySubmissionsPanel, false);
    show(gradePanel, true);
    show(success, false);
    loadGrade();
    window.scrollTo(0, 0);
  }

  function showSuccess(count, replaced) {
    var name = identity ? identity.name || "" : "";
    var sid = identity ? identity.student_id || "" : "";
    var klass = identity && identity.class ? identity.class : "";
    if (okName) okName.textContent = name || "—";
    if (okSid) okSid.textContent = sid || "—";
    if (okClass) okClass.textContent = klass || "未填写";
    if (okCount) okCount.textContent = String(count);
    if (okTime) okTime.textContent = fmtTime(new Date());
    if (okReplaced) show(okReplaced, !!replaced);
    setStep("done");
    show(submitView, false);
    show(identityView, false);
    show(tokenBox, false);
    show(success, true);
    window.scrollTo(0, 0);
  }

  function files() {
    return fileInput && fileInput.files ? Array.prototype.slice.call(fileInput.files) : [];
  }

  function totalSize() {
    var total = 0;
    for (var i = 0; i < selectedFiles.length; i += 1) total += selectedFiles[i].size;
    return total;
  }

  function renderFiles() {
    var count = selectedFiles.length;
    if (pickBtn) {
      pickBtn.textContent = count
        ? "重新选择文件（已选 " + count + " 个）"
        : "选择文件（可多选）";
    }
    if (fileSummary) {
      if (count) {
        fileSummary.textContent = "已选 " + count + " 个 · 共 " + fmtSize(totalSize());
        fileSummary.classList.remove("hidden");
      } else {
        fileSummary.textContent = "";
        fileSummary.classList.add("hidden");
      }
    }
    if (fileEmpty) show(fileEmpty, count === 0);
    if (!fileList) return;
    fileList.innerHTML = "";
    selectedFiles.forEach(function (file, index) {
      var kind = fileKind(file.name);
      var li = document.createElement("li");
      li.className = "file-card";

      var badge = document.createElement("span");
      badge.className = "badge badge-" + kind.key;
      badge.textContent = kind.label;

      var main = document.createElement("div");
      main.className = "file-main";
      var name = document.createElement("span");
      name.className = "file-name";
      name.textContent = file.name;
      name.title = file.name;
      var size = document.createElement("span");
      size.className = "file-size";
      size.textContent = fmtSize(file.size);
      main.appendChild(name);
      main.appendChild(size);

      var state = document.createElement("span");
      var stateKey = upload.fileStates[index] || "waiting";
      state.className = "file-state " + stateKey;
      state.textContent = stateKey === "done" ? "已完成" : stateKey === "uploading" ? "上传中" : "等待";

      var remove = document.createElement("button");
      remove.type = "button";
      remove.className = "file-remove";
      remove.textContent = "移除";
      remove.setAttribute("aria-label", "移除 " + file.name);
      remove.addEventListener("click", function () {
        removeFile(index);
      });

      li.appendChild(badge);
      li.appendChild(main);
      li.appendChild(state);
      li.appendChild(remove);
      fileList.appendChild(li);
    });
  }

  function removeFile(index) {
    if (submitting || index < 0 || index >= selectedFiles.length) return;
    selectedFiles.splice(index, 1);
    requestId = "";
    if (upload.resumeRecord && !matchesResumeRecord(selectedFiles, upload.resumeRecord)) {
      clearStoredUpload();
      hideResumePrompt();
    }
    renderFiles();
    if (selectedFiles.length) validateFiles();
    else fieldError("files", "");
  }

  function validateFiles() {
    if (selectedFiles.length === 0) {
      fieldError("files", "请至少选择一个文件。");
      return false;
    }
    if (selectedFiles.length > MAX_FILES) {
      fieldError("files", "一次最多选择 " + MAX_FILES + " 个文件。");
      return false;
    }
    var total = 0;
    for (var i = 0; i < selectedFiles.length; i += 1) {
      var file = selectedFiles[i];
      var suffix = suffixOf(file.name);
      if (ALLOWED.indexOf(suffix) < 0) {
        fieldError("files", "不支持「" + file.name + "」的类型。");
        return false;
      }
      if (file.size > MAX_FILE) {
        fieldError("files", "「" + file.name + "」超过 80MB。");
        return false;
      }
      total += file.size;
    }
    if (total > MAX_TOTAL) {
      fieldError("files", "文件总大小超过 200MB，请压缩后再传。");
      return false;
    }
    fieldError("files", "");
    return true;
  }

  function setProgress(percent) {
    var value = Math.max(0, Math.min(100, Number(percent) || 0));
    if (progressBar) progressBar.style.width = value + "%";
  }

  function setBusy(busy, percent) {
    submitting = busy;
    if (submitBtn) {
      submitBtn.disabled = busy;
      if (busy) {
        var label = typeof percent === "number" && percent > 0
          ? "提交中 " + percent + "%"
          : "提交中…";
        submitBtn.innerHTML = '<span class="spinner"></span>' + label;
      } else {
        submitBtn.textContent = "提交";
      }
    }
    if (pickBtn) pickBtn.disabled = busy;
    if (submitForm) submitForm.classList.toggle("busy", busy);
    show(progressBox, busy);
    if (busy) setProgress(typeof percent === "number" ? percent : 0);
    else setProgress(0);
    if (formStatus) {
      formStatus.textContent = busy
        ? "正在上传，请不要关闭页面。"
        : "提交后请等待页面提示，不要重复点击。";
    }
  }

  function handleFileChange() {
    selectedFiles = files();
    requestId = "";
    upload.resynced = false;
    upload.idRetried = false;
    upload.fileStates = selectedFiles.map(function () { return "waiting"; });
    renderFiles();

    var record = upload.resumeRecord;
    if (record) {
      if (matchesResumeRecord(selectedFiles, record)) {
        setError(formError, "");
        if (formStatus) {
          formStatus.textContent = "已匹配上次的文件，点「提交」或「继续上传」只补未传分片。";
        }
        if (upload.resumeWanted) {
          upload.resumeWanted = false;
          requestId = record.request_id;
          hideResumePrompt();
          beginUpload();
          return;
        }
      } else {
        // 换了文件：旧记录不再匹配，按规范清理
        clearStoredUpload();
        upload.resumeWanted = false;
        hideResumePrompt();
      }
    }
    validateFiles();
  }

  function resetSubmitState() {
    // 切换/退出登录/会话失效等进入身份入口的路径统一清提交态，
    // 防止上一位学生的文件跟随新账号落盘。
    if (submitForm) submitForm.reset();
    if (fileInput && fileInput.parentNode) {
      var fresh = fileInput.cloneNode(false);
      fresh.value = "";
      fileInput.parentNode.replaceChild(fresh, fileInput);
      fileInput = fresh;
      fileInput.addEventListener("change", handleFileChange);
    }
    selectedFiles = [];
    requestId = "";
    lastPercent = -1;
    upload.session += 1;
    upload.active = false;
    upload.paused = false;
    upload.uploading = false;
    upload.finishing = false;
    upload.uploadId = "";
    upload.queue = [];
    upload.inFlight = 0;
    upload.received = {};
    upload.receivedBytes = 0;
    upload.totalBytes = 0;
    upload.fileStates = [];
    upload.resynced = false;
    upload.idRetried = false;
    show(pausedBox, false);
    hideResumePrompt();
    if (fileList) fileList.innerHTML = "";
    fieldError("files", "");
    setError(formError, "");
    setUploadIdle();
    if (submitBtn) submitBtn.disabled = false;
    renderFiles();
  }

  function loadMe(value) {
    var url = "/api/me" + (value ? "?t=" + encodeURIComponent(value) : "");
    return fetch(url)
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        if (!payload || payload.ok === false) {
          showToken();
          setError(pageError, "提交端暂时不可用，请稍后重试。");
          return;
        }
        if (!payload.authorized) {
          showToken();
          return;
        }
        identity = payload.identity || null;
        if (identity) showSubmit();
        else showIdentity();
      })
      .catch(function () {
        showToken();
        setError(pageError, "连接不到老师电脑上的提交服务，请确认服务已开启并在同一局域网。");
      });
  }

  function authRequest(path, data, errorBox, button, busyText, onError) {
    setError(errorBox, "");
    button.disabled = true;
    button.textContent = busyText;
    return fetch(path, { method: "POST", body: data })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        button.disabled = false;
        if (!payload || !payload.ok) {
          if (payload && payload.error === "bad_token") {
            showToken();
            setError(pageError, "访问口令不正确，请向老师重新获取链接。");
          } else {
            setError(errorBox, (payload && payload.message) || "操作失败，请稍后重试。");
            if (typeof onError === "function") onError(payload);
          }
          return null;
        }
        return payload;
      })
      .catch(function () {
        setError(errorBox, "网络断开或服务已关闭，请确认在同一局域网后重试。");
        return null;
      })
      .finally(function () {
        button.disabled = false;
        button.textContent = button === loginBtn ? "登录" : "注册并开始提交";
      });
  }

  loginForm.addEventListener("submit", function (event) {
    event.preventDefault();
    var sid = document.getElementById("loginSid").value.trim().toUpperCase();
    var password = document.getElementById("loginPassword").value.trim();
    if (!sid || !password) {
      setError(loginError, "请填写学号和密码。");
      return;
    }
    var data = new FormData();
    data.append("student_id", sid);
    data.append("password", password);
    data.append("token", tokenValue());
    authRequest("/api/login", data, loginError, loginBtn, "登录中…")
      .then(function (payload) {
        if (!payload) return;
        identity = payload.identity || null;
        showSubmit();
      });
  });

  registerForm.addEventListener("submit", function (event) {
    event.preventDefault();
    var name = document.getElementById("regName").value.trim();
    var sid = document.getElementById("regSid").value.trim().toUpperCase();
    var password = document.getElementById("regPassword").value.trim();
    var confirmPassword = document.getElementById("regPassword2").value.trim();
    if (!name) {
      setError(registerError, "请填写姓名。");
      return;
    }
    if (!sid || !/^[A-Za-z0-9]{2,32}$/.test(sid)) {
      setError(registerError, "学号只能包含字母和数字，长度 2~32 位。");
      return;
    }
    if (password.length < 6 || password.length > 64) {
      setError(registerError, "密码长度需为 6~64 位（首尾空白不计）。");
      return;
    }
    if (password !== confirmPassword) {
      setError(registerError, "两次输入的密码不一致。");
      return;
    }
    var data = new FormData();
    data.append("name", name);
    data.append("student_id", sid);
    data.append("class", document.getElementById("regClass").value.trim());
    data.append("major", document.getElementById("regMajor").value.trim());
    data.append("password", password);
    data.append("token", tokenValue());
    setError(registerSidError, "");
    show(registerToLogin, false);
    if (registerToLogin) registerToLogin.classList.remove("primary-action");
    if (registerBtn) registerBtn.classList.remove("ghost");
    authRequest("/api/register", data, registerError, registerBtn, "注册中…", function (payload) {
      if (payload && payload.error === "already_registered") {
        var message = payload.message || "该学号已注册，请直接登录。";
        setError(registerError, "");
        setError(registerSidError, message);
        show(registerToLogin, true);
        if (registerToLogin) registerToLogin.classList.add("primary-action");
        if (registerBtn) registerBtn.classList.add("ghost");
        var loginSid = document.getElementById("loginSid");
        if (loginSid) loginSid.value = sid;
      } else {
        setError(registerSidError, "");
        show(registerToLogin, false);
        if (registerToLogin) registerToLogin.classList.remove("primary-action");
        if (registerBtn) registerBtn.classList.remove("ghost");
      }
    })
      .then(function (payload) {
        if (!payload) return;
        identity = payload.identity || null;
        showSubmit();
      });
  });

  tabLogin.addEventListener("click", function () { setAuthTab("login"); });
  tabRegister.addEventListener("click", function () { setAuthTab("register"); });

  registerToLogin.addEventListener("click", function () {
    var sidInput = document.getElementById("regSid");
    var sid = sidInput ? sidInput.value.trim().toUpperCase() : "";
    setAuthTab("login");
    var loginSid = document.getElementById("loginSid");
    if (loginSid && sid) loginSid.value = sid;
    var loginPassword = document.getElementById("loginPassword");
    if (loginPassword) loginPassword.focus();
  });

  tokenBtn.addEventListener("click", function () {
    token = (tokenInput.value || "").trim();
    setError(pageError, "");
    loadMe(token);
  });

  switchBtn.addEventListener("click", function () {
    storageClear();
    clearPortalTab();
    clearGradeDom();
    upload.resumeRecord = null;
    upload.resumeWanted = false;
    hideResumePrompt();
    fetch("/api/logout", { method: "POST" })
      .then(function () {
        identity = null;
        showIdentity();
      })
      .catch(function () {
        identity = null;
        showIdentity();
      });
  });

  tabSubmit.addEventListener("click", function () {
    showSubmitTab(false);
  });

  if (tabSubmissions) {
    tabSubmissions.addEventListener("click", function () {
      showMySubmissions();
    });
  }

  tabGrades.addEventListener("click", function () {
    showGrade();
  });

  if (gradeReportBtn) {
    gradeReportBtn.addEventListener("click", function () {
      if (!gradeReportImg || !gradeDownload || !gradeDownload.getAttribute("href")) return;
      var url = gradeDownload.getAttribute("href");
      if (!gradeReportImg.getAttribute("src")) {
        gradeReportImg.src = url;
      }
      show(gradeReportImg, true);
      show(gradeReportActions, true);
      gradeReportBtn.textContent = "报告单已展开";
      gradeReportImg.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
  }

  if (gradeReportImg) {
    gradeReportImg.addEventListener("click", function () {
      gradeReportImg.classList.toggle("is-full");
    });
    gradeReportImg.addEventListener("error", function () {
      show(gradeReportImg, false);
      show(gradeReportActions, false);
      show(gradeNoReport, true);
    });
  }

  if (gradeCloseReport) {
    gradeCloseReport.addEventListener("click", function () {
      if (gradeReportImg) {
        gradeReportImg.classList.remove("is-full");
        show(gradeReportImg, false);
      }
      show(gradeReportActions, false);
      if (gradeReportBtn) gradeReportBtn.textContent = "查看成绩报告单";
    });
  }

  pickBtn.addEventListener("click", function () {
    fileInput.click();
  });

  fileInput.addEventListener("change", handleFileChange);

  function submitLegacy() {
    var data = new FormData();
    data.append("token", tokenValue());
    if (!requestId) requestId = newRequestId();
    data.append("request_id", requestId);
    selectedFiles.forEach(function (file) {
      data.append("files", file, file.name);
    });

    setBusy(true, 0);
    lastPercent = -1;
    var xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/submit", true);
    xhr.timeout = 120000;

    if (xhr.upload) {
      xhr.upload.onprogress = function (event) {
        if (!event.lengthComputable || !event.total) return;
        var percent = Math.round((event.loaded / event.total) * 100);
        if (percent === lastPercent) return;
        lastPercent = percent;
        setProgress(percent);
        if (percent < 100) setBusy(true, percent);
      };
    }

    xhr.onload = function () {
      setBusy(false);
      var payload = null;
      try {
        payload = JSON.parse(xhr.responseText || "{}");
      } catch (error) {
        payload = null;
      }
      if (!payload || !payload.ok) {
        if (payload && payload.error === "bad_token") {
          showToken();
          setError(pageError, "访问口令不正确，请向老师重新获取链接。");
        } else if (payload && payload.error === "identity_required") {
          identity = null;
          showIdentity();
          setError(pageError, "登录已失效，请重新登录。");
        } else if (xhr.status === 413) {
          setError(formError, "上传内容超过 200MB，请压缩或分批提交。");
        } else {
          setError(
            formError,
            (payload && payload.message) || "提交失败，请稍后重试。"
          );
        }
        return;
      }
      clearStoredUpload();
      hideResumePrompt();
      show(pausedBox, false);
      showSuccess(payload.file_count || selectedFiles.length || 0, !!payload.replaced);
      requestId = "";
    };

    xhr.onerror = function () {
      setBusy(false);
      setError(formError, "网络断开或服务已关闭，请确认手机和老师电脑在同一局域网后重试。");
    };

    xhr.ontimeout = function () {
      setBusy(false);
      setError(formError, "上传超时，请检查网络后重试；重试不会重复提交。");
    };

    xhr.send(data);
  }

  resumeBtn.addEventListener("click", function () {
    var record = upload.resumeRecord;
    if (!record) {
      hideResumePrompt();
      return;
    }
    if (!selectedFiles.length) {
      upload.resumeWanted = true;
      setError(
        formError,
        "请先选择上次提交的 " + record.files.length + " 个文件（同名同大小），选好后会自动继续上传。"
      );
      if (pickBtn) pickBtn.focus();
      return;
    }
    if (!matchesResumeRecord(selectedFiles, record)) {
      upload.resumeWanted = true;
      setError(
        formError,
        "已选文件与上次不一致：请重新选择上次的 " + record.files.length + " 个文件，或点「放弃」开始新提交。"
      );
      return;
    }
    requestId = record.request_id;
    hideResumePrompt();
    setError(formError, "");
    beginUpload();
  });

  resumeDropBtn.addEventListener("click", abandonResume);

  resumeUploadBtn.addEventListener("click", function () {
    show(pausedBox, false);
    setError(formError, "");
    beginUpload();
  });

  submitForm.addEventListener("submit", function (event) {
    event.preventDefault();
    if (submitting) return;
    setError(formError, "");
    if (!validateFiles()) {
      if (pickBtn) pickBtn.scrollIntoView({ block: "center", behavior: "smooth" });
      return;
    }
    if (!identity) {
      showIdentity();
      return;
    }
    beginUpload();
  });

  againBtn.addEventListener("click", function () {
    upload.resumeRecord = null;
    upload.resumeWanted = false;
    hideResumePrompt();
    show(pausedBox, false);
    resetSubmitState();
    setStep("files");
    setGradeTab("submit");
    writePortalTab("submit");
    show(submitView, true);
    show(submitForm, true);
    show(mySubmissionsPanel, false);
    show(gradePanel, false);
    show(success, false);
    window.scrollTo(0, 0);
  });

  loadMe(token);
})();

