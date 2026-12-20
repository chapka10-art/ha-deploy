export const LIMIT = 20 * 1024 * 1024
export const MAX_BACKUP = 29 * 1024 * 1024
const allowed = /^[\w.-]+\.(yaml|yml|json|css|js|png|jpe?g|webp|svg)$/i

export async function compare(a, b, page=0) {
  if (!Number.isSafeInteger(page) || page<0) throw Error('Неверная страница')
  if (typeof document!=='undefined') return background('compare',[a,b,page])
  for (const f of [a, b]) {
    if (!f || f.size > 1048576 || !/\.(yaml|yml|json|css|js|txt)$/i.test(f.name))
      throw Error('Выберите два текстовых файла до 1 МиБ каждый')
  }
  const [x, y] = await Promise.all([a,b].map(async f => (await f.text()).split('\n')))
  let count=0, current=0, rows=0, used=0, detail=''
  const limit=16384
  for (let i=0; i<Math.max(x.length,y.length); i++) {
    if (x[i]===y[i]) continue
    count++
    const line='Строка '+(i+1)+'\n− '+(x[i]??'')+'\n+ '+(y[i]??'')+'\n'
    let start=0
    while(start<line.length) {
      if(rows===100 || used>=limit-1) {
        current++
        used=rows=0
      }
      let end=Math.min(start+limit-used,line.length)
      if(end<line.length && /[\uD800-\uDBFF]/.test(line[end-1])) end--
      if(current===page) detail+=line.slice(start,end)
      used+=end-start
      rows++
      start=end
    }
  }
  if(page>current) throw Error('Страница вне диапазона')
  return {count,detail,pages:current+1}
}

export async function inspect(files, manifest) {
  if (!files.length || files.length > 100) throw Error('Выберите от 1 до 100 файлов')
  if (!globalThis.crypto?.subtle) throw Error('Для SHA-256 требуется HTTPS или localhost')
  let expected
  if (manifest) {
    if (manifest.size > 65536) throw Error('Манифест больше 64 КиБ')
    try { expected = JSON.parse(await manifest.text()) } catch { throw Error('Ошибка JSON манифеста') }
    if (!expected || typeof expected !== 'object' || Array.isArray(expected) ||
        Object.entries(expected).some(([n,h]) => !allowed.test(n) || typeof h !== 'string' || !/^[a-f0-9]{64}$/i.test(h)))
      throw Error('Неверный формат манифеста')
  }
  const hashes = Object.create(null), seen = new Set(), lines = []
  let total = 0, ok = true
  for (const file of files) {
    const n = file.name
    total += file.size
    if (!allowed.test(n) || n.length > 255 || seen.has(n.toLowerCase()) || total > LIMIT)
      throw Error('Проверьте тип, длину и уникальность имён, общий размер до 20 МиБ')
    seen.add(n.toLowerCase())
    const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
    hashes[n] = Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,'0')).join('')
    const match = expected && expected[n]?.toLowerCase() === hashes[n]
    if (expected && !match) ok = false
    lines.push([n, file.size+' Б', hashes[n], !expected ? 'без эталона' : match ? 'совпадает' : 'НЕ СОВПАДАЕТ'].join(' · '))
  }
  for (const name of Object.keys(expected || {})) {
    if (!Object.hasOwn(hashes,name)) {
      ok = false
      lines.push('Отсутствует: '+name)
    }
  }
  return {ok, hashes, detail:lines.join('\n')}
}

async function background(method,args){
  const worker=new Worker(new URL('./core.js',import.meta.url),{type:'module'})
  try {
    return await new Promise((resolve,reject)=>{
      worker.onmessage=({data})=>data.error?reject(Error(data.error)):resolve(data.result)
      worker.onerror=()=>reject(Error('Не удалось запустить обработку копии'))
      worker.postMessage({method,args})
    })
  } finally { worker.terminate() }
}

export async function backup(files, manifest) {
  if(typeof document!=='undefined') return background('backup',[files,manifest])
  const {ok,hashes} = await inspect(files, manifest)
  if (!ok) throw Error('Состав или суммы не совпадают с манифестом')
  const entries = []
  for (const file of files) {
    const bytes = new Uint8Array(await file.arrayBuffer())
    let data = ''
    for (let i=0; i<bytes.length; i+=24576)
      data += btoa(String.fromCharCode(...bytes.subarray(i,i+24576)))
    entries.push({name:file.name,data})
  }
  return new Blob([JSON.stringify({format:'ha_deploy/1',created:new Date().toISOString(),appVersion:'0.3.0',hashes,entries})],{type:'application/json'})
}

export async function restore(blob) {
  if(typeof document!=='undefined') return background('restore',[blob])
  if (!blob || blob.size > MAX_BACKUP) throw Error('Выберите копию до 29 МиБ')
  let obj, files
  try {
    obj = JSON.parse(await blob.text())
    if (obj.format !== 'ha_deploy/1' || !Array.isArray(obj.entries) || obj.entries.length > 100) throw Error()
    files = obj.entries.map(({name,data}) => {
      if (typeof name !== 'string' || !allowed.test(name) || typeof data !== 'string') throw Error()
      const raw = atob(data), bytes = new Uint8Array(raw.length)
      for (let i=0;i<raw.length;i++) bytes[i] = raw.charCodeAt(i)
      return new File([bytes],name)
    })
  } catch { throw Error('Повреждённая копия или неизвестный формат') }
  const manifest = new Blob([JSON.stringify(obj.hashes)])
  const result = await inspect(files, manifest)
  if (!result.ok) throw Error('Нарушена целостность копии')
  return {files,manifest,...result}
}


if(typeof WorkerGlobalScope!=='undefined' && self instanceof WorkerGlobalScope) {
  self.onmessage=async({data})=>{
    try {
      const result=await (data.method==='compare'?compare:data.method==='backup'?backup:restore)(...data.args)
      self.postMessage({result})
    } catch (e) { self.postMessage({error:e.message}) }
  }
}
