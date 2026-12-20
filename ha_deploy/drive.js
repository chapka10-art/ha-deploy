import {MAX_BACKUP} from './core.js'

export function drive(token, send = fetch) {
  if (!token || /\s/.test(token)) throw Error('Введите временный токен Google')
  async function request(path, options = {}) {
    let response
    try {
      response = await send('https://www.googleapis.com'+path, {
        ...options, credentials:'omit', redirect:'error', referrerPolicy:'no-referrer',
        signal:AbortSignal.timeout(60000),
        headers:{...options.headers, Authorization:'Bearer '+token}
      })
    } catch { throw Error('Сеть Google Drive недоступна или истекло время ожидания') }
    if (!response.ok) throw Error('Google Drive HTTP '+response.status)
    return response
  }
  return {
    async list() {
      const params = new URLSearchParams({
        q:"trashed = false and appProperties has { key='ha_deploy' and value='backup' }",
        fields:'files(id,name,size)',orderBy:'createdTime desc',pageSize:'100'
      })
      return (await (await request('/drive/v3/files?'+params)).json()).files
    },
    async read(id) {
      if (!/^[\w-]+$/.test(id)) throw Error('Выберите копию')
      const response = await request('/drive/v3/files/'+id+'?alt=media')
      const chunks = []
      let size = 0
      for await (const chunk of response.body) {
        size += chunk.length
        if (size > MAX_BACKUP) throw Error('Превышен размер копии')
        chunks.push(chunk)
      }
      return new Blob(chunks)
    },
    async create(name, blob) {
      if (blob.size > MAX_BACKUP) throw Error('Превышен размер копии')
      const boundary = crypto.randomUUID()
      const meta = {name,appProperties:{ha_deploy:'backup'}}
      const part = '--'+boundary+'\r\nContent-Type: application/json\r\n\r\n'
      const body = new Blob([part,JSON.stringify(meta),'\r\n',part,blob,'\r\n--'+boundary+'--\r\n'])
      const result = await request('/upload/drive/v3/files?uploadType=multipart&fields=id,name',{
        method:'POST', headers:{'Content-Type':'multipart/related; boundary='+boundary},body
      })
      return (await result.json()).id
    }
  }
}
