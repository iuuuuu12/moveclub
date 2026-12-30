let weekPlanRows=[],weekPlanRequest=0,personalRecordLimit=20,homePlanDate=null;
Object.assign(translations,{'个人设置':'Personal settings','意见和反馈':'Feedback','账号与安全':'Account and security','晴日':'Daylight','轻盈浅色':'A light, airy view','夜航':'Nightfall','安静深色':'A quiet, dark view','把热爱，':'Make your passion ','练成日常。':'an everyday thing.','累计打卡':'Check-ins','自由填写你的运动':'Write your own activity','自由填写训练项目':'Write your own activity','今天的状态、路过的风景，或者给自己的一句加油…':'Today’s feeling, a little scenery, or a word of encouragement…','游泳':'Swimming','徒步':'Hiking','拉伸':'Stretching','舞蹈':'Dancing','给坚持的你':'For the one who showed up','今天，也算数。':'Today counts, too.','收下这份小成就 ✓':'Keep this little win ✓','去练迹看看 ↗':'See move notes ↗','更多打卡记录':'More check-ins','我的出勤记录':'My check-ins','先记录今天的一小步。':'Start with today’s little move.','界面风格':'Appearance','界面语言':'Language'});
function closeAccountMenu(){ $('accountMenu').hidden=true;$('userBadge').setAttribute('aria-expanded','false') }
$('userBadge').setAttribute('aria-haspopup','menu');$('userBadge').onclick=()=>{if(!user)return showAuth('login');const show=$('accountMenu').hidden;$('menuAccountName').textContent='@'+(user.username||user.name);$('accountMenu').hidden=!show;$('userBadge').setAttribute('aria-expanded',String(show))};
document.addEventListener('click',e=>{if(!e.target.closest('.header-actions'))closeAccountMenu()});
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeAccountMenu()});
$('accountMenu').addEventListener('keydown',e=>{const items=[...$('accountMenu').querySelectorAll('button:not([hidden])')],index=items.indexOf(document.activeElement);if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){e.preventDefault();const next=e.key==='Home'?0:e.key==='End'?items.length-1:(index+(e.key==='ArrowDown'?1:-1)+items.length)%items.length;items[next]?.focus()}});
$('menuSettings').onclick=()=>{closeAccountMenu();showSettings()};$('menuFeedback').onclick=()=>{closeAccountMenu();$('feedbackDialog').showModal()};$('menuSwitch').onclick=()=>{closeAccountMenu();signOut()};$('menuSignOut').onclick=()=>{closeAccountMenu();signOut()};
const settingsBeforeExperience=showSettings;showSettings=function(){settingsBeforeExperience();paintPreferenceChoices()};$('openSettings').onclick=()=>showSettings();$('editAvatar').onclick=()=>showSettings();
function paintPreferenceChoices(){for(const button of document.querySelectorAll('[data-preference]')){const value=$(button.dataset.preference==='theme'?'themeSelect':'languageSelect').value;const selected=button.dataset.value===value;button.setAttribute('aria-checked',String(selected));button.classList.toggle('selected',selected);button.tabIndex=selected?0:-1}}
function choosePreference(button){$(button.dataset.preference==='theme'?'themeSelect':'languageSelect').value=button.dataset.value;paintPreferenceChoices()}
for(const id of ['themeChoices','languageChoices']){$(id).onclick=e=>{const b=e.target.closest('[data-preference]');if(b)choosePreference(b)};$(id).onkeydown=e=>{if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;e.preventDefault();const buttons=[...$(id).querySelectorAll('[data-preference]')],index=buttons.indexOf(document.activeElement),next=buttons[(index+(e.key==='ArrowLeft'||e.key==='ArrowUp'?-1:1)+buttons.length)%buttons.length];choosePreference(next);next.focus()}}
const activities=[['力量训练','dumbbell'],['跑步','footprints'],['瑜伽','flower-2'],['骑行','bike'],['游泳','sparkles'],['徒步','footprints'],['拉伸','flower-2'],['舞蹈','sparkles']];
function paintActivities(){for(const [list,id] of [['activitySuggestions','kind'],['planSuggestions','planKind']])$(list).innerHTML=activities.map(([kind,icon],i)=>`<button type="button" class="activity-chip activity-${i%4} ${$(id).value===kind?'selected':''}" data-activity-target="${id}" data-activity-kind="${kind}" aria-pressed="${$(id).value===kind}"><img src="/assets/icons/${icon}.svg" alt="">${tr(kind)}</button>`).join('')}
for(const id of ['activitySuggestions','planSuggestions'])$(id).onclick=e=>{const b=e.target.closest('[data-activity-kind]');if(b){$(b.dataset.activityTarget).value=b.dataset.activityKind;paintActivities()}};
$('kind').addEventListener('input',paintActivities);$('planKind').addEventListener('input',paintActivities);
const showPlanBeforeExperience=showPlan;showPlan=function(plan=null){showPlanBeforeExperience(plan);paintActivities()};
function weekDates(){const today=new Date(dateKey(new Date())+'T12:00:00+08:00'),monday=new Date(today);monday.setUTCDate(monday.getUTCDate()-((monday.getUTCDay()+6)%7));return Array.from({length:7},(_,i)=>{const date=new Date(monday);date.setUTCDate(date.getUTCDate()+i);return dateKey(date)})}
renderWeek=function(records){weekRecords=records||[];const dates=weekDates(),done=new Set(weekRecords.map(r=>r.day)),labels=uiLanguage==='en'?['M','T','W','T','F','S','S']:['一','二','三','四','五','六','日'],today=dateKey(new Date());let count=0;$('weekDays').innerHTML=dates.map((key,i)=>{const checked=done.has(key);if(checked)count++;const planned=weekPlanRows.some(p=>p.day===key);return `<button class="week-day ${key===today?'today':''} ${checked?'done':''} ${key>today?'future':''} ${planned?'has-plan':''} ${homePlanDate===key?'plan-selected':''}" data-week-plan="${key}" aria-label="${key}${planned?(uiLanguage==='en'?' planned':' 有训练计划'):''}"><span>${labels[i]}</span><span class="date">${checked?'<img class="icon" src="/assets/icons/check.svg" alt="">':Number(key.slice(-2))}</span>${planned?'<i class="week-plan-dot"></i>':''}</button>`}).join('');const goal=getGoal();$('goalValue').textContent=goal;$('weekProgress').textContent=tr(`本周已出勤 ${count} / ${goal} 天`);$('goalMessage').textContent=tr(count>=goal?'小目标达成，你真的很棒！':'慢慢来，也是在向前。');$('goalBar').style.width=Math.min(100,count/goal*100)+'%';$('todayLabel').textContent=new Intl.DateTimeFormat(uiLanguage==='en'?'en':'zh-CN',{timeZone:'Asia/Shanghai',month:'long',day:'numeric',weekday:'long'}).format(new Date());renderHomePlans()};
async function refreshWeekPlans(){if(!token)return;const epoch=accountEpoch,id=++weekPlanRequest,months=[...new Set(weekDates().map(k=>k.slice(0,7)))];try{const results=await Promise.all(months.map(month=>api('/plans?month='+month)));if(epoch!==accountEpoch||id!==weekPlanRequest)return;weekPlanRows=results.flat();renderWeek(weekRecords)}catch{}}
const homePlans=document.createElement('section');homePlans.id='homePlans';homePlans.className='home-plans';document.querySelector('.week-card').appendChild(homePlans);
Object.assign(translations,{'本周计划':'This week’s plans','查看日历':'View calendar','添加计划':'Add plan','查看本周全部':'Show full week','本周还没有计划，先安排一次运动。':'No plans this week. Plan your next workout.','当天没有计划，可以添加一次运动。':'No plans that day. Add a workout.'});
function renderHomePlans(){if(!$('homePlans'))return;if(!token){homePlans.hidden=true;homePlans.replaceChildren();return}homePlans.hidden=false;const dates=weekDates();if(homePlanDate&&!dates.includes(homePlanDate))homePlanDate=null;const rows=weekPlanRows.filter(p=>dates.includes(p.day)&&(!homePlanDate||p.day===homePlanDate)).sort((a,b)=>a.day.localeCompare(b.day)||a.id-b.id);homePlans.innerHTML=`<div class="home-plans-heading"><h3>${homePlanDate?esc(homePlanDate.slice(5).replace('-',' / '))+' '+tr('的计划'):tr('本周计划')}</h3><button class="text-button" data-home-calendar>${tr('查看日历')} ↗</button></div><div class="home-plan-list">${rows.length?rows.map(p=>`<button class="home-plan-row ${p.done?'is-done':''}" data-home-plan="${p.id}"><span class="home-plan-date">${esc(p.day.slice(5).replace('-','/'))}</span><span class="home-plan-copy"><b class="user-content">${esc(p.kind)} · ${p.minutes} ${tr('分钟')}</b>${p.note?`<span class="user-content">${esc(p.note)}</span>`:''}<small>${tr(p.done?'已完成':'待开始')} · ${tr('点击编辑')}</small></span><span aria-hidden="true">↗</span></button>`).join(''):`<p class="home-plan-empty">${tr(homePlanDate?'当天没有计划，可以添加一次运动。':'本周还没有计划，先安排一次运动。')}</p>`}</div><div class="home-plan-tools"><button class="secondary" data-home-add>＋ ${tr('添加计划')}</button>${homePlanDate?`<button class="text-button" data-home-all>${tr('查看本周全部')}</button>`:''}</div>`}
$('weekDays').onclick=e=>{const b=e.target.closest('[data-week-plan]');if(!b)return;homePlanDate=b.dataset.weekPlan;renderWeek(weekRecords)};
function addHomePlan(){
  selectedDate=homePlanDate||dateKey(new Date());
  showPlan();
}
homePlans.onclick=e=>{if(!token)return showAuth('login');const row=e.target.closest('[data-home-plan]');if(row)return showPlan(weekPlanRows.find(p=>p.id===Number(row.dataset.homePlan)));if(e.target.closest('[data-home-all]')){homePlanDate=null;return renderWeek(weekRecords)}if(e.target.closest('[data-home-add]'))return addHomePlan();if(e.target.closest('[data-home-calendar]')){selectedDate=homePlanDate||dateKey(new Date());monthCursor=new Date(selectedDate+'T12:00:00+08:00');tab('calendar')}};
const weekHint=document.createElement('p');weekHint.className='week-plan-hint';weekHint.textContent=tr('轻点日期查看当天计划，点击计划可编辑');document.querySelector('.week-card').appendChild(weekHint);
const loadCalendarBeforeHomePlans=loadCalendar;loadCalendar=async function(){await loadCalendarBeforeHomePlans();await refreshWeekPlans()};
const savePlanBeforeExperience=$('planForm').onsubmit;$('planForm').onsubmit=async e=>{await savePlanBeforeExperience(e);refreshWeekPlans()};
function paintPersonalRecords(){const rows=myProfile?.records||[];$('records').innerHTML=rows.length?rows.slice(0,personalRecordLimit).map(r=>`<article class="personal-record"><div class="record-mark">✓</div><div class="record-copy"><b class="user-content">${esc(tr(r.kind))}</b><small>${r.created?localTime(r.created,{date:true}):esc(r.day)}</small>${r.note?`<p class="user-content">${esc(r.note)}</p>`:''}</div><strong>${r.minutes}<small>${tr('分钟')}</small></strong></article>`).join('')+(rows.length>personalRecordLimit?`<button class="secondary full" data-more-records>${tr('更多打卡记录')}</button>`:''):`<div class="empty">${tr('先记录今天的一小步。')}</div>`}
$('records').onclick=e=>{if(e.target.closest('[data-more-records]')){personalRecordLimit+=20;paintPersonalRecords()}};
loadMe=async function(){const epoch=accountEpoch,m=await api('/me');if(epoch!==accountEpoch)return;applyPreferences(m);renderAvatar(m);renderWeek(m.records);$('streak').innerHTML=m.streak+'<small> '+tr('天')+'</small>';$('minutes').innerHTML=m.minutes+'<small> '+tr('分钟')+'</small>';$('days').innerHTML=m.days+'<small> '+tr('天')+'</small>';$('profileName').textContent=m.name;if(typeof renderAccount==='function')renderAccount(m);$('personalStats').innerHTML=`<span><b>${m.days}</b>${tr('打卡天数')}</span><span><b>${m.minutes}</b>${tr('分钟')}</span><span><b>${m.streak}</b>${tr('连续打卡')}</span>`;paintPersonalRecords()};
async function imagePayload(file,maxDimension=1600){if(file.size<250*1024&&['image/jpeg','image/png'].includes(file.type))return fileBase64Original(file);const source=URL.createObjectURL(file);try{const img=new Image();img.src=source;await img.decode();const scale=Math.min(1,maxDimension/Math.max(img.width,img.height));const canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(img.width*scale));canvas.height=Math.max(1,Math.round(img.height*scale));const ctx=canvas.getContext('2d');ctx.fillStyle='#f5f4ec';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(img,0,0,canvas.width,canvas.height);return canvas.toDataURL('image/jpeg',.86).split(',')[1]}finally{URL.revokeObjectURL(source)}}
const fileBase64Original=fileBase64;fileBase64=file=>imagePayload(file,512);
const rewardArt=['alpine','coast','forest','buddy','runner','night'];
const rewardQuotes=['你不必一下子很厉害，今天出现就很了不起。','把日子过成自己喜欢的节奏。','你迈出的每一步，都在悄悄成为力量。','今天的汗水，是送给明天的礼物。','风景会变，坚持会带你走远。','有时候，动起来就是最好的答案。','允许自己慢一点，也为自己勇敢一点。','别急，身体和生活都在慢慢回应你。','今天为自己留出的时间，很值得。','小小的坚持，也会长成自己的光。','山风和晚霞，都在前方等你。','再普通的一天，也藏着你的进步。'];
function showCheckinReward(workout){let history=[];const key='fitReward:'+user.id;try{history=JSON.parse(localStorage.getItem(key)||'[]')}catch{}let index;do{index=Math.floor(Math.random()*rewardArt.length*rewardQuotes.length)}while((history.includes(index)||history.length&&Math.floor(index/rewardQuotes.length)===Math.floor(history[history.length-1]/rewardQuotes.length))&&history.length<rewardArt.length*rewardQuotes.length);if(history.length>=50)history=history.slice(-30);history.push(index);try{localStorage.setItem(key,JSON.stringify(history))}catch{}const art=rewardArt[Math.floor(index/rewardQuotes.length)],quote=rewardQuotes[index%rewardQuotes.length];$('rewardImage').src='/assets/rewards/'+art+'.svg';$('rewardQuote').textContent=uiLanguage==='en'?['Showing up today is already a little win.','Every small move is making you stronger.','A little effort today. A gift for tomorrow.','Your pace. Your progress. Keep moving.'][index%4]:quote;$('rewardDetail').textContent=`${user.name} · ${dateKey(new Date())}\n${tr(workout.kind)} · ${workout.minutes} ${tr('分钟')}`;$('rewardDialog').showModal()}
$('rewardGoTimeline').onclick=()=>{$('rewardDialog').close();tab('timeline')};
$('checkinForm').onsubmit=async e=>{e.preventDefault();const button=$('submitCheckin'),epoch=accountEpoch;button.disabled=true;window.circleWriteBusy=true;button.textContent=tr('正在保存这一练…');try{const file=$('photo').files[0];if(!file)throw Error(tr('先选一张训练照片'));const workout={kind:$('kind').value.trim(),minutes:Number($('duration').value),note:$('note').value};const data=await imagePayload(file);if(epoch!==accountEpoch)throw Error(tr('圈子或账号已切换，请重新确认'));const photo=await api('/photos',{data});if(epoch!==accountEpoch)throw Error(tr('圈子或账号已切换，请重新确认'));await api('/posts',{...workout,photo:photo.id,...(typeof getPublishScope==='function'?getPublishScope():{})});if(epoch!==accountEpoch)return;$('checkinForm').reset();$('photoPreview').hidden=true;$('photoPreview').removeAttribute('src');$('uploadLabel').hidden=false;paintActivities();tab('home');celebrate();showCheckinReward(workout)}catch(error){toast(error.message)}finally{window.circleWriteBusy=false;button.disabled=false;button.textContent=tr('完成今天的打卡 ↗')}};
const saveSettingsBeforeExperience=$('settingsForm').onsubmit;$('settingsForm').onsubmit=async e=>{await saveSettingsBeforeExperience(e);paintActivities();paintMySpaces();paintFriends();paintCircleScope();paintPreferenceChoices();if(current==='home')loadHome();if(current==='timeline')loadTimeline();if(current==='chat'){lastMessages='';loadChat()}};
const resetSpaceBeforeExperience=resetCircleSpace;resetCircleSpace=function(){homePlanDate=null;weekPlanRows=[];weekPlanRequest++;personalRecordLimit=20;closeAccountMenu();if($('rewardDialog').open)$('rewardDialog').close();resetSpaceBeforeExperience()};
const tabBeforeExperience=tab;tab=function(name){closeAccountMenu();tabBeforeExperience(name);if(name==='checkin')paintActivities()};
paintActivities();paintPreferenceChoices();renderWeek([]);

for(const id of ['duration','planMinutes']){const group=document.createElement('span');group.className='duration-presets';group.innerHTML=[15,30,45,60].map(n=>`<button type="button" data-duration="${n}" class="${Number($(id).value)===n?'selected':''}">${n} ${tr('分钟')}</button>`).join('');$(id).after(group);group.onclick=e=>{const b=e.target.closest('[data-duration]');if(!b)return;$(id).value=b.dataset.duration;for(const option of group.children)option.classList.toggle('selected',option===b)}}

// Keep the guide available before sign-in and reuse the existing entry points.
;(() => {
  Object.assign(translations, {'新手指引':'Quick guide',
    'Move Club v1.1.0 · 更新日志':'Move Club v1.1.0 · What’s new',
    '2026-12-30 · 新增饮食拍照记录、DeepSeek 整餐估算和首次登录引导，优化聊天发送。':'2026-12-30 · Photo food diary, DeepSeek estimates, first-login tour and smoother chat.',
    'v1.0.0 · 网页打卡、运动日历和搭子圈子。':'v1.0.0 · Check-ins, calendar, friends and circles.'});
  const launch = document.createElement('button');
  launch.className = 'guide-launch';
  launch.setAttribute('aria-haspopup', 'dialog');
  launch.textContent = '新手指引';
  document.querySelector('#home .greeting').append(launch);

  const guide = document.createElement('dialog');
  guide.id = 'moveGuide';
  guide.setAttribute('aria-labelledby', 'guideTitle');
  document.body.append(guide);

  const steps = [
    {
      target: '.hero-cta', art: 'dumbbell',
      title: ['从第一次打卡开始', 'Log your first workout'],
      text: ['拍张照片，填上运动项目和时长。发布前可以选「仅自己可见」，也可以分享给圈子。', 'Add a photo, activity and duration. Keep it private with Only me, or share with a circle.'],
      actions: [['去打卡', 'Check in', () => tab('checkin')]]
    },
    {
      target: '#mealLaunch', art: 'kettlebell',
      title: ['拍照记下这一餐', 'Log a meal'],
      text: ['选好餐次，拍照或从相册选图。点选识别出的食物，调整克重，就能查看这一餐和全天的估算热量。', 'Pick a meal and take or upload a photo. Confirm the foods and adjust weights to estimate meal and daily calories.'],
      actions: [['饮食记录', 'Food diary', () => $('mealLaunch').click()]]
    },
    {
      target: '#weekDays', art: 'shoe',
      title: ['安排下一练', 'Plan your next workout'],
      text: ['在日历上选一天，点「添加计划」填好项目和时长。计划只有你能看，练完记得再打卡。', 'Pick a day and tap Add plan. Enter an activity and duration. Plans are private. Check in separately after training.'],
      actions: [['添加计划', 'Add plan', addHomePlan]]
    },
    {
      target: 'nav [data-tab="timeline"]', art: 'kettlebell',
      title: ['在练迹回看每一次进步', 'Look back in Move notes'],
      text: ['点「个人动态」查看自己的全部打卡。切到圈子，就能给搭子的动态点赞、留言。', 'Find every check-in in My workouts. Switch to a circle to like and comment on friends’ posts.'],
      actions: [['查看个人动态', 'My workouts', () => $('openPersonalWorkouts').click()]]
    },
    {
      target: 'nav [data-tab="companions"]', art: 'shoe',
      title: ['找个搭子一起练', 'Find a workout buddy'],
      text: ['点「搭子」里的「添加好友」，用对方完整的登录用户名发送申请。收到的邀请在「新的好友」里。', 'In Companions, tap Add friend and search by the exact username. Check Friend requests for invitations.'],
      actions: [['添加好友', 'Add friend', () => $('addCompanion').click()]]
    },
    {
      target: 'nav [data-tab="companions"]', art: 'dumbbell',
      title: ['加入或创建训练圈', 'Join or start a circle'],
      text: ['在「搭子」里搜圈子名称，或用邀请码加入。自己建圈时关闭名称搜索，就能只邀请熟人。', 'In Companions, search by circle name or enter an invite code. Turn off search when creating a circle to make it invite-only.'],
      actions: [['查找圈子', 'Find circles', () => $('findCompanionCircle').click()],
        ['创建圈子', 'Create circle', () => $('createCompanionCircle').click()]]
    },
    {
      target: 'nav [data-tab="chat"]', art: 'kettlebell',
      title: ['在消息里约好时间', 'Make plans in Messages'],
      text: ['选一位好友私聊，或打开圈子群聊，问问大家下次什么时候一起练。', 'Send a friend a direct message or open a circle chat to plan your next session together.']
    },
    {
      target: 'nav [data-tab="profile"]', art: 'shoe',
      title: ['去「我的」看运动成果', 'Track progress in Me'],
      text: ['这里能看运动统计和打卡记录，也能在个人设置里换头像、改昵称。想再看一遍指引，随时回首页。', 'Review stats and check-ins, or update your photo and nickname in Settings. Replay this guide anytime from Home.']
    }
  ];

  guide.innerHTML = `
    <div class="guide-spot"></div>
    <section class="guide-card">
      <div class="guide-top">
        <b></b><div class="guide-meter" aria-hidden="true">${'<i></i>'.repeat(steps.length)}</div>
        <button class="guide-skip"></button>
      </div>
      <div aria-live="polite" aria-atomic="true">
        <h2 id="guideTitle"></h2>
        <p></p>
      </div>
      <div class="guide-actions"></div>
      <div class="guide-bottom">
        <img alt="">
        <button class="guide-back"></button>
        <button class="guide-next" autofocus></button>
      </div>
    </section>`;
  const card = guide.querySelector('.guide-card');
  const spot = guide.querySelector('.guide-spot');
  const next = guide.querySelector('.guide-next');
  const back = guide.querySelector('.guide-back');
  const skip = guide.querySelector('.guide-skip');
  let index, initialScroll;

  function positionGuide() {
    if (!guide.open) return;
    const target = document.querySelector(steps[index].target);
    const height = guide.clientHeight;
    card.style.maxHeight = '';
    const navTop = document.querySelector('nav').getBoundingClientRect().top;
    let rect = target.getBoundingClientRect();
    if (target.closest('#home') && (rect.top < 12 || rect.bottom > navTop - 12 ||
        Math.max(rect.top, height - rect.bottom) < card.offsetHeight + 28)) {
      window.scrollBy({top: rect.top - 44, behavior:'instant'});
      rect = target.getBoundingClientRect();
    }
    const above = rect.top > height - rect.bottom;
    const space = above ? rect.top : height - rect.bottom;
    Object.assign(spot.style, {
      left: rect.left - 4 + 'px', top: rect.top - 4 + 'px',
      width: rect.width + 8 + 'px', height: rect.height + 8 + 'px'
    });
    card.classList.toggle('above', above);
    card.style.maxHeight = Math.max(100, space - 36) + 'px';
    card.classList.toggle('compact', card.scrollHeight > card.clientHeight + 14);
    card.style.top = (above ? rect.top - card.offsetHeight - 23 : rect.bottom + 23) + 'px';
    const arrow = rect.left + rect.width / 2 - card.getBoundingClientRect().left;
    card.style.setProperty('--pointer', Math.max(24, Math.min(card.offsetWidth - 24, arrow)) + 'px');
  }

  function renderStep() {
    const lang = uiLanguage === 'en' ? 1 : 0;
    const step = steps[index];
    const last = index === steps.length - 1;
    card.querySelector('b').textContent = (index + 1) + ' / ' + steps.length;
    card.querySelectorAll('i').forEach((bar, n) => bar.classList.toggle('filled', n <= index));
    card.querySelector('img').src = '/assets/icons/mascot-' + step.art + '.svg';
    $('guideTitle').textContent = step.title[lang];
    card.querySelector('p').textContent = step.text[lang];
    skip.textContent = ['跳过', 'Skip'][lang];
    skip.hidden = last;
    back.hidden = index === 0;
    back.textContent = ['上一步', 'Back'][lang];
    next.textContent = (last ? ['完成', 'Done'] : ['下一步', 'Next'])[lang];
    const actions = card.querySelector('.guide-actions');
    actions.replaceChildren();
    for (const action of step.actions || []) {
      const button = document.createElement('button');
      button.textContent = action[lang] + ' ↗';
      button.onclick = () => {
        guide.close();
        if (!token) return showAuth('login');
        action[2]();
      };
      actions.append(button);
    }
    card.scrollTop = 0;
    positionGuide();
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
      card.animate([{opacity:0,translate:'0 6px'}, {opacity:1,translate:'0 0'}], {duration:180});
    }
  }

  // Wait for the recovery-code dialog and all guide targets before claiming.
  window.offerFirstGuide = async () => {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', window.offerFirstGuide, {once:true});
      return;
    }
    const account = user?.id;
    const ready = () => token && account && user?.id === account && current === 'home' &&
      !document.querySelector('dialog[open]') && steps.every(step => document.querySelector(step.target));
    if (!ready()) return;
    try {
      const result = await api('/guide/claim', {account}, '');
      if (result.show && ready()) launch.click();
    } catch {
      // A failed claim must never block login or manual access.
    }
  };
  const layoutObserver = new ResizeObserver(positionGuide);
  launch.onclick = () => {
    index = 0;
    initialScroll = window.scrollY;
    guide.showModal();
    renderStep();
    layoutObserver.observe($('home'));
    layoutObserver.observe(document.querySelector('nav'));
    window.addEventListener('resize', positionGuide);
  };
  guide.onclose = () => {
    layoutObserver.disconnect();
    window.removeEventListener('resize', positionGuide);
    if (current === 'home') window.scrollTo({top:initialScroll, behavior:'instant'});
  };
  skip.onclick = () => guide.close();
  back.onclick = () => { if (index > 0) { index--; renderStep(); } };
  next.onclick = () => {
    if (index === steps.length - 1) return guide.close();
    index++;
    renderStep();
  };
  guide.onkeydown = e => {
    if (e.key === 'ArrowRight') next.click();
    if (e.key === 'ArrowLeft') back.click();
  };
})();
