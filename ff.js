(()=>{
const $=id=>document.getElementById(id)
const target=$('dev-target'),os=$('dev-os'),run=$('ff-run'),stop=$('ff-stop'),msg=$('ff-msg')
const item=(tag,value,cls='')=>{const e=document.createElement(tag);e.textContent=value;e.className=cls;return e}
let nodes=[],local={},chosen=null,pin=null,sending=false
const busy=n=>n.tasks.some(t=>['active','queued'].includes(t[1]))

function deviceSubtitle(n){
  if(n.id==='air') return 'Tailscale MCP · '+(n.port?'Freefall :'+n.port:'Локально')
  if(n.id==='pro') return 'Tailscale MCP'+(n.configured?' · SSH':'')
  if(n.id==='hetzner') return 'Linux VPS · без GUI'
  return n.configured?'SSH · удалённый узел':'Резервный узел'
}

function render(){
  const eligible=n=>n.ready&&($('ff-mode').value!=='drive'||n.id==='air')&&n.rights.screen!==false&&($('ff-mode').value==='dry-run'||n.rights.access!==false)
  const matches=n=>eligible(n)&&(os.value==='any'||n.os===os.value)
  const auto=target.value==='auto'
  const pinned=nodes.find(n=>n.id===pin)
  if(pinned&&!busy(pinned)&&Date.now()>pinUntil)pin=null
  chosen=auto?(pin?pinned:nodes.find(n=>matches(n)&&!busy(n))):nodes.find(n=>n.id===target.value)

  const readyCount=nodes.filter(n=>n.ready).length
  const onlineCount=nodes.filter(n=>n.ready||n.connected||n.id==='air'||n.id==='pro').length
  $('dev-count').textContent=readyCount+' из '+nodes.length+' · Freefall готов'

  const kpiDev=$('kpi-devices'),kpiNote=$('kpi-devices-note')
  if(kpiDev&&kpiNote){
    kpiDev.textContent=nodes.length?(onlineCount+' / '+nodes.length):'—'
    kpiNote.textContent=nodes.length?('Air + Pro Remote MCP · Freefall: '+readyCount):'Нет связи с Control'
  }

  $('dev-grid').replaceChildren(...nodes.map(n=>{
    const c=item('article','',chosen===n?'picked':'')
    const isMcpNode=n.id==='air'||n.id==='pro'
    const state=n.ready&&n.rights.screen===false?'Нужна запись экрана'
      :n.ready&&n.rights.access===false?'Только тест'
      :n.ready?(busy(n)?'В работе':'Freefall на связи')
      :isMcpNode?'MCP онлайн'
      :!n.configured?'Не подключён'
      :!n.connected?'Нет ответа'
      :n.arch==='x86_64'&&n.os==='macOS'?'Intel · только MCP'
      :'Онлайн (без Freefall)'
    c.append(
      item('strong',n.name),
      item('small',[n.os,n.arch].filter(Boolean).join(' · ')),
      item('b',state,(n.ready||isMcpNode)?'ready':''),
      item('small',deviceSubtitle(n))
    )
    if(n.id==='air'&&n.ready){
      c.append(item('small',(n.rights.chatgpt?'ChatGPT · ':'')+'Экран '+(n.rights.screen?'✓':'—')+' · Ввод '+(n.rights.access?'✓':'—')))
    }
    c.onclick=()=>{target.value=n.id;pin=null;render()}
    return c
  }))

  const localAir=nodes.find(n=>n.id==='air')
  const ok=chosen&&matches(chosen)&&!busy(chosen)
  $('dev-route').textContent=!nodes.length?'Нет связи с Control'
    :ok?'Маршрут Freefall → '+chosen.name+' · '+chosen.os
    :chosen&&busy(chosen)?chosen.name+' · занят'
    :(auto||chosen?.id==='air')&&localAir?.ready&&os.value!=='Windows'&&os.value!=='Linux'&&!localAir.rights.screen?'MacBook Air · разрешите запись экрана для Freefall.'
    :(auto||chosen?.id==='air')&&localAir?.ready&&!localAir.rights.access&&$('ff-mode').value==='background'?'MacBook Air · требуется Универсальный доступ.'
    :'Freefall ожидает свободную совместимую сессию.'

  $('dev-name').textContent=chosen?.name||'Авто'
  $('ff-status').textContent=chosen?.ready?'Порт '+chosen.port:auto&&localAir?.ready?'Air · порт '+localAir.port:local.step?'Настройка Air · '+local.step:'Нет сессии'
  run.disabled=!ok||sending
  stop.disabled=!(chosen?.ready||(auto&&nodes.filter(n=>n.ready).length===1))
  $('ff-open').disabled=!local.installed
  const rows=chosen?.tasks||[]
  $('ff-tasks').replaceChildren(...rows.slice().reverse().map(([id,state])=>item('div','№ '+id+' · '+({active:'В работе',queued:'В очереди',completed:'Завершено',done:'Завершено',needs_input:'Нужен ответ в Freefall',stopped:'Остановлено'}[state]||state))))
}

let pinUntil=0,loading=false
async function refresh(){
  if(loading)return
  loading=true
  try{const d=await(await fetch('/api/devices',{signal:AbortSignal.timeout(4500)})).json();nodes=d.nodes;local=d.local}
  catch{nodes=[];local={}}
  finally{loading=false;render()}
}

$('ff-mode').onchange=target.onchange=os.onchange=()=>{pin=null;render()}
for(const op of ['run','open','stop'])$('ff-'+op).onclick=async()=>{
  const n=chosen||(op==='stop'?nodes.find(n=>n.ready):null),text=$('ff-text').value.trim(),mode=$('ff-mode').value
  if(op==='run'&&!text){msg.textContent='Введите задачу';return}
  if(op==='run'&&!confirm(n.name+' · '+(mode==='drive'?'Разрешить реальное управление мышью и клавиатурой для этой задачи? Двойное Esc останавливает ввод.':mode==='background'?'Разрешить фоновый ввод?':'Тест без ввода и кликов?')))return
  if(op==='run')sending=true
  render()
  try{
    const body=op==='open'?{op}:{op,device:n.id,port:n.port,...(op==='run'?{text,mode,os:os.value,confirmDrive:mode==='drive'}:{})}
    const r=await (await fetch('/api/freefall',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})).json()
    if(!r.ok&&r.error==='mode'){msg.textContent='Режим не поддерживается текущей сессией. Переподключите Freefall в нужном режиме.';return}
    if(!r.ok)throw Error()
    msg.textContent=r.id?n.name+' · принято № '+r.id:op==='stop'?'Остановка подтверждена':'Открываю Freefall на Air'
    if(r.id){$('ff-text').value='';pin=n.id;pinUntil=Date.now()+6000}
  }catch{msg.textContent='Нет подтверждения. Проверьте сессию Freefall перед повтором.'}
  finally{sending=false;refresh()}
}
refresh();setInterval(refresh,3000)
})()
