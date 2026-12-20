import {service} from './drive.js'

const el = id=>document.getElementById(id)
const labels = {added:'Новые',removed:'Отсутствуют',changed:'Изменены',same:'Без изменений'}
const relations = {first:'Первый пакет',newer:'Доступно обновление',older:'Есть более новая локальная версия',
  current:'Уже проверено',conflict:'Содержимое отличается при совпадении версии'}
let current, candidates=[], diagnostic=''
export const diagnostics = ()=>diagnostic
export function sortVersions(items) {
  return items.sort((a,b)=>{
    const x=a.version.split('.').map(Number), y=b.version.split('.').map(Number)
    return a.project.localeCompare(b.project) || y[0]-x[0] || y[1]-x[1] || y[2]-x[2]
  })
}

async function history() {
  const {items}=await service('history')
  const checked=items.find(r=>r.kind==='package')
  if (checked) el('lastChecked').textContent=checked.project+' '+checked.version
  const label=r=>new Option(r.project+' · '+r.version+' · '+r.id.slice(0,8),r.id)
  const base=el('base').value
  el('base').replaceChildren(new Option('Предыдущая проверенная версия','auto'),...items.map(label))
  if (items.some(r=>r.id===base)) el('base').value=base
  el('history').replaceChildren(...items.filter(r=>r.kind==='package').map(label))
}
function reset() {
  current=undefined
  diagnostic=''
  el('verified').hidden=true
  el('paging').hidden=true
  el('images').replaceChildren()
  for (const id of ['changes','delivery','summary']) el(id).textContent=''
}
export function clearCatalog() {
  candidates=[]
  el('latest').textContent='Запросите список Drive'
  el('versions').replaceChildren()
  el('catalog').textContent=''
}
function selected(id) {
  const file=el(id).files[0]
  if (!file) throw Error('Выберите файл')
  return file
}
function pair() {
  if (!current) throw Error('Сначала проверьте пакет')
  return {id:current.id,base:current.base}
}
function display(row) {
  const describe=v=>v?v.size+' Б · '+v.sha256:'—'
  return [labels[row.status]+' · '+row.path,'До: '+describe(row.before),'После: '+describe(row.after)].join('\n')
}
async function show(result) {
  await history()
  current=result
  const {manifest:m,base,relation,previous,counts,rows,id}=result
  el('history').value=id
  el('lastChecked').textContent=m.project+' '+m.version
  diagnostic=['ZIP · проверен · '+m.version+' · '+relations[relation],
    'Предыдущая максимальная версия: '+(previous||'—'),
    'Эталон: '+(base?base.slice(0,12):'нет, сравнение с пустым набором'),
    Object.entries(counts).map(([k,v])=>labels[k]+': '+v).join(' · ')].join('\n')
  el('summary').textContent=[m.project+' · '+m.date,m.changes,diagnostic,'ZIP SHA-256: '+id,
    ...rows.map(display)].join('\n\n')
  el('paths').replaceChildren(...rows.map(r=>new Option(labels[r.status]+' · '+r.path,r.path)))
  el('verified').hidden=false
  return ['Проверено · '+m.project+' '+m.version,diagnostic]
}
async function choose() {
  const item=candidates[el('versions').selectedIndex]
  if (!item) throw Error('Сначала получите список версий')
  return show(await service('select',{...item,base:el('base').value}))
}
function populate(zips){
  clearCatalog()
  const errors=[]
  const reasons={denied:'нет доступа',stale:'изменился размер',size:'размер ZIP',name:'имя файла',duplicate:'дублирующееся имя',checksum:'SHA-256',manifest:'манифест',structure:'структура ZIP'}
  for(const item of zips) {
    if(item.issue) errors.push(item.name+' · отклонён · '+(reasons[item.issue]||item.issue))
    else candidates.push(item)
  }
  sortVersions(candidates)
  const latest=new Map()
  for(const r of candidates) if(!latest.has(r.project)) latest.set(r.project,r.version)
  el('latest').textContent=Array.from(latest,([p,v])=>p+' '+v).join(' · ')||'Нет проверенных версий'
  el('versions').replaceChildren(...candidates.map(r=>new Option(r.project+' · '+r.version+' · '+r.name,r.name)))
  el('catalog').textContent=['Проверено ZIP: '+zips.length+' · допущено: '+candidates.length,...candidates.map(r=>r.project+' '+r.version+' · '+r.date+' · '+r.name+' · проверен'),...errors].join('\n')
  diagnostic='Проверка Drive · ZIP: '+zips.length+' · отклонено: '+errors.length
}

async function showPartial() {
  const part=await service('partial')
  if(!part.total) return
  const message='Сохранено '+part.done+' из '+part.total+'. Запустите обновление для продолжения.'
  populate(part.items)
  el('catalog').textContent=message+'\n'+el('catalog').textContent
  el('latest').textContent='Проверка не завершена'
  el('homeStatus').textContent=message
}
async function updates(){
  let batch
  try {
    do {
      batch=await service('scan')
      el('catalog').textContent='Обработано ZIP: '+batch.done+' из '+batch.total
    } while(!batch.complete)
  } catch(e) {
    await showPartial()
    throw e
  }
  populate(batch.catalog)
  if (!candidates.length) return ['Нет доступных проверенных пакетов']
  const first=candidates[0]
  if (candidates.some(r=>r.project!==first.project))
    return ['Найдено несколько проектов. Выберите версию в списке, новые версии каждого проекта идут первыми.']
  if (candidates.some(r=>r.version===first.version && r.id!==first.id))
    return ['У последней версии несколько разных ZIP. Выберите файл вручную.']
  const totals=diagnostic
  const result=await choose()
  diagnostic=totals+'\n'+diagnostic
  return result
}
export async function reviewFile(blob) {
  reset()
  return show(await service('review',{blob,base:el('base').value}))
}
async function picture(path,side) {
  const blob=await service('picture',{...pair(),path,side})
  const ext=path.split('.').pop().toLowerCase()
  const type=({svg:'svg+xml',jpg:'jpeg'})[ext]||ext
  const url=URL.createObjectURL(blob.slice(0,blob.size,'image/'+type))
  try {
    const img=new Image()
    img.alt=side==='before'?'Эталон':'Новый файл'
    img.src=url
    await img.decode()
    const figure=document.createElement('figure'), caption=document.createElement('figcaption')
    caption.textContent=img.alt+' · '+img.naturalWidth+' × '+img.naturalHeight
    figure.append(caption,img)
    el('images').append(figure)
  } catch { throw Error('Предпросмотр недоступен. Проверьте формат изображения.') }
  finally { URL.revokeObjectURL(url) }
}

export function dashboard(action,save) {
  const loaded=history().then(async()=>{
    const {last,catalog}=await service('overview')
    if(last) el('lastChecked').textContent=last
    if(catalog.length) populate(catalog)
    await showPartial()
  }).catch(()=>{})
  for (const [id,fn] of Object.entries({
    updates,rescan:updates,choose,review:()=>reviewFile(selected('zipFile')),
    reopen:()=>service('reopen',{id:el('history').value,base:el('base').value}).then(show)
  })) action(id,'reviewStatus',async()=>{
    await loaded
    reset()
    try { return await fn() }
    catch (e) {
      diagnostic='Проверка ZIP не завершена · '+e.message
      throw Error(diagnostic)
    }
  })
  action('reference','reviewStatus',async()=>{
    const {id}=await service('reference',{blob:selected('referenceFile')})
    await history()
    el('base').value=id
    return ['Эталон добавлен. Выберите пакет и выполните сравнение.']
  })
  action('health','cloud',async()=>{
    const {files}=await service('health')
    return ['Авторизация, корневая папка и чтение списка packages доступны. ZIP: '+files.length]
  })
  action('testwrite','cloud',async()=>{
    if (!confirm('Создать новый тестовый отчёт в reports?')) return ['Отменено']
    return ['Запись подтверждена',(await service('testwrite')).name]
  })
  let cursors=[null], page=0, next=null
  el('paths').onchange=()=>{
    cursors=[null]; page=0; next=null
    el('paging').hidden=true
    el('changes').textContent=''
    el('images').replaceChildren()
  }
  async function renderDiff(index,cursor) {
    const row=current.rows[el('paths').selectedIndex]
    if (row.image) {
      for (const key of ['before','after']) if(row[key]) await picture(row.path,key)
      return [display(row)]
    }
    const {lines,endings,next:following}=await service('detail',{...pair(),path:row.path,cursor})
    if(el('paths').value!==row.path) throw Error('Выберите файл повторно')
    page=index
    cursors[page]=cursor
    next=following
    el('paging').hidden=!next && page===0
    el('prevDiff').hidden=page===0
    el('nextDiff').hidden=!next
    el('pageNumber').textContent='Страница '+(page+1)
    const pre=document.createElement('pre')
    pre.textContent=display(row)+'\n'
    for (const [i,line] of lines.entries()) {
      const span=document.createElement('span')
      span.className=line.startsWith('+')?'plus':line.startsWith('-')?'minus':''
      span.textContent=line+(endings[i]?'':' ⟨без LF⟩')+'\n'
      pre.append(span)
    }
    return [pre]
  }
  action('detail','changes',()=>{
    el('paths').onchange()
    return renderDiff(0,null)
  })
  action('prevDiff','changes',()=>renderDiff(page-1,cursors[page-1]))
  action('nextDiff','changes',()=>renderDiff(page+1,next))
  action('retrieve','delivery',async()=>{
    const blob=await service('retrieve',pair())
    save('dashboard-'+current.manifest.version+'.zip',blob)
    return ['ZIP подготовлен к ручной установке']
  })
  for (const [id,role] of Object.entries({publish:'archive',zipBackup:'backups'})) {
    action(id,'delivery',async()=>{
      if (!confirm('Отправить проверенный ZIP без шифрования в '+role+'?')) return ['Отменено']
      return ['Сохранён новый ZIP',(await service('publish',{...pair(),role})).name]
    })
  }
  el('diffReport').onclick=()=>save('dashboard-diff.txt',new Blob([el('summary').textContent]))
}
