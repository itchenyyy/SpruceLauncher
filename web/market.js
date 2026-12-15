let viewToken=0,panel='market',rows=[],focusMod=null,detailPage=0,detailIndex=0,historyAll=false,updatesList=[]
let filters={query:'',game:'',loader:'',source:'all',category:'',sort:'relevance',offset:0}
const platforms={mr:'Modrinth',cf:'CurseForge'}
const categories={'':'全部分类',adventure:'冒险',decoration:'装饰',equipment:'装备',food:'食物',library:'前置库',magic:'魔法',technology:'科技',worldgen:'世界生成',storage:'存储',optimization:'性能优化',utility:'实用工具',mobs:'生物'}
const sorts={relevance:'综合排序',downloads:'下载最多',follows:'热门关注',updated:'最近更新',newest:'最新发布'}
const ready=()=>['Fabric','Forge','NeoForge'].includes(selected()?.kind)
const platformName=x=>platforms[x]||x
const fmt=n=>Number(n||0).toLocaleString('zh-CN')
function options(name,labels,attr=''){
 return `<select name="${name}" aria-label="${Object.values(labels)[0]}" ${attr}>${Object.entries(labels).map(([v,label])=>`<option value="${esc(v)}" ${filters[name]===v?'selected':''}>${esc(label)}</option>`).join('')}</select>`
}
function marketHead(){
 return `<div class="toolbar"><div class="inline"><h1>模组中心</h1><div class="tabs">${btn('discover','在线浏览','',panel==='market'?'active':'')}${btn('local','本地模组','',panel==='local'?'active':'')}</div></div>
 <div class="inline">${panel==='local'&&selected()?openBtn('mods','打开模组目录','模组目录'):''}${btn('sources','来源与更新','settings','soft')}</div></div>`
}
function cover(h){
 const label=h.title||'?'
 return `<span class="modIcon" style="--hue:${label.charCodeAt(0)*13%360}">${esc(label[0])}${h.icon_url?`<img referrerpolicy="no-referrer" alt="" src="${esc(h.icon_url)}">`:''}</span>`
}
function loadIcons(){
 document.querySelectorAll('.modIcon img').forEach(img=>{
  img.onload=()=>img.classList.add('loaded')
  img.onerror=()=>img.remove()
  if(img.complete&&img.naturalWidth)img.onload()
 })
}
function filtersUI(){
 const v=selected(), fit=ready()&&filters.game===v.base&&filters.loader===v.kind.toLowerCase()
 const games=Array.from(new Set([v?.base,filters.game,...catalog.filter(c=>c.type==='release').map(c=>c.id)].filter(Boolean)))
 return `<form id="searchMods"><div class="line">
 <div class="queryBox">${icon('search')}<input name="query" type="search" maxlength="100" placeholder="搜索中文名或英文名，如 机械动力、Sodium" value="${esc(filters.query)}" aria-label="模组名称"></div>
 <button class="primary">搜索</button>${ready()?btn('fit',fit?'取消匹配':'匹配当前实例',fit?'check':'',fit?'tag':'soft','',v.kind+' '+v.base):''}${btn('resetFilters','重置','refresh','soft')}</div>
 <div class="selectors">${options('source',{all:state.hasCF?'全部来源':'默认 · Modrinth',mr:'Modrinth',cf:state.hasCF?'CurseForge':'CurseForge · 配置'})}
 ${options('game',{'':'全部版本',...Object.fromEntries(games.map(g=>[g,g]))})}
 ${options('loader',{'':'全部加载器',fabric:'Fabric',forge:'Forge',neoforge:'NeoForge',quilt:'Quilt'})}
 ${options('category',categories)}${options('sort',sorts)}</div></form>`
}
async function findMods(data){
 if(data.source==='cf'&&!state.hasCF){$('#searchMods select').value=filters.source;return sources()}
 filters={...data,offset:0}
 return online()
}
function renderMarket(data){
 rows=data.hits
 const counts=Object.entries(data.totals).map(([k,n])=>platformName(k)+' '+fmt(n)).join('  ·  ')
 const max=Math.max(1,...Object.entries(data.totals).map(([k,n])=>Math.ceil((k==='cf'?Math.min(10000,n):n)/data.size)))
 const pager=`<form id="pageJump" class="inline">${btn('prev','上一页','','soft')}<input name="number" type="number" min="1" max="${max}" value="${filters.offset/data.size+1}" required aria-label="页码"><span>/ ${max}</span><button class="soft">跳转</button>${btn('next','下一页','','soft')}</form>`
 $('#pager').innerHTML=`<small>${esc(counts)}${data.translated?' · 译名匹配 '+esc(data.translated):''}</small>${pager}`
 $('#pager [data-act=prev]').disabled=!filters.offset
 $('#pager [data-act=next]').disabled=!data.more
 $('#market').innerHTML=(data.warnings.length?`<p class="warning">${esc(data.warnings.join(' · '))}</p>`:'')+
 (rows.length?`<div class="modGrid">${rows.map((h,i)=>`<button class="card" data-act="details" data-key="${i}">
 ${cover(h)}<span class="stack"><strong title="${esc(h.title)}">${esc(h.chinese?h.chinese+' · '+h.title:h.title)}</strong>
 <small>${esc(h.author)} · ${fmt(h.downloads)} 次下载</small>
 <span class="desc">${esc(h.description)}</span>
 <span class="sources">${h.projects.map(p=>`<span class="badge ${p.source}">${platformName(p.source)}</span>`).join('')}</span></span>${icon('arrow',15)}</button>`).join('')}</div>`:empty('search','没有找到匹配的模组，试试其他名称或清除筛选。',btn('resetFilters','清除筛选','','soft')))
 loadIcons()
}
let previous=null,scrollPosition=0
async function online(restore=false){
 panel='market'
 const token=++viewToken
 page.innerHTML=marketHead()+filtersUI()+'<div id="market" class="list">'+empty('search','正在获取模组…')+'</div><div id="pager" class="line"></div>'
 $('#searchMods').onchange=e=>{if(e.target.tagName==='SELECT')findMods(Object.fromEntries(new FormData(e.currentTarget))).catch(fail)}
 try{
  const data=restore&&previous?previous:await api('search',filters)
  if(token!==viewToken)return
  previous=data;renderMarket(data)
  if(restore)$('#market').scrollTop=scrollPosition
 }catch(e){
  if(token===viewToken)$('#market').innerHTML=empty('search',e.message,btn('online','重试','refresh','soft'))
 }
}
async function details(){
 const token=++viewToken,project=focusMod.projects[detailIndex],v=selected()
 const all=historyAll||!ready()
 const game=all?'':v.base,loader=all?'':v.kind.toLowerCase()
 page.innerHTML=toolbar('模组详情',btn('backMarket','返回搜索结果','','soft'))+`<div class="line projectHead">${cover(focusMod)}${stack(focusMod.title,focusMod.author+' · '+fmt(focusMod.downloads)+' 次下载')}<div class="tabs">${focusMod.projects.map((p,i)=>btn('sourceDetail',platformName(p.source),'',i===detailIndex?'active':'',i)).join('')}</div></div><div id="project" class="list">${empty('library','正在读取详情和版本…')}</div>`
 loadIcons()
 try{
  const d=await api('detail',{id:project.id,source:project.source,game,loader,page:detailPage})
  if(token!==viewToken)return
 const images=d.gallery.map((url,i)=>`<button data-act="picture" data-key="${i}"><img src="${esc(url)}" loading="lazy" referrerpolicy="no-referrer" alt="截图 ${i+1}"></button>`).join('')
  const notice=!d.permitted?'此项目不提供客户端安装或第三方下载。':!ready()?'请先在版本库选择 Fabric、Forge 或 NeoForge 实例后安装。':all?'全部版本仅供浏览，切换到当前实例可安装匹配版本。':'将安装到 '+(v.title||v.id)
  $('#project').innerHTML=`<p>${esc(d.summary)}</p><small>${esc(d.tags.join(' · '))}</small>${images?'<div class="gallery">'+images+'</div>':''}
  <div class="line versionsHead"><strong>${all?'全部版本':esc(v.kind+' · '+v.base)}（${fmt(d.total)}）</strong>
  ${ready()?btn('toggleHistory',all?'仅看当前实例':'全部历史版本','','soft'):btn('library','选择实例','library','soft')}</div>
  <p class="notice">${esc(notice)}</p>
  ${d.versions.map(f=>`<div class="row">${stack(f.name,f.date+' · '+f.tags)}<span class="tag">${esc(f.channel)}</span>
   ${!all&&f.enabled?btn('chooseFile','安装','down','soft',f.id):''}</div>`).join('')||empty('library','没有匹配的版本')}
  <div class="actions">${detailPage?btn('versionsPrev','上一页','','soft'):''}${d.total>50*(detailPage+1)?btn('versionsNext','下一页','','soft'):''}</div>`
 }catch(e){if(token===viewToken)$('#project').innerHTML=empty('library',e.message,btn('retryDetail','重试','refresh','soft'))}
}
function sources(){
 modal('来源与更新',`<form id="sourceSettings">
 <div><p class="dialogText">Modrinth 已启用。添加 CurseForge 密钥后，可同时搜索两个平台。密钥由 Windows 加密保存在本机。</p>
 <label class="field">CurseForge API 密钥<input type="password" autocomplete="off" name="key" maxlength="256" placeholder="${state.hasCF?'已配置 · 留空保持不变':'选填'}"></label></div>
 ${state.hasCF?'<label><input type="checkbox" name="clear">移除本机保存的密钥</label>':''}
 <div><label><input type="checkbox" name="autoMods" ${state.cfg.autoMods?'checked':''}>进入本地模组时自动检查更新</label>
 <p class="dialogText">检查时会向 Modrinth 发送启用中模组的 SHA-1，或向 CurseForge 查询已记录的项目编号。更新前会请你确认。</p></div>
 <div class="actions">${btn('dismiss','取消','','soft')}<button class="primary">保存设置</button></div></form>`)
}
async function saveSources(data){
 busy=true
 try{
  state=await api('sourceSettings',{...data,autoMods:!!data.autoMods})
  if(!state.hasCF)filters.source='all'
  if(tab==='mods')await mods()
  notify('来源与更新设置已保存')
 }finally{busy=false}
}
async function mods(){
 if(panel==='market')return online()
 const token=++viewToken,v=selected()
 page.innerHTML=marketHead()
 if(!v){page.innerHTML+=empty('mods','请先选择一个已安装的游戏版本',btn('library','打开版本库','library','primary'));return}
 page.innerHTML+=`<div class="line">${stack(v.title||v.id,v.kind+' · '+v.base)}<div class="inline">${btn('local','刷新','refresh','soft')}${ready()?btn('checkUpdates','检查更新','down','primary'):btn('down','安装加载器','down','primary')}</div></div><div id="localList" class="list"></div>`
 const names=await api('mods')
 if(token!==viewToken)return
 $('#localList').innerHTML='<div id="updateResults"></div>'+ (names.map(n=>{
  const off=n.toLowerCase().endsWith('.disabled')
  return `<div class="row">${icon('mods',24)}${stack(off?n.slice(0,-9):n,off?'已禁用':'已启用')}${btn('toggle',off?'启用':'禁用','','soft',n)}</div>`
 }).join('')||empty('mods','将可信的模组文件放入目录，或前往在线浏览。',btn('discover','在线浏览','search','soft')))
 if(state.cfg.autoMods&&ready()&&names.length)await checkUpdates()
}
async function checkUpdates(){
 const box=$('#updateResults')
 if(!box||box.dataset.running)return
 box.dataset.running='1';box.innerHTML='<p class="notice">正在检查更新…</p>'
 try{
  const data=await api('updates')
  if(!box.isConnected)return
  updatesList=data.items
  box.innerHTML=`<p class="notice">已识别 ${data.recognized} / ${data.scanned} 个启用模组 · ${data.items.length} 项更新 ${esc(data.warnings.join(' · '))}</p>`+data.items.map((u,i)=>`<div class="row current">${stack(u.name,u.old+' · '+platformName(u.source)+' · '+u.channel)}${btn('updateFile','更新','down','primary',i)}</div>`).join('')
 }finally{delete box.dataset.running}
}

async function marketClick(act,key){
 switch(act){
 case 'local':panel='local';return mods()
 case 'discover':return online()
 case 'sources':return sources()
 case 'prev':case 'next':filters.offset=Math.max(0,filters.offset+(act==='next'?20:-20));return online()
 case 'resetFilters':filters={query:'',game:'',loader:'',source:'all',category:'',sort:'relevance',offset:0};return online()
 case 'fit':{
  const data=Object.fromEntries(new FormData($('#searchMods')))
  const v=selected(),match=data.game===v.base&&data.loader===v.kind.toLowerCase()
  return findMods({...data,game:match?'':v.base, loader:match?'':v.kind.toLowerCase()})
 }
 case 'details':
  scrollPosition=$('#market').scrollTop;focusMod=rows[Number(key)]
  detailPage=0;detailIndex=0;historyAll=false;return details()
 case 'sourceDetail':detailIndex=Number(key);detailPage=0;return details()
 case 'backMarket':return online(true)
 case 'retryDetail':return details()
 case 'toggleHistory':historyAll=!historyAll;detailPage=0;return details()
 case 'versionsPrev':detailPage--;return details()
 case 'versionsNext':detailPage++;return details()
 case 'chooseFile':return previewContent('modPreview',{...focusMod.projects[detailIndex],version:key})
 case 'picture':{
  const src=document.querySelectorAll('.gallery img')[Number(key)].src
  modal('项目截图',`<img referrerpolicy="no-referrer" class="zoomImage" alt="项目截图" src="${esc(src)}">`);return
 }
 case 'checkUpdates':return checkUpdates()
 case 'updateFile':{
  const u=updatesList[Number(key)]
  return previewContent('modPreview',{update:u.sha,old:u.old})
 }
 }
}
