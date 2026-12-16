const packButton=()=>btn('packPreview','导入整合包','library','soft')
const humanKind=k=>({original:'原版',fabric:'Fabric',forge:'Forge',neoforge:'NeoForge'}[k]||k)
function modInstallPreview(result,key){
 const statusLabels={download:'将下载',installed:'已安装',disabled:'已禁用',conflict:'同名文件冲突'}
 const row=mod=>`<li class="dependency-row" title="${esc(mod.file)}">
   <div class="dependency-name"><strong>${esc(mod.title)}</strong>
   ${mod.version&&mod.version!==mod.title?`<span class="dependency-version">${esc(mod.version)}</span>`:''}</div>
   <span class="tag dependency-status ${mod.status==='disabled'||mod.status==='conflict'?'blocked':''}">${statusLabels[mod.status]}</span>
 </li>`
 const files=[result.main,...result.dependencies]
 const downloads=files.filter(file=>file.status==='download').length
 const blocked=files.some(file=>file.status==='disabled'||file.status==='conflict')
 const instance=selected()
 modal('确认安装模组',`
  <p class="dialogText">安装到 ${esc(instance.title||instance.id)}。${key?.update?'更新前会备份 '+esc(key.old)+'。':''}</p>
  <div class="list files dependency-list">
   <h3>主模组</h3>
   <ul>${row(result.main)}</ul>
   <h3>必需前置模组 <span>${result.dependencies.length} 个</span></h3>
   ${result.dependencies.length?`<ul>${result.dependencies.map(row).join('')}</ul>`:'<p>此版本未声明必需前置模组。</p>'}
  </div>
  ${blocked?'<p class="dialogText">请在本地模组中启用所需模组，或处理同名文件冲突后再安装。</p>':''}
  <div class="actions">${btn('dismiss',!downloads&&!blocked?'关闭':'取消','','soft')}
  ${!blocked&&downloads?btn('addMods','下载并安装 '+downloads+' 个模组','down','primary'):''}</div>`)
}

function packPreview(result){
 const detail=result.curseFiles?`CurseForge · 将按清单检查并下载 ${result.curseFiles} 个必需文件，自动安装对应游戏和加载器。`:result.local?'使用当前选中的游戏版本和加载器。':'将按清单下载所需游戏、加载器和模组。'
 const needKey=result.curseFiles&&!state.hasCF
 modal('导入整合包',`<div class="row packInfo">${cube}${stack(result.name,'Minecraft '+result.base+' · '+humanKind(result.kind)+' '+(result.loader||''))}</div>
  <p class="dialogText">${detail}将创建独立实例，共 ${result.count} 个文件。模组与脚本可运行代码，请仅导入可信的整合包。</p>
  ${needKey?`<form id="packKey"><label class="field">CurseForge API 密钥<input type="password" autocomplete="off" name="key" required minlength="8" maxlength="256"></label>
   <small>清单只提供文件编号，查询下载地址需要密钥。验证后由 Windows 加密保存在本机。</small>
   <div class="actions">${btn('dismiss','取消','','soft')}<button class="primary">保存密钥并导入</button></div></form>`:
   `<div class="actions">${btn('dismiss','取消','','soft')}${btn('importPack',result.local?'确认导入':'下载并导入','library','primary')}</div>`}`)
}
function beginPackDrop(){
 if(tab!=='library'||dialog.open||busy||playing)return false
 busy=true
 document.body.classList.add('busy')
 $('.pack-drop span').textContent='正在识别整合包…'
 return true
}
function finishPackDrop(result){
 busy=false
 document.body.classList.remove('busy')
 if(tab!=='library')return
 $('.pack-drop span').textContent='拖入整合包或点击选择'
 if(result.error)notify(result.error,true)
 else packPreview(result.value)
}
// WebView2 delivers the native path through pywebview's drop listener on main.
document.addEventListener('dragover',e=>{
 if(!e.dataTransfer.types.includes('Files'))return
 e.preventDefault()
 const active=tab==='library'&&!!e.target.closest('main')&&!dialog.open&&!busy&&!playing
 page.classList.toggle('dragging-pack',active)
 e.dataTransfer.dropEffect=active?'copy':'none'
})
document.addEventListener('dragleave',e=>{
 if(!e.relatedTarget)page.classList.remove('dragging-pack')
})
document.addEventListener('drop',e=>{
 page.classList.remove('dragging-pack')
 e.preventDefault()
 const files=e.dataTransfer.files
 if(tab==='library'&&e.target.closest('main')&&!dialog.open&&!busy&&!playing){
  if(files.length===1&&/\.(mrpack|zip)$/i.test(files[0].name))return
  notify('请一次拖入一个 .mrpack 或 .zip 整合包文件',true)
 }
 e.stopPropagation()
},true)

async function previewContent(op,key){
 busy=true;document.body.classList.add('busy')
 try{
  if(op==='modPreview')progress({stage:'检查版本与必需依赖'})
  const result=await api(op,key)
  if(!result)return
  if(op==='modPreview'){
   modInstallPreview(result,key)
  }else{
   packPreview(result)
  }
 }finally{progress(null);busy=false;document.body.classList.remove('busy')}
}
function applyTheme(color=state.cfg.color,shade=state.cfg.shade){
 const style=document.documentElement.style
 style.setProperty('--mint',color)
 style.setProperty('--shade',shade/100)
 const luminance=color.match(/[\da-f]{2}/gi).map((part,index)=>{
  const channel=parseInt(part,16)/255
  return (channel<=.04045?channel/12.92:((channel+.055)/1.055)**2.4)*[.2126,.7152,.0722][index]
 }).reduce((sum,channel)=>sum+channel,0)
 style.setProperty('--ink',luminance>.179?'#000':'#fff')
}
async function background(){
 const src=await api('wallpaper')
 if(src)document.documentElement.style.setProperty('--wallpaper','url("'+src+'")')
 else document.documentElement.style.removeProperty('--wallpaper')
}
function themes(){
 const c=state.cfg
 page.innerHTML=toolbar('个性化',btn('settings','返回设置','settings','soft'))+
 `<form id="theme" class="settings list">
 <div class="themePreview"><span>Minecraft</span><div class="primary">${icon('play')} 启动游戏</div></div>
 <div class="line"><div class="inline">主题色 ${['#74efaf','#92cdff','#cfb6ff','#ffb9ac','#ffd979'].map(color=>`<button type="button" data-act="color" data-key="${color}" style="background:${color}" class="swatch" title="${color}"></button>`).join('')}<input name="color" type="color" value="${esc(c.color)}" aria-label="自定义主题色"></div>
 <label>背景遮罩<input name="shade" type="range" min="0" max="75" value="${Number(c.shade)}"><output>${Number(c.shade)}%</output></label></div>
 <div class="line"><small>支持 JPG、PNG 和 WebP，最大 12 MB</small><div class="inline">${btn('pickImage','更换壁纸','folder','soft')}${btn('resetTheme','恢复默认','','soft')}<button class="primary">保存主题</button></div></div></form>`
 const f=$('#theme')
 f.oninput=()=>{applyTheme(f.color.value,f.shade.value);$('output').textContent=f.shade.value+'%'}
}
async function extras(act,key){
 switch(act){
 case 'online':return online()
 
 
 case 'packPreview':case 'modPreview':return previewContent(act,key)
 case 'addMods':panel='local';dialog.close();return run(act)
 case 'importPack':dialog.close();return run(act)
 case 'theme':if(tab!=='settings')await show('settings');return themes()
 case 'color':$('#theme').color.value=key;return $('#theme').oninput()
 case 'pickImage':
  state=await api('pickImage')
  await background();return
 case 'resetTheme':
  state=await api('save',{color:'#74efaf',shade:0,reset:true})
  applyTheme();await background();return themes()
 default:return marketClick(act,key)
 }
}
