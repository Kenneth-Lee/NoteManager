/* Directory-tree file creation/deletion (safe trash) for the web UI. */
(function () {
    'use strict';

    var _CATALOG = {
        'filetree.close': { zh: '关闭', en: 'Close' },
        'filetree.cancel': { zh: '取消', en: 'Cancel' },
        'filetree.loading': { zh: '正在加载…', en: 'Loading…' },
        'filetree.load_failed': { zh: '加载失败', en: 'Failed to load' },
        'filetree.create.title': { zh: '新建笔记', en: 'New Note' },
        'filetree.create.dir': { zh: '目录', en: 'Directory' },
        'filetree.create.filename': { zh: '文件名', en: 'Filename' },
        'filetree.create.type': { zh: '类型', en: 'Type' },
        'filetree.create.type_txt': { zh: '纯文本 (.txt)', en: 'Plain Text (.txt)' },
        'filetree.create.submit': { zh: '创建并打开', en: 'Create & Open' },
        'filetree.create.err_empty': { zh: '请输入文件名', en: 'Please enter a filename' },
        'filetree.create.err_no_url': {
            zh: '创建成功，但服务端没有返回可打开的地址',
            en: 'Created, but server did not return an openable URL'
        },
        'filetree.create.opening': { zh: '已创建，正在打开…', en: 'Created, opening…' },
        'filetree.create.failed': { zh: '创建失败', en: 'Failed to create note' },
        'filetree.create.root_dir': { zh: '项目根目录', en: 'Project root' },
        'filetree.delete.title': { zh: '删除笔记', en: 'Delete Note' },
        'filetree.delete.checking': { zh: '正在检查影响…', en: 'Checking references…' },
        'filetree.delete.exclusive_assets': {
            zh: '同时删除仅被本文引用的图片',
            en: 'Also delete images referenced only by this note'
        },
        'filetree.delete.exclusive_assets_count': {
            zh: '同时删除仅被本文引用的图片（{count} 张）',
            en: 'Also delete images referenced only by this note ({count})'
        },
        'filetree.delete.warning_html': {
            zh: '笔记会移到 <code>.NoteManager/trash</code>。共享图片不会删除；独占图片是否一起删除由上面的选项决定。',
            en: 'The note will be moved to <code>.NoteManager/trash</code>. Shared images are kept; exclusive images follow the option above.'
        },
        'filetree.delete.submit': { zh: '移到回收站', en: 'Move to Trash' },
        'filetree.delete.failed': { zh: '删除失败', en: 'Failed to delete note' },
        'filetree.delete.backlinks': { zh: '被引用：{count} 篇', en: 'Referenced by: {count} notes' },
        'filetree.delete.images': { zh: '文中图片引用：{count} 张', en: 'Image references: {count}' },
        'filetree.delete.image_breakdown': {
            zh: '独占：{exclusive} 张 · 共享：{shared} 张',
            en: 'Exclusive: {exclusive} · Shared: {shared}'
        },
        'filetree.delete.impact_unavailable': { zh: '无法获取影响信息。', en: 'Could not check references.' },
        'filetree.delete.check_failed': { zh: '检查失败', en: 'Check failed' },
        'filetree.trash.title': { zh: '回收站', en: 'Trash' },
        'filetree.trash.empty': { zh: '回收站是空的。', en: 'Trash is empty.' },
        'filetree.trash.untitled': { zh: '未命名', en: 'Untitled' },
        'filetree.trash.assets_count': { zh: '图片 {count} 张', en: '{count} images' },
        'filetree.trash.legacy': { zh: '旧格式', en: 'Legacy' },
        'filetree.trash.restore': { zh: '恢复', en: 'Restore' },
        'filetree.trash.restore_failed': { zh: '恢复失败', en: 'Restore failed' },
        'filetree.trash.load_unavailable': { zh: '无法加载回收站。', en: 'Could not load trash.' },
        'filetree.assets.title': { zh: '资源清理', en: 'Asset Cleanup' },
        'filetree.assets.select_all': { zh: '全选未引用图片', en: 'Select all unreferenced images' },
        'filetree.assets.move_count': { zh: '移到回收站（{count}）', en: 'Move to Trash ({count})' },
        'filetree.assets.summary': {
            zh: '未引用图片 {orphans} 张 · 缺失引用 {missing} 条',
            en: '{orphans} unreferenced images · {missing} missing references'
        },
        'filetree.assets.empty': { zh: '没有未引用图片。', en: 'No unreferenced images.' },
        'filetree.assets.missing_heading': { zh: '缺失引用：', en: 'Missing references:' },
        'filetree.assets.load_unavailable': { zh: '无法加载资源。', en: 'Could not load assets.' },
        'filetree.assets.clean_failed': { zh: '清理失败', en: 'Cleanup failed' },
        'filetree.new_in_current_dir': { zh: '在当前目录新建笔记', en: 'New note in current directory' },
        'filetree.confirm_delete_dirty': {
            zh: '当前文档有未保存的修改，删除后不会保存。确定继续吗？',
            en: 'This document has unsaved changes that will not be saved if deleted. Continue?'
        }
    };
    if (window.NmI18n && typeof window.NmI18n.register === 'function') {
        window.NmI18n.register(_CATALOG);
    }
    function _t(key, params) {
        if (window.NmI18n && typeof window.NmI18n.t === 'function') return window.NmI18n.t(key, params);
        var e = _CATALOG[key];
        var s = (e && (e.zh || e.en)) || key;
        if (params) {
            Object.keys(params).forEach(function (k) {
                s = s.split('{' + k + '}').join(params[k] == null ? '' : String(params[k]));
            });
        }
        return s;
    }

    var p = window.NM_PROFILE || {};
    if (p.flavor !== 'project' || p.project_num == null) return;
    var project = p.project_num;
    var base = '/p/' + project + '/';
    var createOverlay = null;
    var deleteOverlay = null;
    var trashOverlay = null;
    var assetsOverlay = null;

    function encodeRel(path) {
        return String(path || '').replace(/^\/+/, '').split('/').map(encodeURIComponent).join('/');
    }

    function makeOverlay(kind) {
        var overlay = document.createElement('div');
        overlay.className = 'nm-note-overlay';
        overlay.hidden = true;
        overlay.dataset.kind = kind;
        document.body.appendChild(overlay);
        overlay.addEventListener('mousedown', function (event) {
            if (event.target === overlay) closeOverlay(overlay);
        });
        return overlay;
    }

    function closeOverlay(overlay) {
        if (!overlay) return;
        overlay.hidden = true;
        if (document.body.classList.contains('nm-note-open')) {
            document.body.classList.remove('nm-note-open');
        }
    }

    function errorText(node, text) {
        node.textContent = text || '';
        node.hidden = !text;
    }

    function ensureCreateDialog() {
        if (createOverlay) return;
        createOverlay = makeOverlay('create');
        createOverlay.innerHTML = '<div class="nm-note-dialog" role="dialog" aria-label="' + _t('filetree.create.title') + '">' +
            '<div class="nm-note-head"><h2>' + _t('filetree.create.title') + '</h2>' +
            '<button type="button" class="nm-note-close" aria-label="' + _t('filetree.close') + '">×</button></div>' +
            '<div class="nm-note-field"><label>' + _t('filetree.create.dir') + '</label><div class="nm-note-dir" id="nm-note-dir"></div></div>' +
            '<div class="nm-note-field"><label for="nm-note-name">' + _t('filetree.create.filename') + '</label>' +
            '<input id="nm-note-name" type="text" value="untitled" autocomplete="off" spellcheck="false"></div>' +
            '<div class="nm-note-field"><label for="nm-note-ext">' + _t('filetree.create.type') + '</label>' +
            '<select id="nm-note-ext"><option value=".md">Markdown (.md)</option>' +
            '<option value=".rst">reStructuredText (.rst)</option>' +
            '<option value=".txt">' + _t('filetree.create.type_txt') + '</option></select></div>' +
            '<div class="nm-note-error" id="nm-note-error" hidden></div>' +
            '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">' + _t('filetree.cancel') + '</button>' +
            '<button type="button" class="nm-note-primary" id="nm-note-create">' + _t('filetree.create.submit') + '</button></div>' +
            '</div>';
        createOverlay.querySelector('.nm-note-close').addEventListener('click', function () {
            closeOverlay(createOverlay);
        });
        createOverlay.querySelector('.nm-note-cancel').addEventListener('click', function () {
            closeOverlay(createOverlay);
        });
        createOverlay.querySelector('#nm-note-name').addEventListener('keydown', function (event) {
            if (event.key === 'Enter') {
                event.preventDefault();
                submitCreate();
            }
        });
        createOverlay.querySelector('#nm-note-create').addEventListener('click', submitCreate);
    }

    function submitCreate() {
        if (!createOverlay) return;
        var dir = createOverlay.dataset.dir || '';
        var nameInput = createOverlay.querySelector('#nm-note-name');
        var extSelect = createOverlay.querySelector('#nm-note-ext');
        var err = createOverlay.querySelector('#nm-note-error');
        var btn = createOverlay.querySelector('#nm-note-create');
        var filename = String(nameInput.value || '').trim();
        if (!filename) {
            errorText(err, _t('filetree.create.err_empty'));
            nameInput.focus();
            return;
        }
        btn.disabled = true;
        errorText(err, '');
        window.__nmSuppressBuildReload = true;
        fetch('/api/create_note_in_dir', {
            method: 'POST',
            headers: {'Content-Type': 'application/json; charset=utf-8'},
            body: JSON.stringify({
                project: project,
                dir_rel_path: dir,
                filename: filename,
                source_ext: extSelect.value || '.md'
            })
        }).then(function (r) {
            return r.json().then(function (data) {
                if (!r.ok || !data.ok) throw new Error(data.error || ('HTTP ' + r.status));
                return data;
            });
        }).then(function (data) {
            var rel = data.html_rel_path ||
                String(data.source_rel_path || '').replace(/\.(md|rst|txt)$/i, '.html');
            var target = data.open_url || (rel ? base + encodeRel(rel) : '');
            if (!target) {
                window.__nmSuppressBuildReload = false;
                btn.disabled = false;
                errorText(err, _t('filetree.create.err_no_url'));
                return;
            }
            btn.textContent = _t('filetree.create.opening');
            window.location.assign(target);
        }).catch(function (e) {
            window.__nmSuppressBuildReload = false;
            btn.disabled = false;
            errorText(err, e && e.message ? e.message : _t('filetree.create.failed'));
        });
    }

    function currentSourceDir() {
        var p = window.NM_PROFILE || {};
        var rel = String(p.source_rel || '').replace(/\\/g, '/');
        if (rel) {
            var slash = rel.lastIndexOf('/');
            return slash >= 0 ? rel.slice(0, slash) : '';
        }
        // 无源码页面（索引页等）source_rel 为空：落到首页 hash 约定。
        // 首页的径向目录图与 Alt+Up 会把当前目录记在 #nm-dir=<path>，
        // “新建笔记”用它作默认目录。
        var hash = String(window.location.hash || '');
        var marker = '#nm-dir=';
        if (hash.indexOf(marker) === 0) {
            try {
                return decodeURIComponent(hash.slice(marker.length));
            } catch (e) {
                return '';
            }
        }
        return '';
    }

    function openCreate(dir) {
        ensureCreateDialog();
        createOverlay.dataset.dir = String(dir || '');
        createOverlay.querySelector('#nm-note-dir').textContent = dir ? dir : _t('filetree.create.root_dir');
        createOverlay.querySelector('#nm-note-name').value = 'untitled';
        var err = createOverlay.querySelector('#nm-note-error');
        errorText(err, '');
        var btn = createOverlay.querySelector('#nm-note-create');
        btn.disabled = false;
        btn.textContent = _t('filetree.create.submit');
        createOverlay.hidden = false;
        document.body.classList.add('nm-note-open');
        var input = createOverlay.querySelector('#nm-note-name');
        setTimeout(function () { input.focus(); input.select(); }, 0);
    }

    function addTextLine(parent, text, className) {
        var div = document.createElement('div');
        div.className = className || '';
        div.textContent = text;
        parent.appendChild(div);
        return div;
    }

    function ensureDeleteDialog() {
        if (deleteOverlay) return;
        deleteOverlay = makeOverlay('delete');
        deleteOverlay.innerHTML = '<div class="nm-note-dialog" role="dialog" aria-label="' + _t('filetree.delete.title') + '">' +
            '<div class="nm-note-head"><h2>' + _t('filetree.delete.title') + '</h2>' +
            '<button type="button" class="nm-note-close" aria-label="' + _t('filetree.close') + '">×</button></div>' +
            '<div class="nm-note-file" id="nm-note-file"></div>' +
            '<div class="nm-note-impact" id="nm-note-impact">' + _t('filetree.delete.checking') + '</div>' +
            '<label class="nm-note-asset-choice" id="nm-note-asset-choice" hidden>' +
            '<input type="checkbox" id="nm-note-delete-assets" checked> ' +
            '<span id="nm-note-asset-text">' + _t('filetree.delete.exclusive_assets') + '</span></label>' +
            '<div class="nm-note-warning">' + _t('filetree.delete.warning_html') + '</div>' +
            '<div class="nm-note-error" id="nm-note-delete-error" hidden></div>' +
            '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">' + _t('filetree.cancel') + '</button>' +
            '<button type="button" class="nm-note-danger" id="nm-note-delete">' + _t('filetree.delete.submit') + '</button></div>' +
            '</div>';
        deleteOverlay.querySelector('.nm-note-close').addEventListener('click', function () {
            closeOverlay(deleteOverlay);
        });
        deleteOverlay.querySelector('.nm-note-cancel').addEventListener('click', function () {
            closeOverlay(deleteOverlay);
        });
        deleteOverlay.querySelector('#nm-note-delete').addEventListener('click', submitDelete);
    }

    function submitDelete() {
        if (!deleteOverlay) return;
        var source = deleteOverlay.dataset.source || '';
        var btn = deleteOverlay.querySelector('#nm-note-delete');
        var err = deleteOverlay.querySelector('#nm-note-delete-error');
        btn.disabled = true;
        errorText(err, '');
        window.__nmSuppressBuildReload = true;
        fetch('/api/delete_note', {
            method: 'POST',
            headers: {'Content-Type': 'application/json; charset=utf-8'},
            body: JSON.stringify({
                project: project,
                source_rel_path: source,
                delete_assets: (function () {
                    var cb = deleteOverlay.querySelector('#nm-note-delete-assets');
                    var choice = deleteOverlay.querySelector('#nm-note-asset-choice');
                    return !!(cb && cb.checked && choice && !choice.hidden);
                })()
            })
        }).then(function (r) {
            return r.json().then(function (data) {
                if (!r.ok || !data.ok) throw new Error(data.error || ('HTTP ' + r.status));
                return data;
            });
        }).then(function () {
            // Close and remove the row immediately.  Navigation may be delayed
            // or blocked by a beforeunload prompt; the user must still see that
            // the note has already moved to trash.
            closeOverlay(deleteOverlay);
            document.querySelectorAll('.nm-file').forEach(function (row) {
                if (row.getAttribute('data-nm-source') === source) row.remove();
            });
            var dir = deleteOverlay.dataset.redirectDir || '';
            setTimeout(function () {
                window.__nmSuppressBuildReload = false;
            }, 1200);
            window.location.href = dir
                ? base + 'index.html#nm-dir=' + encodeURIComponent(dir)
                : base;
        }).catch(function (e) {
            window.__nmSuppressBuildReload = false;
            btn.disabled = false;
            errorText(err, e && e.message ? e.message : _t('filetree.delete.failed'));
        });
    }

    function parentDir(source) {
        var parts = String(source || '').replace(/\\/g, '/').split('/');
        parts.pop();
        return parts.join('/');
    }

    function openDelete(source, title, redirectDir) {
        ensureDeleteDialog();
        deleteOverlay.dataset.source = source;
        deleteOverlay.dataset.redirectDir = redirectDir || parentDir(source);
        deleteOverlay.querySelector('#nm-note-file').textContent = title || source;
        var impact = deleteOverlay.querySelector('#nm-note-impact');
        impact.textContent = _t('filetree.delete.checking');
        var err = deleteOverlay.querySelector('#nm-note-delete-error');
        errorText(err, '');
        var assetChoice = deleteOverlay.querySelector('#nm-note-asset-choice');
        if (assetChoice) {
            assetChoice.hidden = true;
            var assetCb = deleteOverlay.querySelector('#nm-note-delete-assets');
            if (assetCb) assetCb.checked = true;
        }
        deleteOverlay.querySelector('#nm-note-delete').disabled = true;
        deleteOverlay.hidden = false;
        document.body.classList.add('nm-note-open');
        fetch('/api/note_delete_info', {
            method: 'POST',
            headers: {'Content-Type': 'application/json; charset=utf-8'},
            body: JSON.stringify({
                project: project,
                source_rel_path: source
            })
        }).then(function (r) {
            return r.json().then(function (data) {
                if (!r.ok || !data.ok) throw new Error(data.error || ('HTTP ' + r.status));
                return data;
            });
        }).then(function (data) {
            impact.textContent = '';
            addTextLine(impact, _t('filetree.delete.backlinks', {count: data.backlink_count}), 'nm-note-impact-main');
            if (data.backlinks && data.backlinks.length) {
                var list = document.createElement('div');
                list.className = 'nm-note-impact-list';
                data.backlinks.slice(0, 4).forEach(function (item) {
                    addTextLine(list, '· ' + (item.title || item.path), '');
                });
                impact.appendChild(list);
            }
            addTextLine(impact, _t('filetree.delete.images', {count: data.image_count}), 'nm-note-impact-main');
            if (data.image_count) {
                addTextLine(
                    impact,
                    _t('filetree.delete.image_breakdown', {
                        exclusive: data.exclusive_image_count || 0,
                        shared: data.shared_image_count || 0
                    }),
                    'nm-note-impact-list'
                );
            }
            if (data.images && data.images.length) {
                var images = document.createElement('div');
                images.className = 'nm-note-impact-list';
                data.images.slice(0, 4).forEach(function (name) {
                    addTextLine(images, '· ' + name, '');
                });
                impact.appendChild(images);
            }
            var choice = deleteOverlay.querySelector('#nm-note-asset-choice');
            var choiceText = deleteOverlay.querySelector('#nm-note-asset-text');
            if (choice && choiceText && data.exclusive_image_count > 0) {
                choice.hidden = false;
                choiceText.textContent = _t('filetree.delete.exclusive_assets_count', {
                    count: data.exclusive_image_count
                });
            }
            deleteOverlay.querySelector('#nm-note-delete').disabled = false;
        }).catch(function (e) {
            impact.textContent = _t('filetree.delete.impact_unavailable');
            errorText(err, e && e.message ? e.message : _t('filetree.delete.check_failed'));
            deleteOverlay.querySelector('#nm-note-delete').disabled = false;
        });
    }

    function ensureTrashDialog() {
        if (trashOverlay) return;
        trashOverlay = makeOverlay('trash');
        trashOverlay.innerHTML = '<div class="nm-note-dialog" role="dialog" aria-label="' + _t('filetree.trash.title') + '">' +
            '<div class="nm-note-head"><h2>' + _t('filetree.trash.title') + '</h2>' +
            '<button type="button" class="nm-note-close" aria-label="' + _t('filetree.close') + '">×</button></div>' +
            '<div class="nm-trash-list" id="nm-trash-list">' + _t('filetree.loading') + '</div>' +
            '<div class="nm-note-error" id="nm-trash-error" hidden></div>' +
            '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">' + _t('filetree.close') + '</button></div>' +
            '</div>';
        trashOverlay.querySelector('.nm-note-close').addEventListener('click', function () {
            closeOverlay(trashOverlay);
        });
        trashOverlay.querySelector('.nm-note-cancel').addEventListener('click', function () {
            closeOverlay(trashOverlay);
        });
    }

    function formatSize(size) {
        var n = Number(size) || 0;
        if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + ' MB';
        if (n >= 1024) return Math.round(n / 1024) + ' KB';
        return n + ' B';
    }

    function renderTrash(data) {
        var list = trashOverlay.querySelector('#nm-trash-list');
        var err = trashOverlay.querySelector('#nm-trash-error');
        errorText(err, '');
        list.textContent = '';
        var items = (data && data.items) || [];
        if (!items.length) {
            addTextLine(list, _t('filetree.trash.empty'), 'nm-trash-empty');
            return;
        }
        items.forEach(function (item) {
            var row = document.createElement('div');
            row.className = 'nm-trash-item';
            var main = document.createElement('div');
            main.className = 'nm-trash-main';
            addTextLine(main, item.title || item.source_rel_path || _t('filetree.trash.untitled'), 'nm-trash-title');
            addTextLine(main, item.source_rel_path || '', 'nm-trash-path');
            var meta = [];
            if (item.created_at) meta.push(String(item.created_at).replace('T', ' '));
            if (item.asset_count) meta.push(_t('filetree.trash.assets_count', {count: item.asset_count}));
            if (item.size) meta.push(formatSize(item.size));
            if (item.legacy) meta.push(_t('filetree.trash.legacy'));
            addTextLine(main, meta.join(' · '), 'nm-trash-meta');
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'nm-trash-restore';
            btn.textContent = _t('filetree.trash.restore');
            btn.addEventListener('click', function () {
                btn.disabled = true;
                errorText(err, '');
                fetch('/api/trash_restore', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json; charset=utf-8'},
                    body: JSON.stringify({project: project, trash_id: item.trash_id})
                }).then(function (r) {
                    return r.json().then(function (d) {
                        if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
                        return d;
                    });
                }).then(function () {
                    window.location.href = base;
                }).catch(function (e) {
                    btn.disabled = false;
                    errorText(err, e && e.message ? e.message : _t('filetree.trash.restore_failed'));
                });
            });
            row.appendChild(main);
            row.appendChild(btn);
            list.appendChild(row);
        });
    }

    function openTrash() {
        ensureTrashDialog();
        var list = trashOverlay.querySelector('#nm-trash-list');
        var err = trashOverlay.querySelector('#nm-trash-error');
        errorText(err, '');
        list.textContent = _t('filetree.loading');
        trashOverlay.hidden = false;
        document.body.classList.add('nm-note-open');
        fetch('/api/trash_list', {
            method: 'POST',
            headers: {'Content-Type': 'application/json; charset=utf-8'},
            body: JSON.stringify({project: project})
        }).then(function (r) {
            return r.json().then(function (d) {
                if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
                return d;
            });
        }).then(renderTrash).catch(function (e) {
            list.textContent = _t('filetree.trash.load_unavailable');
            errorText(err, e && e.message ? e.message : _t('filetree.load_failed'));
        });
    }

    function ensureAssetsDialog() {
        if (assetsOverlay) return;
        assetsOverlay = makeOverlay('assets');
        assetsOverlay.innerHTML = '<div class="nm-note-dialog nm-assets-dialog" role="dialog" aria-label="' + _t('filetree.assets.title') + '">' +
            '<div class="nm-note-head"><h2>' + _t('filetree.assets.title') + '</h2>' +
            '<button type="button" class="nm-note-close" aria-label="' + _t('filetree.close') + '">×</button></div>' +
            '<div class="nm-assets-summary" id="nm-assets-summary"></div>' +
            '<div class="nm-assets-toolbar"><label class="nm-assets-all"><input type="checkbox" id="nm-assets-all"> ' + _t('filetree.assets.select_all') + '</label>' +
            '<button type="button" class="nm-note-danger" id="nm-assets-trash" disabled>' + _t('filetree.delete.submit') + '</button></div>' +
            '<div class="nm-assets-list" id="nm-assets-list">' + _t('filetree.loading') + '</div>' +
            '<div class="nm-assets-missing" id="nm-assets-missing"></div>' +
            '<div class="nm-note-error" id="nm-assets-error" hidden></div>' +
            '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">' + _t('filetree.close') + '</button></div>' +
            '</div>';
        assetsOverlay.querySelector('.nm-note-close').addEventListener('click', function () {
            closeOverlay(assetsOverlay);
        });
        assetsOverlay.querySelector('.nm-note-cancel').addEventListener('click', function () {
            closeOverlay(assetsOverlay);
        });
        assetsOverlay.querySelector('#nm-assets-all').addEventListener('change', function () {
            var checked = this.checked;
            assetsOverlay.querySelectorAll('.nm-asset-check').forEach(function (cb) {
                cb.checked = checked;
            });
            updateAssetTrashButton();
        });
        assetsOverlay.querySelector('#nm-assets-trash').addEventListener('click', trashSelectedAssets);
        assetsOverlay.addEventListener('change', function (event) {
            if (event.target && event.target.classList.contains('nm-asset-check')) {
                updateAssetTrashButton();
            }
        });
    }

    function updateAssetTrashButton() {
        if (!assetsOverlay) return;
        var n = assetsOverlay.querySelectorAll('.nm-asset-check:checked').length;
        var btn = assetsOverlay.querySelector('#nm-assets-trash');
        btn.disabled = n === 0;
        btn.textContent = n ? _t('filetree.assets.move_count', {count: n}) : _t('filetree.delete.submit');
    }

    function renderAssets(data) {
        var list = assetsOverlay.querySelector('#nm-assets-list');
        var summary = assetsOverlay.querySelector('#nm-assets-summary');
        var missingBox = assetsOverlay.querySelector('#nm-assets-missing');
        var err = assetsOverlay.querySelector('#nm-assets-error');
        var items = (data && data.items) || [];
        var missing = (data && data.missing) || [];
        errorText(err, '');
        summary.textContent = _t('filetree.assets.summary', {
            orphans: items.length,
            missing: missing.length
        });
        list.textContent = '';
        missingBox.textContent = '';
        if (!items.length) {
            addTextLine(list, _t('filetree.assets.empty'), 'nm-assets-empty');
        }
        items.forEach(function (item) {
            var row = document.createElement('label');
            row.className = 'nm-asset-item';
            var cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.className = 'nm-asset-check';
            cb.value = item.path;
            var img = document.createElement('img');
            img.loading = 'lazy';
            img.alt = '';
            img.src = base + encodeRel(item.path);
            img.addEventListener('error', function () { img.style.display = 'none'; });
            var main = document.createElement('div');
            main.className = 'nm-asset-main';
            addTextLine(main, item.path, 'nm-asset-path');
            addTextLine(main, formatSize(item.size), 'nm-asset-size');
            row.appendChild(cb);
            row.appendChild(img);
            row.appendChild(main);
            list.appendChild(row);
        });
        if (missing.length) {
            addTextLine(missingBox, _t('filetree.assets.missing_heading'), 'nm-assets-missing-title');
            missing.slice(0, 8).forEach(function (p) {
                addTextLine(missingBox, '· ' + p, 'nm-asset-missing');
            });
        }
        assetsOverlay.querySelector('#nm-assets-all').checked = false;
        updateAssetTrashButton();
    }

    function loadAssets() {
        var list = assetsOverlay.querySelector('#nm-assets-list');
        var err = assetsOverlay.querySelector('#nm-assets-error');
        list.textContent = _t('filetree.loading');
        errorText(err, '');
        fetch('/api/orphan_assets', {
            method: 'POST',
            headers: {'Content-Type': 'application/json; charset=utf-8'},
            body: JSON.stringify({project: project})
        }).then(function (r) {
            return r.json().then(function (d) {
                if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
                return d;
            });
        }).then(renderAssets).catch(function (e) {
            list.textContent = _t('filetree.assets.load_unavailable');
            errorText(err, e && e.message ? e.message : _t('filetree.load_failed'));
        });
    }

    function openAssets() {
        ensureAssetsDialog();
        assetsOverlay.hidden = false;
        document.body.classList.add('nm-note-open');
        loadAssets();
    }

    function trashSelectedAssets() {
        if (!assetsOverlay) return;
        var paths = [];
        assetsOverlay.querySelectorAll('.nm-asset-check:checked').forEach(function (cb) {
            paths.push(cb.value);
        });
        if (!paths.length) return;
        var btn = assetsOverlay.querySelector('#nm-assets-trash');
        var err = assetsOverlay.querySelector('#nm-assets-error');
        btn.disabled = true;
        fetch('/api/trash_orphans', {
            method: 'POST',
            headers: {'Content-Type': 'application/json; charset=utf-8'},
            body: JSON.stringify({project: project, paths: paths})
        }).then(function (r) {
            return r.json().then(function (d) {
                if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
                return d;
            });
        }).then(function () {
            errorText(err, '');
            loadAssets();
        }).catch(function (e) {
            btn.disabled = false;
            errorText(err, e && e.message ? e.message : _t('filetree.assets.clean_failed'));
        });
    }

    var assetsBtn = document.getElementById('nm-assets-open');
    if (assetsBtn) {
        assetsBtn.addEventListener('click', openAssets);
    }

    var trashBtn = document.getElementById('nm-trash-open');
    if (trashBtn) {
        trashBtn.addEventListener('click', openTrash);
    }

    var rootBtn = document.getElementById('nm-new-root');
    if (rootBtn) {
        rootBtn.title = _t('filetree.new_in_current_dir');
        rootBtn.setAttribute('data-i18n-title', 'filetree.new_in_current_dir');
        rootBtn.addEventListener('click', function () { openCreate(currentSourceDir()); });
    }
    document.querySelectorAll('[data-nm-add-dir]').forEach(function (btn) {
        btn.addEventListener('click', function (event) {
            event.preventDefault();
            event.stopPropagation();
            openCreate(btn.getAttribute('data-nm-add-dir') || '');
        });
    });
    document.querySelectorAll('[data-nm-delete-source]').forEach(function (btn) {
        btn.addEventListener('click', function (event) {
            event.preventDefault();
            event.stopPropagation();
            openDelete(
                btn.getAttribute('data-nm-delete-source') || '',
                btn.getAttribute('data-nm-delete-title') || ''
            );
        });
    });
    var currentDelete = document.getElementById('nm-delete-current');
    if (currentDelete) {
        currentDelete.addEventListener('click', function (event) {
            event.preventDefault();
            if (window.__nmDirty && !window.confirm(_t('filetree.confirm_delete_dirty'))) return;
            var source = currentDelete.getAttribute('data-nm-delete-source') || '';
            openDelete(
                source,
                currentDelete.getAttribute('data-nm-delete-title') || '',
                parentDir(source)
            );
        });
    }
    if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
        window.NmI18n.onChange(function () {
            if (createOverlay && createOverlay.hidden) {
                if (createOverlay.parentNode) createOverlay.parentNode.removeChild(createOverlay);
                createOverlay = null;
            }
            if (deleteOverlay && deleteOverlay.hidden) {
                if (deleteOverlay.parentNode) deleteOverlay.parentNode.removeChild(deleteOverlay);
                deleteOverlay = null;
            }
            if (trashOverlay && trashOverlay.hidden) {
                if (trashOverlay.parentNode) trashOverlay.parentNode.removeChild(trashOverlay);
                trashOverlay = null;
            }
            if (assetsOverlay && assetsOverlay.hidden) {
                if (assetsOverlay.parentNode) assetsOverlay.parentNode.removeChild(assetsOverlay);
                assetsOverlay = null;
            }
        });
    }
    document.addEventListener('keydown', function (event) {
        if (event.key !== 'Escape') return;
        if (createOverlay && !createOverlay.hidden) {
            event.preventDefault();
            closeOverlay(createOverlay);
        } else if (deleteOverlay && !deleteOverlay.hidden) {
            event.preventDefault();
            closeOverlay(deleteOverlay);
        } else if (trashOverlay && !trashOverlay.hidden) {
            event.preventDefault();
            closeOverlay(trashOverlay);
        } else if (assetsOverlay && !assetsOverlay.hidden) {
            event.preventDefault();
            closeOverlay(assetsOverlay);
        }
    });
})();
