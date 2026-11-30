'use strict';

const byId = id => document.getElementById(id);
const main = byId('content');
const loginForm = byId('login-form');
const actionForm = byId('action-form');
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', dateStyle: 'medium', timeStyle: 'short',
});
const sections = {
  users: ['用户管理', '查看账号资料，停用或恢复普通用户。'],
  circles: ['圈子管理', '管理圈子资料、成员和发布到圈子的内容。'],
  feedback: ['用户反馈', '查看反馈，更新处理状态。'],
  audit: ['操作记录', '查看账号和圈子的操作历史。'],
  security: ['账号安全', '管理当前管理员的密码、恢复码和登录设备。'],
};
const circlePanels = {
  settings: '圈子资料', members: '成员', posts: '打卡动态', interactions: '互动', messages: '圈子消息',
};
const statusLabels = {
  active: '正常', disabled: '已停用', frozen: '已冻结', open: '待处理', resolved: '已处理',
};
const auditLabels = {
  'account.register': '注册账号', 'account.login': '登录账号', 'account.logout-all': '退出全部设备',
  'account.password': '修改密码', 'account.recover': '重置密码', 'account.recovery.rotate': '更新恢复码',
  'admin.user.active': '恢复用户', 'admin.user.disabled': '停用用户',
  'admin.feedback.open': '重新打开反馈', 'admin.feedback.resolved': '处理反馈',
  'circle.create': '创建圈子', 'circle.update': '更新圈子资料', 'circle.rotate': '更新圈子邀请码',
  'circle.status': '更新圈子状态', 'circle.member': '更新圈子成员', 'circle.moderate': '处理圈子内容',
};

let operator;
let section = 'users';
let currentCircle = '';
let circlePanel = 'settings';
let viewVersion = 0;
let action;
let recovering = false;
let photoUrl;
let photoVersion = 0;
let lastSessionRenewal = 0;
const filters = {};

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function button(text, click, variant = 'secondary') {
  const node = element('button', 'button ' + variant, text);
  node.type = 'button';
  node.addEventListener('click', click);
  return node;
}

function date(value) {
  return value > 0 ? dateFormat.format(new Date(value * 1000)) : '—';
}

function statusBadge(status) {
  const node = element('span', 'status', statusLabels[status] || status);
  if (['open', 'disabled', 'frozen'].includes(status)) node.dataset.tone = 'warn';
  return node;
}

function panel(text, error = false) {
  const box = element('div', 'panel');
  if (text) box.append(element('p', error ? 'state error' : 'state', text));
  return box;
}

function report(target, text) {
  target.textContent = text;
  target.hidden = !text;
}

function notice(text, error = false) {
  byId('notice').dataset.type = error ? 'error' : 'success';
  report(byId('notice'), text);
}

async function api(path, data) {
  const post = data !== undefined;
  const response = await fetch('/api' + path, {
    method: post ? 'POST' : 'GET',
    headers: { 'X-Fit-Client': 'web', ...(post && { 'Content-Type': 'application/json' }) },
    body: post ? JSON.stringify(data) : undefined,
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    const error = new Error(result?.error || '请求失败，请重试');
    error.status = response.status;
    throw error;
  }
  return result;
}

function showLogin(message = '') {
  operator = null;
  viewVersion++;
  currentCircle = '';
  section = 'users';
  for (const key of Object.keys(filters)) delete filters[key];
  main.replaceChildren();
  document.querySelectorAll('dialog[open]').forEach(dialog => dialog.close());
  byId('workspace').hidden = true;
  byId('startup').hidden = true;
  byId('login-page').hidden = false;
  loginForm.reset();
  setRecoveryMode(false);
  report(byId('login-error'), message);
}

function handleError(error) {
  if (operator && (error.status === 401 || (error.status === 403 && error.message === '无管理员权限'))) {
    showLogin('请重新登录管理员账号。');
    return true;
  }
  return false;
}

function showWorkspace(user) {
  operator = user;
  lastSessionRenewal = Date.now();
  byId('startup').hidden = true;
  byId('login-page').hidden = true;
  byId('workspace').hidden = false;
  byId('account-mark').textContent = Array.from(user.name || user.username)[0];
  byId('operator-name').textContent = '@' + user.username;
  loginForm.reset();
  navigate('users', false);
}

function setRecoveryMode(enabled) {
  recovering = enabled;
  byId('login-title').textContent = enabled ? '找回管理员密码' : '管理员登录';
  byId('login-description').textContent = enabled ? '输入用户名和恢复码，设置新的密码。' : '使用现有管理员账号进入管理后台。';
  byId('login-password-label').textContent = enabled ? '新密码' : '密码';
  loginForm.elements.password.autocomplete = enabled ? 'new-password' : 'current-password';
  loginForm.elements.password.minLength = enabled ? 8 : 0;
  loginForm.elements.password.value = '';
  loginForm.elements.recoveryCode.value = '';
  loginForm.elements.recoveryCode.disabled = !enabled;
  loginForm.elements.recoveryCode.required = enabled;
  loginForm.elements.confirmation.value = '';
  loginForm.elements.confirmation.disabled = !enabled;
  loginForm.elements.confirmation.required = enabled;
  byId('recovery-field').hidden = !enabled;
  byId('confirmation-field').hidden = !enabled;
  byId('login-submit').textContent = enabled ? '重置密码' : '登录';
  byId('toggle-recovery').textContent = enabled ? '返回登录' : '找回密码';
  report(byId('login-error'), '');
}

function showRecovery(code) {
  byId('recovery-value').textContent = code;
  byId('copy-recovery').textContent = '复制';
  byId('recovery-dialog').showModal();
}

byId('toggle-recovery').onclick = () => setRecoveryMode(!recovering);
loginForm.onsubmit = async event => {
  event.preventDefault();
  if (recovering && loginForm.elements.password.value !== loginForm.elements.confirmation.value) {
    report(byId('login-error'), '两次输入的新密码不一致。');
    return;
  }
  const submit = byId('login-submit');
  submit.disabled = true;
  byId('toggle-recovery').disabled = true;
  report(byId('login-error'), '');
  const payload = {
    username: loginForm.elements.username.value.trim(),
    password: loginForm.elements.password.value,
    client: 'web',
  };
  try {
    if (recovering) {
      payload.recoveryCode = loginForm.elements.recoveryCode.value;
      const result = await api('/auth/recover', payload);
      setRecoveryMode(false);
      showRecovery(result.recoveryCode);
    } else {
      const result = await api('/auth/admin-login', payload);
      showWorkspace(result.user);
    }
  } catch (error) {
    report(byId('login-error'), error.message);
  } finally {
    submit.disabled = false;
    byId('toggle-recovery').disabled = false;
    loginForm.elements.password.value = '';
    loginForm.elements.confirmation.value = '';
  }
};

async function boot() {
  try {
    const { user } = await api('/auth/session');
    if (user.role === 'admin') showWorkspace(user);
    else showLogin();
  } catch (error) {
    showLogin(error.status === 401 ? '' : error.message);
  }
}

async function renewActiveSession() {
  if (!operator || document.hidden || Date.now() - lastSessionRenewal < 5 * 60 * 1000) return;
  const activeOperator = operator;
  lastSessionRenewal = Date.now();
  try {
    const { user } = await api('/auth/session');
    if (operator === activeOperator && (user.role !== 'admin' || user.id !== operator.id)) showLogin('账号已切换，请重新登录。');
  } catch (error) {
    if (operator === activeOperator) handleError(error);
  }
}

for (const event of ['pointerdown', 'keydown', 'visibilitychange']) {
  document.addEventListener(event, renewActiveSession, { passive: true });
}

async function signOut() {
  await api('/auth/logout', {});
  showLogin();
}

byId('sign-out').onclick = async event => {
  const control = event.currentTarget;
  control.disabled = true;
  try { await signOut(); }
  catch (error) { if (!handleError(error)) notice(error.message, true); }
  finally { control.disabled = false; }
};

function updateHeading(title, description) {
  byId('section-title').textContent = title;
  byId('section-description').textContent = description;
}

function navigate(name, focus = true) {
  section = name;
  currentCircle = '';
  notice('');
  for (const tab of byId('navigation').querySelectorAll('button')) {
    if (tab.dataset.section === name) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  }
  updateHeading(...sections[name]);
  byId('refresh').hidden = name === 'security';
  if (focus) byId('section-title').focus();
  load();
}

byId('navigation').onclick = event => {
  const tab = event.target.closest('[data-section]');
  if (tab) navigate(tab.dataset.section);
};
byId('refresh').onclick = () => load();

async function load() {
  const version = ++viewVersion;
  if (section === 'security') {
    main.setAttribute('aria-busy', 'false');
    byId('refresh').disabled = false;
    main.replaceChildren(renderSecurity());
    return;
  }
  const identifier = currentCircle;
  const endpoint = identifier ? circlePath(identifier, 'manage') : '/admin/' + section;
  main.setAttribute('aria-busy', 'true');
  main.replaceChildren(panel('正在加载…'));
  byId('refresh').disabled = true;
  try {
    const data = await api(endpoint);
    if (version !== viewVersion) return;
    main.replaceChildren();
    if (identifier) {
      updateHeading(data.circle.name, sections.circles[1]);
      main.append(renderCircleDetail(data));
    } else if (section === 'circles' && data.supportsCircles === false) {
      main.append(panel('当前数据源没有圈子功能。'));
    } else {
      const rows = section === 'circles' ? data.circles : data;
      if (section === 'users') main.append(renderUserStats(rows));
      main.append(renderList(section, rows));
    }
  } catch (error) {
    if (version !== viewVersion || handleError(error)) return;
    const errorPanel = panel(error.message, true);
    errorPanel.querySelector('p').setAttribute('role', 'alert');
    main.replaceChildren(errorPanel);
    if (identifier) main.append(button('返回圈子列表', () => navigate('circles')));
  } finally {
    if (version === viewVersion) {
      main.setAttribute('aria-busy', 'false');
      byId('refresh').disabled = false;
    }
  }
}

function table(headers, rows) {
  const wrap = element('div', 'table-wrap');
  wrap.tabIndex = 0;
  wrap.setAttribute('role', 'region');
  wrap.setAttribute('aria-label', '数据列表');
  const grid = element('table');
  grid.setAttribute('role', 'table');
  const headings = grid.createTHead().insertRow();
  for (const label of headers) {
    const th = element('th', '', label);
    th.scope = 'col';
    headings.append(th);
  }
  const body = grid.createTBody();
  for (const cells of rows) {
    const row = body.insertRow();
    for (const [index, value] of cells.entries()) {
      const cell = row.insertCell();
      const label = element('span', 'cell-label', headers[index]);
      label.setAttribute('aria-hidden', 'true');
      const content = element('div', 'cell-content');
      if (value instanceof Node) content.append(value);
      else content.textContent = value;
      cell.append(label, content);
    }
  }
  wrap.append(grid);
  return wrap;
}

function renderUserStats(rows) {
  const box = element('div', 'stats');
  const active = rows.filter(row => row.status === 'active').length;
  for (const [label, value] of [
    ['已加载账号', rows.length], ['正常', active], ['已停用', rows.length - active],
  ]) {
    const card = element('div', 'stat');
    card.append(element('span', '', label), element('strong', '', value));
    box.append(card);
  }
  return box;
}

function identity(name, username) {
  const box = element('div', 'identity');
  const copy = element('div', 'identity-name');
  copy.append(element('b', '', name), element('small', '', username ? '@' + username : '访客账号'));
  box.append(copy);
  return box;
}

function userCells(user) {
  const disabled = user.status === 'disabled';
  const actionLabel = disabled ? '恢复' : '停用';
  return [
    identity(user.name, user.username),
    user.role === 'admin' ? '管理员' : '普通用户',
    statusBadge(user.status), date(user.created_at),
    user.role === 'admin' ? '—' : button(actionLabel, () => confirmAction({
      title: actionLabel + '账号',
      description: '确认' + actionLabel + '「' + user.name + '」？' + (disabled ? '' : '该账号的全部登录会话将失效。'),
      path: '/admin/users/status', body: { userId: user.id, status: disabled ? 'active' : 'disabled' },
      password: true, label: actionLabel,
    }), disabled ? 'secondary' : 'secondary danger'),
  ];
}

function circleCells(circle) {
  const copy = element('div', 'identity-name');
  copy.append(element('b', '', circle.name), element('small', '', circle.description || ''));
  return [
    copy, statusBadge(circle.status), circle.memberCount, circle.discoverable ? '公开可搜索' : '凭邀请码加入',
    button('管理', () => {
      currentCircle = circle.id;
      circlePanel = 'settings';
      notice('');
      updateHeading(circle.name, sections.circles[1]);
      load();
    }),
  ];
}

function feedbackCells(row) {
  const open = row.status === 'open';
  const label = open ? '标为已处理' : '重新打开';
  const text = element('div', 'section-card');
  text.append(element('b', '', row.name), element('p', '', row.text));
  return [
    text, statusBadge(row.status), date(row.created),
    button(label, () => confirmAction({
      title: label, description: '确认更新这条反馈的处理状态？',
      path: '/admin/feedback/status', body: { id: row.id, status: open ? 'resolved' : 'open' },
      password: true, label,
    })),
  ];
}

const listOptions = {
  users: { headers: ['账号', '角色', '状态', '注册时间', '操作'], states: ['active', 'disabled'], search: '搜索昵称或用户名', keys: ['name', 'username'], cells: userCells, limit: 500 },
  circles: { headers: ['圈子', '状态', '成员数', '加入方式', '操作'], states: ['active', 'frozen'], search: '搜索圈子名称或简介', keys: ['name', 'description'], cells: circleCells, limit: 500 },
  feedback: { headers: ['反馈内容', '状态', '提交时间', '操作'], states: ['open', 'resolved'], search: '搜索提交人或反馈内容', keys: ['name', 'text'], cells: feedbackCells, limit: 200 },
  audit: {
    headers: ['操作', '操作者 ID', '目标 ID', '时间'], states: [], search: '搜索操作或账号 ID',
    keys: ['action', 'actor_id', 'target_id'], limit: 200,
    cells: row => [auditLabels[row.action] || row.action, row.actor_id || '—', row.target_id || '—', date(row.created)],
  },
};

function renderList(name, rows) {
  const options = listOptions[name];
  const box = panel();
  const tools = byId('list-tools').content.firstElementChild.cloneNode(true);
  const results = tools.querySelector('.results');
  const search = tools.querySelector('input');
  const state = tools.querySelector('select');
  const displayed = element('div');
  for (const value of options.states) state.add(new Option(statusLabels[value], value));
  state.parentElement.hidden = !options.states.length;
  search.placeholder = options.search;
  search.value = filters[name]?.query || '';
  state.value = filters[name]?.status || '';
  function update() {
    filters[name] = { query: search.value, status: state.value };
    const query = search.value.trim().toLowerCase();
    const matches = rows.filter(row => (!state.value || row.status === state.value)
      && (!query || [...options.keys.map(key => row[key]), auditLabels[row.action]]
        .some(value => String(value ?? '').toLowerCase().includes(query))));
    results.textContent = matches.length + ' / ' + rows.length + ' 条' + (rows.length === options.limit ? ' · 已达本列表加载上限' : '');
    displayed.replaceChildren(matches.length
      ? table(options.headers, matches.map(options.cells))
      : element('p', 'state', rows.length ? '没有匹配的记录。' : '暂无记录。'));
  }
  search.oninput = update;
  state.onchange = update;
  box.append(tools, displayed);
  update();
  return box;
}

function circlePath(id, actionName) {
  return '/admin/circles/' + encodeURIComponent(id) + '/' + actionName;
}

function renderCircleDetail(data) {
  const { circle } = data;
  const frozen = circle.status === 'frozen';
  const label = frozen ? '解冻圈子' : '冻结圈子';
  const container = element('div');
  const toolbar = element('div', 'toolbar');
  const controls = element('div', 'inline');
  controls.append(statusBadge(circle.status), button(label, () => confirmAction({
    title: label,
    description: '确认' + label + '「' + circle.name + '」？' + (frozen ? '成员将恢复发布和聊天权限。' : '冻结后成员只能浏览。'),
    path: circlePath(circle.id, 'status'), body: { status: frozen ? 'active' : 'frozen' }, password: true, label,
  }), frozen ? 'secondary' : 'secondary danger'));
  toolbar.append(button('← 返回圈子列表', () => navigate('circles')), controls);
  const box = panel();
  const tabs = element('nav', 'subnav');
  tabs.setAttribute('aria-label', '圈子管理功能');
  const body = element('div', 'panel-body stack');

  function select(view) {
    circlePanel = view;
    for (const tab of tabs.children) tab.setAttribute('aria-current', String(tab.dataset.panel === view));
    if (view === 'settings') body.replaceChildren(circleSettings(circle));
    if (view === 'members') body.replaceChildren(circleMembers(circle.id, data.members));
    if (view === 'posts' || view === 'messages') body.replaceChildren(...moderation(circle.id, view, data[view]));
    if (view === 'interactions') {
      body.replaceChildren(
        element('h3', '', '点赞'), ...moderation(circle.id, 'likes', data.likes),
        element('h3', '', '评论与回复'), ...moderation(circle.id, 'comments', data.comments),
      );
    }
  }
  for (const [view, text] of Object.entries(circlePanels)) {
    const tab = button(text, () => select(view), '');
    tab.dataset.panel = view;
    tabs.append(tab);
  }
  box.append(tabs, body);
  container.append(toolbar, box);
  select(circlePanel);
  return container;
}

function field(label, control) {
  const wrapper = element('label', '', label);
  wrapper.append(control);
  return wrapper;
}

function formInput(name, type, maxLength, value = '') {
  const input = element('input');
  input.type = type;
  input.name = name;
  input.maxLength = maxLength;
  input.value = value;
  return input;
}

function submitButton(label) {
  const node = element('button', 'button primary', label);
  node.type = 'submit';
  return node;
}

function circleSettings(circle) {
  const container = element('div', 'stack');
  const form = element('form', 'section-card');
  const name = formInput('name', 'text', 24, circle.name);
  name.required = true;
  const description = element('textarea');
  description.rows = 3;
  description.maxLength = 120;
  description.value = circle.description || '';
  const discoverable = element('input');
  discoverable.type = 'checkbox';
  discoverable.checked = circle.discoverable;
  const check = field('允许其他用户搜索此圈子', discoverable);
  check.className = 'checkbox';
  check.prepend(discoverable);
  const save = element('div');
  save.append(submitButton('保存资料'));
  form.append(field('圈子名称', name), field('简介', description), check, save);
  form.onsubmit = event => {
    event.preventDefault();
    saveChange(event.submitter, circlePath(circle.id, 'update'), {
      name: name.value, description: description.value, discoverable: discoverable.checked,
    });
  };

  const invitation = element('section', 'section-card stack');
  const code = element('code', '', circle.invite_code);
  const controls = element('div', 'inline');
  controls.append(code, button('复制', async () => {
    try {
      await navigator.clipboard.writeText(code.textContent);
      notice('邀请码已复制。');
    } catch {
      notice('无法访问剪贴板，请手动复制邀请码。', true);
    }
  }), button('生成新邀请码', () => confirmAction({
    title: '生成新邀请码', description: '旧邀请码将立即失效，已加入的成员不受影响。',
    path: circlePath(circle.id, 'invite'), body: {}, label: '生成',
  })));
  invitation.append(element('h3', '', '邀请码'), controls);
  container.append(form, invitation);
  return container;
}

function circleMembers(circleId, members) {
  if (!members.length) return element('p', 'state', '暂无成员。');
  return table(['成员', '圈子身份', '账号状态', '操作'], members.map(member => {
    const active = member.status === 'active';
    const owner = member.role === 'owner';
    const label = active ? '移除' : '恢复成员';
    return [
      member.name, owner ? '群主' : active ? '成员' : '已移除', statusBadge(member.accountStatus),
      owner ? '—' : button(label, () => confirmAction({
        title: label, description: '确认' + label + '「' + member.name + '」？' + (active ? '恢复前该成员无法重新加入。' : ''),
        path: circlePath(circleId, 'member'), body: { userId: member.user_id, status: active ? 'removed' : 'active' }, label,
      }), active ? 'secondary danger' : 'secondary'),
    ];
  }));
}

function moderation(circleId, kind, records) {
  if (!records.length) return [element('p', 'state', '暂无内容。')];
  return records.map(record => {
    const card = element('article', 'section-card');
    const header = element('div', 'inline');
    header.append(element('b', '', record.name));
    if (record.hidden) header.append(element('span', 'status', '已隐藏'));
    card.append(header);
    const description = kind === 'posts'
      ? record.kind + ' · ' + record.minutes + ' 分钟\n' + (record.note || '')
      : kind === 'likes' ? '赞了动态' : record.text;
    card.append(element('p', '', description));
    if (record.fitness_posts) {
      card.append(element('small', 'small-block', '关联动态 · ' + record.fitness_posts.kind + ' ' + (record.fitness_posts.note || '')));
    }
    const controls = element('div', 'inline');
    if (kind === 'posts' && record.photo) controls.append(button('查看照片', () => previewPhoto(circleId, record.photo)));
    if (kind !== 'likes') {
      const label = record.hidden ? '恢复显示' : '隐藏';
      controls.append(button(label, () => confirmAction({
        title: label + '内容', description: '确认在这个圈子中' + label + '这条内容？',
        path: circlePath(circleId, 'moderate'), body: { kind, id: record.id, hidden: !record.hidden }, label,
      })));
    }
    if (controls.childElementCount) card.append(controls);
    return card;
  });
}

async function previewPhoto(circleId, photoId) {
  const dialog = byId('photo-dialog');
  const status = byId('photo-status');
  const preview = byId('photo-preview');
  const version = ++photoVersion;
  report(status, '正在加载照片…');
  dialog.showModal();
  try {
    const response = await fetch('/api' + circlePath(circleId, 'photos/' + encodeURIComponent(photoId)));
    if (!response.ok) {
      const error = new Error('照片暂时无法查看。');
      error.status = response.status;
      throw error;
    }
    const image = await response.blob();
    if (version !== photoVersion) return;
    photoUrl = URL.createObjectURL(image);
    preview.src = photoUrl;
    preview.hidden = false;
    report(status, '');
  } catch (error) {
    if (version === photoVersion && !handleError(error)) report(status, error.message);
  }
}

function renderSecurity() {
  const layout = element('div', 'security-layout');
  const password = panel();
  const form = element('form', 'panel-body');
  const current = formInput('current', 'password', 128);
  current.autocomplete = 'current-password';
  const next = formInput('next', 'password', 128);
  const confirmation = formInput('confirmation', 'password', 128);
  for (const input of [current, next, confirmation]) input.required = true;
  next.autocomplete = confirmation.autocomplete = 'new-password';
  next.minLength = confirmation.minLength = 8;
  const error = element('p', 'form-error');
  error.hidden = true;
  error.setAttribute('role', 'alert');
  form.append(element('h2', '', '修改密码'), element('p', 'muted', '修改后，其他设备会退出登录。'),
    field('当前密码', current), field('新密码', next), field('确认新密码', confirmation), error, submitButton('修改密码'));
  form.onsubmit = async event => {
    event.preventDefault();
    if (next.value !== confirmation.value) return report(error, '两次输入的新密码不一致。');
    const submit = event.submitter;
    submit.disabled = true;
    report(error, '');
    try {
      await api('/auth/password', { currentPassword: current.value, password: next.value, client: 'web' });
      form.reset();
      notice('密码已修改。');
    } catch (failure) {
      if (!handleError(failure)) report(error, failure.message);
    } finally {
      submit.disabled = false;
    }
  };
  password.append(form);

  const sessions = panel();
  const content = element('div', 'panel-body stack');
  const recovery = element('section', 'section-card stack');
  recovery.append(element('h3', '', '恢复码'), element('p', 'muted', '生成新恢复码会让旧恢复码立即失效。'),
    button('重新生成恢复码', () => confirmAction({
      title: '重新生成恢复码', description: '请确认管理员当前密码。',
      path: '/auth/recovery/rotate', body: { client: 'web' }, password: true, label: '生成恢复码',
      complete: result => showRecovery(result.recoveryCode),
    })));
  const devices = element('section', 'section-card stack');
  devices.append(element('h3', '', '登录设备'), element('p', 'muted', '结束当前账号在所有设备上的登录会话。'),
    button('退出全部设备', () => confirmAction({
      title: '退出全部设备', description: '继续后，当前浏览器也将退出后台。',
      path: '/auth/logout-all', body: {}, label: '全部退出', complete: () => showLogin(),
    }), 'secondary danger'));
  content.append(recovery, devices);
  sessions.append(content);
  layout.append(password, sessions);
  return layout;
}

function confirmAction(operation) {
  action = operation;
  actionForm.reset();
  const needsPassword = Boolean(operation.password);
  actionForm.elements.currentPassword.disabled = !needsPassword;
  actionForm.elements.currentPassword.required = needsPassword;
  byId('action-password-field').hidden = !needsPassword;
  byId('action-title').textContent = operation.title;
  byId('action-description').textContent = operation.description;
  byId('action-submit').textContent = operation.label;
  report(byId('action-error'), '');
  byId('action-dialog').showModal();
}

actionForm.onsubmit = async event => {
  event.preventDefault();
  if (!action) return;
  const operation = action;
  const submit = byId('action-submit');
  submit.disabled = true;
  actionForm.querySelector('[data-close]').disabled = true;
  report(byId('action-error'), '');
  try {
    const payload = { ...operation.body };
    if (operation.password) payload.currentPassword = actionForm.elements.currentPassword.value;
    const result = await api(operation.path, payload);
    byId('action-dialog').close();
    if (operation.complete) operation.complete(result);
    else {
      notice('操作已保存。');
      load();
    }
  } catch (error) {
    if (!handleError(error)) report(byId('action-error'), error.message);
  } finally {
    submit.disabled = false;
    actionForm.querySelector('[data-close]').disabled = false;
    actionForm.elements.currentPassword.value = '';
  }
};

async function saveChange(control, endpoint, payload) {
  control.disabled = true;
  try {
    await api(endpoint, payload);
    notice('操作已保存。');
    load();
  } catch (error) {
    if (!handleError(error)) notice(error.message, true);
  } finally {
    control.disabled = false;
  }
}

document.querySelectorAll('[data-close]').forEach(control => {
  control.onclick = () => byId(control.dataset.close).close();
});
byId('action-dialog').addEventListener('cancel', event => {
  if (byId('action-submit').disabled) event.preventDefault();
});
byId('action-dialog').addEventListener('close', () => {
  action = null;
  actionForm.reset();
});
byId('recovery-dialog').addEventListener('close', () => { byId('recovery-value').textContent = ''; });
byId('copy-recovery').onclick = async event => {
  const control = event.currentTarget;
  try {
    await navigator.clipboard.writeText(byId('recovery-value').textContent);
    control.textContent = '已复制';
  } catch {
    control.textContent = '请手动复制';
  }
};
byId('photo-dialog').addEventListener('close', () => {
  photoVersion++;
  if (photoUrl) URL.revokeObjectURL(photoUrl);
  photoUrl = undefined;
  byId('photo-preview').hidden = true;
  byId('photo-preview').removeAttribute('src');
});

boot();
