/* Mermaid code-block editor with live preview, templates and line palette. */
(function () {
  'use strict';

  var _CATALOG = {
    'mermaid_ed.btn.title': {
      zh: '编辑/插入 Mermaid：编辑光标处的图或插入新图',
      en: 'Edit/Insert Mermaid: edit diagram at cursor or insert a new diagram'
    },
    'mermaid_ed.btn.aria': { zh: '编辑或插入 Mermaid', en: 'Edit or Insert Mermaid' },
    'mermaid_ed.writable_only': {
      zh: 'Mermaid 编辑器仅在可写的源文件页签可用',
      en: 'Mermaid editor is only available in writable Source view'
    },
    'mermaid_ed.err.case_mismatch': {
      zh: '第一行“{bad}”不是图类型：mermaid 区分大小写，应为“{good}”',
      en: 'First line "{bad}" is not a diagram type: Mermaid is case-sensitive, did you mean "{good}"?'
    },
    'mermaid_ed.dialog_title': { zh: '编辑 Mermaid', en: 'Edit Mermaid' },
    'mermaid_ed.close': { zh: '关闭', en: 'Close' },
    'mermaid_ed.cancel': { zh: '取消', en: 'Cancel' },
    'mermaid_ed.cancel_esc': { zh: '取消（Esc）', en: 'Cancel (Esc)' },
    'mermaid_ed.template_label': { zh: '模板 ', en: 'Template ' },
    'mermaid_ed.apply': { zh: '应用到源文件', en: 'Apply to Source' },
    'mermaid_ed.param_dialog_aria': { zh: '插入 Mermaid 元素', en: 'Insert Mermaid Element' },
    'mermaid_ed.generated_label': { zh: '生成的 Mermaid：', en: 'Generated Mermaid:' },
    'mermaid_ed.diagram_label': { zh: '示意图：', en: 'Preview:' },
    'mermaid_ed.insert': { zh: '插入', en: 'Insert' },
    'mermaid_ed.diagram_empty': { zh: '示意图', en: 'Preview' },
    'mermaid_ed.diagram_unavailable': { zh: '示意图不可用：{err}', en: 'Preview unavailable: {err}' },
    'mermaid_ed.syntax_error': { zh: 'Mermaid 语法错误', en: 'Mermaid syntax error' },
    'mermaid_ed.fill_required': { zh: '请填写：{fields}', en: 'Please fill in: {fields}' },
    'mermaid_ed.cannot_generate': { zh: '无法生成 Mermaid 源码', en: 'Failed to generate Mermaid code' },
    'mermaid_ed.elements_title': { zh: '{group}元素', en: '{group} Elements' },
    'mermaid_ed.fill_params_hint': { zh: '填写参数', en: 'Configure parameters' },
    'mermaid_ed.palette_btn_title': { zh: '{label}（{hint}）', en: '{label} ({hint})' },
    'mermaid_ed.pie_show_data': { zh: ' 显示数值（showData）', en: ' Show values (showData)' },
    'mermaid_ed.pie_title': { zh: '标题 ', en: 'Title ' },
    'mermaid_ed.pie_title_placeholder': { zh: '可留空', en: 'Optional' },
    'mermaid_ed.preview_empty': { zh: 'Mermaid 预览', en: 'Mermaid preview' },
    'mermaid_ed.empty_error': { zh: 'Mermaid 源码不能为空', en: 'Mermaid source cannot be empty' },
    'mermaid_ed.applied_stay': {
      zh: 'Mermaid 已应用到源文件（编辑框仍打开；:wq 或“应用到源文件”关闭）',
      en: 'Mermaid applied to source (editor remains open; use :wq or "Apply to Source" to close)'
    },
    'mermaid_ed.applied': {
      zh: 'Mermaid 已应用到源文件；请继续编辑文本，完成后保存退出',
      en: 'Mermaid applied to source; continue editing and save when done'
    }
  };
  if (window.NmI18n && typeof window.NmI18n.register === 'function') {
    window.NmI18n.register(_CATALOG);
  }
  function _isEn() {
    if (!window.NmI18n) return window.NM_LANG === 'en';
    var l = typeof window.NmI18n.getLang === 'function' ? window.NmI18n.getLang() : window.NmI18n.lang;
    return l === 'en';
  }
  function _L(zh, en) {
    return _isEn() ? en : zh;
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

  var TEMPLATES = [
    {
      key: 'flow', label: '流程图', enLabel: 'Flowchart',
      text: 'flowchart TD\n    A[开始] --> B{判断}\n    B -->|是| C[结束]\n    B -->|否| D[处理]\n    D --> B',
      enText: 'flowchart TD\n    A[Start] --> B{Decision}\n    B -->|Yes| C[End]\n    B -->|No| D[Process]\n    D --> B'
    },
    {
      key: 'sequence', label: '时序图', enLabel: 'Sequence Diagram',
      text: 'sequenceDiagram\n    participant A as 客户端\n    participant B as 服务端\n    A->>B: 请求\n    B-->>A: 响应',
      enText: 'sequenceDiagram\n    participant A as Client\n    participant B as Server\n    A->>B: Request\n    B-->>A: Response'
    },
    {
      key: 'class', label: '类图', enLabel: 'Class Diagram',
      text: 'classDiagram\n    class Animal {\n        +String name\n        +move()\n    }\n    Animal <|-- Dog'
    },
    {
      key: 'state', label: '状态图', enLabel: 'State Diagram',
      text: 'stateDiagram-v2\n    [*] --> Idle\n    Idle --> Running: start\n    Running --> Idle: stop\n    Idle --> [*]'
    },
    {
      key: 'er', label: 'ER 图', enLabel: 'ER Diagram',
      text: 'erDiagram\n    USER ||--o{ ORDER : places\n    USER {\n        string name\n        string email\n    }\n    ORDER {\n        int id\n    }'
    },
    {
      key: 'gantt', label: '甘特图', enLabel: 'Gantt Chart',
      text: 'gantt\n    title 项目计划\n    dateFormat YYYY-MM-DD\n    section 设计\n    需求 :a1, 2026-01-01, 7d\n    实现 :after a1, 14d',
      enText: 'gantt\n    title Project Plan\n    dateFormat YYYY-MM-DD\n    section Design\n    Spec :a1, 2026-01-01, 7d\n    Build :after a1, 14d'
    },
    {
      key: 'pie', label: '饼图', enLabel: 'Pie Chart',
      text: 'pie title 分布\n    "A" : 40\n    "B" : 35\n    "C" : 25',
      enText: 'pie title Distribution\n    "A" : 40\n    "B" : 35\n    "C" : 25'
    },
    {
      key: 'git', label: 'Git 图', enLabel: 'Git Graph',
      text: 'gitGraph\n    commit\n    branch feature\n    checkout feature\n    commit\n    checkout main\n    merge feature'
    }
  ];

  var PALETTE = {
    flow: {label: '流程图', enLabel: 'Flowchart', items: [
      {label: '矩形节点', enLabel: 'Rectangle Node', params: [
        {key: 'id', label: '节点 ID', enLabel: 'Node ID', placeholder: 'A', required: true},
        {key: 'text', label: '显示文字', enLabel: 'Label', placeholder: '节点', enPlaceholder: 'Node'}
      ], build: function (v) {
        return (v.id || 'A') + '[' + (v.text || _L('节点', 'Node')) + ']';
      }},
      {label: '圆角节点', enLabel: 'Rounded Node', params: [
        {key: 'id', label: '节点 ID', enLabel: 'Node ID', placeholder: 'A', required: true},
        {key: 'text', label: '显示文字', enLabel: 'Label', placeholder: '节点', enPlaceholder: 'Node'}
      ], build: function (v) {
        return (v.id || 'A') + '(' + (v.text || _L('节点', 'Node')) + ')';
      }},
      {label: '判断节点', enLabel: 'Decision Node', params: [
        {key: 'id', label: '节点 ID', enLabel: 'Node ID', placeholder: 'A', required: true},
        {key: 'text', label: '显示文字', enLabel: 'Label', placeholder: '条件', enPlaceholder: 'Condition'}
      ], build: function (v) {
        return (v.id || 'A') + '{' + (v.text || _L('条件', 'Condition')) + '}';
      }},
      {label: '圆形节点', enLabel: 'Circle Node', params: [
        {key: 'id', label: '节点 ID', enLabel: 'Node ID', placeholder: 'A', required: true},
        {key: 'text', label: '显示文字', enLabel: 'Label', placeholder: '节点', enPlaceholder: 'Node'}
      ], build: function (v) {
        return (v.id || 'A') + '((' + (v.text || _L('节点', 'Node')) + '))';
      }},
      {label: '数据库节点', enLabel: 'Database Node', params: [
        {key: 'id', label: '节点 ID', enLabel: 'Node ID', placeholder: 'A', required: true},
        {key: 'text', label: '显示文字', enLabel: 'Label', placeholder: '数据库', enPlaceholder: 'Database'}
      ], build: function (v) {
        return (v.id || 'A') + '[(' + (v.text || _L('数据库', 'Database')) + ')]';
      }},
      {label: '子流程', enLabel: 'Subprocess', params: [
        {key: 'id', label: '节点 ID', enLabel: 'Node ID', placeholder: 'A', required: true},
        {key: 'text', label: '显示文字', enLabel: 'Label', placeholder: '子流程', enPlaceholder: 'Subprocess'}
      ], build: function (v) {
        return (v.id || 'A') + '[[' + (v.text || _L('子流程', 'Subprocess')) + ']]';
      }},
      {label: '箭头', enLabel: 'Arrow', params: [
        {key: 'from', label: '起点', enLabel: 'From', placeholder: 'A', required: true},
        {key: 'to', label: '终点', enLabel: 'To', placeholder: 'B', required: true},
        {key: 'label', label: '箭头文字', enLabel: 'Edge label', placeholder: '可选', enPlaceholder: 'Optional'},
        {key: 'style', label: '线型', enLabel: 'Line style', type: 'select', options: [
          {value: '-->', label: '实线箭头', enLabel: 'Solid arrow'},
          {value: '-.->', label: '虚线箭头', enLabel: 'Dotted arrow'},
          {value: '==>', label: '粗箭头', enLabel: 'Thick arrow'},
          {value: '---', label: '无箭头实线', enLabel: 'Solid line'}
        ]}
      ], build: function (v) {
        var label = v.label ? '|' + v.label + '|' : '';
        return (v.from || 'A') + ' ' + (v.style || '-->') + label + ' ' + (v.to || 'B');
      }},
      {label: '子图', enLabel: 'Subgraph', params: [
        {key: 'name', label: '子图名称', enLabel: 'Subgraph name', placeholder: '名称', enPlaceholder: 'Group', required: true}
      ], build: function (v) {
        return 'subgraph ' + (v.name || _L('名称', 'Group')) + '\n    A --> B\nend';
      }},
      {label: '注释', enLabel: 'Comment', params: [
        {key: 'text', label: '注释内容', enLabel: 'Comment text', placeholder: '说明', enPlaceholder: 'Comment', required: true}
      ], build: function (v) {
        return '%% ' + (v.text || _L('说明', 'Comment'));
      }}
    ]},
    sequence: {label: '时序图', enLabel: 'Sequence Diagram', items: [
      {label: '参与者', enLabel: 'Participant', params: [
        {key: 'alias', label: '别名', enLabel: 'Alias', placeholder: 'A', required: true},
        {key: 'name', label: '显示名称', enLabel: 'Display name', placeholder: '名称', enPlaceholder: 'Name'}
      ], build: function (v) {
        return 'participant ' + (v.alias || 'A') + (v.name ? ' as ' + v.name : '');
      }},
      {label: '消息', enLabel: 'Message', params: [
        {key: 'from', label: '发送方', enLabel: 'From', placeholder: 'A', required: true},
        {key: 'to', label: '接收方', enLabel: 'To', placeholder: 'B', required: true},
        {key: 'text', label: '消息', enLabel: 'Message', placeholder: '消息', enPlaceholder: 'Message', required: true},
        {key: 'arrow', label: '线型', enLabel: 'Arrow style', type: 'select', options: [
          {value: '->>', label: '实线箭头', enLabel: 'Solid arrow'},
          {value: '-->>', label: '虚线箭头', enLabel: 'Dotted arrow'},
          {value: '-)', label: '开放箭头', enLabel: 'Open arrow'},
          {value: '--x', label: '叉号', enLabel: 'Cross arrow'}
        ]}
      ], build: function (v) {
        return (v.from || 'A') + (v.arrow || '->>') + (v.to || 'B') + ': ' + (v.text || _L('消息', 'Message'));
      }},
      {label: '备注', enLabel: 'Note', params: [
        {key: 'position', label: '位置', enLabel: 'Position', type: 'select', options: [
          {value: 'over', label: '覆盖', enLabel: 'Over'},
          {value: 'right of', label: '右侧', enLabel: 'Right of'},
          {value: 'left of', label: '左侧', enLabel: 'Left of'}
        ]},
        {key: 'target', label: '对象', enLabel: 'Participant', placeholder: 'A', required: true},
        {key: 'text', label: '备注', enLabel: 'Note text', placeholder: '说明', enPlaceholder: 'Note', required: true}
      ], build: function (v) {
        return 'Note ' + (v.position || 'over') + ' ' + (v.target || 'A') + ': ' + (v.text || _L('说明', 'Note'));
      }},
      {label: '循环', enLabel: 'Loop', params: [
        {key: 'condition', label: '条件', enLabel: 'Condition', placeholder: '条件', enPlaceholder: 'Condition', required: true},
        {key: 'from', label: '发送方', enLabel: 'From', placeholder: 'A'},
        {key: 'to', label: '接收方', enLabel: 'To', placeholder: 'B'},
        {key: 'text', label: '消息', enLabel: 'Message', placeholder: '消息', enPlaceholder: 'Message'}
      ], build: function (v) {
        return 'loop ' + (v.condition || _L('条件', 'Condition')) + '\n    ' +
          (v.from || 'A') + '->>' + (v.to || 'B') + ': ' + (v.text || _L('消息', 'Message')) + '\nend';
      }},
      {label: '条件', enLabel: 'Alt / Else', params: [
        {key: 'condition', label: '条件', enLabel: 'Condition', placeholder: '条件', enPlaceholder: 'Condition', required: true},
        {key: 'yes', label: '成立时消息', enLabel: 'Then message', placeholder: '成立', enPlaceholder: 'Success'},
        {key: 'no', label: '否则消息', enLabel: 'Else message', placeholder: '不成立', enPlaceholder: 'Failure'}
      ], build: function (v) {
        return 'alt ' + (v.condition || _L('条件', 'Condition')) + '\n    A->>B: ' + (v.yes || _L('成立', 'Success')) +
          '\nelse ' + _L('否则', 'else') + '\n    A->>B: ' + (v.no || _L('不成立', 'Failure')) + '\nend';
      }},
      {label: '激活', enLabel: 'Activate', params: [
        {key: 'participant', label: '参与者', enLabel: 'Participant', placeholder: 'A', required: true}
      ], build: function (v) {
        return 'activate ' + (v.participant || 'A');
      }},
      {label: '取消激活', enLabel: 'Deactivate', params: [
        {key: 'participant', label: '参与者', enLabel: 'Participant', placeholder: 'A', required: true}
      ], build: function (v) {
        return 'deactivate ' + (v.participant || 'A');
      }}
    ]},
    'class': {label: '类图', enLabel: 'Class Diagram', items: [
      {label: '类', enLabel: 'Class', insert: 'class Name'},
      {label: '属性', enLabel: 'Attribute', insert: '+String name'},
      {label: '方法', enLabel: 'Method', insert: '+method()'},
      {label: '继承', enLabel: 'Inheritance', insert: 'A <|-- B'},
      {label: '组合', enLabel: 'Composition', insert: 'A *-- B'},
      {label: '聚合', enLabel: 'Aggregation', insert: 'A o-- B'},
      {label: '关联', enLabel: 'Association', insert: 'A --> B'},
      {label: '依赖', enLabel: 'Dependency', insert: 'A ..> B'},
      {label: '注释', enLabel: 'Note', insert: 'note for A "说明"', enInsert: 'note for A "Note"'}
    ]},
    state: {label: '状态图', enLabel: 'State Diagram', items: [
      {label: '开始', enLabel: 'Start', insert: '[*] --> State'},
      {label: '结束', enLabel: 'End', insert: 'State --> [*]'},
      {label: '转移', enLabel: 'Transition', insert: 'State --> State2 : event'},
      {label: '复合状态', enLabel: 'Composite State', insert: 'state 复合状态 {\n    [*] --> A\n}', enInsert: 'state Composite {\n    [*] --> A\n}'},
      {label: '选择', enLabel: 'Choice', insert: 'state 选择 <<choice>>', enInsert: 'state Choice <<choice>>'},
      {label: '分叉', enLabel: 'Fork', insert: 'state 分叉 <<fork>>', enInsert: 'state Fork <<fork>>'},
      {label: '汇合', enLabel: 'Join', insert: 'state 汇合 <<join>>', enInsert: 'state Join <<join>>'},
      {label: '备注', enLabel: 'Note', insert: 'note right of State : 说明', enInsert: 'note right of State : Note'}
    ]},
    er: {label: 'ER 图', enLabel: 'ER Diagram', items: [
      {label: '实体', enLabel: 'Entity', insert: 'ENTITY'},
      {label: '实体字段', enLabel: 'Entity Fields', insert: 'ENTITY {\n    string name\n}'},
      {label: '一对多', enLabel: 'One-to-Many', insert: 'A ||--o{ B : relation'},
      {label: '一对一', enLabel: 'One-to-One', insert: 'A ||--|| B : relation'},
      {label: '多对多', enLabel: 'Many-to-Many', insert: 'A }o--o{ B : relation'},
      {label: '主键', enLabel: 'Primary Key', insert: 'string id PK'},
      {label: '外键', enLabel: 'Foreign Key', insert: 'int other_id FK'}
    ]},
    gantt: {label: '甘特图', enLabel: 'Gantt Chart', items: [
      {label: '分区', enLabel: 'Section', insert: 'section 名称', enInsert: 'section Name'},
      {label: '任务', enLabel: 'Task', insert: '任务 :a1, 2026-01-01, 7d', enInsert: 'Task :a1, 2026-01-01, 7d'},
      {label: '接续任务', enLabel: 'After Task', insert: '任务 :after a1, 5d', enInsert: 'Task :after a1, 5d'},
      {label: '里程碑', enLabel: 'Milestone', insert: '里程碑 :milestone, m1, 2026-01-10, 0d', enInsert: 'Milestone :milestone, m1, 2026-01-10, 0d'},
      {label: '完成状态', enLabel: 'Done Task', insert: '任务 :done, a2, 2026-01-01, 3d', enInsert: 'Task :done, a2, 2026-01-01, 3d'},
      {label: '进行中', enLabel: 'Active Task', insert: '任务 :active, a3, 2026-01-04, 3d', enInsert: 'Task :active, a3, 2026-01-04, 3d'}
    ]},
    pie: {label: '饼图', enLabel: 'Pie Chart', items: [
      {label: '数据项', enLabel: 'Slice', insert: '"标签" : 40', enInsert: '"Label" : 40'}
    ]},
    git: {label: 'Git 图', enLabel: 'Git Graph', items: [
      {label: '提交', enLabel: 'Commit', params: [
        {key: 'id', label: '提交 ID', enLabel: 'Commit ID', placeholder: 'abc123'},
        {key: 'tag', label: '标签', enLabel: 'Tag', placeholder: 'v1.0'},
        {key: 'type', label: '类型', enLabel: 'Type', type: 'select', options: [
          {value: '', label: '普通', enLabel: 'Normal'},
          {value: 'HIGHLIGHT', label: '高亮', enLabel: 'Highlight'},
          {value: 'REVERSE', label: '反向', enLabel: 'Reverse'}
        ]}
      ], build: function (v) {
        var out = 'commit';
        if (v.id) out += ' id: "' + String(v.id).replace(/"/g, '\\"') + '"';
        if (v.tag) out += ' tag: "' + String(v.tag).replace(/"/g, '\\"') + '"';
        if (v.type) out += ' type: ' + v.type;
        return out;
      }},
      {label: '分支', enLabel: 'Branch', params: [
        {key: 'name', label: '分支名', enLabel: 'Branch name', placeholder: 'feature', required: true}
      ], build: function (v) { return 'branch ' + (v.name || 'feature'); }},
      {label: '切换分支', enLabel: 'Checkout', params: [
        {key: 'name', label: '分支名', enLabel: 'Branch name', placeholder: 'feature', required: true}
      ], build: function (v) { return 'checkout ' + (v.name || 'feature'); }},
      {label: '合并', enLabel: 'Merge', params: [
        {key: 'name', label: '分支名', enLabel: 'Branch name', placeholder: 'feature', required: true},
        {key: 'id', label: '合并提交 ID', enLabel: 'Merge commit ID', placeholder: 'abc123'}
      ], build: function (v) {
        return 'merge ' + (v.name || 'feature') +
          (v.id ? ' id: "' + String(v.id).replace(/"/g, '\\"') + '"' : '');
      }},
      {label: '标签', enLabel: 'Tag', params: [
        {key: 'name', label: '标签名', enLabel: 'Tag name', placeholder: 'v1.0', required: true}
      ], build: function (v) { return 'tag ' + (v.name || 'v1.0'); }},
      {label: '樱桃采摘', enLabel: 'Cherry-pick', params: [
        {key: 'id', label: '提交 ID', enLabel: 'Commit ID', placeholder: 'abc123', required: true}
      ], build: function (v) {
        return 'cherry-pick id: "' + String(v.id || 'abc123').replace(/"/g, '\\"') + '"';
      }}
    ]}
  };

  function iconHtml(name) {
    return window.NmIcons ? window.NmIcons.html(name) : '';
  }

  function paletteIcon(label) {
    var icons = {
      '矩形节点': 'shape-rect', '圆角节点': 'shape-round', '判断节点': 'shape-diamond',
      '圆形节点': 'shape-circle', '数据库节点': 'shape-db', '子流程': 'shape-subprocess',
      '箭头': 'shape-arrow', '子图': 'shape-subgraph', '注释': 'shape-note',
      '参与者': 'shape-participant', '消息': 'shape-message', '备注': 'shape-note',
      '循环': 'shape-loop', '条件': 'shape-condition', '激活': 'shape-activate',
      '取消激活': 'shape-deactivate',
      '类': 'shape-class', '属性': 'shape-attr', '方法': 'shape-method',
      '继承': 'shape-inherit', '组合': 'shape-compose', '聚合': 'shape-aggregate',
      '关联': 'shape-associate', '依赖': 'shape-depend',
      '开始': 'shape-start', '结束': 'shape-end', '转移': 'shape-transition',
      '复合状态': 'shape-state', '选择': 'shape-choice', '分叉': 'shape-fork', '汇合': 'shape-join',
      '实体': 'shape-entity', '实体字段': 'shape-field', '一对多': 'shape-one-many',
      '一对一': 'shape-one-one', '多对多': 'shape-many-many', '主键': 'shape-key',
      '外键': 'shape-key', '分区': 'shape-partition', '任务': 'shape-task',
      '接续任务': 'shape-task', '里程碑': 'shape-milestone', '完成状态': 'shape-status',
      '进行中': 'shape-status', '数据项': 'shape-data',
      '提交': 'shape-commit', '分支': 'shape-branch', '切换分支': 'shape-branch',
      '合并': 'shape-merge', '标签': 'shape-tag', '樱桃采摘': 'shape-commit'
    };
    return icons[label] || 'shape-diamond';
  }

  function readConfig() {
    var el = document.getElementById('nm-page-meta');
    if (!el) return null;
    try {
      var cfg = JSON.parse(el.textContent || '{}');
      return cfg && cfg.editable ? cfg : null;
    } catch (e) {
      return null;
    }
  }

  function setStatus(text, isError) {
    var el = document.getElementById('nm-source-status');
    if (!el) return;
    el.textContent = text || '';
    el.style.color = isError ? '#f88' : '#98c379';
  }

  function detectCategory(text) {
    var first = String(text || '').split('\n').map(function (line) { return line.trim(); })
      .filter(Boolean)[0] || '';
    if (/^sequenceDiagram\b/i.test(first)) return 'sequence';
    if (/^classDiagram\b/i.test(first)) return 'class';
    if (/^stateDiagram\b/i.test(first)) return 'state';
    if (/^erDiagram\b/i.test(first)) return 'er';
    if (/^gantt\b/i.test(first)) return 'gantt';
    if (/^pie\b/i.test(first)) return 'pie';
    if (/^gitGraph\b/i.test(first)) return 'git';
    return 'flow';
  }

  function findMarkdown(cm) {
    var lines = cm.getValue().split('\n');
    var cursor = cm.getCursor().line;
    for (var i = 0; i < lines.length; i++) {
      var open = lines[i].match(/^\s*(`{3,}|~{3,})\s*mermaid\b[^\n]*$/i);
      if (!open) continue;
      var fence = open[1];
      var end = -1;
      for (var j = i + 1; j < lines.length; j++) {
        if (new RegExp('^\\s*' + (fence.charAt(0) === '`' ? '`' : '~') + '{3,}\\s*$').test(lines[j])) {
          end = j;
          break;
        }
      }
      if (end < 0) continue;
      if (cursor >= i && cursor <= end) {
        return {
          start: {line: i, ch: 0},
          end: {line: end, ch: lines[end].length},
          text: lines.slice(i + 1, end).join('\n'),
          format: 'markdown'
        };
      }
    }
    return null;
  }

  function findRst(cm) {
    var lines = cm.getValue().split('\n');
    var cursor = cm.getCursor().line;
    for (var i = 0; i < lines.length; i++) {
      var dm = lines[i].match(/^\s*(\.\.\s+(?:(?:code-block|code)::\s*mermaid|mermaid::?))\s*$/i);
      if (!dm) continue;   // NoteManager 的 code-block:: mermaid 和 sphinxcontrib.mermaid 的 .. mermaid:: 都认
      var body = [];
      var end = i;
      var minIndent = Infinity;
      var opts = [];   // :alt: / :caption: 选项行，应用时原样写回
      for (var j = i + 1; j < lines.length; j++) {
        if (!lines[j].trim()) {
          body.push('');
          end = j;
          continue;
        }
        if (/^\s+:[a-zA-Z][\w-]*:/.test(lines[j])) { end = j; opts.push(lines[j].trim()); continue; }   // 选项行不是图源码
        if (!/^\s+/.test(lines[j])) break;
        var indent = lines[j].match(/^\s*/)[0].length;
        minIndent = Math.min(minIndent, indent);
        body.push(lines[j]);
        end = j;
      }
      if (cursor < i || cursor > end) continue;
      if (!isFinite(minIndent)) minIndent = 3;
      var text = body.map(function (line) {
        return line.length >= minIndent ? line.slice(minIndent) : line.trim();
      }).join('\n').replace(/^\n+|\n+$/g, '');
      return {
        start: {line: i, ch: 0},
        end: {line: end, ch: lines[end].length},
        text: text,
        format: 'rst',
        directive: dm[1],   // 应用时沿用原指令（.. mermaid:: 不改成 code-block）和选项行
        options: opts
      };
    }
    return null;
  }

  function findBlock(cm, ext) {
    return String(ext || '').toLowerCase() === '.rst' ? findRst(cm) : findMarkdown(cm);
  }

  function sourceFor(format, text, directive, options) {
    if (format === 'rst') {
      var head = (directive || '.. code-block:: mermaid') + '\n';
      (options || []).forEach(function (o) { head += '   ' + o + '\n'; });
      return head + '\n' +
        text.split('\n').map(function (line) { return '   ' + line; }).join('\n');
    }
    return '```mermaid\n' + text + '\n```';
  }

  function ensureButton() {
    if (document.getElementById('nm-source-mermaid')) return;
    var save = document.getElementById('nm-source-save');
    var toolbar = document.querySelector('.nm-source-toolbar');
    if (!save || !toolbar) return;
    var button = document.createElement('button');
    button.type = 'button';
    button.id = 'nm-source-mermaid';
    button.className = 'nm-source-secondary nm-icon-btn';
    button.title = _t('mermaid_ed.btn.title');
    button.setAttribute('aria-label', _t('mermaid_ed.btn.aria'));
    button.setAttribute('data-i18n-title', 'mermaid_ed.btn.title');
    button.setAttribute('data-i18n-aria-label', 'mermaid_ed.btn.aria');
    if (window.NmIcons) window.NmIcons.set(button, 'mermaid', _t('mermaid_ed.btn.aria'), button.title);
    button.style.display = 'none';
    var anchor = document.getElementById('nm-source-object') ||
      document.getElementById('nm-source-reference') || save;
    anchor.insertAdjacentElement('afterend', button);
    button.addEventListener('click', openEditor);
  }

  function openEditor() {
    var cfg = readConfig();
    var cm = window.__nmCM;
    if (!cfg || !cm) {
      setStatus(_t('mermaid_ed.writable_only'), true);
      return;
    }
    var ext = String(cfg.source_ext || '').toLowerCase();
    var existing = findBlock(cm, ext);
    showDialog(cm, existing || {
      start: null, end: null, text: '', format: ext === '.rst' ? 'rst' : 'markdown'
    });
  }

  function makeEditor(textarea, mainCm) {
    if (typeof CodeMirror === 'undefined') {
      return {
        getValue: function () { return textarea.value; },
        setValue: function (v) { textarea.value = v; },
        focus: function () { textarea.focus(); },
        select: function () { textarea.select(); },
        raw: null,
        home: function () { textarea.setSelectionRange(0, 0); },
        replaceSelection: function (text) {
          var start = textarea.selectionStart;
          var end = textarea.selectionEnd;
          textarea.setRangeText(text, start, end, 'end');
        },
        insertStandalone: function (text) {
          var pos = textarea.selectionStart;
          var before = textarea.value.slice(0, pos);
          var lineStart = before.lastIndexOf('\n') + 1;
          var lineEnd = textarea.value.indexOf('\n', pos);
          if (lineEnd < 0) lineEnd = textarea.value.length;
          var line = textarea.value.slice(lineStart, lineEnd);
          if (line.trim()) {
            var indent = (line.match(/^[\t ]*/) || [''])[0];
            textarea.setRangeText('\n' + indent + text, lineEnd, lineEnd, 'end');
          } else {
            textarea.setRangeText(text, lineStart, lineEnd, 'end');
          }
        },
        onChange: function (fn) { textarea.addEventListener('input', fn); }
      };
    }
    var vim = mainCm && String(mainCm.getOption('keyMap') || '').indexOf('vim') >= 0;
    var cm = CodeMirror.fromTextArea(textarea, {
      mode: null,
      theme: 'dracula',
      lineNumbers: true,
      lineWrapping: true,
      keyMap: vim ? 'vim' : 'default'
    });
    cm.setSize('100%', '100%');
    return {
      getValue: function () { return cm.getValue(); },
      setValue: function (v) { cm.setValue(v); },
      focus: function () { cm.focus(); },
      select: function () { cm.execCommand('selectAll'); },
      raw: cm,
      replaceSelection: function (text) { cm.replaceSelection(text); },
      /* 不全选：vim 键位下全选后按 c/d 之类的键会把整段当操作对象 */
      home: function () { cm.setCursor({line: 0, ch: 0}); },
      insertStandalone: function (text) {
        var cursor = cm.getCursor();
        var line = cm.getLine(cursor.line) || '';
        if (line.trim()) {
          var indent = (line.match(/^[\t ]*/) || [''])[0];
          cm.replaceRange('\n' + indent + text, {line: cursor.line, ch: line.length});
        } else {
          cm.replaceRange(text, {line: cursor.line, ch: 0}, {line: cursor.line, ch: line.length});
        }
      },
      onChange: function (fn) { cm.on('change', fn); }
    };
  }

  /* 把 mermaid 最常见的两句废话翻译成人话 */
  var KNOWN_HEADS = ['flowchart', 'graph', 'sequenceDiagram', 'classDiagram', 'stateDiagram-v2',
    'stateDiagram', 'erDiagram', 'gantt', 'pie', 'gitGraph', 'journey', 'timeline', 'mindmap', 'quadrantChart'];
  function explainMermaidError(text, message) {
    var first = String(text || '').split('\n')[0].trim();
    var m = first.match(/^([A-Za-z][\w-]*)/);
    if (m && /No diagram type detected/i.test(message)) {
      var lower = m[1].toLowerCase();
      var known = KNOWN_HEADS.filter(function (h) { return h.toLowerCase() === lower; })[0];
      if (known && known !== m[1]) {
        return _t('mermaid_ed.err.case_mismatch', {bad: m[1], good: known});
      }
    }
    return message;
  }

  function itemDisplayLabel(item) {
    return (_isEn() && item.enLabel) ? item.enLabel : item.label;
  }

  function itemInsertText(item) {
    return (_isEn() && item.enInsert) ? item.enInsert : item.insert;
  }

  function templateText(item) {
    return (_isEn() && item.enText) ? item.enText : item.text;
  }

  function showDialog(cm, block) {
    var exists = !!block.start;
    var overlay = document.createElement('div');
    overlay.className = 'nm-note-overlay nm-mermaid-overlay';
    var dlgTitle = _t('mermaid_ed.dialog_title');
    var closeText = _t('mermaid_ed.close');
    var applyText = _t('mermaid_ed.apply');
    overlay.innerHTML =
      '<div class="nm-note-dialog nm-mermaid-dialog" role="dialog" aria-label="' + dlgTitle + '">' +
        '<div class="nm-note-head"><h2>' + dlgTitle + '</h2>' +
          '<button type="button" class="nm-note-close" aria-label="' + closeText + '" title="' + closeText + '">' + iconHtml('close') + '</button></div>' +
        (exists ? '' : '<div class="nm-mermaid-template"><label>' + _t('mermaid_ed.template_label') + '<select id="nm-mermaid-template"></select></label></div>') +
        '<div class="nm-mermaid-palette">' +
          '<div class="nm-mermaid-palette-list" id="nm-mermaid-palette-list"></div>' +
          '<div class="nm-mermaid-properties" id="nm-mermaid-properties"></div>' +
        '</div>' +
        '<div class="nm-mermaid-body">' +
          '<textarea id="nm-mermaid-input" rows="14" spellcheck="false" placeholder="flowchart TD&#10;    A --> B"></textarea>' +
          '<div class="nm-mermaid-preview" id="nm-mermaid-preview"></div>' +
        '</div>' +
        '<div class="nm-note-error" id="nm-mermaid-error" hidden></div>' +
        '<div class="nm-note-actions"><button type="button" class="nm-note-cancel" title="' + _t('mermaid_ed.cancel_esc') + '" aria-label="' + _t('mermaid_ed.cancel') + '">' + iconHtml('close') + '</button>' +
          '<button type="button" class="nm-note-primary" id="nm-mermaid-apply" title="' + applyText + '" aria-label="' + applyText + '">' + iconHtml('check') + '</button></div>' +
      '</div>';
    document.body.appendChild(overlay);
    document.body.classList.add('nm-note-open');

    var textarea = overlay.querySelector('#nm-mermaid-input');
    var preview = overlay.querySelector('#nm-mermaid-preview');
    var error = overlay.querySelector('#nm-mermaid-error');
    var template = overlay.querySelector('#nm-mermaid-template');
    var editor = makeEditor(textarea, cm);
    var current = block.text || '';
    var timer = null;
    var renderSeq = 0;
    var activeCategory = detectCategory(current);

    if (template) {
      template.innerHTML = TEMPLATES.map(function (item) {
        return '<option value="' + item.key + '">' + itemDisplayLabel(item) + '</option>';
      }).join('');
      template.value = activeCategory;
      if (!current) {
        var initial = TEMPLATES.filter(function (item) { return item.key === activeCategory; })[0] || TEMPLATES[0];
        current = templateText(initial);
      }
      template.addEventListener('change', function () {
        var found = TEMPLATES.filter(function (item) { return item.key === template.value; })[0];
        if (found) {
          editor.setValue(templateText(found));
          activeCategory = found.key;
          drawPalette();
          renderPreview();
        }
      });
    }
    editor.setValue(current);

    function showParams(item) {
      var pOverlay = document.createElement('div');
      pOverlay.className = 'nm-note-overlay nm-mermaid-param-overlay';
      var en = _isEn();
      var fields = item.params.map(function (param) {
        var pLabel = (en && param.enLabel) ? param.enLabel : param.label;
        if (param.type === 'select') {
          return '<label class="nm-mermaid-param-field"><span>' + pLabel + '</span>' +
            '<select data-param="' + param.key + '">' +
            param.options.map(function (opt) {
              var optLabel = (en && opt.enLabel) ? opt.enLabel : opt.label;
              return '<option value="' + opt.value + '"' +
                (opt.value === (param.default || '') ? ' selected' : '') + '>' + optLabel + '</option>';
            }).join('') + '</select></label>';
        }
        var pHolder = (en && param.enPlaceholder) ? param.enPlaceholder : (param.placeholder || '');
        return '<label class="nm-mermaid-param-field"><span>' + pLabel +
          (param.required ? ' *' : '') + '</span><input type="text" data-param="' + param.key +
          '" placeholder="' + pHolder + '" value="' +
          (param.default || '').replace(/"/g, '&quot;') + '"></label>';
      }).join('');
      var pClose = _t('mermaid_ed.close');
      var pInsert = _t('mermaid_ed.insert');
      pOverlay.innerHTML =
        '<div class="nm-note-dialog nm-mermaid-param-dialog" role="dialog" aria-label="' + _t('mermaid_ed.param_dialog_aria') + '">' +
          '<div class="nm-note-head"><h2>' + itemDisplayLabel(item) + '</h2>' +
            '<button type="button" class="nm-note-close" aria-label="' + pClose + '" title="' + pClose + '">' + iconHtml('close') + '</button></div>' +
          '<div class="nm-mermaid-param-fields">' + fields + '</div>' +
          '<div class="nm-note-error" id="nm-mermaid-param-error" hidden></div>' +
          '<div class="nm-mermaid-param-preview-label">' + _t('mermaid_ed.generated_label') + '</div>' +
          '<pre class="nm-mermaid-param-preview" id="nm-mermaid-param-preview"></pre>' +
          '<div class="nm-mermaid-param-preview-label">' + _t('mermaid_ed.diagram_label') + '</div>' +
          '<div class="nm-mermaid-param-diagram" id="nm-mermaid-param-diagram"></div>' +
          '<div class="nm-note-actions"><button type="button" class="nm-note-cancel" title="' + _t('mermaid_ed.cancel_esc') + '" aria-label="' + _t('mermaid_ed.cancel') + '">' + iconHtml('close') + '</button>' +
            '<button type="button" class="nm-note-primary" id="nm-mermaid-param-insert" title="' + pInsert + '" aria-label="' + pInsert + '">' + iconHtml('plus') + '</button></div>' +
        '</div>';
      document.body.appendChild(pOverlay);
      var error = pOverlay.querySelector('#nm-mermaid-param-error');
      var preview = pOverlay.querySelector('#nm-mermaid-param-preview');
      var diagram = pOverlay.querySelector('#nm-mermaid-param-diagram');
      var diagramSeq = 0;
      var diagramTimer = null;

      function collect() {
        var values = {};
        pOverlay.querySelectorAll('[data-param]').forEach(function (el) {
          values[el.getAttribute('data-param')] = el.value.trim();
        });
        return values;
      }

      function generated() {
        try {
          return item.build ? item.build(collect()) : (itemInsertText(item) || '');
        } catch (e) {
          return '';
        }
      }

      function renderDiagram(code) {
        var seq = ++diagramSeq;
        clearTimeout(diagramTimer);
        diagramTimer = setTimeout(function () {
          if (!diagram || !code.trim()) {
            if (diagram) diagram.textContent = _t('mermaid_ed.diagram_empty');
            return;
          }
          if (typeof window.mermaid === 'undefined') {
            diagram.textContent = code;
            return;
          }
          var heads = {
            flow: 'flowchart TD', sequence: 'sequenceDiagram', class: 'classDiagram',
            state: 'stateDiagram-v2', er: 'erDiagram', gantt: 'gantt',
            pie: 'pie', git: 'gitGraph'
          };
          var source = (heads[activeCategory] || 'flowchart TD') + '\n' + code;
          var id = 'nm-mermaid-param-' + Date.now() + '-' + seq;
          try {
            Promise.resolve(window.mermaid.render(id, source)).then(function (result) {
              if (seq !== diagramSeq) return;
              diagram.innerHTML = (result && (result.svg || result)) || '';
            }).catch(function (err) {
              if (seq !== diagramSeq) return;
              diagram.textContent = _t('mermaid_ed.diagram_unavailable', {
                err: (err && err.message) || _t('mermaid_ed.syntax_error')
              });
            });
          } catch (err) {
            diagram.textContent = _t('mermaid_ed.diagram_unavailable', {
              err: (err && err.message) || _t('mermaid_ed.syntax_error')
            });
          }
        }, 220);
      }

      function update() {
        error.hidden = true;
        var code = generated();
        preview.textContent = code;
        renderDiagram(code);
      }

      var close = function () {
        if (pOverlay.parentNode) pOverlay.parentNode.removeChild(pOverlay);
      };

      pOverlay.querySelector('.nm-note-close').addEventListener('click', close);
      pOverlay.querySelector('.nm-note-cancel').addEventListener('click', close);
      pOverlay.addEventListener('mousedown', function (event) {
        if (event.target === pOverlay) close();
      });
      pOverlay.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') close();
      });
      pOverlay.querySelectorAll('[data-param]').forEach(function (el) {
        el.addEventListener('input', update);
        el.addEventListener('change', update);
      });
      pOverlay.querySelector('#nm-mermaid-param-insert').addEventListener('click', function () {
        var values = collect();
        var missing = item.params.filter(function (param) {
          return param.required && !values[param.key];
        });
        if (missing.length) {
          var sep = _isEn() ? ', ' : '、';
          error.textContent = _t('mermaid_ed.fill_required', {
            fields: missing.map(function (param) {
              return (_isEn() && param.enLabel) ? param.enLabel : param.label;
            }).join(sep)
          });
          error.hidden = false;
          return;
        }
        var text = generated();
        if (!text) {
          error.textContent = _t('mermaid_ed.cannot_generate');
          error.hidden = false;
          return;
        }
        editor.insertStandalone(text);
        editor.focus();
        renderPreview();
        close();
      });

      update();
      var first = pOverlay.querySelector('[data-param]');
      if (first) first.focus();
    }

    function drawPalette() {
      var list = overlay.querySelector('#nm-mermaid-palette-list');
      var props = overlay.querySelector('#nm-mermaid-properties');
      if (!list) return;
      var group = PALETTE[activeCategory] || PALETTE.flow;
      var gLabel = itemDisplayLabel(group);
      list.innerHTML = '<span class="nm-mermaid-palette-title">' + _t('mermaid_ed.elements_title', {group: gLabel}) + '</span>' +
        group.items.map(function (item, index) {
          var hasParams = !!(item.params && item.params.length);
          var dispLabel = itemDisplayLabel(item);
          var hint = hasParams ? _t('mermaid_ed.fill_params_hint') : String(itemInsertText(item)).replace(/"/g, '&quot;');
          var btnTitle = _t('mermaid_ed.palette_btn_title', {label: dispLabel, hint: hint});
          return '<button type="button" data-mermaid-palette="' + index + '" ' +
            'data-mermaid-palette-label="' + dispLabel.replace(/"/g, '&quot;') + '" ' +
            'aria-label="' + dispLabel.replace(/"/g, '&quot;') + '" ' +
            'title="' + btnTitle.replace(/"/g, '&quot;') + '">' +
            iconHtml(paletteIcon(item.label)) + '</button>';
        }).join('');
      list.querySelectorAll('[data-mermaid-palette]').forEach(function (button) {
        button.addEventListener('click', function () {
          var idx = parseInt(button.getAttribute('data-mermaid-palette'), 10);
          var item = group.items[idx];
          if (!item) return;
          if (item.params && item.params.length) {
            showParams(item);
          } else if (item.insert) {
            editor.insertStandalone(itemInsertText(item));
            editor.focus();
            renderPreview();
          }
        });
      });
      if (!props) return;
      props.innerHTML = '';
      if (activeCategory === 'pie') {
        var label = document.createElement('label');
        label.className = 'nm-mermaid-property';
        var cb = document.createElement('input');
        cb.type = 'checkbox';
        var lines = editor.getValue().split('\n');
        cb.checked = /\bshowData\b/.test(lines[0] || '');
        cb.addEventListener('change', function () {
          setPieShowData(cb.checked);
        });
        label.appendChild(cb);
        label.appendChild(document.createTextNode(_t('mermaid_ed.pie_show_data')));
        props.appendChild(label);
        var titleLabel = document.createElement('label');
        titleLabel.className = 'nm-mermaid-property';
        titleLabel.appendChild(document.createTextNode(_t('mermaid_ed.pie_title')));
        var titleInput = document.createElement('input');
        titleInput.type = 'text';
        titleInput.value = pieTitle();
        titleInput.placeholder = _t('mermaid_ed.pie_title_placeholder');
        titleInput.addEventListener('change', function () {
          setPieTitle(titleInput.value);
        });
        titleLabel.appendChild(titleInput);
        props.appendChild(titleLabel);
      }
    }

    function pieTitle() {
      var lines = editor.getValue().split('\n');
      if (!/^\s*pie\b/i.test(lines[0] || '')) return '';
      var first = lines[0].match(/\s+title\s+(.+)$/i);
      if (first) return first[1].trim();
      for (var i = 1; i < Math.min(lines.length, 5); i++) {
        var m = lines[i].match(/^\s*title\s+(.+)$/i);
        if (m) return m[1].trim();
      }
      return '';
    }

    function setPieTitle(value) {
      var lines = editor.getValue().split('\n');
      if (!/^\s*pie\b/i.test(lines[0] || '')) return;
      lines[0] = lines[0].replace(/\s+title\s+.+$/i, '').trimEnd();
      for (var i = 1; i < Math.min(lines.length, 5); i++) {
        if (/^\s*title\s+/i.test(lines[i])) {
          lines.splice(i, 1);
          i--;
        }
      }
      if (String(value || '').trim()) lines.splice(1, 0, '    title ' + String(value).trim());
      editor.setValue(lines.join('\n'));
      renderPreview();
    }

    function setPieShowData(on) {
      var lines = editor.getValue().split('\n');
      if (!/^\s*pie\b/i.test(lines[0] || '')) return;
      var first = lines[0].replace(/\s+showData\b/gi, '').trimEnd();
      if (on) {
        var titleMatch = first.match(/\s+title\s+(.+)$/i);
        if (titleMatch) {
          first = first.slice(0, titleMatch.index).trimEnd();
          lines.splice(1, 0, '    title ' + titleMatch[1]);
        }
        first = first.replace(/^(\s*)pie\b/i, '$1pie showData');
      }
      lines[0] = first;
      editor.setValue(lines.join('\n'));
      renderPreview();
    }

    function renderPreview() {
      var text = editor.getValue().trim();
      var seq = ++renderSeq;
      error.hidden = true;
      preview.innerHTML = '';
      if (!text) {
        preview.textContent = _t('mermaid_ed.preview_empty');
        return;
      }
      if (typeof window.mermaid === 'undefined') {
        preview.textContent = text;
        return;
      }
      var id = 'nm-mermaid-preview-' + Date.now() + '-' + seq;
      try {
        Promise.resolve(window.mermaid.render(id, text)).then(function (result) {
          if (seq !== renderSeq) return;
          preview.innerHTML = (result && (result.svg || result)) || '';
        }).catch(function (err) {
          if (seq !== renderSeq) return;
          preview.textContent = '';
          error.textContent = explainMermaidError(text, (err && err.message) || _t('mermaid_ed.syntax_error'));
          error.hidden = false;
        });
      } catch (err) {
        error.textContent = explainMermaidError(text, (err && err.message) || _t('mermaid_ed.syntax_error'));
        error.hidden = false;
      }
    }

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
      if (event.key === 'Escape' && !event.target.closest('.CodeMirror')) close();
    });
    editor.onChange(function () {
      var detected = detectCategory(editor.getValue());
      if (detected !== activeCategory) {
        activeCategory = detected;
        drawPalette();
      }
      clearTimeout(timer);
      timer = setTimeout(renderPreview, 260);
    });

    /* opts.stay：:w 把当前内容应用到源文件但留在编辑框里继续改（以前 :w 等于 :wq，
       按一下就退出）；:wq / :x / 按钮“应用到源文件”才是应用并关闭。 */
    function apply(opts) {
      var text = editor.getValue().trim();
      if (!text) {
        error.textContent = _t('mermaid_ed.empty_error');
        error.hidden = false;
        return;
      }
      var source = sourceFor(block.format, text, block.directive, block.options);
      if (exists) {
        // 块范围含尾随空行时补回一个换行，否则后面的段落会被粘到最后一行图源码上
        var lastLine = cm.getLine(block.end.line) || '';
        if (!lastLine.trim() && block.end.line > block.start.line) source += '\n';
        cm.replaceRange(source, block.start, block.end);
        var lines = source.split('\n');
        block.end = {line: block.start.line + lines.length - 1, ch: lines[lines.length - 1].length};
      } else {
        var cursor = cm.getCursor();
        var line = Math.max(0, Math.min(cursor.line, cm.lineCount() - 1));
        var prefix = (cm.getLine(line) || '').trim() ? '\n' : '';
        cm.replaceRange(prefix + source + '\n', {line: line, ch: 0}, {line: line, ch: 0});
        var newLines = source.split('\n');
        block.start = {line: line + (prefix ? 1 : 0), ch: 0};
        block.end = {line: block.start.line + newLines.length - 1, ch: newLines[newLines.length - 1].length};
        exists = true;
      }
      if (opts && opts.stay) {
        error.hidden = true;
        setStatus(_t('mermaid_ed.applied_stay'));
        editor.focus();
        return;
      }
      close();
      cm.focus();
      setStatus(_t('mermaid_ed.applied'));
    }

    overlay.querySelector('#nm-mermaid-apply').addEventListener('click', apply);
    if (editor.raw) {
      editor.raw.__nmMermaidEditor = {
        close: close,
        apply: apply,
        message: function (text) {
          error.textContent = text;
          error.hidden = false;
        }
      };
    }

    drawPalette();
    renderPreview();
    editor.focus();
    editor.home();
  }

  document.addEventListener('DOMContentLoaded', ensureButton);
  window.nmMermaidEditor = {
    findBlock: findBlock,
    sourceFor: sourceFor,
    templates: TEMPLATES,
    palette: PALETTE
  };
})();
