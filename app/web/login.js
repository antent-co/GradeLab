/* 登录兼容脚本：只使用 ES5 与 XMLHttpRequest，
   避免旧浏览器内核无法解析 app.js 时登录 / 注册按钮失效。 */
(function () {
  "use strict";

  function byId(id) {
    return document.getElementById(id);
  }

  function hasClass(el, name) {
    return !!el && (" " + el.className + " ").indexOf(" " + name + " ") > -1;
  }

  function setClass(el, name, on) {
    if (!el) return;
    var text = " " + el.className + " ";
    if (on && text.indexOf(" " + name + " ") < 0) {
      el.className = (el.className ? el.className + " " : "") + name;
    } else if (!on && text.indexOf(" " + name + " ") > -1) {
      text = text.replace(" " + name + " ", " ");
      el.className = text.replace(/^\s+|\s+$/g, "").replace(/\s+/g, " ");
    }
  }

  function setText(el, text) {
    if (!el) return;
    if ("textContent" in el) el.textContent = text;
    else el.innerText = text;
  }

  function trim(text) {
    return String(text || "").replace(/^\s+|\s+$/g, "");
  }

  function request(method, path, body, callback) {
    var xhr = new XMLHttpRequest();
    xhr.open(method, path, true);
    xhr.setRequestHeader("Content-Type", "application/json");
    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) return;
      var data = {};
      try {
        data = JSON.parse(xhr.responseText || "{}");
      } catch (error) {
        data = {};
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        callback(null, data);
      } else {
        callback(new Error(data.error || "请求失败：" + xhr.status));
      }
    };
    xhr.send(body ? JSON.stringify(body) : null);
  }

  var authMode = "login";

  window.setAuthTab = function (mode) {
    authMode = mode;
    setClass(byId("tabLogin"), "on", mode === "login");
    setClass(byId("tabRegister"), "on", mode === "register");
    setText(byId("authBtn"), mode === "login" ? "登录" : "注册并登录");
  };

  function afterAuth() {
    if (typeof window.boot === "function") {
      window.boot();
    } else {
      window.gradelabLoginRefresh();
    }
  }

  window.submitAuth = function () {
    var username = trim(byId("username") ? byId("username").value : "");
    var password = byId("password") ? byId("password").value : "";
    setText(byId("authErr"), "");
    if (!username || !password) {
      setText(byId("authErr"), "请填写用户名和密码");
      return;
    }
    var button = byId("authBtn");
    if (button) button.disabled = true;
    request(
      "POST",
      authMode === "login" ? "/api/login" : "/api/register",
      { username: username, password: password },
      function (error) {
        if (button) button.disabled = false;
        if (error) {
          setText(byId("authErr"), error.message);
          return;
        }
        if (byId("password")) byId("password").value = "";
        afterAuth();
      }
    );
  };

  window.submitGate = function () {
    var code = trim(byId("gateCode") ? byId("gateCode").value : "");
    setText(byId("gateErr"), "");
    if (!code) {
      setText(byId("gateErr"), "请输入访问口令");
      return;
    }
    request("POST", "/api/gate", { code: code }, function (error) {
      if (error) {
        setText(byId("gateErr"), error.message);
        return;
      }
      if (byId("gateCode")) byId("gateCode").value = "";
      afterAuth();
    });
  };

  window.gradelabLoginRefresh = function () {
    request("GET", "/api/me", null, function (_error, me) {
      me = me || {};
      var blocked = !!me.gate_required && !me.gate_ok;
      setClass(byId("gateBox"), "hidden", !blocked);
      setClass(byId("authBox"), "hidden", blocked);
      var logged = !!me.user && !blocked;
      setClass(byId("loginView"), "hidden", logged);
      setClass(byId("shell"), "hidden", !logged);
      if (blocked && byId("gateCode") && byId("gateCode").focus) {
        byId("gateCode").focus();
      }
    });
  };

  function bootFallback() {
    if (typeof window.boot === "function") return;
    window.gradelabLoginRefresh();
  }

  if (document.addEventListener) {
    document.addEventListener("DOMContentLoaded", bootFallback, false);
  } else if (window.attachEvent) {
    window.attachEvent("onload", bootFallback);
  } else {
    window.onload = bootFallback;
  }
})();
