import {compare,inspect,backup,restore} from './core.js'
import {drive} from './drive.js'

const el = id => document.getElementById(id)
const key = 'haDeployLog030'
let log = []
try {
  const saved = JSON.parse(localStorage.getItem(key))
  if (Array.isArray(saved)) log = saved.filter(x=>typeof x==='string').slice(0,100)
} catch {}
function render() {
  el('log').textContent = log.join('\n')
  try { localStorage.setItem(key,JSON.stringify(log)) } catch {}
}
render()
function record(message) {
  log.unshift(new Date().toISOString()+' '+message)
  log.length = Math.min(100,log.length)
  render()
}
function save(name, blob) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),30000)
}
function action(id, target, fn) {
  const button = el(id)
  button.onclick = async () => {
    const out = el(target)
    const controls = document.querySelectorAll('button,input,select')
    controls.forEach(x=>x.disabled=true)
    out.textContent = 'Выполняется…'
    try {
      const [summary, detail=''] = await fn()
      out.textContent = summary+'\n'+detail
      record(summary)
    } catch (error) {
      out.textContent = error instanceof SyntaxError ? 'Ошибка формата ответа' : error.message
      record('Ошибка операции «'+button.textContent+'»')
    } finally { controls.forEach(x=>x.disabled=false) }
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
action('compare','result',async()=>{
  const {count,detail} = await compare(el('old').files[0],el('new').files[0])
  return ['Различающихся позиций: '+count+' (показано до 100)',detail]
})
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
function api() {
  if (!isSecureContext) throw Error('Для Drive требуется HTTPS или localhost')
  return drive(el('token').value.trim())
}
function forget() {
  el('token').value = ''
  el('remote').replaceChildren()
  el('cloud').textContent = ''
}
addEventListener('pagehide',forget)
el('disconnect').onclick = forget
el('token').oninput = ()=>el('remote').replaceChildren()
action('list','cloud',async()=>{
  const files = await api().list()
  el('remote').replaceChildren(...files.map(f=>new Option(f.name,f.id)))
  return ['Получено копий: '+files.length]
})
action('read','cloud',async()=>loadCopy(await api().read(el('remote').value)))
action('upload','cloud',async()=>{
  const client = api()
  const blob = await backup(...selection())
  if (!confirm('Отправить файлы пакета в Google Drive без шифрования?')) return ['Отправка отменена']
  await client.create(filename(),blob)
  return ['Новая копия записана в Drive. Обновите список.']
})
action('diag','diagnostic',async()=>{
  const checks = ['Защищённый контекст: '+isSecureContext,'SHA-256: '+!!crypto?.subtle,
    'Восстановление: '+(typeof DataTransfer==='function'),'Drive: '+(el('token').value?'токен введён, доступ не проверен':'токен не введён')]
  try { checks.push('Журнал сохранён: '+(localStorage.getItem(key)===JSON.stringify(log))) }
  catch { checks.push('Журнал только в памяти') }
  return ['Диагностика HA Deploy 0.3.0',checks.join('\n')]
})
el('clear').onclick = ()=>{ log=[]; render() }
el('save').onclick = ()=>save('ha-deploy-report.txt',new Blob(['HA Deploy 0.3.0\n',el('diagnostic').textContent,'\n',log.join('\n')]))

