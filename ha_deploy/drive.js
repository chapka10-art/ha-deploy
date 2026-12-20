export async function service(action, params={}, send=fetch) {
  const write = action==='write'
  const headers = {'X-HA-Deploy':'1','Content-Type':write?'application/octet-stream':'application/json'}
  if (write) headers['X-Folder']=params.role
  let response
  try {
    response = await send('./service/'+action,{
      method:'POST', headers, redirect:'error', mode:'same-origin', cache:'no-store',
      body:write?params.blob:JSON.stringify(params)
    })
  } catch { throw Error('Нет соединения с сервером HA Deploy') }
  if (!response.ok) {
    if (response.status===413) throw Error('Превышен размер запроса')
    if (response.status===400) throw Error('Проверьте подключение, названия папок и выбранный файл')
    throw Error('Ошибка сервера или Google Drive. Проверьте авторизацию и доступ к папке')
  }
  return action==='read' ? response.blob() : response.json()
}
