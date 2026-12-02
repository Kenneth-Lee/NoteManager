/* NoteManager: in-browser source editor (CodeMirror 5) + save + paste image */
(function () {
  var VIM_LS = 'nm-editor-vim';

  function readVimPref() {
    try {
      return window.localStorage.getItem(VIM_LS) === '1';
    } catch (e) {
      return false;
    }
  }

  function writeVimPref(on) {
    try {
      if (on) window.localStorage.setItem(VIM_LS, '1');
      else window.localStorage.removeItem(VIM_LS);
    } catch (e) {}
  }

  /** 旧版缓存的整页 HTML 可能没有这两个按钮；注入后只需更新 _static/nm-editor.js 即可生效 */
  var NM_BTN_STYLE =
    'padding:6px 12px;border-radius:4px;cursor:pointer;font-size:13px;font-family:inherit;';
  var NM_NEW_STYLE =
    NM_BTN_STYLE + 'background:#3d4451;color:#e0e0e0;border:1px solid #5c6370;';
  var NM_DEL_STYLE =
    NM_BTN_STYLE +
    'background:#3d4451;color:#e5a3a3;border:1px solid #8b4d4d;margin-left:0;';

  function ensureNoteToolbarButtons() {
    var tb = document.querySelector('.nm-source-toolbar');
    if (!tb) return;
    var save = document.getElementById('nm-source-save');
    if (!save) return;
    var after = save;
    function add(id, title, text, style) {
      if (document.getElementById(id)) {
        after = document.getElementById(id);
        return;
      }
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.id = id;
      btn.className = 'nm-source-secondary';
      btn.title = title;
      btn.textContent = text;
      btn.style.cssText = style || NM_NEW_STYLE;
      after.insertAdjacentElement('afterend', btn);
      after = btn;
    }
    add('nm-source-new', '在与当前笔记相同的目录下新建文件', '新建笔记', NM_NEW_STYLE);
    add('nm-source-paste-image', '把剪贴板中的图片粘贴到当前笔记目录的 _static', '粘贴图片', NM_NEW_STYLE);
    add('nm-source-import', '把本地文件或 URL 导入当前笔记目录的 _static', '导入资源', NM_NEW_STYLE);
    add('nm-source-reference', '从工程已有资源中选择并插入当前笔记', '引用资源', NM_NEW_STYLE);
    add('nm-source-rename', '重命名当前笔记文件', '重命名', NM_NEW_STYLE);
    add('nm-source-delete', '删除磁盘上的当前源文件', '删除当前笔记', NM_DEL_STYLE);
  }

  function projectFromPath() {
    var m = window.location.pathname.match(/^\/p\/(\d+)\//);
    return m ? parseInt(m[1], 10) : -1;
  }

  function getSourceJumpParams() {
    try {
      var u = new URL(window.location.href);
      var src = (u.searchParams.get('src') || '').trim();
      var ln = parseInt(u.searchParams.get('line') || '0', 10);
      if (!src) return null;
      return { src: src.replace(/\\/g, '/'), line: ln > 0 ? ln : 1, url: u };
    } catch (e) {
      return null;
    }
  }

  /** 仅 nmrd Web 以 /p/<工程号>/ 提供页面时可编辑；拷贝出去的 html 目录走只读降级 */
  function isNmWebUiPath() {
    return /^\/p\/\d+\//.test(window.location.pathname || '');
  }

  function scheduleRefresh(cm) {
    if (!cm) return;
    var h = Math.max(360, window.innerHeight - 220) + 'px';
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        cm.setSize(null, h);
        cm.refresh();
        cm.setSize(null, h);
        cm.refresh();
      });
    });
  }

  function mountReadonlyFallback(mount, initial) {
    var tb = document.querySelector('.nm-source-toolbar');
    if (tb) tb.style.display = 'none';
    var hint = document.createElement('div');
    hint.className = 'nm-source-readonly-hint';
    hint.textContent =
      '当前页面不是通过 NoteManager 控制台打开（或无法访问 /p/… 路径），源文件以只读方式显示；编辑与保存需在本机使用 Web 控制台浏览工程。';
    mount.appendChild(hint);
    var pre = document.createElement('pre');
    pre.className = 'nm-source-static-fallback';
    pre.textContent = initial;
    mount.appendChild(pre);
  }

  document.addEventListener('DOMContentLoaded', function () {
    var metaEl = document.getElementById('nm-page-meta');
    if (!metaEl) return;
    var cfg;
    try {
      cfg = JSON.parse(metaEl.textContent);
    } catch (e) {
      return;
    }
    if (!cfg.editable) return;

    var srcEl = document.getElementById('nm-source-json');
    if (!srcEl) return;
    var initial = '';
    try {
      initial = JSON.parse(srcEl.textContent);
    } catch (e2) {
      initial = '';
    }
    if (typeof initial !== 'string') initial = '';

    var mount = document.getElementById('nm-editor-mount');
    if (!mount) return;

    var webUi = isNmWebUiPath();
    var hasCM = typeof CodeMirror !== 'undefined';
    if (!webUi || !hasCM) {
      mountReadonlyFallback(mount, initial);
      return;
    }

    var project = projectFromPath();
    if (project < 0) {
      mountReadonlyFallback(mount, initial);
      return;
    }

    var preCode = document.querySelector('#nm-panel-source pre');
    if (preCode) preCode.style.display = 'none';

    // CodeMirror materializes a trailing empty line for a final newline.
    // Hide that editor-only phantom line; add the newline back on save.
    var editorInitial = initial.replace(/\r?\n$/, '');
    var ta = document.createElement('textarea');
    ta.value = editorInitial;
    mount.appendChild(ta);

    var ext = (cfg.source_ext || '').toLowerCase();

    function nmRstAdornment(text) {
      var t = String(text || '').trim();
      if (t.length < 2) return false;
      var ch = t.charAt(0);
      if (!/[=\-~^*"'`#<>+:]/.test(ch)) return false;
      for (var i = 1; i < t.length; i++) {
        if (t.charAt(i) !== ch) return false;
      }
      return true;
    }

    function nmRstMode() {
      return {
        startState: function () {
          return {inLiteral: false, literalIndent: 0, pendingLiteral: false};
        },
        copyState: function (state) {
          return {
            inLiteral: state.inLiteral,
            literalIndent: state.literalIndent,
            pendingLiteral: state.pendingLiteral
          };
        },
        token: function (stream, state) {
          if (stream.sol()) {
            var line = stream.string || '';
            if (state.inLiteral) {
              if (!line.trim()) {
                stream.skipToEnd();
                return null;
              }
              var indent = (line.match(/^\s*/) || [''])[0].length;
              if (indent >= state.literalIndent) {
                stream.skipToEnd();
                return 'nm-literal';
              }
              state.inLiteral = false;
            }
            if (state.pendingLiteral) {
              if (!line.trim()) {
                stream.skipToEnd();
                return null;
              }
              if (/^\s+\S/.test(line)) {
                state.inLiteral = true;
                state.pendingLiteral = false;
                state.literalIndent = (line.match(/^\s*/) || [''])[0].length;
                stream.skipToEnd();
                return 'nm-literal';
              }
              state.pendingLiteral = false;
            }
            if (/::\s*$/.test(line)) {
              state.pendingLiteral = true;
            }
            var next = stream.lookAhead(1) || '';
            if (nmRstAdornment(line)) {
              stream.skipToEnd();
              return 'nm-adornment';
            }
            if (line.trim() && nmRstAdornment(next)) {
              stream.skipToEnd();
              return 'nm-title';
            }
            if (/^\s*\.\.\s+_[^:]+:/.test(line)) {
              stream.skipToEnd();
              return 'nm-label';
            }
            if (/^\s*\.\.\s+/.test(line)) {
              stream.skipToEnd();
              return 'nm-directive';
            }
            if (/^\s*:[A-Za-z0-9_-]+:/.test(line) && !/^:[A-Za-z0-9_-]+:`/.test(line)) {
              stream.skipToEnd();
              return 'nm-field';
            }
            if (/^\s*\|/.test(line)) {
              stream.skipToEnd();
              return 'nm-quote';
            }
            if (/^\s*(?:[-+*]|\d+\.)\s+/.test(line)) {
              stream.match(/^\s*(?:[-+*]|\d+\.)\s+/);
              return 'nm-list';
            }
          }
          if (stream.eatSpace()) return null;

          var role = stream.match(/^:[A-Za-z0-9_-]+:`[^`]*`/);
          if (role) {
            if (/^:index:/.test(role[0])) return 'nm-index';
            if (/^:dtag:/.test(role[0])) return 'nm-dtag';
            if (/^:math:/.test(role[0])) return 'nm-math';
            return 'nm-role';
          }
          if (stream.match(/^``[^`]+``/)) return 'string';
          if (stream.match(/^\*\*[^*]+\*\*/)) return 'strong';
          if (stream.match(/^\*[^*]+\*/)) return 'em';
          stream.next();
          return null;
        }
      };
    }

    function nmMdMode(config) {
      var md = CodeMirror.getMode(config, 'markdown');
      return {
        startState: function () { return {md: CodeMirror.startState(md)}; },
        copyState: function (state) { return {md: CodeMirror.copyState(md, state.md)}; },
        token: function (stream, state) {
          if (stream.sol() && /^\s*(?:[-+*]|\d+\.)\s+/.test(stream.string)) {
            stream.match(/^\s*(?:[-+*]|\d+\.)\s+/);
            return 'nm-list';
          }
          var role = stream.match(/^:[A-Za-z0-9_-]+:`[^`]*`/);
          if (role) {
            if (/^:index:/.test(role[0])) return 'nm-index';
            if (/^:dtag:/.test(role[0])) return 'nm-dtag';
            if (/^:math:/.test(role[0])) return 'nm-math';
            return 'nm-role';
          }
          var before = stream.string.charAt(stream.pos - 1);
          if ((stream.sol() || !before || /\s/.test(before)) &&
              stream.match(/^#[^\s#][\w\u4e00-\u9fff/+.-]*/)) {
            return 'nm-dtag';
          }
          return md.token(stream, state.md);
        }
      };
    }

    if (CodeMirror.defineMode) {
      try {
        if (!CodeMirror.modes['nm-rst']) CodeMirror.defineMode('nm-rst', nmRstMode);
        if (!CodeMirror.modes['nm-md']) CodeMirror.defineMode('nm-md', nmMdMode);
      } catch (e) {}
    }

    var modeName = ext === '.md' ? 'nm-md' : (ext === '.rst' ? 'nm-rst' : null);
    var cm = CodeMirror.fromTextArea(ta, {
      lineNumbers: true,
      mode: modeName,
      theme: 'afternoon',
      indentUnit: 4,
      lineWrapping: true,
    });

    var editorHeight = Math.max(360, window.innerHeight - 220) + 'px';
    cm.setSize(null, editorHeight);

    var vimCb = document.getElementById('nm-source-vim');
    function vimKeyMapAvailable() {
      return !!(CodeMirror.keyMap && CodeMirror.keyMap.vim);
    }
    function applyVimKeyMap(useVim) {
      var on = !!(useVim && vimKeyMapAvailable());
      cm.setOption('keyMap', on ? 'vim' : 'default');
      if (vimCb) vimCb.checked = on;
      writeVimPref(on);
      window.__nmVimEnabled = on;
      try {
        document.dispatchEvent(new CustomEvent('nm-vim-pref', {detail: {on: on}}));
      } catch (e) {}
      if (typeof updateVimRuler === 'function') updateVimRuler();
      if (on) {
        try { setStatus('Vim 模式：:help 查看命令'); } catch (e) {}
      }
    }
    applyVimKeyMap(readVimPref());
    if (vimCb) {
      vimCb.addEventListener('change', function () {
        applyVimKeyMap(vimCb.checked);
      });
    }

    window.__nmCM = cm;
    window.__nmInitialSource = editorInitial;
    window.__nmDirty = false;

    var decoratedLiteralLines = [];
    var decoratedQuoteLines = [];
    var sourceDecorateTimer = null;
    function clearSourceBlockLines() {
      decoratedLiteralLines.forEach(function (handle) {
        cm.removeLineClass(handle, 'background', 'nm-source-literal-line');
      });
      decoratedQuoteLines.forEach(function (handle) {
        cm.removeLineClass(handle, 'background', 'nm-source-quote-line');
      });
      decoratedLiteralLines = [];
      decoratedQuoteLines = [];
    }
    function updateSourceBlockLines() {
      if (!cm || (ext !== '.rst' && ext !== '.md')) return;
      var literal = [];
      var quote = [];
      if (ext === '.rst') {
        var pending = false;
        var inLiteral = false;
        var literalIndent = 0;
        for (var i = 0; i < cm.lineCount(); i++) {
          var text = cm.getLine(i) || '';
          if (inLiteral) {
            if (!text.trim()) { literal.push(i); continue; }
            var indent = (text.match(/^\s*/) || [''])[0].length;
            if (indent >= literalIndent) { literal.push(i); continue; }
            inLiteral = false;
          }
          if (pending) {
            if (!text.trim()) continue;
            if (/^\s+\S/.test(text)) {
              inLiteral = true;
              literalIndent = (text.match(/^\s*/) || [''])[0].length;
              literal.push(i);
              pending = false;
              continue;
            }
            pending = false;
          }
          if (/::\s*$/.test(text)) pending = true;
          if (/^\s*\|/.test(text)) quote.push(i);
        }
      } else {
        var fence = null;
        for (var j = 0; j < cm.lineCount(); j++) {
          var lineText = cm.getLine(j) || '';
          var fenceMatch = /^\s*(```|~~~)/.test(lineText);
          if (fenceMatch) {
            literal.push(j);
            fence = fence ? null : (lineText.match(/^\s*(```|~~~)/) || ['', '```'])[1];
            continue;
          }
          if (fence) { literal.push(j); continue; }
          if (/^\s*>/.test(lineText)) quote.push(j);
        }
      }
      clearSourceBlockLines();
      decoratedLiteralLines = [];
      decoratedQuoteLines = [];
      literal.forEach(function (line) {
        decoratedLiteralLines.push(cm.addLineClass(line, 'background', 'nm-source-literal-line'));
      });
      quote.forEach(function (line) {
        decoratedQuoteLines.push(cm.addLineClass(line, 'background', 'nm-source-quote-line'));
      });
    }
    updateSourceBlockLines();
    cm.on('changes', function () {
      clearTimeout(sourceDecorateTimer);
      sourceDecorateTimer = setTimeout(updateSourceBlockLines, 120);
    });

    function recomputeDirty() {
      window.__nmDirty = cm.getValue() !== window.__nmInitialSource;
    }

    cm.on('change', function () {
      recomputeDirty();
    });

    window.addEventListener('beforeunload', function (e) {
      if (!window.__nmDirty) return;
      e.preventDefault();
      e.returnValue = '';
    });

    var sourcePanel = document.getElementById('nm-panel-source');
    function sourcePanelVisible() {
      if (!sourcePanel) return false;
      return (
        sourcePanel.classList.contains('active') ||
        (document.body.classList && document.body.classList.contains('nm-split'))
      );
    }

    var tabsLeft = document.querySelector('.nm-tabs-left');
    if (tabsLeft) {
      tabsLeft.addEventListener(
        'click',
        function (e) {
          var tab = e.target.closest && e.target.closest('.nm-tab');
          if (!tab) return;
          var name = tab.getAttribute('data-tab');
          if (!name || name === 'source') return;
          if (!sourcePanelVisible()) return;
          if (!window.__nmDirty) return;
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
          askUnsaved('切换到「' + (name === 'render' ? '渲染' : name === 'warnings' ? '诊断' : name) + '」').then(function (choice) {
            if (choice === 'save') {
              saveSource();
            } else if (choice === 'discard') {
              discardSourceChanges();
              var target = document.querySelector('.nm-tab[data-tab="' + name + '"]');
              if (target) target.click();
            }
          });
        },
        true
      );

      tabsLeft.addEventListener('click', function (e) {
        var tab = e.target.closest && e.target.closest('.nm-tab');
        if (!tab) return;
        if (tab.getAttribute('data-tab') !== 'source') return;
        scheduleRefresh(window.__nmCM);
        setTimeout(function () {
          if (window.__nmCM) window.__nmCM.focus();
        }, 0);
      });
    }

    if (sourcePanel && window.IntersectionObserver) {
      var io = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (en) {
            if (en.target !== sourcePanel) return;
            if (en.intersectionRatio <= 0) return;
            scheduleRefresh(window.__nmCM);
          });
        },
        { threshold: [0, 0.01, 1] }
      );
      io.observe(sourcePanel);
    }

    window.addEventListener('resize', function () {
      if (!sourcePanelVisible()) return;
      scheduleRefresh(window.__nmCM);
    });

    document.addEventListener('nm-layout-change', function () {
      if (!window.__nmCM) return;
      if (sourcePanelVisible()) scheduleRefresh(window.__nmCM);
    });

    var saveBtn = document.getElementById('nm-source-save');
    ensureNoteToolbarButtons();
    var statusEl = document.getElementById('nm-source-status');

    function setStatus(msg, isErr) {
      if (!statusEl) return;
      statusEl.textContent = msg || '';
      statusEl.style.color = isErr ? '#f88' : '#98c379';
    }

    function askUnsaved(action) {
      return new Promise(function (resolve) {
        var overlay = document.createElement('div');
        overlay.className = 'nm-note-overlay';
        overlay.innerHTML =
          '<div class="nm-note-dialog" role="dialog" aria-label="未保存的修改">' +
            '<div class="nm-note-head"><h2>有未保存的修改</h2>' +
              '<button type="button" class="nm-note-close" aria-label="关闭">×</button></div>' +
            '<p class="nm-import-hint">' + (action || '离开源文件') +
              '前需要处理当前修改。</p>' +
            '<div class="nm-note-actions">' +
              '<button type="button" class="nm-note-cancel">取消</button>' +
              '<button type="button" class="nm-note-danger" data-unsaved="discard">不保存退出</button>' +
              '<button type="button" class="nm-note-primary" data-unsaved="save">保存并退出</button>' +
            '</div>' +
          '</div>';
        document.body.appendChild(overlay);
        document.body.classList.add('nm-note-open');
        function done(value) {
          if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
          document.body.classList.remove('nm-note-open');
          resolve(value);
        }
        overlay.querySelector('.nm-note-close').addEventListener('click', function () { done('cancel'); });
        overlay.querySelector('.nm-note-cancel').addEventListener('click', function () { done('cancel'); });
        overlay.querySelector('[data-unsaved="discard"]').addEventListener('click', function () { done('discard'); });
        overlay.querySelector('[data-unsaved="save"]').addEventListener('click', function () { done('save'); });
        overlay.addEventListener('mousedown', function (event) {
          if (event.target === overlay) done('cancel');
        });
        overlay.addEventListener('keydown', function (event) {
          if (event.key === 'Escape') done('cancel');
        });
        var save = overlay.querySelector('[data-unsaved="save"]');
        if (save) save.focus();
      });
    }

    function discardSourceChanges() {
      if (typeof window.__nmInitialSource === 'string' && cm.getValue() !== window.__nmInitialSource) {
        cm.setValue(window.__nmInitialSource);
      }
      window.__nmDirty = false;
    }

    function saveSource(options) {
      options = options || {};
      if (!options.stay && document.body.classList.contains('nm-split')) {
        try {
          var srcScroller = cm.getScrollerElement && cm.getScrollerElement();
          var renderEl = document.getElementById('nm-panel-render');
          sessionStorage.setItem('nm-split-restore', JSON.stringify({
            sourceScroll: srcScroller ? srcScroller.scrollTop : 0,
            renderScroll: renderEl ? renderEl.scrollTop : 0,
            ts: Date.now()
          }));
        } catch (e) {}
      }
      if (options.stay) window.__nmSuppressBuildReload = true;
      setStatus('保存中…');
      fetch('/api/save_source', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json; charset=utf-8' },
        body: JSON.stringify({
          project: project,
          source_rel_path: cfg.source_rel,
          content: cm.getValue() + (initial.endsWith('\n') ? '\n' : ''),
        }),
      })
        .then(function (r) {
          if (!r.ok) {
            return r.text().then(function (t) {
              throw new Error(t || 'HTTP ' + r.status);
            });
          }
          return r.json();
        })
        .then(function (d) {
          if (d.ok) {
            window.__nmInitialSource = cm.getValue();
            window.__nmDirty = false;
            if (options.stay) {
              setStatus('已保存');
              try { cm.focus(); } catch (e) {}
              // update_file emits build_complete while the request is in
              // flight; keep the source tab open instead of reloading it.
              setTimeout(function () {
                window.__nmSuppressBuildReload = false;
              }, 3000);
              return;
            }
            window.__nmSuppressBuildReload = false;
            if (options.quit && window.nmExitSplit) window.nmExitSplit();
            switchToRenderTab();
            setStatus('已保存，正在刷新…');
            window.location.reload();
          } else {
            window.__nmSuppressBuildReload = false;
            setStatus(d.error || '保存失败', true);
          }
        })
        .catch(function (err) {
          window.__nmSuppressBuildReload = false;
          try { sessionStorage.removeItem('nm-split-restore'); } catch (e) {}
          setStatus(err && err.message ? err.message : '网络错误', true);
        });
    }

    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        saveSource();
      });
    }

    var importOverlay = null;

    function insertAssetResult(d) {
      var line = ext === '.rst' ? d.insert_rst : d.insert_markdown;
      if (!line) {
        setStatus('服务端没有返回插入片段', true);
        return false;
      }
      cm.replaceSelection(line + '\n');
      recomputeDirty();
      setStatus('已插入资源引用，请保存退出');
      return true;
    }

    function uploadPasteFile(file) {
      var fd = new FormData();
      fd.append('project', String(project));
      fd.append('source_rel_path', cfg.source_rel);
      fd.append('file', file, file.name || 'paste.png');
      setStatus('上传图片…');
      fetch('/api/paste_image', { method: 'POST', body: fd })
        .then(function (r) {
          return r.json().then(function (d) {
            if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
            return d;
          });
        })
        .then(function (d) {
          if (insertAssetResult(d)) setStatus('图片已插入，请保存退出');
        })
        .catch(function (err) {
          setStatus(err && err.message ? err.message : '上传图片失败', true);
        });
    }

    function pasteImageFromClipboard() {
      if (!navigator.clipboard || typeof navigator.clipboard.read !== 'function') {
        setStatus('浏览器不支持从剪贴板读取，请在编辑区按 Ctrl+V', true);
        return;
      }
      setStatus('读取剪贴板…');
      navigator.clipboard.read().then(function (items) {
        for (var i = 0; i < items.length; i++) {
          var types = items[i].types || [];
          for (var j = 0; j < types.length; j++) {
            if (types[j].indexOf('image/') !== 0) continue;
            return items[i].getType(types[j]).then(function (blob) {
              var f = new File([blob], 'paste' + (blob.type === 'image/jpeg' ? '.jpg' : '.png'), {
                type: blob.type,
              });
              uploadPasteFile(f);
            });
          }
        }
        setStatus('剪贴板里没有图片', true);
      }).catch(function (err) {
        setStatus('无法读取剪贴板，请在编辑区按 Ctrl+V 或使用「导入资源」', true);
      });
    }

    function ensureImportDialog() {
      if (importOverlay) return;
      importOverlay = document.createElement('div');
      importOverlay.className = 'nm-note-overlay';
      importOverlay.hidden = true;
      importOverlay.innerHTML = '<div class="nm-note-dialog" role="dialog" aria-label="导入资源">' +
        '<div class="nm-note-head"><h2>导入资源</h2>' +
        '<button type="button" class="nm-note-close" aria-label="关闭">×</button></div>' +
        '<p class="nm-import-hint">资源会保存到当前笔记目录的 <code>_static/</code>，并插入引用。</p>' +
        '<div class="nm-note-field"><label>本地文件</label>' +
        '<input type="file" id="nm-import-file"></div>' +
        '<div class="nm-note-field"><label for="nm-import-url">或资源 URL</label>' +
        '<input type="url" id="nm-import-url" placeholder="https://example.com/image.png" autocomplete="off"></div>' +
        '<div class="nm-note-error" id="nm-import-error" hidden></div>' +
        '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">取消</button>' +
        '<button type="button" class="nm-note-primary" id="nm-import-url-btn">导入 URL</button></div>' +
        '</div>';
      document.body.appendChild(importOverlay);
      importOverlay.addEventListener('mousedown', function (event) {
        if (event.target === importOverlay) closeImportDialog();
      });
      importOverlay.querySelector('.nm-note-close').addEventListener('click', closeImportDialog);
      importOverlay.querySelector('.nm-note-cancel').addEventListener('click', closeImportDialog);
      importOverlay.querySelector('#nm-import-file').addEventListener('change', function () {
        if (this.files && this.files[0]) uploadImportFile(this.files[0]);
      });
      importOverlay.querySelector('#nm-import-url-btn').addEventListener('click', importFromUrl);
      importOverlay.querySelector('#nm-import-url').addEventListener('keydown', function (event) {
        if (event.key === 'Enter') {
          event.preventDefault();
          importFromUrl();
        }
      });
    }

    function setImportError(text) {
      var err = importOverlay && importOverlay.querySelector('#nm-import-error');
      if (!err) return;
      err.textContent = text || '';
      err.hidden = !text;
    }

    function closeImportDialog() {
      if (!importOverlay) return;
      importOverlay.hidden = true;
      document.body.classList.remove('nm-note-open');
    }

    function openImportDialog() {
      ensureImportDialog();
      importOverlay.hidden = false;
      document.body.classList.add('nm-note-open');
      setImportError('');
      var file = importOverlay.querySelector('#nm-import-file');
      if (file) file.value = '';
      var url = importOverlay.querySelector('#nm-import-url');
      if (url) url.value = '';
      setTimeout(function () { if (url) url.focus(); }, 0);
    }

    var referenceOverlay = null;
    var referenceItems = [];

    function refEncodePath(path) {
      return String(path || '').split('/').map(encodeURIComponent).join('/');
    }

    function refFormatSize(size) {
      size = Number(size) || 0;
      if (size < 1024) return size + ' B';
      if (size < 1024 * 1024) return (size / 1024).toFixed(1) + ' KB';
      return (size / 1024 / 1024).toFixed(1) + ' MB';
    }

    function referenceRelative(sourceRel, assetRel) {
      var from = String(sourceRel || '').split('/').slice(0, -1);
      var to = String(assetRel || '').split('/');
      var common = 0;
      while (common < from.length && common < to.length && from[common] === to[common]) common++;
      var out = [];
      for (var i = common; i < from.length; i++) out.push('..');
      return out.concat(to.slice(common)).join('/');
    }

    function referenceScope(item) {
      var scope = referenceOverlay.querySelector('#nm-reference-scope').value;
      var source = String(cfg.source_rel || '').replace(/\\/g, '/');
      var dir = source.indexOf('/') >= 0 ? source.slice(0, source.lastIndexOf('/')) : '';
      var staticPrefix = (dir ? dir + '/' : '') + '_static/';
      if (scope === 'static') return item.path.indexOf(staticPrefix) === 0;
      if (scope === 'subtree') {
        if (!dir) return true;
        return item.path === dir || item.path.indexOf(dir + '/') === 0;
      }
      if (scope === 'orphan') return !Number(item.reference_count || 0);
      return true;
    }

    function referenceGlobMatch(path, query) {
      if (!query) return true;
      if (!/[*?[{]/.test(query)) {
        return path.toLowerCase().indexOf(query.toLowerCase()) >= 0;
      }
      var pattern = query.replace(/\\/g, '/');
      var out = '^';
      function escapeChar(ch) {
        return /[.+^${}()|[\]\\]/.test(ch) ? '\\' + ch : ch;
      }
      for (var i = 0; i < pattern.length; i++) {
        var ch = pattern[i];
        if (ch === '*') {
          out += '.*';
        } else if (ch === '?') {
          out += '.';
        } else if (ch === '[') {
          var close = pattern.indexOf(']', i + 1);
          if (close < 0) {
            out += '\\[';
          } else {
            var body = pattern.slice(i + 1, close);
            if (body.indexOf('|') >= 0) {
              out += '(?:' + body.split('|').map(function (part) {
                return part.split('').map(escapeChar).join('');
              }).join('|') + ')';
            } else {
              out += '[' + body.replace(/\\/g, '\\\\') + ']';
            }
            i = close;
          }
        } else if (ch === '{') {
          var braceClose = pattern.indexOf('}', i + 1);
          if (braceClose < 0) {
            out += '\\{';
          } else {
            out += '(?:' + pattern.slice(i + 1, braceClose).split(',').map(function (part) {
              return part.split('').map(escapeChar).join('');
            }).join('|') + ')';
            i = braceClose;
          }
        } else {
          out += escapeChar(ch);
        }
      }
      out += '$';
      try {
        return new RegExp(out, 'i').test(path);
      } catch (e) {
        return path.toLowerCase().indexOf(query.toLowerCase()) >= 0;
      }
    }

    function renderReferenceList() {
      if (!referenceOverlay) return;
      var query = String(referenceOverlay.querySelector('#nm-reference-search').value || '')
        .trim().toLowerCase();
      var list = referenceOverlay.querySelector('#nm-reference-list');
      var summary = referenceOverlay.querySelector('#nm-reference-summary');
      var insert = referenceOverlay.querySelector('#nm-reference-insert');
      list.textContent = '';
      var visible = referenceItems.filter(function (item) {
        return referenceScope(item) && referenceGlobMatch(item.path, query);
      });
      if (!visible.length) {
        list.textContent = '没有匹配的资源。';
        list.className = 'nm-reference-list nm-assets-empty';
      } else {
        list.className = 'nm-reference-list';
      }
      visible.forEach(function (item) {
        var row = document.createElement('label');
        row.className = 'nm-asset-item';
        var cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.className = 'nm-reference-check';
        cb.value = item.path;
        var img = document.createElement('img');
        img.loading = 'lazy';
        img.alt = '';
        img.src = '/p/' + project + '/' + refEncodePath(item.path);
        img.addEventListener('error', function () { img.style.display = 'none'; });
        var main = document.createElement('div');
        main.className = 'nm-asset-main';
        var path = document.createElement('div');
        path.className = 'nm-asset-path';
        path.textContent = item.path;
        var meta = document.createElement('div');
        meta.className = 'nm-asset-size';
        var refs = Number(item.reference_count || 0);
        meta.textContent = (refs ? '引用 ' + refs + ' 篇' : '未引用') +
          ' · ' + refFormatSize(item.size || 0);
        main.appendChild(path);
        main.appendChild(meta);
        row.appendChild(cb);
        row.appendChild(img);
        row.appendChild(main);
        list.appendChild(row);
      });
      var n = list.querySelectorAll('.nm-reference-check').length;
      summary.textContent = '可选 ' + n + ' 张 · 当前目录 _static 优先';
      insert.disabled = n === 0;
    }

    function closeReferenceDialog() {
      if (!referenceOverlay) return;
      referenceOverlay.hidden = true;
      document.body.classList.remove('nm-note-open');
    }

    function openReferenceDialog() {
      if (ext !== '.md' && ext !== '.rst') {
        setStatus('只有 Markdown/reST 笔记可以插入图片引用', true);
        return;
      }
      if (!referenceOverlay) {
        referenceOverlay = document.createElement('div');
        referenceOverlay.className = 'nm-note-overlay';
        referenceOverlay.hidden = true;
        referenceOverlay.innerHTML = '<div class="nm-note-dialog nm-reference-dialog" role="dialog" aria-label="引用资源">' +
          '<div class="nm-note-head"><h2>引用资源</h2>' +
          '<button type="button" class="nm-note-close" aria-label="关闭">×</button></div>' +
          '<p class="nm-import-hint">从工程已有资源中选择；插入后会变成当前笔记的图片引用。</p>' +
          '<div class="nm-reference-filters">' +
          '<select id="nm-reference-scope">' +
          '<option value="static">当前目录 _static</option>' +
          '<option value="subtree">当前目录及子目录</option>' +
          '<option value="orphan">未引用资源</option>' +
          '<option value="all">全部资源</option>' +
          '</select>' +
          '<input id="nm-reference-search" type="search" placeholder="过滤路径（支持 *.png / *.[jpg|png] / *.{jpg,png}）" autocomplete="off">' +
          '</div>' +
          '<div class="nm-assets-summary" id="nm-reference-summary"></div>' +
          '<div class="nm-reference-list" id="nm-reference-list">正在加载…</div>' +
          '<div class="nm-note-error" id="nm-reference-error" hidden></div>' +
          '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">取消</button>' +
          '<button type="button" class="nm-note-primary" id="nm-reference-insert" disabled>确定（插入引用）</button></div>' +
          '</div>';
        document.body.appendChild(referenceOverlay);
        referenceOverlay.addEventListener('mousedown', function (event) {
          if (event.target === referenceOverlay) closeReferenceDialog();
        });
        referenceOverlay.querySelector('.nm-note-close').addEventListener('click', closeReferenceDialog);
        referenceOverlay.querySelector('.nm-note-cancel').addEventListener('click', closeReferenceDialog);
        referenceOverlay.querySelector('#nm-reference-scope').addEventListener('change', renderReferenceList);
        referenceOverlay.querySelector('#nm-reference-search').addEventListener('input', renderReferenceList);
        referenceOverlay.querySelector('#nm-reference-insert').addEventListener('click', insertReferenceSelection);
      }
      referenceOverlay.hidden = false;
      document.body.classList.add('nm-note-open');
      var list = referenceOverlay.querySelector('#nm-reference-list');
      var err = referenceOverlay.querySelector('#nm-reference-error');
      err.hidden = true;
      list.textContent = '正在加载…';
      fetch('/api/list_assets', {
        method: 'POST',
        headers: {'Content-Type': 'application/json; charset=utf-8'},
        body: JSON.stringify({project: project})
      }).then(function (r) {
        return r.json().then(function (d) {
          if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
          return d;
        });
      }).then(function (data) {
        referenceItems = (data.items || []).slice();
        renderReferenceList();
      }).catch(function (e) {
        list.textContent = '无法加载资源。';
        err.textContent = e && e.message ? e.message : '加载失败';
        err.hidden = false;
      });
    }

    function insertReferenceSelection() {
      if (!referenceOverlay) return;
      var checked = referenceOverlay.querySelectorAll('.nm-reference-check:checked');
      if (!checked.length) return;
      var blocks = [];
      checked.forEach(function (cb) {
        var rel = referenceRelative(cfg.source_rel, cb.value);
        if (ext === '.rst') blocks.push('.. image:: ' + rel);
        else blocks.push('![' + (cb.value.split('/').pop() || '') + '](' + rel + ')');
      });
      cm.replaceSelection(blocks.join('\n\n') + '\n');
      recomputeDirty();
      closeReferenceDialog();
      setStatus('已插入 ' + blocks.length + ' 条图片引用，请保存退出');
    }

    function finishImport(d) {
      if (!d.ok) {
        setImportError(d.error || '导入失败');
        return;
      }
      if (!insertAssetResult(d)) {
        setImportError('服务端没有返回插入片段');
        return;
      }
      closeImportDialog();
    }

    function uploadImportFile(file) {
      if (!importOverlay) return;
      setImportError('');
      var fd = new FormData();
      fd.append('project', String(project));
      fd.append('source_rel_path', cfg.source_rel);
      fd.append('file', file, file.name || 'resource');
      setStatus('导入资源…');
      fetch('/api/import_asset', { method: 'POST', body: fd })
        .then(function (r) {
          return r.json().then(function (d) {
            if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
            return d;
          });
        })
        .then(finishImport)
        .catch(function (err) {
          setImportError(err && err.message ? err.message : '导入失败');
        });
    }

    function importFromUrl() {
      var urlInput = importOverlay && importOverlay.querySelector('#nm-import-url');
      if (!urlInput) return;
      var url = String(urlInput.value || '').trim();
      if (!url) {
        setImportError('请输入资源 URL');
        urlInput.focus();
        return;
      }
      setImportError('');
      var btn = importOverlay.querySelector('#nm-import-url-btn');
      btn.disabled = true;
      setStatus('下载资源…');
      fetch('/api/import_url', {
        method: 'POST',
        headers: {'Content-Type': 'application/json; charset=utf-8'},
        body: JSON.stringify({
          project: project,
          source_rel_path: cfg.source_rel,
          url: url,
        }),
      })
        .then(function (r) {
          return r.json().then(function (d) {
            if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
            return d;
          });
        })
        .then(finishImport)
        .catch(function (err) {
          setImportError(err && err.message ? err.message : '导入 URL 失败');
        })
        .finally(function () { btn.disabled = false; });
    }

    var pasteImageBtn = document.getElementById('nm-source-paste-image');
    if (pasteImageBtn) {
      pasteImageBtn.addEventListener('click', pasteImageFromClipboard);
    }
    var importBtn = document.getElementById('nm-source-import');
    if (importBtn) {
      importBtn.addEventListener('click', openImportDialog);
    }
    var referenceBtn = document.getElementById('nm-source-reference');
    if (referenceBtn) {
      referenceBtn.addEventListener('click', openReferenceDialog);
    }

    function switchToRenderTab() {
      document.querySelectorAll('.nm-tab').forEach(function (t) {
        t.classList.remove('active');
      });
      document.querySelectorAll('.nm-tab-panel').forEach(function (p) {
        p.classList.remove('active');
      });
      var renderTab = document.querySelector('.nm-tab[data-tab="render"]');
      var renderPanel = document.getElementById('nm-panel-render');
      if (renderTab) renderTab.classList.add('active');
      if (renderPanel) renderPanel.classList.add('active');
    }

    function quitToRender() {
      if (!window.__nmDirty) {
        if (window.nmExitSplit) window.nmExitSplit();
        switchToRenderTab();
        return;
      }
      askUnsaved('返回「渲染」').then(function (choice) {
        if (choice === 'save') {
          saveSource();
        } else if (choice === 'discard') {
          discardSourceChanges();
          if (window.nmExitSplit) window.nmExitSplit();
          switchToRenderTab();
        }
      });
    }

    if (CodeMirror.Vim && typeof CodeMirror.Vim.defineEx === 'function') {
      // Ex commands are global to CodeMirror.Vim.  Wrap defineEx so a
      // CodeMirror instance can carry its own local Ex command scope (the
      // Mermaid dialog does).  Without this, :q in a nested editor would run
      // the note-level quit command.
      if (!CodeMirror.Vim.__nmScopedEx) {
        var nmOriginalDefineEx = CodeMirror.Vim.defineEx;
        CodeMirror.Vim.defineEx = function (name, prefix, func) {
          return nmOriginalDefineEx.call(CodeMirror.Vim, name, prefix, function (cm, params) {
            var local = cm && cm.__nmMermaidEditor;
            if (local) {
              if (name === 'quit') {
                local.close();
                return;
              }
              if (name === 'wq' || name === 'x') {
                local.apply();
                return;
              }
              if (name === 'help' || name === 'vimhelp') {
                local.message('Mermaid 编辑框：:w 应用并关闭，:q 关闭，Esc 返回源码');
                return;
              }
              local.message('Mermaid 编辑框中不可用：:' + (prefix || name));
              return;
            }
            return func.apply(this, arguments);
          });
        };
        CodeMirror.Vim.__nmScopedEx = true;
      }
      var VIM_SETTINGS_KEY = 'nm-vim-settings';
      var vimSettings = {tw: 80, sw: 4, ai: true, colorscheme: 'afternoon'};
      try {
        var savedVimSettings = JSON.parse(localStorage.getItem(VIM_SETTINGS_KEY) || '{}');
        if (savedVimSettings && typeof savedVimSettings === 'object') {
          if (savedVimSettings.tw) vimSettings.tw = parseInt(savedVimSettings.tw, 10) || 80;
          if (savedVimSettings.sw) vimSettings.sw = parseInt(savedVimSettings.sw, 10) || 4;
          if (typeof savedVimSettings.ai === 'boolean') vimSettings.ai = savedVimSettings.ai;
          if (['morning', 'afternoon', 'evening'].indexOf(savedVimSettings.colorscheme) >= 0) {
            vimSettings.colorscheme = savedVimSettings.colorscheme;
          }
        }
      } catch (e) {}
      function persistVimSettings() {
        try { localStorage.setItem(VIM_SETTINGS_KEY, JSON.stringify(vimSettings)); } catch (e) {}
      }
      function applyVimSettings(editor) {
        if (!editor) return;
        editor.setOption('indentUnit', vimSettings.sw);
        editor.setOption('tabSize', vimSettings.sw);
        editor.setOption('smartIndent', !!vimSettings.ai);
        editor.setOption('theme', vimSettings.colorscheme);
      }
      function isCjkChar(ch) {
        return !!ch && /[\u3400-\u9fff\uf900-\ufaff]/.test(ch);
      }
      function charDisplayWidth(ch) {
        if (!ch) return 0;
        var code = ch.codePointAt(0);
        // Vim textwidth counts display cells: CJK/fullwidth characters are 2.
        if (code >= 0x1100 && (
            code <= 0x115f || code === 0x2329 || code === 0x232a ||
            (code >= 0x2e80 && code <= 0xa4cf && code !== 0x303f) ||
            (code >= 0xac00 && code <= 0xd7a3) ||
            (code >= 0xf900 && code <= 0xfaff) ||
            (code >= 0xfe10 && code <= 0xfe19) ||
            (code >= 0xfe30 && code <= 0xfe6f) ||
            (code >= 0xff00 && code <= 0xff60) ||
            (code >= 0xffe0 && code <= 0xffe6) ||
            (code >= 0x1f300 && code <= 0x1faff)
        )) return 2;
        return 1;
      }
      function displayWidth(text) {
        var width = 0;
        for (var i = 0; i < text.length; i++) {
          width += charDisplayWidth(text.charAt(i));
        }
        return width;
      }
      function joinParagraphLines(lines) {
        var out = '';
        for (var i = 0; i < lines.length; i++) {
          var line = lines[i].trim();
          if (!line) continue;
          if (!out) {
            out = line;
          } else if (isCjkChar(out.slice(-1)) || isCjkChar(line.charAt(0))) {
            out += line;
          } else {
            out += ' ' + line;
          }
        }
        return out;
      }
      function formatVimText(text, width) {
        var lines = String(text || '').split('\n');
        // Do not silently corrupt structured markup: headings, lists,
        // tables, code fences, reST directives/fields.
        for (var i = 0; i < lines.length; i++) {
          var t = lines[i].trim();
          if (/^(```|~~~|\||#|[-*+]\s|\d+\.\s|>|\.\.\s|:[A-Za-z])/.test(t)) return text;
        }
        var out = [];
        var paragraph = [];
        function flush() {
          if (!paragraph.length) return;
          var indent = (paragraph[0].match(/^\s*/) || [''])[0];
          var joined = joinParagraphLines(paragraph);
          var tokens = joined.match(/[A-Za-z0-9_]+|[\u3400-\u9fff\uf900-\ufaff]|[^\sA-Za-z0-9_\u3400-\u9fff\uf900-\ufaff]+/g) || [];
          var line = indent;
          var prev = '';
          tokens.forEach(function (token) {
            var needsSpace = line.trim() && prev && /[A-Za-z0-9_]$/.test(prev) && /^[A-Za-z0-9_]/.test(token);
            var candidate = line + (needsSpace ? ' ' : '') + token;
            if (displayWidth(candidate) > width && line.trim()) {
              out.push(line.replace(/\s+$/, ''));
              line = indent + token;
            } else {
              line = candidate;
            }
            prev = token.slice(-1);
          });
          if (line.trim()) out.push(line.replace(/\s+$/, ''));
          paragraph = [];
        }
        lines.forEach(function (raw) {
          if (!raw.trim()) {
            flush();
            out.push('');
          } else {
            paragraph.push(raw);
          }
        });
        flush();
        return out.join('\n');
      }
      var GQ_KIND_LABELS = {
        paragraph: '普通段落',
        list: '列表',
        quote: '引用',
        'line-block': '行块',
        literal: '裸文本',
        table: '表格',
        keep: '保持原样'
      };

      function gqSplitLines(text) {
        return String(text || '').replace(/\r\n?/g, '\n').split('\n');
      }

      function gqJoinLines(lines) {
        var out = '';
        lines.forEach(function (line) {
          line = String(line || '').trim();
          if (!line) return;
          if (!out) out = line;
          else if (isCjkChar(out.slice(-1)) || isCjkChar(line.charAt(0))) out += line;
          else out += ' ' + line;
        });
        return out;
      }

      function gqTokenize(text) {
        return text.match(/[A-Za-z0-9_]+|[\u3400-\u9fff\uf900-\ufaff]|[^\sA-Za-z0-9_\u3400-\u9fff\uf900-\ufaff]+/g) || [];
      }

      function gqWrap(text, width, firstPrefix, restPrefix) {
        var tokens = gqTokenize(String(text || '').trim());
        if (!tokens.length) return [firstPrefix.replace(/\s+$/, '')];
        var lines = [];
        var line = firstPrefix;
        var prev = '';
        var has = false;
        tokens.forEach(function (token) {
          var needsSpace = has && prev && /[A-Za-z0-9_]$/.test(prev) &&
            /^[A-Za-z0-9_]/.test(token);
          var candidate = line + (needsSpace ? ' ' : '') + token;
          if (has && displayWidth(candidate) > width) {
            lines.push(line.replace(/\s+$/, ''));
            line = restPrefix + token;
            has = true;
          } else {
            line = candidate;
            has = true;
          }
          prev = token.slice(-1);
        });
        if (has) lines.push(line.replace(/\s+$/, ''));
        return lines.length ? lines : [firstPrefix.replace(/\s+$/, '')];
      }

      function gqFormatParagraph(text, width) {
        var lines = gqSplitLines(text);
        var out = [];
        var group = [];
        function flush() {
          if (!group.length) return;
          var indent = (group[0].match(/^\s*/) || [''])[0];
          var wrapped = gqWrap(gqJoinLines(group), width, indent, indent);
          wrapped.forEach(function (line) { out.push(line); });
          group = [];
        }
        lines.forEach(function (line) {
          if (!line.trim()) { flush(); out.push(''); }
          else group.push(line);
        });
        flush();
        return out.join('\n');
      }

      function gqListMarker(line) {
        var match = /^(\s*)([-+*]|\d+\.)(\s+)(.*)$/.exec(line);
        if (!match) return null;
        return {
          indent: match[1],
          marker: match[2],
          firstPrefix: match[1] + match[2] + ' ',
          content: match[4]
        };
      }

      function gqFormatList(text, width) {
        var lines = gqSplitLines(text);
        var out = [];
        var item = null;
        function flushItem() {
          if (!item) return;
          var restPrefix = ' '.repeat(displayWidth(item.firstPrefix));
          item.paragraphs.forEach(function (paragraph, index) {
            if (!paragraph.length) return;
            if (index > 0) out.push('');
            var firstPrefix = index === 0 ? item.firstPrefix : restPrefix;
            var wrapped = gqWrap(gqJoinLines(paragraph), width, firstPrefix, restPrefix);
            wrapped.forEach(function (line) { out.push(line); });
          });
          item = null;
        }
        lines.forEach(function (line) {
          var marker = gqListMarker(line);
          if (marker) {
            var pending = item && item.pendingBlank;
            flushItem();
            if (pending) out.push('');
            item = {
              firstPrefix: marker.firstPrefix,
              pendingBlank: false,
              paragraphs: [[marker.content]]
            };
            return;
          }
          if (!line.trim()) {
            if (item) item.pendingBlank = true;
            else out.push('');
            return;
          }
          if (!item) {
            out.push(line);
            return;
          }
          var indent = (line.match(/^\s*/) || [''])[0].length;
          if (item.pendingBlank && indent < displayWidth(item.firstPrefix)) {
            // A non-indented paragraph ends the list item.
            flushItem();
            out.push('');
            out.push(line);
            return;
          }
          if (item.pendingBlank) {
            item.paragraphs.push([]);
            item.pendingBlank = false;
          }
          item.paragraphs[item.paragraphs.length - 1].push(line);
        });
        flushItem();
        return out.join('\n');
      }

      function gqStripPrefixedLines(text, prefixRe) {
        var lines = gqSplitLines(text);
        var prefixes = [];
        var contents = [];
        for (var i = 0; i < lines.length; i++) {
          var match = prefixRe.exec(lines[i]);
          if (!match) {
            if (!lines[i].trim()) {
              prefixes.push('');
              contents.push('');
              continue;
            }
            // Quote/line-block continuation lines may be written without the
            // prefix; normalize them under the prefix found on the first line.
            prefixes.push('');
            contents.push(lines[i].trim());
            continue;
          }
          prefixes.push(match[1]);
          contents.push(lines[i].slice(match[0].length));
        }
        return {prefix: prefixes[0] || '', contents: contents};
      }

      function gqFormatPrefixed(text, width, prefixRe) {
        var parsed = gqStripPrefixedLines(text, prefixRe);
        if (!parsed) return text;
        var prefix = parsed.prefix;
        var restPrefix = prefix;
        var out = [];
        var group = [];
        function flush() {
          if (!group.length) return;
          gqWrap(gqJoinLines(group), width, prefix, restPrefix).forEach(function (line) {
            out.push(line);
          });
          group = [];
        }
        parsed.contents.forEach(function (line) {
          if (!line.trim()) { flush(); out.push(''); }
          else group.push(line);
        });
        flush();
        return out.join('\n');
      }

      function gqFormatLiteral(text, width) {
        var lines = gqSplitLines(text);
        var out = [];
        var group = [];
        var indent = '';
        for (var i = 0; i < lines.length; i++) {
          if (lines[i].trim()) { indent = (lines[i].match(/^\s*/) || [''])[0]; break; }
        }
        function flush() {
          if (!group.length) return;
          gqWrap(gqJoinLines(group), width, indent, indent).forEach(function (line) {
            out.push(line);
          });
          group = [];
        }
        lines.forEach(function (line) {
          if (!line.trim()) { flush(); out.push(''); }
          else group.push(line);
        });
        flush();
        return out.join('\n');
      }

      function gqSplitTableRow(line) {
        var trimmed = String(line || '').trim();
        if (trimmed.indexOf('|') < 0) return null;
        var leading = trimmed.charAt(0) === '|';
        var trailing = trimmed.charAt(trimmed.length - 1) === '|';
        var body = trimmed;
        if (leading) body = body.slice(1);
        if (trailing) body = body.slice(0, -1);
        return {
          leading: leading,
          trailing: trailing,
          cells: body.split(/(?<!\\)\|/).map(function (cell) { return cell.trim(); })
        };
      }

      function gqFormatRstTable(text, width) {
        var lines = gqSplitLines(text);
        var lead = 0, trail = 0;
        while (lead < lines.length && !lines[lead].trim()) lead++;
        while (trail < lines.length - lead && !lines[lines.length - 1 - trail].trim()) trail++;
        lines = lines.slice(lead, lines.length - trail);
        if (lines.length < 3) return null;
        var borderRe = /^\s*\+(?:[-=]+\+)+\s*$/;
        if (!borderRe.test(lines[0])) return null;
        function splitBorder(line) {
          var trimmed = line.trim();
          return trimmed.slice(1, -1).split('+').map(function (part) { return part.length; });
        }
        function splitCells(line) {
          var trimmed = line.trim();
          if (!/^\|.*\|$/.test(trimmed)) return null;
          return trimmed.slice(1, -1).split('|').map(function (cell) { return cell.trim(); });
        }
        var firstWidths = splitBorder(lines[0]);
        var tableRows = [];
        for (var i = 0; i < lines.length; i++) {
          var line = lines[i];
          if (!line.trim()) return null;
          if (borderRe.test(line)) {
            var lens = splitBorder(line);
            if (lens.length !== firstWidths.length) return null;
            tableRows.push({border: true, char: line.trim().indexOf('=') >= 0 ? '=' : '-', lens: lens});
          } else {
            var cells = splitCells(line);
            if (!cells || cells.length !== firstWidths.length) return null;
            tableRows.push({border: false, cells: cells});
          }
        }
        if (!tableRows.some(function (row) { return row.border; })) return null;
        var widths = firstWidths.map(function (len) { return Math.max(3, len); });
        tableRows.forEach(function (row) {
          if (row.border) return;
          row.cells.forEach(function (cell, index) {
            widths[index] = Math.max(widths[index], displayWidth(cell) + 2);
          });
        });
        function padCell(cell, field) {
          var gap = Math.max(0, field - displayWidth(cell));
          return cell + ' '.repeat(gap);
        }
        return '\n'.repeat(lead) + tableRows.map(function (row) {
          if (row.border) {
            return '+' + widths.map(function (w) { return row.char.repeat(w); }).join('+') + '+';
          }
          return '| ' + row.cells.map(function (cell, index) {
            return padCell(cell, widths[index] - 2);
          }).join(' | ') + ' |';
        }).join('\n') + '\n'.repeat(trail);
      }

      function gqFormatTable(text, width) {
        var lines = gqSplitLines(text);
        var lead = 0, trail = 0;
        while (lead < lines.length && !lines[lead].trim()) lead++;
        while (trail < lines.length - lead && !lines[lines.length - 1 - trail].trim()) trail++;
        lines = lines.slice(lead, lines.length - trail);
        if (lines.length < 2) return null;
        var rows = lines.map(gqSplitTableRow);
        for (var i = 0; i < rows.length; i++) if (!rows[i]) return null;
        var columns = rows[0].cells.length;
        if (columns < 1 || rows.some(function (row) { return row.cells.length !== columns; })) return null;
        var delimiter = rows[1].cells;
        var aligns = [];
        for (var j = 0; j < columns; j++) {
          if (!/^:?-{3,}:?$/.test(delimiter[j])) return null;
          aligns.push(
            delimiter[j].charAt(0) === ':' && delimiter[j].slice(-1) === ':' ? 'center' :
            delimiter[j].charAt(0) === ':' ? 'left' :
            delimiter[j].slice(-1) === ':' ? 'right' : 'left'
          );
        }
        var widths = [];
        for (var c = 0; c < columns; c++) {
          var w = 3;
          rows.forEach(function (row) { w = Math.max(w, displayWidth(row.cells[c])); });
          widths.push(w);
        }
        function pad(value, widthValue, align) {
          var gap = Math.max(0, widthValue - displayWidth(value));
          if (align === 'right') return ' '.repeat(gap) + value;
          if (align === 'center') {
            var left = Math.floor(gap / 2);
            return ' '.repeat(left) + value + ' '.repeat(gap - left);
          }
          return value + ' '.repeat(gap);
        }
        function renderRow(row) {
          var cells = row.cells.map(function (cell, index) {
            return pad(cell, widths[index], aligns[index]);
          });
          return (row.leading ? '| ' : '') + cells.join(' | ') + (row.trailing ? ' |' : '');
        }
        var out = rows.map(function (row, index) {
          if (index === 1) {
            return (row.leading ? '| ' : '') + delimiter.map(function (cell, index2) {
              var w = widths[index2];
              var left = aligns[index2] === 'left' || aligns[index2] === 'center' ? ':' : '-';
              var right = aligns[index2] === 'right' || aligns[index2] === 'center' ? ':' : '-';
              return left + '-'.repeat(Math.max(1, w - 2)) + right;
            }).join(' | ') + (row.trailing ? ' |' : '');
          }
          return renderRow(row);
        });
        return '\n'.repeat(lead) + out.join('\n') + '\n'.repeat(trail);
      }

      function gqClassify(text) {
        var lines = gqSplitLines(text);
        var nonblank = lines.filter(function (line) { return line.trim(); });
        if (!nonblank.length) return {kind: 'keep', candidates: ['keep']};
        var first = nonblank[0];
        if (nonblank.some(function (line) {
              return /^\s*(```|~~~)/.test(line) || /^\s*\.\.\s+/.test(line) ||
                /^\s*#{1,6}\s+/.test(line);
            })) {
          return {kind: 'keep', candidates: ['keep']};
        }
        if (ext === '.rst') {
          for (var h = 0; h < lines.length - 1; h++) {
            if (lines[h].trim() && nmRstAdornment(lines[h + 1])) {
              return {kind: 'keep', candidates: ['keep']};
            }
          }
        }
        if (/^\s*>/.test(first)) {
          return {kind: 'quote', candidates: ['quote']};
        }
        if (ext === '.rst' && /^\s*\|/.test(first)) {
          return {kind: 'line-block', candidates: ['line-block']};
        }
        if (gqListMarker(first)) {
          return {kind: 'list', candidates: ['list']};
        }
        if (ext === '.rst' && nonblank.some(function (line) {
              return /^\s*\+(?:[-=]+\+)+\s*$/.test(line);
            })) {
          var rstTable = gqFormatRstTable(text, vimSettings.tw);
          if (rstTable !== null) return {kind: 'table', candidates: ['table']};
          return {kind: 'keep', candidates: ['keep']};
        }
        if (ext === '.md' && nonblank.some(function (line) { return line.indexOf('|') >= 0; })) {
          var table = gqFormatTable(text, vimSettings.tw);
          if (table !== null) return {kind: 'table', candidates: ['table']};
          return {kind: 'paragraph', ambiguous: true,
            candidates: ['table', 'paragraph', 'keep']};
        }
        if (nonblank.every(function (line) { return /^\s+\S/.test(line); })) {
          return {kind: 'paragraph', ambiguous: true,
            candidates: ['literal', 'paragraph', 'keep']};
        }
        return {kind: 'paragraph', candidates: ['paragraph']};
      }

      function gqFormatAs(text, kind, width) {
        if (kind === 'keep') return text;
        if (kind === 'list') return gqFormatList(text, width);
        if (kind === 'quote') return gqFormatPrefixed(text, width, /^(\s*>\s?)/);
        if (kind === 'line-block') return gqFormatPrefixed(text, width, /^(\s*\|\s?)/);
        if (kind === 'literal') return gqFormatLiteral(text, width);
        if (kind === 'table') {
          var table = ext === '.rst' ? gqFormatRstTable(text, width) : gqFormatTable(text, width);
          return table === null ? text : table;
        }
        return gqFormatParagraph(text, width);
      }

      function gqShowDialog(from, to, text, candidates) {
        var overlay = document.createElement('div');
        overlay.className = 'nm-note-overlay';
        var labels = candidates.map(function (kind, index) {
          return '<button type="button" class="nm-gq-choice" data-kind="' + kind +
            '" data-index="' + index + '">' + (index + 1) + '. ' +
            (GQ_KIND_LABELS[kind] || kind) + '</button>';
        }).join('');
        overlay.innerHTML =
          '<div class="nm-note-dialog nm-gq-dialog" role="dialog" aria-label="选择格式化方式">' +
            '<div class="nm-note-head"><h2>选择格式化方式</h2>' +
              '<button type="button" class="nm-note-close" aria-label="关闭">×</button></div>' +
            '<p class="nm-import-hint">源文本有歧义，请选择目标格式，或保持原样。</p>' +
            '<div class="nm-gq-choices">' + labels + '</div>' +
            '<div class="nm-gq-preview">' +
              '<div><h3>原始</h3><pre class="nm-gq-original"></pre></div>' +
              '<div><h3>格式化</h3><pre class="nm-gq-result"></pre></div>' +
            '</div>' +
            '<div class="nm-note-actions">' +
              '<button type="button" class="nm-note-cancel">取消</button>' +
              '<button type="button" class="nm-note-primary" id="nm-gq-apply" disabled>应用</button>' +
            '</div>' +
          '</div>';
        document.body.appendChild(overlay);
        document.body.classList.add('nm-note-open');
        overlay.querySelector('.nm-gq-original').textContent = text;
        overlay.querySelector('.nm-gq-result').textContent = text;
        var selected = null;
        var apply = overlay.querySelector('#nm-gq-apply');
        overlay.querySelectorAll('.nm-gq-choice').forEach(function (button) {
          button.addEventListener('click', function () {
            selected = button.getAttribute('data-kind');
            overlay.querySelectorAll('.nm-gq-choice').forEach(function (b) {
              b.classList.toggle('active', b === button);
            });
            var result = gqFormatAs(text, selected, vimSettings.tw);
            overlay.querySelector('.nm-gq-result').textContent = result;
            apply.disabled = !selected;
          });
        });
        function close() {
          document.removeEventListener('keydown', onKey, true);
          if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
          document.body.classList.remove('nm-note-open');
          cm.focus();
        }
        function onKey(event) {
          if (event.key === 'Escape') {
            event.preventDefault();
            close();
            return;
          }
          if (event.key === 'Enter' && !apply.disabled) {
            event.preventDefault();
            apply.click();
            return;
          }
          var index = parseInt(event.key, 10);
          if (index >= 1 && index <= candidates.length) {
            event.preventDefault();
            var button = overlay.querySelector('.nm-gq-choice[data-index="' + (index - 1) + '"]');
            if (button) button.click();
          }
        }
        document.addEventListener('keydown', onKey, true);
        overlay.querySelector('.nm-note-close').addEventListener('click', close);
        overlay.querySelector('.nm-note-cancel').addEventListener('click', close);
        overlay.addEventListener('mousedown', function (event) {
          if (event.target === overlay) close();
        });
        apply.addEventListener('click', function () {
          if (!selected) return close();
          var result = gqFormatAs(text, selected, vimSettings.tw);
          if (result !== text) {
            cm.replaceRange(result, from, to);
            setStatus('gq: 已格式化 ' + (GQ_KIND_LABELS[selected] || selected));
          } else {
            setStatus('gq: 无需修改');
          }
          close();
        });
        overlay.tabIndex = -1;
        overlay.focus();
      }

      var gqAutoWrapping = false;

      function autoWrapLine(cm, change) {
        if (gqAutoWrapping || !change || !change.origin || change.origin.indexOf('+input') !== 0) return;
        if (cm.state.vim && !cm.state.vim.insertMode) return;
        var cursor = cm.getCursor();
        var line = cm.getLine(cursor.line) || '';
        if (cursor.ch < line.length || !line.trim()) return;
        if (displayWidth(line) <= vimSettings.tw) return;
        var trimmed = line.trim();
        if (/^(#|```|~~~|\.\.\s|:[A-Za-z0-9_-]+:)/.test(trimmed)) return;
        if (ext === '.md' && trimmed.indexOf('|') >= 0) return;
        var info = gqClassify(line);
        if (info.ambiguous || ['paragraph', 'list', 'quote', 'line-block'].indexOf(info.kind) < 0) return;
        var formatted = gqFormatAs(line, info.kind, vimSettings.tw);
        if (formatted === line || formatted.indexOf('\n') < 0) return;
        gqAutoWrapping = true;
        try {
          cm.replaceRange(formatted, {line: cursor.line, ch: 0},
            {line: cursor.line, ch: line.length});
          var parts = formatted.split('\n');
          cm.setCursor({
            line: cursor.line + parts.length - 1,
            ch: parts[parts.length - 1].length
          });
        } finally {
          gqAutoWrapping = false;
        }
      }

      function runGq(editor, from, to, forceDialog) {
        var text = editor.getRange(from, to);
        if (!text.trim()) {
          setStatus('gq: 没有可格式化的内容', true);
          return;
        }
        var info = gqClassify(text);
        if (!forceDialog && info.kind === 'keep') {
          setStatus('gq: 当前内容不适合自动格式化', true);
          return;
        }
        var candidates = info.candidates.slice();
        if (forceDialog) {
          candidates = ['paragraph', 'list', 'quote', 'literal'];
          if (ext === '.rst') candidates.push('line-block', 'table');
          if (ext === '.md') candidates.push('table');
        }
        var previews = candidates.map(function (kind) {
          return gqFormatAs(text, kind, vimSettings.tw);
        });
        var distinct = [];
        previews.forEach(function (value) {
          if (distinct.indexOf(value) < 0) distinct.push(value);
        });
        if (!forceDialog && distinct.length <= 1) {
          var only = distinct.length ? distinct[0] : text;
          if (only === text) {
            setStatus('gq: 无需格式化', true);
            return;
          }
          editor.replaceRange(only, from, to);
          setStatus('gq: 已格式化 ' + (GQ_KIND_LABELS[info.kind] || info.kind));
          return;
        }
        if (!forceDialog && !info.ambiguous) {
          var formatted = gqFormatAs(text, info.kind, vimSettings.tw);
          if (formatted === text) {
            setStatus('gq: 无需格式化', true);
            return;
          }
          editor.replaceRange(formatted, from, to);
          setStatus('gq: 已格式化 ' + (GQ_KIND_LABELS[info.kind] || info.kind));
          return;
        }
        gqShowDialog(from, to, text, candidates);
      }

      if (!CodeMirror.Vim.__nmBasicSettings) {
        CodeMirror.Vim.defineOperator('nmFormatText', function (cm, args, ranges) {
          if (!ranges || !ranges.length) return cm.getCursor();
          var from = ranges[0].anchor;
          var to = ranges[0].head;
          if (from.line > to.line || (from.line === to.line && from.ch > to.ch)) {
            var swap = from; from = to; to = swap;
          }
          runGq(cm, from, to, false);
          return from;
        });
        CodeMirror.Vim.mapCommand('gq', 'operator', 'nmFormatText', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('gq', 'operator', 'nmFormatText', {}, {context: 'visual'});
        CodeMirror.Vim.__nmBasicSettings = true;
      }
      applyVimSettings(cm);
      if (CodeMirror.Vim.defineAction) {
        CodeMirror.Vim.defineAction('joinLines', function (editor, args, vim) {
          args = args || {};
          var startLine;
          var endLine;
          if (vim && vim.visualMode && editor.listSelections().length) {
            var selection = editor.listSelections()[0];
            startLine = Math.min(selection.anchor.line, selection.head.line);
            endLine = Math.max(selection.anchor.line, selection.head.line);
          } else {
            startLine = editor.getCursor().line;
            var repeat = Math.max(parseInt(args.repeat, 10) || 2, 2);
            endLine = Math.min(editor.lastLine(), startLine + repeat - 1);
          }
          if (endLine <= startLine) return;
          var from = {line: startLine, ch: 0};
          var to = {line: endLine, ch: editor.getLine(endLine).length};
          var original = editor.getRange(from, to);
          var firstBreak = original.indexOf('\n');
          var joined = original.replace(/\n[ \t]*/g, function (match, offset, whole) {
            var before = whole.charAt(offset - 1);
            var after = whole.charAt(offset + match.length);
            if (args.keepSpaces || isCjkChar(before) || isCjkChar(after)) return '';
            return ' ';
          });
          editor.replaceRange(joined, from, to);
          if (firstBreak >= 0) {
            var firstLine = original.slice(0, firstBreak);
            var nextStart = firstBreak;
            while (nextStart < original.length && /[ \t]/.test(original.charAt(nextStart + 1))) nextStart++;
            var afterBreak = original.charAt(nextStart + 1);
            var separator = (args.keepSpaces || isCjkChar(firstLine.slice(-1)) || isCjkChar(afterBreak)) ? '' : ' ';
            editor.setCursor({line: startLine, ch: firstLine.length + separator.length});
          }
          if (vim && vim.visualMode) CodeMirror.Vim.exitVisualMode(editor, false);
        });
      }

      var vimRuler = document.createElement('div');
      vimRuler.id = 'nm-vim-ruler';
      vimRuler.className = 'nm-vim-ruler';
      vimRuler.hidden = true;
      document.body.appendChild(vimRuler);
      function sourceEditorFocused() {
        var active = document.activeElement;
        if (!active || !sourcePanel) return false;
        return sourcePanel.contains(active) ||
          !!(active.closest && active.closest('.CodeMirror'));
      }
      function updateVimRuler() {
        if (!vimRuler) return;
        // In split view the source pane remains visible while the user reads
        // the rendered pane; only show the ruler while the editor is focused.
        var split = document.body.classList.contains('nm-split');
        var visible = sourcePanelVisible() &&
          (!split || sourceEditorFocused());
        vimRuler.hidden = !visible;
        if (!visible) return;
        var cursor = cm.getCursor();
        vimRuler.textContent = '行 ' + (cursor.line + 1) + '，列 ' + (cursor.ch + 1) +
          ' / ' + cm.lineCount() + ' 行';
      }
      cm.on('cursorActivity', updateVimRuler);
      cm.on('change', updateVimRuler);
      cm.on('focus', updateVimRuler);
      cm.on('blur', updateVimRuler);
      document.addEventListener('focusin', updateVimRuler);
      document.addEventListener('focusout', updateVimRuler);
      document.addEventListener('nm-layout-change', updateVimRuler);
      document.addEventListener('click', function () {
        setTimeout(updateVimRuler, 0);
      }, true);
      updateVimRuler();

      function expandRstTitleUnderline() {
        if (ext !== '.rst') return false;
        var cursor = cm.getCursor();
        if (cursor.line <= 0) return false;
        var line = cm.getLine(cursor.line) || '';
        var previous = (cm.getLine(cursor.line - 1) || '').replace(/\s+$/, '');
        var match = line.match(/^(\s*)([=\-~^*"'`#<>])\2*$/);
        if (!match || !previous.trim() || /^[=\-~^*"'`#<>]+$/.test(previous.trim())) {
          return false;
        }
        var width = displayWidth(previous.trim());
        var replacement = match[1] + match[2].repeat(width);
        cm.replaceRange(replacement, {line: cursor.line, ch: 0},
          {line: cursor.line, ch: line.length});
        cm.setCursor({line: cursor.line, ch: replacement.length});
        return true;
      }
      if (ext === '.rst') {
        cm.getInputField().addEventListener('keydown', function (event) {
          if (!(event.ctrlKey && !event.altKey && !event.metaKey) ||
              String(event.key).toLowerCase() !== 'j') return;
          if (cm.state.vim && !cm.state.vim.insertMode) return;
          if (expandRstTitleUnderline()) {
            event.preventDefault();
            event.stopImmediatePropagation();
          }
        }, true);
      }

      var ABBREV_KEY = 'nm-vim-abbrevs';
      var abbreviations = {};
      try {
        var savedAbbrevs = JSON.parse(localStorage.getItem(ABBREV_KEY) || '{}');
        if (savedAbbrevs && typeof savedAbbrevs === 'object') abbreviations = savedAbbrevs;
      } catch (e) {}
      function persistAbbreviations() {
        try { localStorage.setItem(ABBREV_KEY, JSON.stringify(abbreviations)); } catch (e) {}
      }
      function displayAbbreviation(rhs) {
        return String(rhs).replace(/\n/g, '↵');
      }
      function decodeAbbreviation(rhs) {
        return String(rhs)
          .replace(/<CR>/gi, '\n')
          .replace(/<Enter>/gi, '\n')
          .replace(/<NL>/gi, '\n')
          .replace(/\\n/g, '\n');
      }
      function listAbbreviations() {
        var keys = Object.keys(abbreviations).sort();
        setStatus(keys.length
          ? 'ab: ' + keys.map(function (k) {
              return k + ' → ' + displayAbbreviation(abbreviations[k]);
            }).join('; ')
          : '没有缩写');
      }
      if (!CodeMirror.Vim.__nmAbbrevHooked) {
        CodeMirror.Vim.defineEx('abbreviate', 'ab', function (cm, params) {
          var args = (params && params.args) || [];
          if (!args.length) { listAbbreviations(); return; }
          var lhs = String(args[0]);
          var rhs = args.slice(1).join(' ');
          if (!rhs) {
            setStatus('ab ' + lhs + ' → ' +
              (abbreviations[lhs] ? displayAbbreviation(abbreviations[lhs]) : '未定义'));
            return;
          }
          rhs = decodeAbbreviation(rhs);
          abbreviations[lhs] = rhs;
          persistAbbreviations();
          setStatus('ab ' + lhs + ' → ' + displayAbbreviation(rhs));
        });
        CodeMirror.Vim.defineEx('unabbreviate', 'una', function (cm, params) {
          var args = (params && params.args) || [];
          if (!args.length) {
            abbreviations = {};
            persistAbbreviations();
            setStatus('已清除所有 Vim 缩写');
            return;
          }
          delete abbreviations[args[0]];
          persistAbbreviations();
          setStatus('已删除缩写 ' + args[0]);
        });
        CodeMirror.Vim.__nmAbbrevHooked = true;
      }
      var expandingAbbrev = false;
      cm.on('change', function (editor, change) {
        if (expandingAbbrev) return;
        if (editor.state.vim && !editor.state.vim.insertMode) return;
        if (!change || !change.origin || change.origin.indexOf('+input') !== 0) return;
        var cursor = editor.getCursor();
        var line = editor.getLine(cursor.line).slice(0, cursor.ch);
        var match = line.match(/(\S+)([ \t,.;:!?])$/);
        if (!match || !abbreviations[match[1]]) return;
        var end = cursor;
        var start = {line: cursor.line, ch: cursor.ch - match[0].length};
        var replacement = abbreviations[match[1]] + match[2];
        expandingAbbrev = true;
        try {
          editor.replaceRange(replacement, start, end, '+nm-abbrev');
          var parts = replacement.split('\n');
          var endLine = start.line + parts.length - 1;
          var endCh = parts.length === 1
            ? start.ch + replacement.length
            : parts[parts.length - 1].length;
          editor.setCursor({line: endLine, ch: endCh});
          setStatus('ab: ' + match[1] + ' → ' +
            displayAbbreviation(abbreviations[match[1]]));
        } finally {
          expandingAbbrev = false;
        }
      });

      function foldMarkAtCursor(editor) {
        var cursor = editor.getCursor();
        var positions = [cursor, {line: cursor.line + 1, ch: 0}];
        for (var p = 0; p < positions.length; p++) {
          var marks = editor.findMarksAt(positions[p]);
          for (var i = 0; i < marks.length; i++) {
            if (marks[i].__nmFold) return marks[i];
          }
        }
        return null;
      }

      function foldRange(editor, startLine, endLine) {
        startLine = Math.max(0, Math.min(startLine, editor.lastLine()));
        endLine = Math.max(startLine, Math.min(endLine, editor.lastLine()));
        if (endLine <= startLine) return null;
        for (var i = 0; i < editor.getAllMarks().length; i++) {
          var existing = editor.getAllMarks()[i];
          if (!existing.__nmFold) continue;
          var found = existing.find();
          if (found && found.from.line <= startLine && found.to.line >= endLine) {
            return null;
          }
        }
        var widget = document.createElement('span');
        widget.className = 'nm-fold-marker';
        widget.textContent = '…';
        widget.title = '折叠 ' + (startLine + 1) + '–' + (endLine + 1) + ' 行';
        var mark = editor.markText(
          {line: startLine, ch: 0},
          {line: endLine, ch: editor.getLine(endLine).length},
          {collapsed: true, replacedWith: widget}
        );
        mark.__nmFold = true;
        widget.addEventListener('mousedown', function (event) {
          event.preventDefault();
          mark.clear();
        });
        return mark;
      }

      function markerFoldRange(editor, line) {
        var text = editor.getLine(line) || '';
        if (text.indexOf('{{{') < 0) return null;
        var depth = 0;
        for (var i = line; i <= editor.lastLine(); i++) {
          var current = editor.getLine(i) || '';
          depth += (current.match(/{{{/g) || []).length;
          depth -= (current.match(/}}}/g) || []).length;
          if (i > line && depth <= 0) {
            return {from: line, to: i};
          }
        }
        return null;
      }

      function rstAdornmentOrder(editor) {
        var order = [];
        for (var i = 0; i < editor.lastLine(); i++) {
          var underline = editor.getLine(i + 1) || '';
          if (!nmRstAdornment(underline)) continue;
          var title = editor.getLine(i) || '';
          if (!title.trim() || nmRstAdornment(title)) continue;
          var ch = underline.trim().charAt(0);
          if (order.indexOf(ch) < 0) order.push(ch);
        }
        return order;
      }

      function sectionLevelAt(editor, line) {
        var text = editor.getLine(line) || '';
        if (!text.trim()) return 0;
        if (ext === '.md') {
          var md = /^(#{1,6})\s+/.exec(text);
          return md ? md[1].length : 0;
        }
        if (ext !== '.rst') return 0;
        if (nmRstAdornment(text)) return 0;
        var underline = editor.getLine(line + 1) || '';
        if (!nmRstAdornment(underline)) return 0;
        var order = rstAdornmentOrder(editor);
        var level = order.indexOf(underline.trim().charAt(0)) + 1;
        return level > 0 ? level : 0;
      }

      function sectionFoldRange(editor, line) {
        var level = sectionLevelAt(editor, line);
        if (!level) return null;
        var end = editor.lastLine();
        for (var i = line + 1; i <= editor.lastLine(); i++) {
          var nextLevel = sectionLevelAt(editor, i);
          if (nextLevel && nextLevel <= level) {
            end = i - 1;
            break;
          }
        }
        if (end <= line) return null;
        // Keep the section heading visible; fold only its body.
        return {from: line + 1, to: end};
      }

      function closeSectionAtCursor(editor) {
        // Keep section folding explicit: the cursor must be on the section
        // heading, so nested levels can be selected unambiguously.
        var range = sectionFoldRange(editor, editor.getCursor().line);
        if (!range) return false;
        foldRange(editor, range.from, range.to);
        return true;
      }

      function closeAllSectionFolds(editor) {
        editor.operation(function () {
          var levels = [];
          for (var i = 0; i <= editor.lastLine(); i++) {
            var level = sectionLevelAt(editor, i);
            if (level) levels.push({line: i, level: level});
          }
          if (!levels.length) return;
          var minLevel = Math.min.apply(null, levels.map(function (x) { return x.level; }));
          levels.forEach(function (item) {
            if (item.level !== minLevel) return;
            var range = sectionFoldRange(editor, item.line);
            if (range) foldRange(editor, range.from, range.to);
          });
        });
      }

      function openFoldAtCursor(editor) {
        var mark = foldMarkAtCursor(editor);
        if (mark) {
          mark.clear();
          return true;
        }
        return false;
      }

      function closeFoldAtCursor(editor) {
        if (foldMarkAtCursor(editor)) return false;
        var line = editor.getCursor().line;
        var range = markerFoldRange(editor, line);
        if (!range) return closeSectionAtCursor(editor);
        foldRange(editor, range.from, range.to);
        return true;
      }

      function toggleFoldAtCursor(editor) {
        if (openFoldAtCursor(editor)) return;
        closeFoldAtCursor(editor);
      }

      function closeAllMarkerFolds(editor) {
        editor.operation(function () {
          var line = 0;
          while (line <= editor.lastLine()) {
            var range = markerFoldRange(editor, line);
            if (range) {
              foldRange(editor, range.from, range.to);
              line = range.to + 1;
            } else {
              line++;
            }
          }
        });
      }

      function openAllFolds(editor) {
        editor.operation(function () {
          editor.getAllMarks().slice().forEach(function (mark) {
            if (mark.__nmFold) mark.clear();
          });
        });
      }

      if (CodeMirror.Vim.defineOperator && CodeMirror.Vim.mapCommand) {
        CodeMirror.Vim.defineOperator('nmFoldRange', function (editor, args, ranges) {
          if (!ranges || !ranges.length) return editor.getCursor();
          var first = ranges[0].anchor;
          var last = ranges[0].head;
          if (first.line > last.line) {
            var tmp = first; first = last; last = tmp;
          }
          foldRange(editor, first.line, last.line);
          return first;
        });
        CodeMirror.Vim.defineAction('nmFoldVisual', function (editor, args, vim) {
          var selections = editor.listSelections();
          if (!selections.length) return;
          var anchor = selections[0].anchor;
          var head = selections[0].head;
          if (anchor.line > head.line) {
            var swap = anchor; anchor = head; head = swap;
          }
          foldRange(editor, anchor.line, head.line);
          if (vim && vim.visualMode && CodeMirror.Vim.exitVisualMode) {
            CodeMirror.Vim.exitVisualMode(editor, false);
          }
        });
        CodeMirror.Vim.defineAction('nmFoldOpen', openFoldAtCursor);
        CodeMirror.Vim.defineAction('nmFoldClose', closeFoldAtCursor);
        CodeMirror.Vim.defineAction('nmFoldToggle', toggleFoldAtCursor);
        CodeMirror.Vim.defineAction('nmFoldCloseAll', function (editor) {
          closeAllMarkerFolds(editor);
          closeAllSectionFolds(editor);
        });
        CodeMirror.Vim.defineAction('nmFoldOpenAll', openAllFolds);
        CodeMirror.Vim.mapCommand('zf', 'operator', 'nmFoldRange', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('zf', 'action', 'nmFoldVisual', {}, {context: 'visual'});
        CodeMirror.Vim.mapCommand('zo', 'action', 'nmFoldOpen', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('zc', 'action', 'nmFoldClose', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('za', 'action', 'nmFoldToggle', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('zM', 'action', 'nmFoldCloseAll', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('zR', 'action', 'nmFoldOpenAll', {}, {context: 'normal'});
      }

      cm.on('change', function (editor, change) {
        autoWrapLine(editor, change);
      });

      function formatCurrentOrSelection(forceDialog) {
        var cursor = cm.getCursor();
        var selected = cm.getSelection();
        var from;
        var to;
        if (selected) {
          var ranges = cm.listSelections();
          from = ranges[0].anchor;
          to = ranges[0].head;
          if (from.line > to.line || (from.line === to.line && from.ch > to.ch)) {
            var swap = from; from = to; to = swap;
          }
        } else {
          from = {line: cursor.line, ch: 0};
          to = {line: cursor.line, ch: cm.getLine(cursor.line).length};
        }
        runGq(cm, from, to, !!forceDialog);
        cm.focus();
      }

      function openEditorSettings() {
        var overlay = document.createElement('div');
        overlay.className = 'nm-note-overlay';
        var abbrText = Object.keys(abbreviations).sort().map(function (k) {
          return k + ' ' + displayAbbreviation(abbreviations[k]);
        }).join('\n');
        overlay.innerHTML =
          '<div class="nm-note-dialog nm-vim-settings-dialog" role="dialog" aria-label="编辑设置">' +
            '<div class="nm-note-head"><h2>编辑设置</h2>' +
              '<button type="button" class="nm-note-close" aria-label="关闭">×</button></div>' +
            '<div class="nm-vim-settings-fields">' +
              '<label>配色 <select id="nm-vim-colorscheme">' +
                '<option value="morning">morning（明亮）</option>' +
                '<option value="afternoon">afternoon（一般）</option>' +
                '<option value="evening">evening（深色）</option>' +
              '</select></label>' +
              '<label>gq 宽度 tw <input id="nm-vim-tw" type="number" min="10" value="' + vimSettings.tw + '"></label>' +
              '<label>缩进宽度 sw <input id="nm-vim-sw" type="number" min="1" value="' + vimSettings.sw + '"></label>' +
              '<label><input id="nm-vim-ai" type="checkbox"' + (vimSettings.ai ? ' checked' : '') + '> 智能缩进 ai</label>' +
            '</div>' +
            '<div class="nm-vim-settings-abbr"><label>文本缩写（每行：缩写 全文；&lt;CR&gt; 表示换行）</label>' +
              '<textarea id="nm-vim-abbr-input" rows="6" spellcheck="false"></textarea></div>' +
            '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">取消</button>' +
              '<button type="button" class="nm-note-primary" id="nm-vim-settings-save">保存</button></div>' +
          '</div>';
        document.body.appendChild(overlay);
        document.body.classList.add('nm-note-open');
        overlay.querySelector('#nm-vim-abbr-input').value = abbrText;
        overlay.querySelector('#nm-vim-colorscheme').value = vimSettings.colorscheme;
        function close() {
          if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
          document.body.classList.remove('nm-note-open');
        }
        overlay.querySelector('.nm-note-close').addEventListener('click', close);
        overlay.querySelector('.nm-note-cancel').addEventListener('click', close);
        overlay.addEventListener('mousedown', function (event) {
          if (event.target === overlay) close();
        });
        overlay.addEventListener('keydown', function (event) {
          if (event.key === 'Escape') close();
        });
        overlay.querySelector('#nm-vim-settings-save').addEventListener('click', function () {
          var tw = parseInt(overlay.querySelector('#nm-vim-tw').value, 10);
          var sw = parseInt(overlay.querySelector('#nm-vim-sw').value, 10);
          if (!(tw >= 10) || !(sw >= 1)) {
            setStatus('设置值无效', true);
            return;
          }
          vimSettings.tw = tw;
          vimSettings.sw = sw;
          vimSettings.ai = overlay.querySelector('#nm-vim-ai').checked;
          vimSettings.colorscheme = overlay.querySelector('#nm-vim-colorscheme').value;
          applyVimSettings(cm);
          var next = {};
          overlay.querySelector('#nm-vim-abbr-input').value.split('\n').forEach(function (line) {
            line = line.trim();
            if (!line) return;
            var m = line.match(/^(\S+)\s+(.*)$/);
            if (m && m[2].trim()) next[m[1]] = decodeAbbreviation(m[2].trim());
          });
          abbreviations = next;
          persistVimSettings();
          persistAbbreviations();
          close();
          setStatus('编辑设置已保存');
        });
        overlay.querySelector('#nm-vim-tw').focus();
        overlay.querySelector('#nm-vim-tw').select();
      }

      var VIM_EX_COMMANDS = [
        'abbreviate', 'colorscheme', 'delete', 'editobject', 'external',
        'formula', 'global', 'help', 'img', 'import', 'map', 'math',
        'mermaid', 'mv', 'new', 'nmap', 'nohlsearch', 'object', 'paste',
        'q', 'quit', 'redo', 'ref', 'registers', 'rename', 'set',
        'setglobal', 'setlocal', 'sort', 'split', 'substitute', 'sync',
        'table', 'una', 'unabbreviate', 'undo', 'unmap', 'vglobal',
        'vimhelp', 'vmap', 'w', 'write', 'wq', 'x', 'yank'
      ];
      var VIM_EX_OPTIONS = ['tw', 'textwidth', 'sw', 'shiftwidth', 'ai', 'autoindent'];
      var VIM_COLORSCHEMES = ['morning', 'afternoon', 'evening'];
      var vimCompletionPopup = null;

      function closeVimCompletion() {
        if (vimCompletionPopup && vimCompletionPopup.parentNode) {
          vimCompletionPopup.parentNode.removeChild(vimCompletionPopup);
        }
        vimCompletionPopup = null;
      }

      function commonCompletionPrefix(values) {
        if (!values.length) return '';
        var prefix = values[0];
        for (var i = 1; i < values.length; i++) {
          while (prefix && values[i].indexOf(prefix) !== 0) {
            prefix = prefix.slice(0, -1);
          }
        }
        return prefix;
      }

      function showVimCompletion(input, matches, base, appendSpace) {
        closeVimCompletion();
        if (!matches.length) return;
        vimCompletionPopup = document.createElement('div');
        vimCompletionPopup.className = 'nm-vim-completion';
        matches.forEach(function (value) {
          var item = document.createElement('button');
          item.type = 'button';
          item.className = 'nm-vim-completion-item';
          item.textContent = value;
          item.addEventListener('mousedown', function (event) {
            event.preventDefault();
          });
          item.addEventListener('click', function () {
            applyVimCompletion(input, base + value + (appendSpace ? ' ' : ''));
            closeVimCompletion();
          });
          vimCompletionPopup.appendChild(item);
        });
        document.body.appendChild(vimCompletionPopup);
        var rect = input.getBoundingClientRect();
        vimCompletionPopup.style.left = Math.max(8, rect.left) + 'px';
        vimCompletionPopup.style.top = (rect.bottom + 3) + 'px';
      }

      function applyVimCompletion(input, value) {
        input.value = value;
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.focus();
        input.setSelectionRange(value.length, value.length);
      }

      function completeVimExInput(input) {
        var value = input.value || '';
        var base = '';
        var prefix = '';
        var matches = [];
        var appendSpace = true;
        var setMatch = value.match(/^(\s*set(?:local|global)?\s+)(\S*)$/);
        var colorMatch = value.match(/^(\s*(?:colo(?:rscheme)?)\s+)(\S*)$/);
        if (setMatch) {
          base = setMatch[1];
          prefix = setMatch[2];
          matches = VIM_EX_OPTIONS.filter(function (name) {
            return name.indexOf(prefix) === 0;
          });
        } else if (colorMatch) {
          base = colorMatch[1];
          prefix = colorMatch[2];
          matches = VIM_COLORSCHEMES.filter(function (name) {
            return name.indexOf(prefix) === 0;
          });
        } else {
          if (!value || /\s/.test(value) || value.charAt(0) === "'") {
            closeVimCompletion();
            return;
          }
          prefix = value;
          matches = VIM_EX_COMMANDS.filter(function (name) {
            return name.indexOf(prefix) === 0;
          });
        }
        if (!matches.length) {
          closeVimCompletion();
          return;
        }
        matches.sort();
        var common = commonCompletionPrefix(matches);
        if (common.length > prefix.length) {
          applyVimCompletion(input, base + common);
        }
        if (matches.length === 1) {
          applyVimCompletion(input, base + matches[0] + (appendSpace ? ' ' : ''));
          closeVimCompletion();
          return;
        }
        showVimCompletion(input, matches, base, appendSpace);
      }

      document.addEventListener('keydown', function (event) {
        if (event.key !== 'Tab' || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
        var input = event.target;
        if (!input || input.tagName !== 'INPUT' || !input.closest ||
            !input.closest('.CodeMirror-dialog')) return;
        var dialogText = input.parentNode ? String(input.parentNode.textContent || '').trim() : '';
        if (dialogText.charAt(0) !== ':') return;
        event.preventDefault();
        event.stopImmediatePropagation();
        completeVimExInput(input);
      }, true);
      document.addEventListener('mousedown', function (event) {
        if (vimCompletionPopup && !vimCompletionPopup.contains(event.target)) closeVimCompletion();
      }, true);
      document.addEventListener('focusin', function (event) {
        if (!vimCompletionPopup) return;
        var target = event.target;
        if (vimCompletionPopup.contains(target)) return;
        if (target && target.closest && target.closest('.CodeMirror-dialog')) return;
        closeVimCompletion();
      }, true);
      document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') closeVimCompletion();
      }, true);

      function addEditorActionButton(id, text, title, handler) {
        if (document.getElementById(id)) return;
        var toolbar = document.querySelector('.nm-source-toolbar');
        var anchor = document.getElementById('nm-source-save');
        if (!toolbar || !anchor) return;
        var button = document.createElement('button');
        button.type = 'button';
        button.id = id;
        button.className = 'nm-source-secondary';
        button.textContent = text;
        button.title = title;
        button.style.cssText = NM_NEW_STYLE;
        anchor.insertAdjacentElement('afterend', button);
        button.addEventListener('click', handler);
      }
      addEditorActionButton('nm-source-format', '格式化选区',
        '按 tw 格式化当前选区或当前行（Ctrl/⌘+Alt+G）', function () {
          formatCurrentOrSelection(false);
        });
      addEditorActionButton('nm-source-settings', '编辑设置',
        '设置 tw/sw/ai 和文本缩写（Ctrl/⌘+Alt+,）', openEditorSettings);
      document.addEventListener('keydown', function (event) {
        if (!(event.ctrlKey || event.metaKey) || !event.altKey) return;
        var target = event.target;
        var inEditor = target && target.closest && target.closest('.CodeMirror');
        if (target && !inEditor && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName || '')) return;
        if (!sourcePanelVisible() || !window.__nmCM) return;
        if (document.querySelector('.nm-note-overlay:not([hidden])')) return;
        if (event.code === 'KeyG') {
          event.preventDefault();
          formatCurrentOrSelection(!!event.shiftKey);
        } else if (event.code === 'Comma' && !event.shiftKey) {
          event.preventDefault();
          openEditorSettings();
        }
      });

      function applyEditorColorscheme(name) {
        name = String(name || '').trim().toLowerCase();
        if (['morning', 'afternoon', 'evening'].indexOf(name) < 0) {
          setStatus('未知配色: ' + name, true);
          return false;
        }
        vimSettings.colorscheme = name;
        applyVimSettings(cm);
        persistVimSettings();
        setStatus('配色: ' + name);
        return true;
      }
      CodeMirror.Vim.defineEx('colorscheme', 'colo', function (cm, params) {
        var args = (params && params.args) || [];
        if (!args.length) {
          setStatus('配色: ' + vimSettings.colorscheme);
          return;
        }
        applyEditorColorscheme(args[0]);
      });

      // CodeMirror Vim's built-in :set doesn't expose custom values through
      // getOption when a callback is used.  Keep a small, explicit :set for
      // the editing options we actually support.
      CodeMirror.Vim.defineEx('set', 'set', function (cm, params) {
        var args = (params && params.args) || [];
        if (!args.length) {
          setStatus('tw=' + vimSettings.tw + ' sw=' + vimSettings.sw +
            ' ' + (vimSettings.ai ? 'ai' : 'noai'));
          return;
        }
        args.forEach(function (arg) {
          var name = String(arg);
          var value;
          var eq = name.indexOf('=');
          if (eq >= 0) {
            value = name.slice(eq + 1);
            name = name.slice(0, eq);
          }
          var getValue = false;
          if (name.charAt(name.length - 1) === '?') {
            name = name.slice(0, -1);
            getValue = true;
          }
          var negated = false;
          if (value === undefined && name.indexOf('no') === 0) {
            negated = true;
            name = name.slice(2);
          }
          if (name === 'textwidth') name = 'tw';
          if (name === 'shiftwidth') name = 'sw';
          if (name === 'autoindent') name = 'ai';
          if (name === 'tw' || name === 'sw' || name === 'ai') {
            if (getValue) {
              setStatus(name + '=' + (name === 'ai' ? String(vimSettings.ai) : vimSettings[name]));
              return;
            }
            if (value === undefined && !negated && name === 'ai') value = true;
            if (name === 'ai') {
              vimSettings.ai = negated ? false : !!value;
              cm.setOption('smartIndent', vimSettings.ai);
            } else {
              var n = parseInt(value, 10);
              if (isNaN(n) || (name === 'tw' && n < 10) || (name === 'sw' && n < 1)) {
                setStatus('无效设置: ' + arg, true);
                return;
              }
              vimSettings[name] = n;
              if (name === 'sw') {
                cm.setOption('indentUnit', n);
                cm.setOption('tabSize', n);
              }
            }
            persistVimSettings();
            return;
          }
          if (CodeMirror.Vim.getOption && CodeMirror.Vim.setOption) {
            var old = CodeMirror.Vim.getOption(name, cm);
            if (getValue || value === undefined) {
              if (old instanceof Error) setStatus(old.message, true);
              else setStatus('  ' + name + '=' + old);
            } else {
              var result = CodeMirror.Vim.setOption(name, value, cm);
              if (result instanceof Error) setStatus(result.message, true);
            }
          }
        });
      });
      CodeMirror.commands.save = function (cm) {
        if (cm && cm.__nmMermaidEditor) {
          cm.__nmMermaidEditor.apply();
          return;
        }
        saveSource({stay: true});
      };
      CodeMirror.Vim.defineEx('quit', 'q', function () {
        quitToRender();
      });
      CodeMirror.Vim.defineEx('wq', 'wq', function () {
        saveSource({quit: true});
      });
      CodeMirror.Vim.defineEx('x', 'x', function () {
        saveSource({quit: true});
      });
    }

    function clickSourceButton(id) {
      var button = document.getElementById(id);
      if (!button) {
        setStatus('当前没有可用的按钮: ' + id, true);
        return false;
      }
      button.click();
      return true;
    }

    var vimHelpOverlay = null;
    function openHelpProject(topic) {
      var params = [];
      topic = String(topic || '').trim();
      if (topic) params.push('q=' + encodeURIComponent(topic));
      params.push('from=' + encodeURIComponent(window.location.href));
      var url = '/help/index.html?' + params.join('&');
      // Help is a separate reading context: open it in a new tab so the
      // current source buffer and Vim mode remain alive.
      window.open(url, '_blank', 'noopener');
    }

    function closeVimHelp() {
      if (!vimHelpOverlay) return;
      vimHelpOverlay.hidden = true;
      document.body.classList.remove('nm-note-open');
    }
    function showVimHelp() {
      if (!vimHelpOverlay) {
        vimHelpOverlay = document.createElement('div');
        vimHelpOverlay.className = 'nm-note-overlay';
        vimHelpOverlay.hidden = true;
        vimHelpOverlay.innerHTML = '<div class="nm-note-dialog nm-vim-help" role="dialog" aria-label="Vim 命令帮助">' +
          '<div class="nm-note-head"><h2>Vim 命令帮助</h2>' +
          '<button type="button" class="nm-note-close" aria-label="关闭">×</button></div>' +
          '<p class="nm-import-hint">在「源文件」页签启用 Vim 键位后，在命令模式输入以下命令。</p>' +
          '<table class="nm-vim-help-table"><thead><tr><th>命令</th><th>作用</th></tr></thead><tbody>' +
          '<tr><td><code>:w</code></td><td>保存，不退出源文件页签</td></tr>' +
          '<tr><td><code>:wq</code> / <code>:x</code></td><td>保存并返回渲染页</td></tr>' +
          '<tr><td><code>:q</code></td><td>返回渲染页；有未保存修改时可保存/放弃/取消</td></tr>' +
          '<tr><td><code>:new</code></td><td>新建笔记</td></tr>' +
          '<tr><td><code>:paste</code> / <code>:img</code></td><td>粘贴剪贴板图片</td></tr>' +
          '<tr><td><code>:import</code></td><td>导入本地文件或 URL 资源</td></tr>' +
          '<tr><td><code>:ref</code></td><td>引用工程已有资源</td></tr>' +
          '<tr><td><code>:object</code> / <code>:editobject</code></td><td>自动识别并编辑表格/公式；都不是则选择新建</td></tr>' +
          '<tr><td><code>:table</code></td><td>编辑/插入表格</td></tr>' +
          '<tr><td><code>:mermaid</code></td><td>编辑/插入 Mermaid 图</td></tr>' +
          '<tr><td><code>:math</code> / <code>:formula</code></td><td>编辑/插入数学公式</td></tr>' +
          '<tr><td><code>:delete</code></td><td>删除当前笔记</td></tr>' +
          '<tr><td><code>:rename</code> / <code>:mv</code></td><td>重命名当前笔记文件</td></tr>' +
          '<tr><td><code>:external</code> / <code>:ext</code></td><td>在外部编辑器中打开当前源文件</td></tr>' +
          '<tr><td><code>:split</code></td><td>切换分屏</td></tr>' +
          '<tr><td><code>:sync</code></td><td>切换分屏同步滚动</td></tr>' +
          '<tr><td><code>:set tw=80</code> / <code>:set tw?</code></td><td>设置/查看 gq 折行宽度</td></tr>' +
          '<tr><td><code>:set sw=2</code></td><td>设置缩进宽度</td></tr>' +
          '<tr><td><code>:set ai</code> / <code>:set noai</code></td><td>开关智能缩进</td></tr>' +
          '<tr><td><code>:colorscheme morning|afternoon|evening</code></td><td>切换源文件编辑器配色</td></tr>' +
          '<tr><td><code>gq</code></td><td>格式化段落、列表、引用/行块、literal 或 Markdown/RST 表格；歧义时弹出并排预览选择框</td></tr>' +
          '<tr><td><code>:ab 缩写 全文</code> / <code>:una 缩写</code></td><td>定义/删除插入模式缩写；全文可用 <code>&lt;CR&gt;</code> 表示换行</td></tr>' +
          '<tr><td><code>:una</code></td><td>清除全部插入模式缩写</td></tr>' +
          '<tr><td><code>zf{motion}</code> / <code>zf</code></td><td>手工折叠范围（普通/可视模式）</td></tr>' +
          '<tr><td><code>zo</code> / <code>zc</code> / <code>za</code></td><td>打开/关闭/切换当前折叠；章节折叠需把光标放在标题行</td></tr>' +
          '<tr><td><code>zM</code> / <code>zR</code></td><td>折叠/打开全部 marker 折叠</td></tr>' +
          '<tr><td><code>Ctrl-J</code></td><td>在 reST 标题下输入一个装饰字符后，扩展为与标题等宽</td></tr>' +
          '<tr><td><code>:help</code> / <code>:vimhelp</code></td><td>显示本帮助；命令模式支持 Tab 补全</td></tr>' +
          '</tbody></table>' +
          '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">关闭</button></div>' +
          '</div>';
        document.body.appendChild(vimHelpOverlay);
        vimHelpOverlay.addEventListener('mousedown', function (event) {
          if (event.target === vimHelpOverlay) closeVimHelp();
        });
        vimHelpOverlay.querySelector('.nm-note-close').addEventListener('click', closeVimHelp);
        vimHelpOverlay.querySelector('.nm-note-cancel').addEventListener('click', closeVimHelp);
        document.addEventListener('keydown', function (event) {
          if (event.key === 'Escape' && vimHelpOverlay && !vimHelpOverlay.hidden) {
            event.preventDefault();
            closeVimHelp();
          }
        });
      }
      vimHelpOverlay.hidden = false;
      document.body.classList.add('nm-note-open');
    }

    if (CodeMirror.Vim && typeof CodeMirror.Vim.defineEx === 'function') {
      CodeMirror.Vim.defineEx('new', 'new', function () {
        clickSourceButton('nm-source-new');
      });
      CodeMirror.Vim.defineEx('paste', 'paste', function () {
        clickSourceButton('nm-source-paste-image');
      });
      CodeMirror.Vim.defineEx('img', 'img', function () {
        clickSourceButton('nm-source-paste-image');
      });
      CodeMirror.Vim.defineEx('import', 'import', function () {
        clickSourceButton('nm-source-import');
      });
      CodeMirror.Vim.defineEx('ref', 'ref', function () {
        clickSourceButton('nm-source-reference');
      });
      CodeMirror.Vim.defineEx('object', 'object', function () {
        clickSourceButton('nm-source-object');
      });
      CodeMirror.Vim.defineEx('editobject', 'editobject', function () {
        clickSourceButton('nm-source-object');
      });
      CodeMirror.Vim.defineEx('table', 'table', function () {
        clickSourceButton('nm-source-table');
      });
      CodeMirror.Vim.defineEx('mermaid', 'mermaid', function () {
        clickSourceButton('nm-source-mermaid');
      });
      CodeMirror.Vim.defineEx('math', 'math', function () {
        clickSourceButton('nm-source-math');
      });
      CodeMirror.Vim.defineEx('formula', 'formula', function () {
        clickSourceButton('nm-source-math');
      });
      CodeMirror.Vim.defineEx('delete', 'delete', function () {
        clickSourceButton('nm-source-delete');
      });
      CodeMirror.Vim.defineEx('rename', 'rename', function () {
        clickSourceButton('nm-source-rename');
      });
      CodeMirror.Vim.defineEx('mv', 'mv', function () {
        clickSourceButton('nm-source-rename');
      });
      CodeMirror.Vim.defineEx('external', 'external', function () {
        clickSourceButton('nm-open-external');
      });
      CodeMirror.Vim.defineEx('ext', 'ext', function () {
        clickSourceButton('nm-open-external');
      });
      CodeMirror.Vim.defineEx('split', 'split', function () {
        clickSourceButton('nm-split-btn');
      });
      CodeMirror.Vim.defineEx('sync', 'sync', function () {
        clickSourceButton('nm-sync-btn');
      });
      CodeMirror.Vim.defineEx('help', 'help', function (cm, params) {
        var args = (params && params.args) || [];
        openHelpProject(args.join(' '));
      });
      CodeMirror.Vim.defineEx('vimhelp', 'vimhelp', function (cm, params) {
        var args = (params && params.args) || [];
        openHelpProject(args.join(' '));
      });
    }

    var jump = getSourceJumpParams();
    if (jump && jump.src === String(cfg.source_rel || '').replace(/\\/g, '/')) {
      setTimeout(function () {
        var line0 = Math.max(0, jump.line - 1);
        cm.focus();
        cm.setCursor({ line: line0, ch: 0 });
        cm.scrollIntoView({ line: line0, ch: 0 }, 120);
        var srcTab = document.querySelector('.nm-tab[data-tab="source"]');
        if (srcTab && typeof srcTab.click === 'function') srcTab.click();
        try {
          jump.url.searchParams.delete('src');
          jump.url.searchParams.delete('line');
          window.history.replaceState({}, '', jump.url.pathname + (jump.url.search ? jump.url.search : '') + jump.url.hash);
        } catch (e) {}
      }, 20);
    }

    function encodeHtmlRel(rel) {
      if (!rel) return '';
      return rel.split('/').map(function (seg) {
        return encodeURIComponent(seg);
      }).join('/');
    }

    var newBtn = document.getElementById('nm-source-new');
    var delBtn = document.getElementById('nm-source-delete');

    function warnLoseUnsaved(action) {
      if (!window.__nmDirty) return true;
      return window.confirm(
        '当前笔记有未保存的修改；继续「' +
          action +
          '」将放弃这些修改（不会写入当前文件）。\n\n确定继续吗？'
      );
    }

    if (newBtn) {
      newBtn.addEventListener('click', function () {
        if (!warnLoseUnsaved('新建笔记')) return;
        var sugg = 'untitled' + ext;
        var name = window.prompt(
          '请输入新文件名（与当前笔记在同一目录）。\n使用 .md 或 .rst；不写后缀则与当前笔记类型相同。',
          sugg
        );
        if (name === null) return;
        name = (name || '').trim();
        if (!name) {
          setStatus('未输入文件名', true);
          return;
        }
        setStatus('创建中…');
        window.__nmSuppressBuildReload = true;
        fetch('/api/create_note', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json; charset=utf-8' },
          body: JSON.stringify({
            project: project,
            source_rel_path: cfg.source_rel,
            filename: name,
            source_ext: ext,
          }),
        })
          .then(function (r) {
            if (!r.ok) {
              return r.text().then(function (t) {
                throw new Error(t || 'HTTP ' + r.status);
              });
            }
            return r.json();
          })
          .then(function (d) {
            if (!d.ok) {
              setStatus(d.error || '创建失败', true);
              return;
            }
            var hr = d.html_rel_path ||
              String(d.source_rel_path || '').replace(/\.(md|rst|txt)$/i, '.html');
            var target = d.open_url || (hr ? '/p/' + project + '/' + encodeHtmlRel(hr) : '');
            if (!target) {
              window.__nmSuppressBuildReload = false;
              setStatus('创建成功，但没有返回可打开的地址', true);
              return;
            }
            window.location.assign(target);
          })
          .catch(function (err) {
            window.__nmSuppressBuildReload = false;
            setStatus(err && err.message ? err.message : '网络错误', true);
          });
      });
    }

    var renameBtn = document.getElementById('nm-source-rename');
    if (renameBtn) {
      renameBtn.addEventListener('click', function () {
        var oldName = String(cfg.source_rel || '').split('/').pop();
        if (!oldName) return;
        if (window.__nmDirty) {
          setStatus('请先保存当前修改，再重命名文件', true);
          return;
        }
        var name = window.prompt('新的文件名（可以只写主文件名）', oldName);
        if (name === null) return;
        name = String(name).trim();
        if (!name || name === oldName) return;
        renameBtn.disabled = true;
        setStatus('正在重命名…');
        window.__nmSuppressBuildReload = true;
        fetch('/api/rename_note', {
          method: 'POST',
          headers: {'Content-Type': 'application/json; charset=utf-8'},
          body: JSON.stringify({
            project: project,
            source_rel_path: cfg.source_rel,
            new_name: name,
          }),
        }).then(function (r) {
          return r.json().then(function (d) {
            if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
            return d;
          });
        }).then(function (d) {
          var target = d.open_url || (d.html_rel_path
            ? '/p/' + project + '/' + d.html_rel_path.replace(/[#?]/g, encodeURIComponent)
            : '');
          if (!target) throw new Error('服务端没有返回新文件地址');
          window.location.assign(target);
        }).catch(function (err) {
          window.__nmSuppressBuildReload = false;
          renameBtn.disabled = false;
          setStatus(err && err.message ? err.message : '重命名失败', true);
        });
      });
    }

    if (delBtn) {
      delBtn.addEventListener('click', function () {
        var msg =
          '确定删除当前笔记吗？源文件将移到工程回收站（.NoteManager/trash），生成的 HTML 会从站点移除。';
        if (window.__nmDirty) {
          msg = '当前有未保存的修改（删除后不会保存到磁盘）。\n\n' + msg;
        }
        if (!window.confirm(msg)) return;
        setStatus('删除中…');
        window.__nmSuppressBuildReload = true;
        fetch('/api/delete_note', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json; charset=utf-8' },
          body: JSON.stringify({
            project: project,
            source_rel_path: cfg.source_rel,
          }),
        })
          .then(function (r) {
            if (!r.ok) {
              return r.text().then(function (t) {
                throw new Error(t || 'HTTP ' + r.status);
              });
            }
            return r.json();
          })
          .then(function (d) {
            if (!d.ok) {
              setStatus(d.error || '删除失败', true);
              return;
            }
            var red = d.redirect_html || 'index.html';
            window.location.href = '/p/' + project + '/' + encodeHtmlRel(red);
          })
          .catch(function (err) {
            window.__nmSuppressBuildReload = false;
            setStatus(err && err.message ? err.message : '网络错误', true);
          });
      });
    }

    cm.on('paste', function (editor, e) {
      var items = e.clipboardData && e.clipboardData.items;
      if (!items) return;
      for (var i = 0; i < items.length; i++) {
        var it = items[i];
        if (!it.type || it.type.indexOf('image/') !== 0) continue;
        e.preventDefault();
        var f = it.getAsFile();
        if (!f) continue;
        uploadPasteFile(f);
        return;
      }
    });
  });
})();

