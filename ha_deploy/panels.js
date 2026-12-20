import {service} from './drive.js'
import {backup} from './core.js'
const el=id=>document.getElementById(id)
const titles=['Главная','Обновления','Файлы','Google Drive','Резервные копии','Диагностика','Журнал','Настройки']
const names={
  scan:'Поиск обновлений',select:'Загрузка версии',health:'Проверка Drive',testwrite:'Запись отчёта',
  diag:'Диагностика 0.2.0',reference:'Эталон',probe:'Манифест',review:'Проверка ZIP',publish:'Отправка пакета',
  retrieve:'Скачивание ZIP',detail:'Различия',picture:'Изображение',reopen:'Повторная проверка',
  connect:'Подключение',disconnect:'Отключение',init:'Создание папок',list:'Список Drive',
  read:'Чтение Drive',write:'Запись Drive',compare:'Сравнение',verify:'Контрольные суммы',
  hashes:'Манифест',backup:'Копия JSON',restore:'Восстановление JSON',diagnose:'Диагностика',
  sendReport:'Отправка отчёта',createCopy:'Создание копии',verifyCopy:'Проверка копии',
  compareCopies:'Сравнение копий',restoreCopy:'Восстановление',downloadCopy:'Скачивание копии',
  uploadCopy:'Отправка копии',foldersSave:'Настройка папок',limitsSave:'Ограничения'
}
const title=k=>names[k]||k
const limits=['storage','files','volume','events','reports']
let records=[],reportId='',timer
const showError=e=>{el('notice').textContent=e.message}
function options(id,items,format,preferred){
  const node=el(id), value=preferred||node.value
  node.replaceChildren(...items.map(r=>new Option(format(r),r.id)))
  if(items.some(r=>r.id===value)) node.value=value
}
async function copies(id){
  const {items}=await service('copies')
  const label=r=>r.ts+' UTC · '+r.project+' '+r.version+' · '+r.id.slice(0,8)
  options('copyList',items,label,id)
  options('copyBase',items,label)
  if(items.length>1 && el('copyBase').value===el('copyList').value)
    el('copyBase').selectedIndex=el('copyList').selectedIndex===0?1:0
}
async function reports(id){
  const {items}=await service('reports')
  options('reportList',items,r=>r.ts+' UTC · '+title(r.action)+' · '+r.id.slice(0,8),id)
}
function tasks(jobs){
  el('activeCount').textContent=String(jobs.length)
  el('tasks').replaceChildren(...jobs.map(j=>{
    const row=document.createElement('div'),bar=document.createElement('progress')
    bar.max=100
    bar.value=j.progress
    row.append(bar,title(j.action)+' · '+j.id.slice(0,8)+' · '+(j.status==='queued'?'в очереди':j.progress+'%'))
    return row
  }))
}
export function activity(){
  clearTimeout(timer)
  timer=setTimeout(async()=>{
    try {
      const {jobs}=await service('jobs')
      tasks(jobs)
      if(jobs.length) activity()
    } catch(e){showError(e)}
  },200)
}
export function overview(state,initial){
  tasks(state.jobs)
  if(state.jobs.length) activity()
  if(initial) for(const k of limits) el('limit-'+k).value=state.limits[k]
  const access=state.log.find(r=>['connect','health','scan','list','read'].includes(r[1]))
  el('driveBadge').textContent='Drive · '+(!state.connected?'не подключён':!access?'профиль сохранён':access[2]?'был доступен':'ошибка доступа')
  el('errors').textContent=state.log.filter(r=>!r[2]).slice(0,5).map(r=>r[0]+' UTC · '+title(r[1])).join('\n')||'Нет ошибок в последних 100 событиях'
}
async function journal(){
  const p={date:el('logDate').value,type:el('logType').value,status:el('logStatus').value}
  records=(await service('records',p)).items
  el('log').textContent=records.map(r=>[
    r.ts+' UTC · '+title(r.action)+' · '+(r.ok?'Успешно':'Ошибка')+' · '+r.milliseconds+' мс',
    r.id,(r.project+' '+r.revision).trim(),r.result,r.error
  ].filter(Boolean).join('\n')).join('\n\n')
  return ['Записей: '+records.length]
}
function chosen(id){
  const value=el(id).value
  if(!value) throw Error('Выберите запись из списка')
  return value
}
export async function create(files,manifest,upload=false){
  if(!files.length) throw Error('Выберите исходные файлы или ZIP')
  let blob
  if(files.length===1 && /\.zip$/i.test(files[0].name)) blob=files[0]
  else {
    const project=el('copyProject').value.trim(),version=el('copyVersion').value.trim()
    const pack=await backup(files,manifest)
    blob=new Blob(['{"project":',JSON.stringify(project),',"version":',JSON.stringify(version),',',pack.slice(1)])
  }
  const r=await service('createCopy',{blob})
  await copies(r.id)
  if(upload){
    try {
      const sent=await service('uploadCopy',{id:r.id})
      return ['Сохранено локально и в Drive',sent.name]
    } catch(e){throw Error('Копия сохранена локально. '+e.message)}
  }
  return ['Сохранено локально · '+r.manifest.project+' '+r.manifest.version+' · файлов: '+r.manifest.files.length]
}
async function view(){
  const r=await service('reports',{id:chosen('reportList')})
  reportId=r.id
  el('diagnostic').textContent=r.body
  return r
}

export function panels(action,save,selection) {
  const articles=[...document.querySelectorAll('main article')]
  articles.forEach((a,i)=>{
    const b=document.createElement('button')
    b.textContent=titles[i]
    if(!i) b.setAttribute('aria-current','page')
    b.onclick=()=>{
      for(const node of articles) node.hidden=node!==a
      for(const node of el('nav').children) node.removeAttribute('aria-current')
      b.setAttribute('aria-current','page')
      if(i===4) copies().catch(showError)
      if(i===5) reports().catch(showError)
      if(i===6) journal().catch(showError)
    }
    el('nav').append(b)
  })
  for(const [key,name] of Object.entries(names)) el('logType').add(new Option(name,key))
  action('importEvents','filterResult',async()=>{
    const file=el('oldLog').files[0]
    if(file?.size>1048576) throw Error('Отчёт больше 1 МиБ')
    const lines=file?(await file.text()).split(/\r?\n/):JSON.parse(localStorage.getItem('haDeployPreviewLog')||'[]')
    const rows=[]
    for(const line of lines.slice(0,100)){
      const match=/^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z) (Сравнение завершено|Проверено файлов|Локальная диагностика завершена|Ошибка проверки|Ошибка пакета)/.exec(line)
      if(!match) continue
      const [,stamp,event]=match
      const type=/пакета|файлов/.test(event)?'verify':event.startsWith('Локальная')?'diag':'compare'
      rows.push([stamp,type,!event.startsWith('Ошибка')])
    }
    if(!rows.length) throw Error('Нет событий 0.2.0. Выберите сохранённый TXT-отчёт.')
    const result=await service('importEvents',{rows})
    await journal()
    return ['Добавлено событий: '+result.imported]
  })
  action('filter','filterResult',journal)
  action('exportLog','filterResult',async()=>{
    await journal()
    save('ha-deploy-log.json',new Blob([JSON.stringify(records,null,2)]))
    return ['Экспортировано записей: '+records.length]
  })
  action('clear','filterResult',async()=>{
    if(!confirm('Очистить серверный журнал?')) return ['Отменено']
    await service('clear')
    return journal()
  })
  action('limitsSave','limitResult',async()=>{
    const values=Object.fromEntries(limits.map(k=>[k,el('limit-'+k).valueAsNumber]))
    if(limits.some(k=>!Number.isInteger(values[k])||!el('limit-'+k).checkValidity()))
      throw Error('Введите целые значения в указанных пределах')
    await service('limitsSave',{limits:values})
    return ['Ограничения сохранены']
  })
  action('createCopy','copyResult',()=>create(Array.from(el('copyFiles').files)))
  action('fromSelection','copyResult',()=>create(...selection()))
  for(const id of ['verifyCopy','compareCopies','downloadCopy','restoreCopy','uploadCopy']){
    action(id,'copyResult',async()=>{
      const key=chosen('copyList')
      if(id==='uploadCopy'&&!confirm('Отправить копию без шифрования в backups?')) return ['Отменено']
      const data=await service(id,{id:key,base:id==='compareCopies'?chosen('copyBase'):undefined})
      if(data instanceof Blob){
        save((id==='restoreCopy'?'restore-':'backup-')+key.slice(0,12)+'.zip',data)
        return [id==='restoreCopy'?'Пакет восстановления проверен и скачан. Установка вручную.':'Копия скачана']
      }
      if(id==='uploadCopy') return ['Записано в Drive',data.name]
      if(id==='verifyCopy') return ['Целостность подтверждена',data.manifest.files.map(f=>f.path+' · '+f.size+' Б · '+f.sha256).join('\n')]
      const status={added:'Новый',changed:'Изменён',removed:'Отсутствует',same:'Без изменений'}
      return ['Сравнение с эталоном',data.rows.map(r=>status[r.status]+' · '+r.path).join('\n')]
    })
  }
  action('diag','reportStatus',async()=>{
    const write=el('writeTest').checked
    if(write&&!confirm('Создать тестовый файл в reports?')) return ['Отменено']
    const r=await service('diagnose',{write})
    reportId=r.id
    el('diagnostic').textContent=r.body
    await reports(r.id)
    return ['Отчёт сохранён локально']
  })
  el('reportList').onchange=()=>{el('diagnostic').textContent=''}
  action('viewReport','reportStatus',async()=>{await view();return ['Отчёт открыт']})
  action('save','reportStatus',async()=>{
    const r=await view()
    save('ha-deploy-'+reportId.slice(0,8)+'.txt',new Blob([r.body]))
    return ['Отчёт скачан']
  })
  action('sendReport','reportStatus',async()=>{
    if(!confirm('Отправить выбранный отчёт в reports?')) return ['Отменено']
    const r=await service('sendReport',{id:chosen('reportList')})
    return ['Отчёт отправлен',r.name]
  })
  return {journal,reports,copies}
}
