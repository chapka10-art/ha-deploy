export async function service(action, params={}, send=fetch) {
  const write = ['createCopy','review','reference'].includes(action)
  const headers = {'X-HA-Deploy':'1','Content-Type':write?'application/octet-stream':'application/json'}
  if (params.base && write) headers['X-Base']=params.base
  if (action==='write' || (action==='publish' && !['archive','backups'].includes(params.role))) throw Error('Запись запрещена')
  let response
  try {
    response = await send('./service/'+action,{
      method:'POST', headers, redirect:'error', mode:'same-origin', cache:'no-store',
      body:write?params.blob:JSON.stringify(params)
    })
    if (response.status===202) {
      const {job}=await response.json()
      const deadline=Date.now()+4200000
      let delay=80
      while (response.status===202) {
        if (Date.now()>deadline) throw Error('timeout')
        await new Promise(resolve=>setTimeout(resolve,delay))
        delay=Math.min(1000,delay*1.5)
        response=await send('./service/poll',{method:'POST',headers:{'X-HA-Deploy':'1','Content-Type':'application/json'},
          redirect:'error',mode:'same-origin',cache:'no-store',body:JSON.stringify({job})})
      }
    }
  } catch { throw Error('Нет соединения с сервером HA Deploy') }
  if (!response.ok) {
    const {error} = await response.json().catch(()=>({}))
    const messages = {
      secure_origin_required:'Откройте Home Assistant через HTTPS для первичной авторизации',
      disconnected:'Подключите Яндекс Диск', auth:'Авторизация истекла или отозвана. Повторите подключение.',
      denied:'Нет доступа к папке либо не хватает прав', network:'Ошибка сети. Повторите запрос позже.',
      rclone:'rclone недоступен', folder:'Проверьте папку packages и её уникальность',
      structure:'Неверная структура ZIP или неподдерживаемый метод упаковки', size:'Ошибка размера или CRC',
      count:'Недопустимое количество файлов', duplicate:'Повторяющийся путь или ключ',
      path:'Недопустимый путь', extension:'Запрещённое расширение', special:'Ссылка или специальный файл',
      manifest:'Нет корректного manifest.json', missing:'Не хватает заявленных файлов',
      extra:'В ZIP есть незаявленные файлы', checksum:'SHA-256 не совпадает', ratio:'Превышен коэффициент сжатия',
      version:'Нужна версия X.Y.Z', project:'Эталон относится к другому проекту',
      stale:'Пакет в Диск изменился. Обновите список.', unknown:'Нет проверенной версии',
      capacity:'Лимит хранилища пакетов исчерпан',limits:'Превышены заданные ограничения пакетов',
      busy:'Очередь заполнена. Повторите позже.',timeout:'Время операции истекло',
      storage:'Не удалось сохранить результат',invalid:'Проверьте параметры операции'
    }
    if (Object.hasOwn(messages,error)) {
      const problem = Error(messages[error])
      problem.invalid = response.status===422
      throw problem
    }
    if (response.status===413) throw Error('Превышен размер запроса')
    if (response.status===400) throw Error('Проверьте подключение, названия папок и выбранный файл')
    throw Error('Ошибка сервера или Яндекс Диск. Проверьте авторизацию и доступ к папке')
  }
  return ['read','picture','retrieve','downloadCopy','restoreCopy'].includes(action) ? response.blob() : response.json()
}
