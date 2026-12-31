import {panels,overview,activity,create} from './panels.js'
import {dashboard,reviewFile,clearCatalog} from './dashboard.js'
import {compare,inspect,backup,restore} from './core.js'
import {service} from './drive.js'

const el = id => document.getElementById(id)
let connected = false
const roles = ['packages','backups','reports','archive']
const localActions = ['compare','verify','hashes','backup','restore']
async function refresh(settings=false) {
  const state = await service('state')
  connected = state.connected
  el('connection').textContent = (connected?'Профиль сохранён':'Нет подключения')+' · папка приложения / '+state.root
  if (settings) for (const role of roles) el(role).value=state.folders[role]
  overview(state,settings)
}
async function record(id,ok,ms) {
  try {
    if (localActions.includes(id)) await service('event',{event:id,ok,ms})
    await refresh()
  } catch { el('connection').textContent='Сервер недоступен. Журнал не обновлён.' }
}
const ready = refresh(true).catch(()=>{el('connection').textContent='Сервер недоступен'})
function save(name, blob) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),30000)
}
const locked=new Set()
function action(id, target, fn) {
  const button = el(id)
  button.onclick = async () => {
    const out = el(target)
    const group=['reviewStatus','delivery','changes'].includes(target)?'review':target
    if(locked.has(group)) {el('notice').textContent='Операция этого раздела уже выполняется'; return}
    locked.add(group)
    const started=performance.now()
    button.disabled=true
    out.classList.remove('error')
    el('notice').classList.remove('error')
    el('notice').textContent=button.textContent+' · выполняется…'
    out.textContent='Выполняется…'
    activity()
    try {
      await ready
      const [summary, detail=''] = await fn()
      if (summary instanceof Node) out.replaceChildren(summary)
      else out.textContent = summary+'\n'+detail
      el('notice').textContent=summary instanceof Node?'Различия показаны':summary
      if(['updates','rescan','choose'].includes(id)){
        el('homeStatus').textContent=out.textContent
        el('updateStatus').textContent=out.textContent
      }
      await record(id,true,Math.round(performance.now()-started))
    } catch (error) {
      out.textContent = error instanceof SyntaxError ? 'Ошибка формата ответа' : error.message
      out.classList.add('error')
      el('notice').classList.add('error')
      el('notice').textContent=out.textContent
      await record(id,false,Math.round(performance.now()-started))
    } finally { button.disabled=false; locked.delete(group) }
  }
}

const selection = () => [Array.from(el('pkg').files),el('manifest').files[0]]
const filename = () => 'ha-deploy-'+new Date().toISOString().replaceAll(':','-')+'.json'
function clearSelectionInfo() {
  el('downloads').replaceChildren()
  el('pkgout').textContent = ''
  el('copies').textContent = ''
}
el('pkg').onchange = el('manifest').onchange = clearSelectionInfo
let manualPage=0
el('old').onchange=el('new').onchange=()=>{
  manualPage=0
  el('manualPages').hidden=true
  el('result').textContent=''
}
async function manualDiff(page){
  const {count,detail,pages}=await compare(el('old').files[0],el('new').files[0],page)
  manualPage=page
  el('manualPages').hidden=pages===1
  el('prevManual').hidden=page===0
  el('nextManual').hidden=page===pages-1
  return ['Различающихся позиций: '+count+' · страница '+(page+1)+' из '+pages,detail]
}
action('compare','result',()=>manualDiff(0))
action('prevManual','result',()=>manualDiff(manualPage-1))
action('nextManual','result',()=>manualDiff(manualPage+1))
action('verify','pkgout',async()=>{
  const [files,manifest] = selection()
  const {ok,detail} = await inspect(files,manifest)
  const status = !manifest ? 'без эталона' : ok ? 'совпадает' : 'есть расхождения'
  return ['Проверено файлов: '+files.length+' · '+status,detail]
})
action('hashes','pkgout',async()=>{
  const {hashes} = await inspect(selection()[0])
  save('manifest.json',new Blob([JSON.stringify(hashes,null,2)]))
  return ['Создан манифест выбранных файлов']
})
action('backup','copies',async()=>{
  save(filename(),await backup(...selection()))
  return ['Создана локальная копия']
})
async function loadCopy(blob) {
  const {files,manifest,detail} = await restore(blob)
  const data = new DataTransfer(), ref = new DataTransfer()
  files.forEach(f=>data.items.add(f))
  ref.items.add(new File([manifest],'manifest.json'))
  clearSelectionInfo()
  el('pkg').files = data.files
  el('manifest').files = ref.files
  el('pkgout').textContent = detail
  for (const f of files) {
    const button = document.createElement('button')
    button.textContent = 'Скачать '+f.name
    button.onclick = ()=>save(f.name,f)
    el('downloads').append(button)
  }
  return ['Восстановлено файлов: '+files.length]
}
action('restore','copies',()=>loadCopy(el('copy').files[0]))

const role = ()=>el('role').value
const resetList = ()=>el('remote').replaceChildren()
el('role').onchange = ()=>{
  resetList()
  el('upload').hidden=!['backups','reports'].includes(role())
}
el('role').onchange()
const secureOAuth = location.protocol === 'https:' && window.isSecureContext
el('oauthFields').disabled = !secureOAuth
el('oauthHelp').hidden = secureOAuth
let oauthSession=''
const clearCredentials=()=>{for(const id of ['clientSecret','authCode']) el(id).value=''}
addEventListener('pagehide',()=>{clearCredentials();oauthSession=''})
action('authorize','cloud',async()=>{
  if (!secureOAuth) throw Error(el('oauthHelp').textContent)
  const client_id=el('clientId').value.trim(),client_secret=el('clientSecret').value
  clearCredentials()
  const popup=window.open('about:blank','_blank')
  if(popup) popup.opener=null
  try {
    const r=await service('authorize',{client_id,client_secret})
    oauthSession=r.session
    if(popup) popup.location.replace(r.url)
    el('oauthLink').href=r.url
    el('oauthLink').hidden=false
    return ['Введите одноразовый код в течение пяти минут']
  } catch(e){if(popup)popup.close();throw e}
})
action('connect','cloud',async()=>{
  if (!secureOAuth) throw Error(el('oauthHelp').textContent)
  const session=oauthSession,code=el('authCode').value.trim()
  oauthSession=''
  clearCredentials()
  el('oauthLink').hidden=true
  await service('connect',{session,code})
  resetList()
  clearCatalog()
  return ['Подключение проверено и сохранено']
})
action('disconnect','cloud',async()=>{
  clearCredentials()
  oauthSession=''
  el('oauthLink').hidden=true
  if (!confirm('Удалить локальный профиль Яндекс Диска?')) return ['Отменено']
  await service('disconnect')
  resetList()
  clearCatalog()
  return ['Профиль удалён']
})
action('folders','settingStatus',async()=>{
  const folders = Object.fromEntries(roles.map(r=>[r,el(r).value]))
  await service('folders',{folders})
  resetList()
  clearCatalog()
  return ['Настройки сохранены. Файлы не перемещались.']
})
action('init','settingStatus',async()=>{
  if (!confirm('Создать backups, reports и archive в HA-Deploy по сохранённым настройкам?')) return ['Отменено']
  await service('init')
  return ['Каталоги подготовлены']
})
action('list','cloud',async()=>{
  resetList()
  const {files} = await service('list',{role:role()})
  el('remote').replaceChildren(...files.map(f=>new Option(f.name+' · '+f.size+' Б',f.name)))
  return ['Получено файлов: '+files.length]
})
async function remote() {
  const name=el('remote').value
  if (!name) throw Error('Выберите файл из списка')
  return new File([await service('read',{role:role(),name})],name)
}
action('download','cloud',async()=>{
  const file=await remote()
  save(file.name,file)
  return ['Файл скачан']
})
action('read','cloud',async()=>{
  if (role()==='reports') throw Error('Для отчёта используйте скачивание')
  const file=await remote()
  if (/\.zip$/i.test(file.name)) return reviewFile(file)
  if (/\.json$/i.test(file.name)) {
    let obj
    try { obj=JSON.parse(await file.text()) } catch { throw Error('Некорректный JSON') }
    if (obj?.format || obj?.entries || role()!=='packages') return loadCopy(file)
  }
  if (role()!=='packages') throw Error('Ожидается JSON-копия')
  const result=await inspect([file])
  const data=new DataTransfer()
  data.items.add(file)
  clearSelectionInfo()
  el('pkg').files=data.files
  el('manifest').value=''
  el('pkgout').textContent=result.detail
  return ['Файл открыт в пакете без эталона']
})
action('upload','cloud',async()=>{
  const folder=role()
  if (folder==='archive') throw Error('Для archive используйте проверенный ZIP в блоке обновлений')
  if (folder==='reports') {
    const {items}=await service('reports')
    if(!items.length) throw Error('Сначала запустите диагностику')
    if(!confirm('Отправить последний отчёт '+items[0].ts+' UTC в reports?')) return ['Отменено']
    const result=await service('sendReport',{id:items[0].id})
    return ['Отчёт отправлен',result.name]
  }
  if(folder==='backups'){
    if(!confirm('Сохранить ZIP с параметрами раздела «Резервные копии» и отправить в Диск?')) return ['Отменено']
    return create(...selection(),true)
  }
  throw Error('Каталог доступен только для чтения')

})

dashboard(action,save)
panels(action,save,selection)
