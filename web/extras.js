const packButton=()=>btn('packPreview','导入整合包','library','soft')
const humanKind=k=>({original:'原版',fabric:'Fabric',forge:'Forge',neoforge:'NeoForge'}[k]||k)
async function previewContent(op,key){
 busy=true;document.body.classList.add('busy')
 try{
  if(op==='modPreview')progress({stage:'检查版本与必需依赖'})
  const result=await api(op,key)
  if(!result)return
  if(op==='modPreview'){
   modal('确认安装模组',`<p class="dialogText">将安装到 ${esc(selected().title||selected().id)} 的模组目录。${key.update?'确认后会备份并替换 '+esc(key.old)+'。':'请确认来源可信，检查是否已安装其他版本。'}</p>
   <div class="list files">${result.map((file,i)=>`<div><span class="tag">${i?'依赖':'模组'}</span> ${esc(file)}</div>`).join('')}</div>
   <div class="actions">${btn('dismiss','取消','','soft')}${btn('addMods','安装 '+result.length+' 个文件','down','primary')}</div>`)
  }else{
   modal('导入整合包',`<div class="row packInfo">${cube}${stack(result.name,'Minecraft '+result.base+' · '+humanKind(result.kind)+' '+(result.loader||''))}</div>
    <p class="dialogText">将创建独立实例，共 ${result.count} 个文件。按需下载游戏、加载器和依赖。模组与脚本可运行代码，请仅导入可信的整合包。</p>
    <div class="actions">${btn('dismiss','取消','','soft')}${btn('importPack','确认导入','library','primary')}</div>`)
  }
 }finally{progress(null);busy=false;document.body.classList.remove('busy')}
}
function applyTheme(color=state.cfg.color,shade=state.cfg.shade){
 const style=document.documentElement.style
 style.setProperty('--mint',color)
 style.setProperty('--shade',shade/100)
 const [r,g,b]=color.match(/\w\w/g).map(x=>parseInt(x,16))
 style.setProperty('--ink',r*.299+g*.587+b*.114<143?'white':'#10221f')
}
async function background(){
 const src=await api('wallpaper')
 document.body.style.backgroundImage=src?'url("'+src+'")':''
}
function themes(){
 const c=state.cfg
 page.innerHTML=toolbar('个性化',btn('settings','返回设置','settings','soft'))+
 `<form id="theme" class="settings list">
 <div class="themePreview"><span>Spruce</span><div class="primary">${icon('play')} 启动游戏</div></div>
 <div class="line"><div class="inline">主题色 ${['#74efaf','#92cdff','#cfb6ff','#ffb9ac','#ffd979'].map(color=>`<button type="button" data-act="color" data-key="${color}" style="background:${color}" class="swatch" title="${color}"></button>`).join('')}<input name="color" type="color" value="${esc(c.color)}" aria-label="自定义主题色"></div>
 <label>背景遮罩<input name="shade" type="range" min="0" max="75" value="${Number(c.shade)}"><output>${Number(c.shade)}%</output></label></div>
 <div class="line"><small>支持 JPG、PNG 和 WebP，最大 12 MB</small><div class="inline">${btn('pickImage','更换壁纸','folder','soft')}${btn('resetTheme','恢复默认','','soft')}<button class="primary">保存主题</button></div></div></form>`
 const f=$('#theme')
 themePreview()
 f.oninput=()=>{applyTheme(f.color.value,f.shade.value);$('output').textContent=f.shade.value+'%'}
}
function themePreview(){
 const preview=$('.themePreview')
 if(preview)preview.style.backgroundImage=getComputedStyle(document.body).backgroundImage
}
async function extras(act,key){
 switch(act){
 case 'online':return online()
 
 
 case 'packPreview':case 'modPreview':return previewContent(act,key)
 case 'addMods':panel='local';dialog.close();return run(act)
 case 'importPack':dialog.close();return run(act)
 case 'theme':return themes()
 case 'color':$('#theme').color.value=key;return $('#theme').oninput()
 case 'pickImage':
  state=await api('pickImage')
  await background();themePreview();return
 case 'resetTheme':
  state=await api('save',{color:'#74efaf',shade:0,reset:true})
  applyTheme();await background();return themes()
 default:return marketClick(act,key)
 }
}
