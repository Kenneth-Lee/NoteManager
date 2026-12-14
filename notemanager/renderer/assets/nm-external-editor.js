/* Open the source file of the current page in an external editor (default: gvim). */
(function () {
  "use strict";

  function detectTarget() {
    var p = window.NM_PROFILE || {};
    if (p.editable_runtime && p.project_num != null && p.source_rel) {
      return {kind: "managed", project: p.project_num, source_rel: p.source_rel};
    }
    if (p.flavor === "temp" && p.temp_key) {
      return {kind: "temp", temp_key: p.temp_key};
    }
    return null;
  }

  function init() {
    var btn = document.getElementById("nm-open-external");
    if (!btn) return;
    var target = detectTarget();
    if (!target) return;
    btn.style.display = "";

    var NM_EXTERNAL_HOTKEY = 'Ctrl/\u2318+Alt+E';
    function onExternalKey(event) {
      if (event.repeat) return;
      if (!(event.ctrlKey || event.metaKey) || !event.altKey) return;
      if (String(event.key || "").toLowerCase() !== "e") return;
      if (btn.style.display === "none" || btn.disabled) return;
      event.preventDefault();
      event.stopPropagation();
      btn.click();
    }
    if (window.NmKeys) window.NmKeys.register('global', onExternalKey);
    else document.addEventListener("keydown", onExternalKey, true);

    btn.addEventListener("click", function () {
      if (btn.disabled) return;
      if (target.kind === "managed" && window.__nmDirty) {
        if (!window.confirm(
          "网页编辑器中有未保存修改；外部编辑器打开的是磁盘上的版本。继续？"
        )) {
          return;
        }
      }

      var payload = target.kind === "managed"
        ? {kind: "managed", project: target.project, source_rel_path: target.source_rel}
        : {kind: "temp", temp_key: target.temp_key};

      var oldText = btn.getAttribute("data-nm-label") || btn.textContent;
      btn.setAttribute("data-nm-label", oldText);
      btn.disabled = true;
      fetch("/api/open_editor", {
        method: "POST",
        headers: {"Content-Type": "application/json; charset=utf-8"},
        body: JSON.stringify(payload)
      })
        .then(function (r) {
          return r.json().then(function (data) {
            return {ok: r.ok, data: data};
          });
        })
        .then(function (res) {
          if (!res.ok || !res.data || !res.data.ok) {
            throw new Error((res.data && res.data.error) || "打开外部编辑器失败");
          }
          btn.textContent = "已请求";
          setTimeout(function () { btn.textContent = oldText; }, 1500);
        })
        .catch(function (err) {
          window.alert(err && err.message ? err.message : "打开外部编辑器失败");
        })
        .then(function () {
          btn.disabled = false;
        }, function () {
          btn.disabled = false;
        });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
