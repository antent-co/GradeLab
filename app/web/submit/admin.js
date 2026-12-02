(function () {
  "use strict";

  var state = {
    items: [],
    summary: {},
    daily: [],
    classes: [],
    unsubmitted: [],
    keyword: "",
    range: "all",
    sort: "time",
    open: {},
    loading: true,
    failed: false,
  };

  function byId(id) {
    return document.getElementById(id);
  }

  var errorBox = byId("adminError");
  var rowsBody = byId("rows");
  var search = byId("search");
  var rangeFilter = byId("rangeFilter");
  var sortBy = byId("sortBy");
  var refreshBtn = byId("refreshBtn");
  var exportBtn = byId("exportBtn");
  var tableFoot = byId("tableFoot");

  function pad2(value) {
    return value < 10 ? "0" + value : String(value);
  }

  function dayKey(date) {
    return date.getFullYear() + "-" + pad2(date.getMonth() + 1) + "-" + pad2(date.getDate());
  }

  function shiftDay(days) {
    var date = new Date();
    date.setDate(date.getDate() + days);
    return dayKey(date);
  }

  function num(value) {
    return value === undefined || value === null || value === "" ? "—" : value;
  }

  function fmtSize(bytes) {
    var size = Number(bytes) || 0;
    if (size >= 1024 * 1024) return (size / 1024 / 1024).toFixed(1) + "MB";
    if (size >= 1024) return Math.round(size / 1024) + "KB";
    return size + "B";
  }

  function itemDate(item) {
    return String((item && item.created_at) || "").slice(0, 10);
  }

  function setError(text, retry) {
    if (!errorBox) return;
    errorBox.innerHTML = "";
    if (!text) {
      errorBox.classList.add("hidden");
      return;
    }
    errorBox.textContent = text;
    if (typeof retry === "function") {
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "retry-btn";
      btn.textContent = "重试";
      btn.addEventListener("click", retry);
      errorBox.appendChild(btn);
    }
    errorBox.classList.remove("hidden");
  }

  function emptyBox(text) {
    var box = document.createElement("div");
    box.className = "state-empty";
    box.textContent = text;
    return box;
  }

  function setText(id, value) {
    var el = byId(id);
    if (el) el.textContent = String(value);
  }

  /* ------------------------------------------------------------ 概览 */
  function renderSummary() {
    var summary = state.summary || {};
    setText("sumPeople", num(summary.people));
    setText("sumSubmissions", num(summary.submissions));
    setText("sumReplaced", num(summary.replaced));
    var size = summary.total_size_text;
    if (size === undefined || size === null || size === "") {
      size = summary.total_size === undefined ? "—" : fmtSize(summary.total_size);
    }
    setText("sumSize", size);
    setText("sumUnsubmitted", num(summary.unsubmitted));
    setText("sumToday", num(summary.today));
  }

  /* ------------------------------------------------------------ 近 7 天趋势 */
  function renderTrend() {
    var box = byId("trend");
    var meta = byId("trendMeta");
    if (!box) return;
    box.innerHTML = "";
    var daily = Array.isArray(state.daily) ? state.daily : [];
    if (meta) meta.textContent = "";
    if (!daily.length) {
      box.appendChild(emptyBox("近 7 天暂无提交数据"));
      return;
    }
    var max = 1;
    var total = 0;
    daily.forEach(function (day) {
      var count = Number(day && day.count) || 0;
      total += count;
      if (count > max) max = count;
    });
    if (meta) meta.textContent = total ? "共 " + total + " 次提交" : "近 7 天暂无提交";
    daily.forEach(function (day) {
      var count = Number(day && day.count) || 0;
      var col = document.createElement("div");
      col.className = "trend-col";

      var countEl = document.createElement("span");
      countEl.className = "trend-count";
      countEl.textContent = String(count);

      var track = document.createElement("div");
      track.className = "trend-track";
      var bar = document.createElement("i");
      if (count > 0) {
        bar.style.height = Math.max(6, Math.round((count / max) * 100)) + "%";
      } else {
        bar.className = "zero";
        bar.style.height = "3px";
      }
      bar.title = (day && day.date ? day.date + " " : "") + count + " 次";
      track.appendChild(bar);

      var label = document.createElement("span");
      label.className = "trend-date";
      label.textContent = (day && day.date) || "";

      col.appendChild(countEl);
      col.appendChild(track);
      col.appendChild(label);
      box.appendChild(col);
    });
  }

  /* ------------------------------------------------------------ 班级分布 */
  function renderClasses() {
    var box = byId("classes");
    var meta = byId("classMeta");
    if (!box) return;
    box.innerHTML = "";
    var classes = Array.isArray(state.classes) ? state.classes : [];
    if (meta) meta.textContent = classes.length ? classes.length + " 个班级" : "";
    if (!classes.length) {
      box.appendChild(emptyBox("还没有班级数据（注册时班级为选填）"));
      return;
    }
    classes.forEach(function (item) {
      var submitted = Number(item && item.submitted) || 0;
      var total = Number(item && item.total) || 0;
      var percent = total > 0 ? Math.round((100 * submitted) / total) : 0;

      var row = document.createElement("div");
      row.className = "class-row";

      var name = document.createElement("span");
      name.className = "class-name";
      name.textContent = (item && item.name) || "未填写班级";
      name.title = name.textContent;

      var count = document.createElement("span");
      count.className = "class-count";
      count.textContent = submitted + " / " + total;

      var bar = document.createElement("span");
      bar.className = "class-bar";
      var fill = document.createElement("i");
      fill.style.width = percent + "%";
      bar.appendChild(fill);

      row.appendChild(name);
      row.appendChild(count);
      row.appendChild(bar);
      box.appendChild(row);
    });
  }

  /* ------------------------------------------------------------ 未交名单 */
  function renderUnsubmitted() {
    var box = byId("unsubmitted");
    var meta = byId("unsubMeta");
    if (!box) return;
    box.innerHTML = "";
    var list = Array.isArray(state.unsubmitted) ? state.unsubmitted : [];
    if (meta) meta.textContent = list.length ? list.length + " 人未提交" : "";
    if (!list.length) {
      box.appendChild(emptyBox("没有未提交学生"));
      return;
    }
    list.forEach(function (item) {
      var row = document.createElement("div");
      row.className = "unsub-row";

      var name = document.createElement("span");
      name.className = "u-name";
      name.textContent = (item && item.name) || "—";

      var sid = document.createElement("span");
      sid.className = "u-sid";
      sid.textContent = (item && item.student_id) || "—";

      var klass = document.createElement("span");
      klass.className = "u-class";
      klass.textContent = (item && item.class) || "未填写班级";

      row.appendChild(name);
      row.appendChild(sid);
      row.appendChild(klass);
      box.appendChild(row);
    });
  }

  /* ------------------------------------------------------------ 列表 */
  function visibleItems() {
    var keyword = state.keyword.trim().toLowerCase();
    var today = dayKey(new Date());
    var weekAgo = shiftDay(-6);
    var items = state.items.filter(function (item) {
      if (keyword) {
        var haystack = [item.name, item.student_id, item.class, item.major]
          .map(function (value) { return String(value || "").toLowerCase(); })
          .join(" ");
        if (haystack.indexOf(keyword) < 0) return false;
      }
      var date = itemDate(item);
      if (state.range === "today" && date !== today) return false;
      if (state.range === "7d" && (!date || date < weekAgo)) return false;
      return true;
    });

    items.sort(function (a, b) {
      if (state.sort === "files") {
        return (Number(b.file_count) || 0) - (Number(a.file_count) || 0);
      }
      if (state.sort === "size") {
        return (Number(b.size) || 0) - (Number(a.size) || 0);
      }
      return String(b.created_at || "").localeCompare(String(a.created_at || ""));
    });
    return items;
  }

  function cell(text, className) {
    var td = document.createElement("td");
    if (className) td.className = className;
    td.textContent = text === undefined || text === null || text === "" ? "—" : String(text);
    return td;
  }

  function detailRow(item, key) {
    var tr = document.createElement("tr");
    tr.className = "detail-tr";
    var td = document.createElement("td");
    td.colSpan = 12;

    var files = Array.isArray(item.files) ? item.files : [];
    var title = document.createElement("p");
    title.className = "detail-title";
    title.textContent = "文件清单（" + files.length + " 个）";
    td.appendChild(title);

    if (files.length) {
      var list = document.createElement("ul");
      list.className = "detail-files";
      files.forEach(function (file) {
        var li = document.createElement("li");
        li.className = "detail-file";
        var name = document.createElement("b");
        name.textContent = (file && file.name) || "未命名文件";
        var size = document.createElement("span");
        size.textContent = file && file.size_text
          ? file.size_text
          : fmtSize(file && file.size);
        li.appendChild(name);
        li.appendChild(size);
        list.appendChild(li);
      });
      td.appendChild(list);
    } else {
      var none = document.createElement("p");
      none.className = "detail-note";
      none.textContent = "这条记录没有文件清单（可能是旧版本数据）。";
      td.appendChild(none);
    }

    var versions = Number(item.versions) || 0;
    if (versions > 0) {
      var note = document.createElement("p");
      note.className = "detail-note warn";
      note.textContent = "本次提交覆盖了旧版本，已备份 " + versions + " 份历史版本（不在本表展开）。";
      td.appendChild(note);
    }

    tr.appendChild(td);
    return tr;
  }

  function renderTable() {
    if (!rowsBody) return;
    rowsBody.innerHTML = "";
    if (state.loading) {
      var loading = document.createElement("tr");
      var loadingCell = document.createElement("td");
      loadingCell.colSpan = 12;
      loadingCell.className = "empty";
      loadingCell.textContent = "正在加载提交清单…";
      loading.appendChild(loadingCell);
      rowsBody.appendChild(loading);
      if (tableFoot) tableFoot.textContent = "";
      return;
    }

    var items = visibleItems();
    if (!items.length) {
      var empty = document.createElement("tr");
      var emptyCell = document.createElement("td");
      emptyCell.colSpan = 12;
      emptyCell.className = "empty";
      if (state.failed && !state.items.length) {
        emptyCell.textContent = "加载失败，请点上方「重试」。";
      } else if (state.items.length) {
        emptyCell.textContent = "没有匹配的提交，试试清空搜索或切换时间范围。";
      } else {
        emptyCell.textContent = "还没有提交记录。学生在提交端提交后会出现在这里。";
      }
      empty.appendChild(emptyCell);
      rowsBody.appendChild(empty);
    }

    items.forEach(function (item, displayIndex) {
      var key = String(item.index !== undefined && item.index !== null ? item.index : displayIndex);
      var open = !!state.open[key];

      var tr = document.createElement("tr");
      if (open) tr.className = "is-open";

      var toggleCell = document.createElement("td");
      toggleCell.className = "col-toggle";
      var toggle = document.createElement("button");
      toggle.type = "button";
      toggle.className = "expand-btn";
      toggle.textContent = open ? "−" : "+";
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute(
        "aria-label",
        (open ? "收起" : "展开") + ((item.name || "该行") + " 的文件清单")
      );
      toggle.addEventListener("click", function () {
        state.open[key] = !state.open[key];
        renderTable();
      });
      toggleCell.appendChild(toggle);
      tr.appendChild(toggleCell);

      tr.appendChild(cell(displayIndex + 1, "num"));
      tr.appendChild(cell(item.name));
      tr.appendChild(cell(item.student_id));
      tr.appendChild(cell(item.class || "未填写"));
      tr.appendChild(cell(item.major || "未填写"));
      tr.appendChild(cell(item.created_at));
      tr.appendChild(cell(item.file_count, "num"));
      tr.appendChild(cell(item.size_text || fmtSize(item.size), "num"));
      tr.appendChild(cell(item.ip));
      var replaced = cell(item.replaced ? "是" : "否");
      if (item.replaced) replaced.style.color = "#a96411";
      tr.appendChild(replaced);
      tr.appendChild(cell(item.updated_at || item.created_at));

      rowsBody.appendChild(tr);
      if (open) rowsBody.appendChild(detailRow(item, key));
    });

    if (tableFoot) {
      var total = state.items.length;
      var shown = items.length;
      tableFoot.textContent = total
        ? "共 " + total + " 条提交记录" + (shown === total ? "" : " · 当前筛选显示 " + shown + " 条")
        : "";
    }

    if (exportBtn) {
      var disabled = !state.items.length;
      exportBtn.classList.toggle("is-disabled", disabled);
      if (disabled) exportBtn.setAttribute("aria-disabled", "true");
      else exportBtn.removeAttribute("aria-disabled");
    }
  }

  function renderAll() {
    renderSummary();
    renderTrend();
    renderClasses();
    renderUnsubmitted();
    renderTable();
  }

  /* ------------------------------------------------------------ 加载 */
  function load() {
    state.loading = true;
    state.failed = false;
    setError("");
    renderTable();
    fetch("/api/admin/list", { headers: { "Cache-Control": "no-cache" } })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        state.loading = false;
        if (!payload || !payload.ok) {
          state.failed = true;
          setError("读取提交清单失败。", load);
          renderTable();
          return;
        }
        state.failed = false;
        state.items = Array.isArray(payload.items) ? payload.items : [];
        state.summary = payload.summary || {};
        state.daily = Array.isArray(payload.daily) ? payload.daily : [];
        state.classes = Array.isArray(payload.classes) ? payload.classes : [];
        state.unsubmitted = Array.isArray(payload.unsubmitted) ? payload.unsubmitted : [];

        var workspace = byId("workspaceName");
        if (workspace) {
          workspace.textContent = payload.workspace_name ||
            (payload.workspace
              ? String(payload.workspace).split(/[\\/]/).filter(Boolean).pop()
              : "—");
        }
        renderAll();
      })
      .catch(function () {
        state.loading = false;
        state.failed = true;
        setError("连接不到提交服务，或当前页面不是从本机打开。", load);
        renderTable();
      });
  }

  if (search) {
    search.addEventListener("input", function () {
      state.keyword = search.value || "";
      renderTable();
    });
  }
  if (rangeFilter) {
    rangeFilter.addEventListener("change", function () {
      state.range = rangeFilter.value || "all";
      renderTable();
    });
  }
  if (sortBy) {
    sortBy.addEventListener("change", function () {
      state.sort = sortBy.value || "time";
      renderTable();
    });
  }
  if (refreshBtn) refreshBtn.addEventListener("click", load);
  if (exportBtn) {
    exportBtn.addEventListener("click", function (event) {
      if (!state.items.length) {
        event.preventDefault();
        setError("暂无提交记录，无法导出。");
      }
    });
  }

  /* ------------------------------------------------------------ 管理页签 */
  var tabSubmissions = byId("tabSubmissions");
  var tabGrades = byId("tabGrades");
  var tabAccounts = byId("tabAccounts");
  var submissionsTab = byId("submissionsTab");
  var gradesTab = byId("gradesTab");
  var accountsTab = byId("accountsTab");
  var gradeError = byId("gradeError");
  var gradeNotice = byId("gradeNotice");
  var gradeSearch = byId("gradeSearch");
  var gradeRiskFilter = byId("gradeRiskFilter");
  var gradeStatusFilter = byId("gradeStatusFilter");
  var gradeRefreshBtn = byId("gradeRefreshBtn");
  var gradeSelectAllBtn = byId("gradeSelectAllBtn");
  var gradeInvertBtn = byId("gradeInvertBtn");
  var gradePublishSelectedBtn = byId("gradePublishSelectedBtn");
  var gradePublishAllBtn = byId("gradePublishAllBtn");
  var gradeCheckAll = byId("gradeCheckAll");
  var gradeRowsBody = byId("gradeRows");
  var gradeMeta = byId("gradeMeta");
  var gradeFoot = byId("gradeFoot");
  var accountError = byId("accountError");
  var accountRows = byId("accountRows");
  var accountMeta = byId("accountMeta");
  var reportModal = byId("reportModal");
  var reportImage = byId("reportImage");
  var reportTitle = byId("reportTitle");
  var reportDownload = byId("reportDownload");
  var reportCloseBtn = byId("reportCloseBtn");

  var gradeState = {
    loaded: false,
    loading: false,
    rows: [],
    excluded: [],
    selected: {},
    keyword: "",
    risk: "all",
    status: "all",
    hasResult: false,
    mismatch: false,
    fallback: false,
    revision: 0,
    publishable: 0,
  };
  var accountState = { loaded: false, loading: false, items: [] };

  var STATUS_LABELS = {
    unpublished: "未下发",
    published: "已下发",
    updated: "有新修订未下发",
    retracted: "已撤回",
    excluded: "已排除",
  };
  var STATUS_CLASS = {
    unpublished: "",
    published: "status-published",
    updated: "status-updated",
    retracted: "status-retracted",
    excluded: "status-excluded",
  };

  function setBoxError(box, text) {
    if (!box) return;
    box.textContent = text || "";
    box.classList.toggle("hidden", !text);
  }

  function switchAdminTab(name) {
    var tabs = [
      ["submissions", tabSubmissions, submissionsTab],
      ["grades", tabGrades, gradesTab],
      ["accounts", tabAccounts, accountsTab],
    ];
    tabs.forEach(function (item) {
      var active = item[0] === name;
      if (item[1]) item[1].className = "auth-tab" + (active ? " on" : "");
      if (item[2]) item[2].classList.toggle("hidden", !active);
    });
    if (name === "grades" && !gradeState.loaded && !gradeState.loading) loadGrades();
    if (name === "accounts" && !accountState.loaded && !accountState.loading) loadAccounts();
  }

  /* ------------------------------------------------------------ 成绩与下发 */
  function visibleGradeRows() {
    var keyword = gradeState.keyword.trim().toLowerCase();
    return gradeState.rows.filter(function (row) {
      if (keyword) {
        var haystack = [row.name, row.student_id, row.class]
          .map(function (value) { return String(value || "").toLowerCase(); })
          .join(" ");
        if (haystack.indexOf(keyword) < 0) return false;
      }
      if (gradeState.risk === "normal" && row.risk !== "normal") return false;
      if (gradeState.risk === "risk" && row.risk === "normal") return false;
      if (gradeState.status !== "all" && row.status !== gradeState.status) return false;
      return true;
    });
  }

  function selectedGradeIds(rows) {
    return rows.filter(function (row) {
      return !!(row.student_id && gradeState.selected[row.student_id]);
    }).map(function (row) { return row.student_id; });
  }

  function updateGradeSelection() {
    var rows = visibleGradeRows();
    var selected = selectedGradeIds(rows);
    if (gradeCheckAll) {
      gradeCheckAll.checked = rows.length > 0 && selected.length === rows.length;
      gradeCheckAll.indeterminate = selected.length > 0 && selected.length < rows.length;
    }
    if (gradePublishSelectedBtn) gradePublishSelectedBtn.disabled = gradeState.mismatch || !selected.length;
    if (gradePublishAllBtn) {
      gradePublishAllBtn.disabled = gradeState.mismatch || !gradeState.publishable;
    }
  }

  function renderGradeRows() {
    if (!gradeRowsBody) return;
    gradeRowsBody.innerHTML = "";
    if (gradeState.loading) {
      var loading = document.createElement("tr");
      var loadingCell = document.createElement("td");
      loadingCell.colSpan = 9;
      loadingCell.className = "grade-row-empty";
      loadingCell.textContent = "正在加载成绩与下发状态…";
      loading.appendChild(loadingCell);
      gradeRowsBody.appendChild(loading);
      return;
    }
    var rows = visibleGradeRows();
    if (!rows.length) {
      var empty = document.createElement("tr");
      var emptyCell = document.createElement("td");
      emptyCell.colSpan = 9;
      emptyCell.className = "grade-row-empty";
      emptyCell.textContent = gradeState.hasResult
        ? "没有匹配的学生，试试清空搜索或切换筛选。"
        : "当前工作区还没有批改结果。先完成一次批改，再回到这里下发。";
      empty.appendChild(emptyCell);
      gradeRowsBody.appendChild(empty);
      updateGradeSelection();
      return;
    }
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      if (row.student_id && gradeState.selected[row.student_id]) {
        tr.className = "is-selected";
      }
      if (row.status === "excluded") tr.className += " is-excluded";

      var checkCell = document.createElement("td");
      checkCell.className = "col-check";
      var check = document.createElement("input");
      check.type = "checkbox";
      check.checked = !!(row.student_id && gradeState.selected[row.student_id]);
      check.disabled = !row.student_id;
      check.addEventListener("change", function () {
        if (row.student_id) {
          if (check.checked) gradeState.selected[row.student_id] = true;
          else delete gradeState.selected[row.student_id];
        }
        renderGradeRows();
      });
      checkCell.appendChild(check);
      tr.appendChild(checkCell);

      [row.name, row.student_id, row.class || "未填写"].forEach(function (value) {
        var td = document.createElement("td");
        td.textContent = value || "—";
        tr.appendChild(td);
      });
      var scoreCell = document.createElement("td");
      scoreCell.className = "num";
      scoreCell.textContent = row.score === null || row.score === undefined ? "—" : String(row.score);
      tr.appendChild(scoreCell);
      var levelCell = document.createElement("td");
      levelCell.textContent = row.level || "—";
      tr.appendChild(levelCell);

      var riskCell = document.createElement("td");
      var risk = document.createElement("span");
      risk.className = row.risk === "normal" ? "risk-normal" : "risk-bad";
      risk.textContent = row.risk_label || row.risk || "—";
      riskCell.appendChild(risk);
      tr.appendChild(riskCell);

      var statusCell = document.createElement("td");
      var status = document.createElement("span");
      status.className = "status-chip " + (STATUS_CLASS[row.status] || "");
      status.textContent = STATUS_LABELS[row.status] || row.status;
      status.title = row.reason || (row.registered === false ? "学生尚未注册，注册后可见" : "");
      statusCell.appendChild(status);
      if (row.reason) {
        var reason = document.createElement("div");
        reason.className = "muted";
        reason.textContent = row.reason;
        statusCell.appendChild(reason);
      }
      if (row.registered === false && row.status !== "excluded") {
        var reg = document.createElement("div");
        reg.className = "muted";
        reg.textContent = "注册后可见";
        statusCell.appendChild(reg);
      }
      tr.appendChild(statusCell);

      var actions = document.createElement("td");
      if (row.report_available) {
        var reportBtn = document.createElement("button");
        reportBtn.type = "button";
        reportBtn.className = "ghost-btn grade-action";
        reportBtn.textContent = "报告单";
        reportBtn.addEventListener("click", function () { openReport(row); });
        actions.appendChild(reportBtn);
      }
      if (row.status === "published" || row.status === "updated") {
        var retract = document.createElement("button");
        retract.type = "button";
        retract.className = "ghost-btn grade-action";
        retract.textContent = "撤回";
        retract.addEventListener("click", function () { retractOne(row); });
        actions.appendChild(retract);
      }
      tr.appendChild(actions);
      gradeRowsBody.appendChild(tr);
    });
    if (gradeFoot) {
      gradeFoot.textContent =
        "共 " + gradeState.rows.length + " 名学生" +
        (rows.length !== gradeState.rows.length ? " · 当前筛选 " + rows.length + " 名" : "");
    }
    updateGradeSelection();
  }

  function renderGradeMeta() {
    if (!gradeMeta) return;
    if (!gradeState.hasResult) {
      gradeMeta.textContent = "当前工作区还没有批改结果。";
      return;
    }
    var published = gradeState.rows.filter(function (row) { return row.status === "published"; }).length;
    var retracted = gradeState.rows.filter(function (row) { return row.status === "retracted"; }).length;
    var updated = gradeState.rows.filter(function (row) { return row.status === "updated"; }).length;
    gradeMeta.textContent =
      "可下发 " + gradeState.publishable + " 人 · 已下发 " + published +
      (updated ? " · 有新修订 " + updated : "") +
      (retracted ? " · 已撤回 " + retracted : "") +
      (gradeState.revision ? " · 批改版本 r" + gradeState.revision : "") +
      (gradeState.fallback ? " · 结果指针缺失，已回退按文件判定" : "");
  }

  function applyGradeNotice() {
    if (!gradeNotice) return;
    if (gradeState.mismatch) {
      gradeNotice.textContent =
        "工作区不一致：批改结果绑定的工作区与当前提交服务工作区不同。已禁用下发，避免写错目录。";
      gradeNotice.classList.remove("hidden");
    } else {
      gradeNotice.classList.add("hidden");
    }
    if (gradePublishSelectedBtn) gradePublishSelectedBtn.disabled = gradeState.mismatch;
    if (gradePublishAllBtn) gradePublishAllBtn.disabled = gradeState.mismatch;
  }

  function loadGrades() {
    gradeState.loading = true;
    setBoxError(gradeError, "");
    renderGradeRows();
    fetch("/api/admin/grades", { cache: "no-store", headers: { "Cache-Control": "no-cache" } })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        gradeState.loading = false;
        if (!payload || !payload.ok) {
          setBoxError(gradeError, (payload && (payload.message || payload.error)) || "读取成绩失败。");
          renderGradeRows();
          return;
        }
        gradeState.loaded = true;
        gradeState.rows = Array.isArray(payload.rows) ? payload.rows : [];
        gradeState.excluded = Array.isArray(payload.excluded) ? payload.excluded : [];
        gradeState.hasResult = !!payload.has_result;
        gradeState.mismatch = !!payload.workspace_mismatch;
        gradeState.fallback = !!payload.fallback;
        gradeState.revision = Number(payload.revision) || 0;
        gradeState.publishable = Number(payload.publishable) || 0;
        gradeState.selected = {};
        renderGradeMeta();
        applyGradeNotice();
        renderGradeRows();
      })
      .catch(function () {
        gradeState.loading = false;
        setBoxError(gradeError, "连接不到提交服务，或当前页面不是从本机打开。");
        renderGradeRows();
      });
  }

  function selectedRowsForPublish(all) {
    if (all) return gradeState.rows.slice();
    var ids = selectedGradeIds(visibleGradeRows());
    return gradeState.rows.filter(function (row) { return ids.indexOf(row.student_id) >= 0; });
  }

  function confirmPublish(all) {
    var rows = selectedRowsForPublish(all);
    if (!rows.length) {
      setBoxError(gradeError, all ? "没有可下发的学生。" : "请先勾选要下发的学生。");
      return;
    }
    var publishable = rows.filter(function (row) { return !row.reason; });
    var excluded = rows.filter(function (row) { return !!row.reason; });
    var unregistered = publishable.filter(function (row) { return row.registered === false; }).length;
    var lines = ["将下发 " + publishable.length + " 名学生。"];
    if (unregistered) lines.push("其中 " + unregistered + " 名尚未注册，注册后可见。");
    if (excluded.length) {
      lines.push("排除 " + excluded.length + " 名：");
      excluded.slice(0, 8).forEach(function (row) {
        lines.push("· " + (row.name || row.student_id || "未命名") + "：" + (row.reason || "不可下发"));
      });
      if (excluded.length > 8) lines.push("……还有 " + (excluded.length - 8) + " 名");
    }
    if (!window.confirm(lines.join("\n"))) return;
    var body = all
      ? { all: true }
      : { student_ids: rows.map(function (row) { return row.student_id; }) };
    fetch("/api/admin/publish", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        if (!payload || !payload.ok) {
          setBoxError(gradeError, (payload && (payload.message || payload.error)) || "下发失败。");
          return;
        }
        setBoxError(gradeError, "");
        window.alert("已下发 " + (payload.published_count || 0) + " 名学生。");
        loadGrades();
      })
      .catch(function () { setBoxError(gradeError, "下发失败，请检查本机服务。"); });
  }

  function retractOne(row) {
    if (!window.confirm("撤回 " + (row.name || row.student_id) + " 的成绩？学生将立即看不到，报告文件保留。")) return;
    fetch("/api/admin/retract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ student_ids: [row.student_id] }),
    })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        if (!payload || !payload.ok) {
          setBoxError(gradeError, (payload && (payload.message || payload.error)) || "撤回失败。");
          return;
        }
        loadGrades();
      })
      .catch(function () { setBoxError(gradeError, "撤回失败，请检查本机服务。"); });
  }

  function openReport(row) {
    if (!reportModal || !reportImage || !reportDownload) return;
    var url = "/api/admin/report/" + encodeURIComponent(row.student_id) + "?_=" + Date.now();
    if (reportTitle) reportTitle.textContent = "成绩报告单 · " + (row.name || row.student_id || "");
    reportImage.src = url;
    reportDownload.href = url;
    reportModal.classList.remove("hidden");
  }

  function closeReport() {
    if (reportModal) reportModal.classList.add("hidden");
    if (reportImage) reportImage.removeAttribute("src");
  }

  /* ------------------------------------------------------------ 学生账号 */
  function loadAccounts() {
    accountState.loading = true;
    setBoxError(accountError, "");
    if (accountRows) accountRows.innerHTML = "";
    fetch("/api/admin/students", { cache: "no-store", headers: { "Cache-Control": "no-cache" } })
      .then(function (response) { return response.json(); })
      .then(function (payload) {
        accountState.loading = false;
        if (!payload || !payload.ok) {
          setBoxError(accountError, "读取学生账号失败。");
          return;
        }
        accountState.loaded = true;
        accountState.items = Array.isArray(payload.items) ? payload.items : [];
        var registeredCount = accountState.items.filter(function (item) { return item.registered; }).length;
        if (accountMeta) {
          accountMeta.textContent =
            "已注册 " + registeredCount + " 人" +
            (accountState.items.length > registeredCount
              ? " · 未注册 " + (accountState.items.length - registeredCount) + " 人"
              : "");
        }
        if (!accountRows) return;
        accountRows.innerHTML = "";
        accountState.items.forEach(function (item) {
          var tr = document.createElement("tr");
          [item.student_id, item.name, item.class || "未填写", item.major || "未填写", item.registered ? "已注册" : "未注册", item.last_login || "从未登录"].forEach(function (value) {
            var td = document.createElement("td");
            td.textContent = value || "—";
            tr.appendChild(td);
          });
          accountRows.appendChild(tr);
        });
      })
      .catch(function () {
        accountState.loading = false;
        setBoxError(accountError, "连接不到提交服务，或当前页面不是从本机打开。");
      });
  }

  if (tabSubmissions) tabSubmissions.addEventListener("click", function () { switchAdminTab("submissions"); });
  if (tabGrades) tabGrades.addEventListener("click", function () { switchAdminTab("grades"); });
  if (tabAccounts) tabAccounts.addEventListener("click", function () { switchAdminTab("accounts"); });
  if (gradeSearch) gradeSearch.addEventListener("input", function () { gradeState.keyword = gradeSearch.value || ""; renderGradeRows(); });
  if (gradeRiskFilter) gradeRiskFilter.addEventListener("change", function () { gradeState.risk = gradeRiskFilter.value || "all"; renderGradeRows(); });
  if (gradeStatusFilter) gradeStatusFilter.addEventListener("change", function () { gradeState.status = gradeStatusFilter.value || "all"; renderGradeRows(); });
  if (gradeRefreshBtn) gradeRefreshBtn.addEventListener("click", loadGrades);
  if (gradeSelectAllBtn) gradeSelectAllBtn.addEventListener("click", function () {
    visibleGradeRows().forEach(function (row) { if (row.student_id) gradeState.selected[row.student_id] = true; });
    renderGradeRows();
  });
  if (gradeInvertBtn) gradeInvertBtn.addEventListener("click", function () {
    visibleGradeRows().forEach(function (row) {
      if (!row.student_id) return;
      if (gradeState.selected[row.student_id]) delete gradeState.selected[row.student_id];
      else gradeState.selected[row.student_id] = true;
    });
    renderGradeRows();
  });
  if (gradeCheckAll) gradeCheckAll.addEventListener("change", function () {
    visibleGradeRows().forEach(function (row) {
      if (!row.student_id) return;
      if (gradeCheckAll.checked) gradeState.selected[row.student_id] = true;
      else delete gradeState.selected[row.student_id];
    });
    renderGradeRows();
  });
  if (gradePublishSelectedBtn) gradePublishSelectedBtn.addEventListener("click", function () { confirmPublish(false); });
  if (gradePublishAllBtn) gradePublishAllBtn.addEventListener("click", function () { confirmPublish(true); });
  if (reportCloseBtn) reportCloseBtn.addEventListener("click", closeReport);
  if (reportModal) reportModal.addEventListener("click", function (event) { if (event.target === reportModal) closeReport(); });

  load();
})();
