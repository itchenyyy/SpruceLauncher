const $=q=>document.querySelector(q)
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const navs={home:'首页',library:'版本库',down:'下载',packs:'整合包',mods:'模组',settings:'设置'}
const dialog=$('dialog'), page=$('#page')
let state, catalog=[], tab='home', filter='release', query='', busy=false, playing=false, toastTimer, loading=false, loadError=''
const selected=()=>state.local.find(v=>v.id===state.cfg.selected)
const latest=()=>catalog.find(v=>v.type==='release')
const instanceTitle=v=>v.title||(v.id===v.base||v.managed||v.id==='fabric-loader-'+v.loader+'-'+v.base?'Minecraft '+v.base:v.id)
const instanceDetail=v=>[v.title?v.base:null,v.kind,v.loader].filter(Boolean).join(' · ')
const btn=(act,text,ico='',style='',data='',title='')=>`<button type="button" data-act="${act}" data-key="${esc(data)}" class="${style}" title="${esc(title)}" aria-label="${esc(title||text)}">${ico?icon(ico):''}${esc(text)}</button>`
const stack=(title,sub)=>`<div class="stack"><strong>${esc(title)}</strong><small>${esc(sub)}</small></div>`
const openBtn=(key,title,text='',ico='folder')=>btn('open',text,ico,'soft',key,title)
const empty=(ico,message,action='')=>`<div class="empty">${icon(ico,36)}<p>${esc(message)}</p>${action}</div>`
const toolbar=(title,actions)=>`<div class="toolbar"><h1>${esc(title)}</h1><div class="inline">${actions}</div></div>`
function notify(msg,bad=false){
 clearTimeout(toastTimer)
 const t=$('#toast')
 t.hidden=false;t.textContent=msg;t.className=bad?'bad':''
 toastTimer=setTimeout(()=>t.hidden=true,bad?7500:3000)
}
async function api(op,data=null){
 const result=await window.pywebview.api.call(op,data)
 if(result.error)throw Error(result.error)
 return result.value
}
function drawHome(){
 const c=state.cfg,v=selected(),next=latest()
 $('#profile').innerHTML=`<span class="account-icon">${fox}</span>`+stack(state.user||c.name,state.user?'微软账号':c.demo?'试玩模式':'离线账号')+icon('arrow',16)
 $('#version').innerHTML=`<span class="instance-icon">${cube}</span>`+stack(v?instanceTitle(v):next?'Minecraft '+next.id:'选择游戏版本',v?instanceDetail(v):next?'最新正式版 · 尚未安装':'前往版本库选择或安装')+icon('arrow',16)
 $('#profile').setAttribute('aria-label','管理账号 '+(state.user||c.name))
 $('#version').setAttribute('aria-label','管理当前实例'+(v?' '+(v.title||v.id):''))
 $('#version').popoverTargetElement=v&&$('#quick').showPopover?$('#quick'):null
 const play=$('#play')
 play.disabled=playing||busy
 play.dataset.act=v?'play':next?'latest':'down'
 play.innerHTML=icon(playing?'check':v?'play':'down',19)+(playing?'游戏运行中':v?'启动游戏':next?'安装游戏':'下载游戏')
}
function alignVersions(){
 const anchor=$('#version').getBoundingClientRect()
 Object.assign($('#quick').style,{left:anchor.left+'px',width:anchor.width+'px',bottom:(innerHeight-anchor.top+8)+'px'})
}
window.addEventListener('resize',()=>{if($('#quick').offsetHeight)alignVersions()})
function quickVersions(){
 const box=$('#quick')
 if(!$('#version').popoverTargetElement)return show('library')
 alignVersions()
 box.innerHTML=state.local.map(v=>`<button data-act="select" data-key="${esc(v.id)}" aria-pressed="${v===selected()}">
  ${cube}${stack(instanceTitle(v),instanceDetail(v))}${v===selected()?icon('check'):''}</button>`).join('')+
  btn('library','管理版本','library')
 requestAnimationFrame(()=>box.querySelector('[aria-pressed=true]')?.focus())
}
function library(){
 page.innerHTML=toolbar('版本库',openBtn('root','打开游戏根目录')+btn('refresh','刷新','refresh','soft')+btn('down','安装版本','plus','primary'))+
 `<button type="button" class="pack-drop" data-act="packPreview">${icon('folder')}<span>拖入整合包或点击选择</span><small>.mrpack · .zip</small></button>`+
 `<div class="list">${state.local.map(v=>{
 const active=v===selected()
 return `<div class="row ${active?'current':''}">${cube}${stack(instanceTitle(v),(v.title?'整合包 · ':'')+instanceDetail(v)+'  ·  Java '+v.java)}
 ${active?'<span class="tag">当前版本</span>':''}
 ${!v.source&&(v.managed||v.id===(v.loader?'fabric-loader-'+v.loader+'-'+v.base:v.base))?btn('repair','修复','fix','soft',v.id):''}
 ${btn('select',active?'返回首页':'选择版本','',active?'':'soft',v.id)}</div>`
 }).join('')||empty('library','版本库还是空的，先安装一个游戏版本吧。',btn('down','前往下载','down','primary')+btn('choose','选择已有游戏目录','folder','soft','root'))}</div>`
}
function downloads(){
 page.innerHTML=toolbar('下载游戏',packButton()+btn('reload','刷新列表','refresh','soft'))+
 `<div class="toolbar"><div class="tabs">${['release','snapshot'].map((t,i)=>btn('filter',i?'快照版':'正式版','',filter===t?'active':'',t)).join('')}</div>
 <div class="queryBox">${icon('search',17)}<input id="query" type="search" value="${esc(query)}" placeholder="搜索版本号" aria-label="搜索版本号"></div></div><div id="results" class="list"></div>`
 $('#query').oninput=e=>{query=e.target.value;results()}
 results()
}
function results(){
 const rows=catalog.filter(x=>x.type===filter&&x.id.toLowerCase().includes(query.toLowerCase().trim()))
 $('#results').innerHTML=rows.map(x=>`<div class="row">${cube}${stack('Minecraft '+x.id,x.date)}
 ${x===latest()?'<span class="tag">最新正式版</span>':''}
 ${state.local.some(v=>v.id===x.id)?'<span class="tag">原版已安装</span>':''}
 ${btn('install','安装','down','soft',x.id)}</div>`).join('')||empty('down',loading?'正在获取版本列表…':loadError||'没有匹配的版本',loadError?btn('reload','重新加载','refresh','soft'):'')
}
async function getCatalog(force=false){
 if(loading)return
 loading=true;loadError=''
 if(tab==='down')results()
 try{
  if(!force) {
   // Show the local cache first, then check for new releases.
   catalog=await api('catalog',false).catch(()=>[])
   drawHome()
   if(tab==='down')results()
  }
  catalog=await api('catalog',true)
 }catch(e){
  loadError='无法获取版本列表，请检查网络或稍后再试。'
  if(force)notify(loadError,true)
 }finally{
  loading=false;drawHome()
  if(tab==='down')results()
 }
}
function settings(){
 const c=state.cfg
 const num=(id,text,min,max)=>`<label class="field">${text}<input required type="number" name="${id}" min="${min}" max="${max}" value="${Number(c[id])}"></label>`
 page.innerHTML=toolbar('启动设置',btn('theme','个性化','palette','soft')+openBtn('log','打开最近的启动日志','启动日志','log'))+
 `<form id="settings" class="settings-form">
 <div class="list settings">
 <section class="settings-group"><h2>游戏目录</h2>
 <div class="row">${stack('游戏根目录',c.root)}${openBtn('root','打开游戏根目录')}${btn('choose','更换目录','','soft','root')}</div>
 <div class="row"><label><input type="checkbox" name="isolate" ${c.isolate?'checked':''}>按版本保存存档、模组和设置</label>
 <div class="inline">${openBtn('saves','打开存档目录','存档')}${openBtn('packs','打开资源包目录','资源包')}</div></div>
 </section>
 <section class="settings-group"><h2>运行环境</h2>
 <div class="inline"><label class="field">Java 运行时<select name="java"><option value="">自动匹配游戏版本</option>
 ${Object.entries(state.java).map(([path,major])=>`<option value="${esc(path)}" ${c.java===path?'selected':''}>Java ${major} · ${esc(path)}</option>`).join('')}</select></label>${btn('choose','手动选择','folder','soft','java')}</div>
 <div class="inline">${num('memory','最大内存 (MB)',512,65536)}${num('width','窗口宽度',640,7680)}${num('height','窗口高度',360,4320)}</div>
 </section>
 <section class="settings-group"><h2>更新</h2>
 <div class="row">
 ${stack('启动器更新','当前版本 v'+state.appVersion+' · GitHub Releases')}
 <label><input type="checkbox" name="autoLauncherUpdates" ${c.autoLauncherUpdates?'checked':''}>启动时检查</label>
 ${btn('checkLauncherUpdate','检查更新','refresh','soft')}
 </div>
 </section>
 </div>
 <div class="line settings-actions"><small>更换目录或切换隔离方式不会迁移原有文件</small><button class="primary">保存设置</button></div>
 </form>`
}
async function show(name=tab){
 page.classList.remove('dragging-pack')
 applyTheme()
 tab=name
 if(tab!=='mods'){++viewToken;panel='market'}
 for(const link of $('nav').querySelectorAll('button')){
  const active=link.dataset.act===tab
  link.classList.toggle('active',active)
  if(active)link.setAttribute('aria-current','page')
  else link.removeAttribute('aria-current')
 }
 document.body.classList.toggle('at-home',tab==='home')
 page.hidden=tab==='home';$('#home').hidden=!page.hidden
 drawHome()
 if(tab==='library')library()
 if(tab==='down')downloads()
 if(tab==='packs')await featuredPacks()
 if(tab==='settings')settings()
 if(tab==='mods')await mods()
}
function modal(title,html){
 dialog.innerHTML=`<div class="toolbar"><h2 id="dialog-title">${esc(title)}</h2>${btn('dismiss','','close','','','关闭')}</div>`+html
 if(!dialog.open)dialog.showModal()
}
function profile(ms=!!state.user){
 const c=state.cfg
 modal('账号管理',`<div class="tabs">${btn('offline','本地账号','',ms?'':'active')}${btn('ms','微软账号','',ms?'active':'')}</div>
 ${ms?`<p class="dialogText">${state.user?'已登录 '+esc(state.user)+'。切换到本地账号即可退出。':'需使用已获 Minecraft 服务授权的应用 ID。重定向地址为 http://localhost，登录仅在本次运行有效。'}</p>
 <form id="login"><label class="field">应用客户端 ID<input required name="client" value="${esc(c.client)}" placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"></label><button class="primary">在浏览器中登录</button></form>`:
 `<p class="dialogText">仅用于本地游戏。请使用拥有授权的游戏，或勾选试玩模式。</p>
 <form id="offline"><label class="field">玩家名称<input required name="name" minlength="3" maxlength="16" pattern="[A-Za-z0-9_]{3,16}" title="3–16 个英文字母、数字或下划线" value="${esc(c.name)}"></label>
 <label><input type="checkbox" name="demo" ${c.demo?'checked':''}>试玩模式</label>
 <button class="primary">${state.user?'退出微软账号并使用本地账号':'保存账号'}</button></form>`}`)
}
function confirmInstall(base,v){
 modal((v?'修复 ':'安装 ')+'Minecraft '+base,`<p class="dialogText">将校验并下载客户端、依赖库和游戏资源，缺少 Java 时自动安装。安装完成后会选中此版本。</p>
 <form id="install"><input type="hidden" name="base" value="${esc(base)}">
 ${v?`<input type="hidden" name="kind" value="${v.kind==='原版'?'original':esc(v.kind.toLowerCase())}"><input type="hidden" name="loader" value="${esc(v.loader)}">`:`<label class="field">版本类型<select name="kind"><option value="original">原版</option><option value="fabric">Fabric · 稳定版加载器</option><option value="forge">Forge · 优先推荐版</option><option value="neoforge">NeoForge · 优先稳定版</option></select></label>
 <label class="field" id="exact" hidden>加载器版本号<input name="loader" placeholder="留空自动匹配" maxlength="48" pattern="[a-zA-Z0-9.+\\-]+"></label>`}
 <p>游戏目录<br>${esc(state.cfg.root)}</p>
 <div class="actions">${btn('dismiss','取消','','soft')}<button class="primary">${v?'开始修复':'开始安装'}</button></div></form>`)
 if(!v)$('#install select').onchange=e=>{
  $('#exact').hidden=e.target.value==='original'
  $('#exact input').value=''
 }
}

function byteSize(n){
 const units=['B','KB','MB','GB','TB']
 let i=0
 while(n>=1024&&i<units.length-1){n/=1024;i++}
 return n.toFixed(i===0?0:n<10?2:1)+' '+units[i]
}
function toggleTransfers(open){
 $('#transfer-details').hidden=!open
 const button=$('[data-act=transferDetails]')
 button.setAttribute('aria-expanded',String(open))
 button.textContent=open?'收起':'详情'
}
function drawTransfers(net){
 const {active,recent,received,speed,failed=[]}=net
 const first=active[0]
 $('#transfer-speed').textContent=byteSize(speed)+'/s'
 $('#transfer-current').textContent=first?
  (active.length>1?active.length+' 个文件并行 · ':'')+first.name:
  recent.length?'最近完成 · '+recent[0].name:'等待下载'
 $('#transfer-total').textContent='本次已接收 '+byteSize(received)
 const row=(file,finished=false)=>{
  const amount=byteSize(file.received)+(file.size?' / '+byteSize(file.size):'')
  const pct=file.size?Math.min(100,Math.floor(100*file.received/file.size)):null
  return `<div class="transfer-row"><div class="line">
   <strong title="${esc(file.name)}">${esc(file.name)}</strong><small>${finished?esc(file.state||'已完成'):file.state==='下载中'?byteSize(file.speed)+'/s':esc(file.state)} · ${amount}${pct===null?'':' · '+pct+'%'}</small></div>
   ${finished?'':`<progress aria-label="${esc(file.name)}" max="100" ${pct===null?'':'value="'+pct+'"'}></progress>`}
   ${file.source?`<small class="transfer-source">${esc(file.source)}</small>`:''}
   ${file.reason?`<p class="transfer-reason">${esc(file.reason)}</p>`:''}</div>`
 }
 const list=$('.transfer-list')
 const html=(active.length?active.map(f=>row(f)).join(''):'<p>当前没有正在传输的文件</p>')+
  (failed.length?'<h3>下载失败</h3>'+failed.map(f=>row(f,true)).join(''):'')+
  (recent.length?'<h3>最近完成</h3>'+recent.map(f=>row(f,true)).join(''):'')
 if(list.transferHTML!==html){
  list.innerHTML=html
  list.transferHTML=html
 }
}
function progress(task){
 const box=$('#progress')
 box.hidden=!task
 $('#network-summary').hidden=$('[data-act=transferDetails]').hidden=!task?.network
 if(task?.network)drawTransfers(task.network)
 else toggleTransfers(false)
 if(!task)return
 const label=$('#progress-label'),bar=box.querySelector('progress')
 if(label.textContent!==task.stage)label.textContent=task.stage
 $('#progress-count').textContent=task.total?(task.stage==='正在下载启动器更新'?
  Math.floor(task.n*100/task.total)+'%':task.n+' / '+task.total):''
 if(task.total){bar.max=task.total;bar.value=task.n}
 else bar.removeAttribute('value')
}
async function run(op,data){
 if(busy)return
 busy=true;document.body.classList.add('busy');drawHome()
 if(['install','importPack','applyLauncherUpdate','addMods'].includes(op)){
  if(op!=='addMods')await show('home')
  progress({stage:op==='applyLauncherUpdate'?'正在连接 GitHub':'准备安装',network:{active:[],recent:[],received:0,speed:0}})
 }
 try{
  state=await api(op,data)
  if(op==='play')playing=true
  if(op==='addMods')notify('模组及必需依赖已安装')
  if(op==='importPack')notify('已导入 '+selected().title)
  if(op==='install'||op==='login')notify(op==='install'?'安装完成，已选中 '+state.cfg.selected:'登录成功')
 }catch(e){
  if(!['install','importPack','applyLauncherUpdate','addMods'].includes(op)||e.message.startsWith('已取消'))throw e
  const titles={install:'游戏安装失败',importPack:'整合包导入失败',addMods:'模组安装失败',applyLauncherUpdate:'启动器更新失败'}
  modal(titles[op],`<div class="pack-error">${esc(e.message)}</div>
   <div class="actions">${btn('dismiss','关闭','','soft')}${op==='importPack'?btn('importPack','重试','refresh','primary'):''}</div>`)
 }finally{
  busy=false;document.body.classList.remove('busy');progress(null);await show()
 }
}
let checkingLauncherUpdate=false
async function checkLauncherUpdate(manual){
 if(checkingLauncherUpdate)return
 checkingLauncherUpdate=true
 if(manual)notify('正在检查启动器更新…')
 try{
  const update=await api('checkLauncherUpdate')
  if(!update){
   if(manual)notify('已是最新版本')
   return
  }
  if(!manual&&(busy||playing||dialog.open)){
   notify('发现 v'+update.version+'，可在设置中更新')
   return
  }
  const canInstall=state.canUpdate&&!playing
  modal('发现新版本',`<p class="dialogText">v${esc(state.appVersion)} → v${esc(update.version)} · ${(update.size/1e6).toFixed(1)} MB</p>
  <p class="dialogText">${canInstall?'将从 GitHub 下载并校验更新，完成后自动重启启动器。':playing?'请退出 Minecraft 后再检查更新。':'可前往 GitHub 下载新版。'}</p>
  <div class="actions">
  ${btn('openLauncherRelease','发行说明','','soft')}
  ${btn('dismiss','稍后','','soft')}
  ${canInstall?btn('applyLauncherUpdate','下载并更新','down','primary'):''}
  </div>`)
 }catch(e){if(manual)fail(e)}
 finally{checkingLauncherUpdate=false}
}
async function click(act,key){
 if(act==='transferDetails')return toggleTransfers($('#transfer-details').hidden)
 if(['close','min','zoom','cancel'].includes(act)){
  if(act==='cancel')notify('正在取消任务…')
  if(act==='close'&&busy&&!confirm('退出启动器并中断当前任务？'))return
  return api(act)
 }
 if(busy)return
 if(act!=='quickVersions')$('#quick').hidePopover?.()
 if(Object.hasOwn(navs,act))return show(act)
 switch(act){
 case 'quickVersions':return quickVersions()
 case 'dismiss':return dialog.close()
 case 'profile':return profile()
 case 'offline':case 'ms':return profile(act==='ms')
 case 'open':return api('open',key)
 case 'play':return run('play')
 case 'checkLauncherUpdate':return checkLauncherUpdate(true)
 case 'openLauncherRelease':return api('openLauncherRelease')
 case 'applyLauncherUpdate':
  dialog.close()
  return run('applyLauncherUpdate')
 case 'latest':return confirmInstall(latest().id)
 case 'repair':{const v=state.local.find(v=>v.id===key);return confirmInstall(v.base,v)}
 case 'install':return confirmInstall(key)
 case 'select':state=await api('save',{selected:key});return show('home')
 case 'toggle':await api('mods',key);return show()
 case 'choose':state=await api('choose',key);return show()
 case 'refresh':state=await api('scan');await show();return notify('版本库已刷新')
 case 'filter':filter=key;return downloads()
 case 'reload':return getCatalog(true)
 default:return extras(act,key)
 }
}
async function submit(form){
 if(form.id==='packKey'){
  if(busy)return
  const key=form.elements.key.value.trim()
  if(!key)return
  busy=true
  const submit=form.querySelector('.primary')
  submit.disabled=true;submit.textContent='正在验证密钥…'
  try{
   state=await api('sourceSettings',{key,autoMods:state.cfg.autoMods})
  }catch(e){
   form.elements.key.setCustomValidity(e.message)
   form.elements.key.reportValidity()
   form.elements.key.setCustomValidity('')
   return
  }finally{
   busy=false;submit.disabled=false;submit.textContent='保存密钥并导入'
  }
  form.reset()
  if(!dialog.open)return
  dialog.close()
  return run('importPack')
 }
 const data=Object.fromEntries(new FormData(form))
 dialog.close()
 if(form.id==='searchMods')return findMods(data)
 if(form.id==='pageJump'){filters.offset=(Number(data.number)-1)*20;return online()}
 if(form.id==='sourceSettings')return saveSources(data)
 if(form.id==='install')return run('install',{base:data.base,kind:data.kind,loader:data.loader||null})
 if(form.id==='login')return run('login',data.client.trim())
 if(form.id==='settings'){
  data.isolate=!!data.isolate
  data.autoLauncherUpdates=!!data.autoLauncherUpdates
 }
 if(form.id==='offline')data.demo=!!data.demo
 state=await api('save',data)
 await show();notify('已保存')
}
function fail(e){notify(e.message,true)}
document.addEventListener('click',e=>{
 const b=e.target.closest('[data-act]')
 if(b)click(b.dataset.act,b.dataset.key).catch(fail)
})
document.addEventListener('submit',e=>{e.preventDefault();submit(e.target).catch(fail)})
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!$('#transfer-details').hidden){toggleTransfers(false);return}
 if(e.key==='Escape'&&!dialog.open&&!busy&&!$('#quick').offsetHeight&&!e.target.closest('input,select,textarea'))show('home').catch(fail)
})
$('.drag').ondblclick=()=>api('zoom')
$('#pine').innerHTML=tree
$('nav').innerHTML=Object.keys(navs).map(id=>btn(id,navs[id],id)).join('')
$('#win').innerHTML=['min','zoom','close'].map((a,i)=>btn(a,'',a,'','',['最小化','最大化或还原','关闭'][i])).join('')
$('#shortcuts').innerHTML=openBtn('game','打开游戏目录')+openBtn('log','查看启动日志','','log')+btn('theme','','palette','soft','','个性化')
async function poll(){
 try{
  const status=await api('status')
  if(status.task&&busy)progress(status.task)
  if(status.playing!==playing){playing=status.playing;drawHome()}
  if(status.exit)notify('游戏异常退出（'+status.exit+'），请查看启动日志',true)
 }finally{setTimeout(poll,busy?350:1200)}
}
async function init(){
 state=await api('scan')
 await background()
 await show()
 getCatalog()
 poll()
 if(state.cfg.autoLauncherUpdates&&state.canUpdate)checkLauncherUpdate(false)
}
if(window.pywebview?.api)init().catch(fail)
else window.addEventListener('pywebviewready',()=>init().catch(fail),{once:true})
