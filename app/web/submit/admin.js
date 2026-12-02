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

  load();
})();
