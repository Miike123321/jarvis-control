(()=>{
const get=id=>document.getElementById('cdp-'+id)
let running=false
async function update(op){
 if(running)return
 if(op==='stop'&&!confirm('Закрыть отдельное окно JARVIS Chrome со всеми его вкладками? Сохраните незавершённую работу.'))return
 running=true
 const buttons=['start','test','stop']
 if(op){
   buttons.forEach(x=>get(x).disabled=true)
   get('note').textContent={start:'Запускаю Chrome…',test:'Проверяю ввод, клик и Enter…',stop:'Закрываю профиль…'}[op]
 }
 try{
 const r=await fetch('/api/chrome',op?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op})}:{})
 const d=await r.json()
 if(!d.ok)throw Error(d.error==='disabled'?'Отключён профиль IT':d.error==='busy'?'Контроллер занят':'Нет подтверждения от Chrome')
 get('status').textContent=d.online?'Подключён · '+d.version+' · вкладок '+d.pages:'Остановлен'
 get('status').classList.toggle('cdp-up',!!d.online)
 get('start').disabled=!!d.online
 get('test').disabled=false
 get('stop').disabled=!d.online
 get('result').textContent=d.checked?'Ввод, клик и Enter проверены · '+new Date(d.checked*1000).toLocaleString('ru-RU'):'В этой сессии проверок ещё нет'
 if(op)get('note').textContent=''
 }catch(e){
 get('note').textContent=e.message
 get('status').textContent='Связь не подтверждена'
 buttons.forEach(x=>get(x).disabled=false)
 }finally{running=false}
}
for(const op of ['start','test','stop'])get(op).onclick=()=>update(op)
update()
setInterval(()=>{if(!document.hidden)update()},5000)
})()
