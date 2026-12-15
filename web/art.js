const paths={
 home:'M3 10 12 3l9 7v10H15v-7H9v7H3Z',
 library:'m12 2 10 5-10 5L2 7z M2 12l10 5 10-5M2 17l10 5 10-5',
 down:'M12 3v12m-5-5 5 5 5-5M3 15v5h18v-5',
 mods:'M4 4h5a3 3 0 1 1 6 0h5v6a3 3 0 1 0 0 5v5h-6a3 3 0 1 0-5 0H4v-6a3 3 0 1 0 0-5Z',
 settings:'m10 2-.6 2.4-2 .9-2.2-1.1-2.3 3.9 2 1.7v4.4l-2 1.7 2.3 3.9 2.2-1.1 2 .9L10 22h4l.6-2.4 2-.9 2.2 1.1 2.3-3.9-2-1.7V9.8l2-1.7-2.3-3.9-2.2 1.1-2-.9L14 2Z M15.3 12a3.3 3.3 0 1 1-6.6 0 3.3 3.3 0 1 1 6.6 0',
 min:'M4 12h16', zoom:'M5 5h14v14H5Z',close:'M5 5l14 14M19 5 5 19',
 arrow:'m6 9 6 6 6-6', folder:'M3 19V5h7l2 3h9v11Z',
 log:'M3 4h18v16H3Z m4 5 3 3-3 3m6 0h4',
 play:'M6 4q0-2 2-1l13 8q2 1 0 2L8 21q-2 1-2-1Z',
 refresh:'M20 10a8 8 0 1 0-2 8 M20 4v6h-6',
 check:'m4 12 5 5L20 6', plus:'M12 5v14M5 12h14',
 cpu:'M5 5h14v14H5Z M9 9h6v6H9Z M9 2v3m6-3v3m7 4h-3m3 6h-3M9 19v3m6-3v3M2 9h3m-3 6h3',
 search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
 fix:'M21 6a6 6 0 0 1-8 7l-8 8-3-3 8-8a6 6 0 0 1 7-8l-4 4 4 4Z',
};
function icon(name,size=18){
 return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="${name==='play'?'currentColor':'none'}" aria-hidden="true"><path d="${paths[name]}"/></svg>`
}
const tree=`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" shape-rendering="crispEdges">
<path fill="#ae7045" d="M13 22h6v9h-6z"/><path fill="#ffc67e" d="M13 22h3v8h-3z"/>
<path fill="#36bc84" d="M14 1h4v4h3v4h3v3h-3v2h4v4h3v2h-4v2h4v3h3v3H1v-3h3v-3h4v-2H4v-2h3v-4h4v-2H8V9h3V5h3Z"/>
<path fill="#88fab1" d="M14 1h2v9h-5v2H8V9h3V5h3ZM11 12h5v5h-5v2H4v-1h3v-4h4zM8 20h8v5h-6v2H1v-2h3v-3h4z"/>
<path fill="#147666" d="M16 10h8v2h-8zm0 7h5v1h7v2H16zm0 8h8v1h7v2H16z"/></svg>`
const cube=`<svg width="42" height="44" viewBox="0 0 40 42"><path fill="#8e5835" d="M1 10 20 1l19 9v22l-19 9L1 32Z"/>
<path fill="#bc8250" d="m1 10 19 9v22L1 32Z"/><path fill="#9c623e" d="m4 24 4 2v4l-4-2zm9 6 4 2v4l-4-2z"/>
<path fill="#724024" d="m26 32 4-2v4l-4 2zm6-7 4-2v4l-4 2z"/>
<path fill="#64b240" d="m1 10 19 9v9l-4-2v-3l-4-2v4l-6-3v-4l-5-2Z"/>
<path fill="#398333" d="m20 19 19-9v7l-4 2v3l-5 2v-3l-5 2v3l-5 2Z"/>
<path fill="#a4e766" d="m1 10 19-9 19 9-19 9Z"/><path fill="#7aca50" d="m6 9 5-2 5 2-5 2zm13 5 6-3 4 2-6 3zm2-8 4-2 4 2-4 2z"/></svg>`
const fox=`<svg width="42" height="42" viewBox="0 0 12 12" shape-rendering="crispEdges">
<path fill="#452e25" d="M0 0h3v3h6V0h3v10H0Z"/><path fill="#ee8236" d="M0 2h2v1h8V2h2v9H0Z"/>
<path fill="#ffab4d" d="M0 3h6v7H0Z"/><path fill="#fff2d8" d="M0 7h2v1h2v1h4V8h2V7h2v4h-2v1H2v-1H0Z"/>
<path fill="#2c2324" d="M2 6h2v2H2zm6 0h2v2H8zM5 8h2v2H5Z"/></svg>`
function wordmark(){
 const letters={M:[17,27,31,21,17,17,17],I:[7,2,2,2,2,2,7],N:[17,25,29,31,23,19,17],E:[31,16,16,30,16,16,31],C:[15,24,16,16,16,24,15],R:[30,17,17,30,20,18,17],A:[14,27,17,31,17,17,17],F:[31,16,16,30,16,16,16],T:[31,4,4,4,4,4,4]}
 let d='',x=0
 for (const c of 'MINECRAFT'){
   const w=c==='I'?3:5
   letters[c].forEach((row,y)=>{for(let i=0;i<w;i++) if(row & (1<<(w-1-i))) d+='M'+(x+i)+' '+y+'h1v1h-1z'})
   x+=w+1
 }
 return `<svg viewBox="-1 -1 53 10"><path d="${d}" stroke="#10221f" stroke-width="1.2" transform="translate(0 .55)"/><path d="${d}" fill="#97aba5" transform="translate(0 .55)"/><path d="${d}" fill="ivory"/></svg><div>JAVA EDITION</div>`
}
