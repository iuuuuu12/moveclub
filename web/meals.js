(() => {
  const t = (zh,en) => uiLanguage === 'en' ? en : zh;
  const slots = () => t(['早餐','午餐','晚餐','加餐'],['Breakfast','Lunch','Dinner','Snack']);
  const energy = items => Math.round(items.reduce((sum,x) => sum + x.kcal*x.grams,0)/100);
  const sumMeals = rows => rows.reduce((sum,m) => sum + energy(m.items),0);
  const launch = document.createElement('button');
  launch.id = 'mealLaunch';
  launch.setAttribute('aria-haspopup','dialog');
  Object.assign(translations,{'饮食记录':'Food diary','拍照记一餐，估算热量':'Snap a meal and estimate calories'});
  launch.innerHTML = `<svg width="48" height="48" viewBox="0 0 48 48" aria-hidden="true">
    <g stroke="#274934" stroke-width="2" stroke-linejoin="round" stroke-linecap="round">
    <path fill="#a7cd73" d="M8 22Q1 11 11 10Q15 0 22 12Q26 3 32 11L32 24Z"/>
    <path fill="#fff" d="M20 22Q21 6 34 10Q47 14 39 25Z"/><circle fill="#ffbd52" cx="32" cy="19" r="5"/>
    <path fill="#ffd099" d="M4 22H44Q41 42 24 42T4 22Z"/><path fill="none" d="M17 29v2m14-2v2m-10 2q3 4 6 0"/></g></svg>
    <span><b>饮食记录</b><small>拍照记一餐，估算热量</small></span><strong>＋</strong>`;
  document.querySelector('#home .hero').after(launch);
  const dialog = document.createElement('dialog');
  dialog.id = 'foodDiary';
  dialog.className = 'user-content';
  dialog.setAttribute('aria-labelledby','mealHeading');
  document.body.append(dialog);
  const find = selector => dialog.querySelector(selector);
  let day, meals, foods, draft, deepseek, version = 0, busy = false, decoding = false;
  const today = () => dateKey(new Date());
  const label = food => food[uiLanguage === 'en' ? 1 : 0];
  const valid = id => dialog.open && version === id;
  const header = title => `<div class="m-head"><h2 id="mealHeading">${title}</h2><button data-exit aria-label="${t('关闭','Close')}">×</button></div>`;
  const notice = message => { find('[role=status]').textContent = message; };
  function close() {
    if (busy) return;
    if (draft) { version++; draft = null; renderDay(); }
    else dialog.close();
  }
  dialog.oncancel = e => { e.preventDefault(); close(); };
  dialog.onclose = () => {
    version++; draft = meals = foods = null; decoding = false;
    busy = false;
    dialog.replaceChildren();
  };
  launch.onclick = () => {
    if (!token) return showAuth('login');
    day = today();
    dialog.showModal();
    loadDay();
  };
  async function loadDay() {
    const id = ++version;
    dialog.innerHTML = header(t('饮食记录','Food diary')) + '<p role="status">…</p>';
    try {
      const result = await api('/meals?day='+day,undefined,'');
      if (!valid(id)) return;
      ({meals,foods,deepseek} = result);
      renderDay();
    } catch (e) {
      if (valid(id)) notice(e.message);
    }
  }
  function nutrients(items) {
    const known = items.filter(item => item.protein != null);
    if (!known.length) return '';
    const sums = ['protein','carbs','fat'].map(key =>
      (known.reduce((sum,item) => sum + item[key]*item.grams,0)/100).toFixed(1));
    const labels = t(['蛋白质','碳水','脂肪'],['Protein','Carbs','Fat']);
    return `<div class="m-nutrients">${labels.map((label,i)=>`<span>${label} ${sums[i]}g</span>`).join('')}</div>` +
      (known.length === items.length ? '' : t('仅统计有营养数据的食物','Only foods with nutrition data included'));
  }
  function renderDay() {
    const groups = slots().map((name,i) => meals.filter(m => m.slot === i));
    const total = sumMeals(meals);
    dialog.innerHTML = header(t('饮食记录','Food diary')) + `
      <div class="m-date"><button data-day="-1" aria-label="${t('前一天','Previous day')}">‹</button>
        <input type="date" aria-label="${t('日期','Date')}" value="${day}" max="${today()}">
        <button data-day="1" aria-label="${t('后一天','Next day')}" ${day >= today()?'disabled':''}>›</button></div>
      <div class="m-total"><span>${day === today()?t('今日摄入','Today'):t('当天摄入','Daily intake')} · ${t('估算','Estimate')}</span>
        <div><b>${total}</b> kcal</div>
        ${nutrients(meals.flatMap(m=>m.items))}
        <div class="m-bar">${groups.map(group=>`<i style="flex:${sumMeals(group)}"></i>`).join('')}</div>
        <small>${t('仅本人可见 · 按已记录的食物合计','Private · Based on logged foods')}</small></div>
      ${groups.map((group,i)=>`<section class="m-group">
        <div><b>${slots()[i]}</b><span>${group.length ? sumMeals(group)+' kcal' : t('未记录','No entries')}</span>
        <button data-add="${i}" aria-label="${t('记录','Log ')+slots()[i]}">＋</button></div>
        ${group.map(m=>`<button class="m-entry" data-edit="${m.id}">
          ${m.photo?`<img alt="" src="data:image/jpeg;base64,${m.photo}">`:''}
          <span>${esc(m.items.map(x=>x.name).join(' · '))}</span><small>${energy(m.items)} kcal ›</small></button>`).join('')}
      </section>`).join('')}
      <p class="m-note">${t('点 ＋ 记录一餐，可分多次拍照。点记录可以修改。','Tap + for each plate. Tap an entry to edit.')}</p>`;
    find('input').onchange = e => {
      if (e.target.value && e.target.value <= today()) { day = e.target.value; loadDay(); }
      else e.target.value = day;
    };
    dialog.scrollTop = 0;
  }
  function edit(record) {
    version++;
    decoding = false;
    draft = JSON.parse(JSON.stringify(record));
    dialog.innerHTML = header(t('记录一餐','Log a meal')) + `
      <div class="m-slots">${slots().map((s,i)=>`<button data-slot="${i}" aria-pressed="${draft.slot===i}">${s}</button>`).join('')}</div>
      <div class="m-photo"><img alt="${t('餐照','Meal photo')}" hidden>
        <div><button data-camera>◉ ${t('拍照','Camera')}</button><button data-album>${t('从相册选','Photos')}</button><button data-clear hidden>${t('移除','Remove')}</button></div>
        <input type="file" accept="image/*" capture="environment" hidden>
        <input type="file" accept="image/*" hidden>
      </div>
      <div class="m-ai" hidden>
        <button data-analyze>✦ ${t('用 DeepSeek 分析整餐','Analyze with DeepSeek')}</button>
        <small>${t('点击将本张餐照发送到 DeepSeek，按 API 用量计费。','Sends this photo to DeepSeek. API charges apply.')}</small>
      </div>
      <div role="status"></div><div class="m-picks" id="matches"></div>
      <input id="foodSearch" type="search" maxlength="40" placeholder="${t('搜索食物，如米饭、鸡胸肉','Search foods, e.g. rice')}" aria-label="${t('搜索食物','Search foods')}">
      <div class="m-picks" id="commonFoods"></div>
      <button data-custom>＋ ${t('自定义食物','Custom food')}</button>
      <div id="mealItems"></div><div id="mealMacros"></div>
      <p class="m-note">${t('本地食物库参考 USDA，AI 估算可能有误。请按实际份量和用油情况调整。','Local foods use USDA data. Verify AI estimates and adjust for serving size and oil.')}</p>
      <div class="m-save"><b id="mealTotal"></b><button data-save>${t('保存记录','Save')}</button></div>
      ${draft.id?`<button data-delete>${t('删除这条记录','Delete entry')}</button>`:''}`;
    const files = dialog.querySelectorAll('input[type=file]');
    files.forEach(input => input.onchange = () => {
      const file = input.files[0];
      input.value = '';
      if (file) scan(file);
    });
    find('[data-camera]').onclick = () => files[0].click();
    find('[data-album]').onclick = () => files[1].click();
    find('#foodSearch').oninput = search;
    showPhoto();
    search();
    renderItems();
    dialog.scrollTop = 0;
  }
  function showPhoto() {
    find('.m-ai').hidden = !deepseek || !draft.photo;
    find('[data-analyze]').disabled = false;
    const image = find('.m-photo img');
    image.hidden = find('[data-clear]').hidden = !draft.photo;
    if (draft.photo) image.src = 'data:image/jpeg;base64,'+draft.photo;
    else image.removeAttribute('src');
  }
  function picks(indices, preview=false) {
    return indices.map(i=>`<button data-food="${i}">${esc(label(foods[i]))} ＋${preview ? `<small>${foods[i][2]} g · ${Math.round(foods[i][2]*foods[i][3]/100)} kcal</small>` : ''}</button>`).join('');
  }
  function search() {
    const query = find('#foodSearch').value.trim().toLowerCase();
    find('#commonFoods').innerHTML = picks(foods.map((f,i)=>i).filter(i=>foods[i].slice(0,2).some(n=>n.toLowerCase().includes(query))).slice(0,query?foods.length:6));
  }
  async function scan(file) {
    const id = ++version;
    find('#matches').replaceChildren();
    notice(t('正在处理照片…','Preparing photo…'));
    decoding = true;
    updateTotal();
    try {
      const bitmap = await createImageBitmap(file);
      const canvas = document.createElement('canvas');
      const ratio = Math.min(1,720/Math.max(bitmap.width,bitmap.height));
      canvas.width = Math.max(1,Math.round(bitmap.width*ratio));
      canvas.height = Math.max(1,Math.round(bitmap.height*ratio));
      canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height);
      bitmap.close();
      if (!valid(id)) return;
      draft.photo = canvas.toDataURL('image/jpeg',.82).split(',')[1];
      showPhoto();
    } catch {
      if (valid(id)) notice(t('无法读取照片，请换一张 JPG 或 PNG。','Try a JPEG or PNG photo.'));
      return;
    } finally {
      if (valid(id)) { decoding = false; updateTotal(); }
    }
    recognize(false);
  }
  async function recognize(useAI) {
    const id = ++version;
    find('#matches').replaceChildren();
    find('[data-analyze]').disabled = useAI;
    notice(useAI ? t('DeepSeek 正在估算份量和营养…','Estimating your meal…') : t('正在本机识别食物…','Recognizing food locally…'));
    try {
      const {matches,items} = await api('/meals/suggest',{
        photo:draft.photo, provider:useAI?'deepseek':'local', language:uiLanguage
      },'');
      if (!valid(id)) return;
      if (items) {
        const box = find('#matches');
        notice(t('DeepSeek 估算 · 请核对后添加','DeepSeek estimate · Check before adding'));
        box.innerHTML = `<div class="m-result"><b>≈ ${energy(items)} kcal</b>${nutrients(items)}
          ${items.map(x=>`<div><span>${esc(x.name)} · ${x.grams}g</span><span>${energy([x])} kcal</span></div>`).join('')}
          <button>${t('添加到本餐','Add to meal')}</button></div>`;
        box.querySelector('button').onclick = () => {
          if (items.length + draft.items.length > 30) return notice(t('每条最多 30 种食物','Up to 30 foods per entry'));
          draft.items.push(...items);
          box.replaceChildren();
          notice(t('已添加，请核对份量后保存。','Added. Review portions before saving.'));
          renderItems();
          find('#mealItems').scrollIntoView({block:'start'});
        };
        return;
      }
      const fallback = useAI ? t('云端未返回结果，已切回本机。','No cloud result. Using local matches. ') : '';
      notice(fallback + (matches.length ? t('可能是这些，点选实际吃的食物','Tap a match to add it') : t('没有合适的结果，请手动添加。','No match. Add foods manually.')));
      find('#matches').innerHTML = picks(matches,true);
    } catch {
      if (valid(id)) notice(t('识别暂不可用，可以手动添加。','Scan unavailable. Add foods manually.'));
    } finally {
      if (valid(id)) find('[data-analyze]').disabled = false;
    }
  }
  function updateTotal() {
    find('#mealMacros').innerHTML = nutrients(draft.items);
    find('#mealTotal').textContent = '≈ '+energy(draft.items)+' kcal';
    find('[data-save]').disabled = decoding || busy || !draft.items.length || !!find('#mealItems :invalid');
  }
  function renderItems() {
    const box = find('#mealItems');
    box.innerHTML = draft.items.map((x,i)=>`<div class="m-item">
      <input data-name maxlength="40" required aria-label="${t('食物名称','Food name')}" placeholder="${t('食物名称','Food name')}" value="${esc(x.name)}">
      <button data-remove="${i}" aria-label="${t('移除食物','Remove food')}">×</button>
      <label>${t('份量 (克)','Weight (g)')}<input type="number" inputmode="numeric" min="1" max="5000" required value="${x.grams}"></label>
      <label>kcal / 100 g<input type="number" inputmode="numeric" min="0" max="900" required value="${x.kcal??''}"></label>
      <strong></strong></div>`).join('');
    Array.from(box.children).forEach((row,i)=>{
      const [name,grams,kcal] = row.querySelectorAll('input');
      const sync = () => {
        const old = draft.items[i];
        const keep = old.name === name.value.trim() && old.kcal === Number(kcal.value);
        draft.items[i] = {...(keep ? old : {}),name:name.value.trim(),grams:Number(grams.value),kcal:kcal.value===''?null:Number(kcal.value)};
        name.setCustomValidity(name.value.trim() ? '' : t('填写名称','Enter a name'));
        row.querySelector('strong').textContent = kcal.value ? energy([draft.items[i]])+' kcal' : '—';
        updateTotal();
      };
      row.oninput = sync;
      sync();
    });
    updateTotal();
  }
  async function save(deleting) {
    if (busy || (!deleting && find('[data-save]').disabled)) return;
    if (deleting && !confirm(t('删除这条记录和餐照？','Delete this meal and photo?'))) return;
    const id = ++version;
    busy = true;
    dialog.querySelectorAll('button,input').forEach(el=>el.disabled=true);
    try {
      await api('/meals',deleting?{id:draft.id,action:'delete'}:draft,'');
      if (!valid(id)) return;
      busy = false;
      draft = null;
      loadDay();
    } catch (e) {
      if (!valid(id)) return;
      busy = false;
      dialog.querySelectorAll('button,input').forEach(el=>el.disabled=false);
      updateTotal();
      notice(e.message);
      find('[role=status]').scrollIntoView({block:'center'});
    }
  }
  dialog.onclick = event => {
    const b = event.target.closest('button');
    if (!b || busy) return;
    const d = b.dataset;
    if ('exit' in d) return close();
    if ('analyze' in d && !decoding && draft.photo) return recognize(true);
    if ('day' in d) {
      const date = new Date(day+'T12:00:00+08:00');
      date.setUTCDate(date.getUTCDate()+Number(d.day));
      day = dateKey(date);
      return loadDay();
    }
    if ('add' in d) return edit({day,slot:Number(d.add),items:[],photo:''});
    if ('edit' in d) return edit(meals.find(m=>m.id===d.edit));
    if ('slot' in d) {
      draft.slot = Number(d.slot);
      dialog.querySelectorAll('[data-slot]').forEach(el=>el.setAttribute('aria-pressed',String(el===b)));
    }
    if ('clear' in d) {
      version++; decoding=false; draft.photo=''; showPhoto(); notice(''); find('#matches').replaceChildren(); updateTotal();
    }
    if ('food' in d || 'custom' in d) {
      if (draft.items.length >= 30) return notice(t('每条最多 30 种食物','Up to 30 foods per entry'));
      const food = foods[d.food];
      draft.items.push(food?{name:label(food),grams:food[2],kcal:food[3]}:{name:find('#foodSearch').value,grams:100,kcal:null});
      renderItems();
      find('#mealItems .m-item:last-child').scrollIntoView({block:'nearest'});
    }
    if ('remove' in d) { draft.items.splice(Number(d.remove),1); renderItems(); }
    if ('save' in d || 'delete' in d) save('delete' in d);
  };
})();
