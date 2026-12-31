import {createServer} from 'node:http'
import {readFile,mkdtemp,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {spawn} from 'node:child_process'
import {createInterface} from 'node:readline'
import {once} from 'node:events'
import assert from 'node:assert/strict'

async function smoke(){
  const el=id=>document.getElementById(id)
  const click=id=>el(id).onclick()
  function pick(id,file){
    const d=new DataTransfer()
    d.items.add(file)
    el(id).files=d.files
  }
  const check=(ok,name)=>{if(!ok) throw Error(name)}
  if(location.protocol==='https:'){
  const opened=window.open
  window.open=()=>null
  el('clientId').value=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')
  el('clientSecret').value=Array.from(crypto.getRandomValues(new Uint8Array(24)),b=>b.toString(16).padStart(2,'0')).join('')
  await click('authorize')
  check(el('clientSecret').value==='' && !el('oauthLink').hidden,'OAuth start')
  check(el('oauthLink').href.startsWith('https://oauth.yandex.ru/authorize?'),'OAuth official URL')
  el('authCode').value='123456'
  await click('connect')
  check(el('authCode').value==='' && el('cloud').textContent.includes('сохранено'),'OAuth complete '+el('cloud').textContent)
  window.open=opened
  }else{check(el('oauthFields').disabled && !el('oauthHelp').hidden,'OAuth disabled before input')}
  if(!window.isSecureContext){
    await click('updates');check(el('summary').textContent.includes('1.10.0'),'HTTP catalog and manifest');
    await click('diag');check(el('diagnostic').textContent.includes('SQLite'),'HTTP diagnostic');
    await click('filter');check(el('log').textContent.trim(),'HTTP journal');
    parent.document.title='PASS '+innerWidth+'x'+innerHeight;return
  }
  const sample=new File(['private-sample'],'test.yaml')
  pick('old',sample)
  pick('new',new File(['other'],'new.yaml'))
  await click('compare')
  check(el('result').textContent.includes('private-sample'),'comparison')
  pick('new',new File(['other\n'.repeat(120)+'end-of-file'],'new.yaml'))
  await click('compare')
  await click('nextManual')
  check(el('result').textContent.includes('end-of-file'),'manual pagination')
  await click('prevManual')
  check(el('result').textContent.includes('private-sample'),'manual previous')
  pick('pkg',sample)
  await click('verify')
  check(el('pkgout').textContent.includes('test.yaml'),'verification')
  pick('zipFile',new File([await (await fetch('./demo.zip')).blob()],'demo.zip'))
  await click('review')
  check(!el('verified').hidden && el('summary').textContent.includes('Demo'),el('reviewStatus').textContent)
  await click('detail')
  check(el('changes').querySelector('.plus'),'text diff')
  check(el('nav').children.length===8,'navigation')
  const updating=click('updates')
  el('nav').children[2].click()
  check(!el('filesPage').hidden,'navigation during job')
  await updating
  check(el('summary').textContent.includes('1.10.0'),el('reviewStatus').textContent)
  check(el('versions').options.length===2 && el('catalog').textContent.includes('broken.zip') && el('catalog').textContent.includes('bad-12.zip'),'catalog')
  el('paths').value='asset.svg'
  await click('detail')
  check(el('images').querySelector('img')?.naturalWidth===32,'preview '+el('changes').textContent)
  el('paths').value='large.yaml'
  await click('detail')
  check(!el('paging').hidden,'paging')
  for(let page=0;page<10&&!el('nextDiff').hidden;page++) await click('nextDiff')
  check(el('changes').textContent.includes('last-line'),'last diff page')
  await click('prevDiff')
  check(!el('nextDiff').hidden,'previous diff page')
  el('paths').value='static.js'
  await click('detail')
  check(el('changes').textContent.includes('EXECUTED') && document.title!=='EXECUTED','inert JS')
  window.confirm=()=>true
  await click('publish')
  check(el('delivery').textContent.includes('.zip'),'publish')
  el('versions').selectedIndex=1
  await click('choose')
  check(el('summary').textContent.includes('Demo · 2026') && el('reviewStatus').textContent.includes('1.9.0'),'version')
  let blob
  URL.createObjectURL=b=>{blob=b;return 'blob:dummy'}
  HTMLAnchorElement.prototype.click=()=>{}
  await click('retrieve')
  check(blob.size>200,'verified zip')
  pick('zipFile',new File(['bad'],'bad.zip'))
  await click('review')
  check(el('verified').hidden,'rejection')
  await click('backup')
  pick('copy',new File([blob],'test.json'))
  el('pkg').value=''
  await click('restore')
  check(await el('pkg').files[0].text()==='private-sample','restore')
  check(el('downloads').children.length===1,'download')
  pick('copyFiles',sample)
  await click('createCopy')
  check(el('copyList').options.length===1,'copy: '+el('copyResult').textContent)
  await click('verifyCopy')
  check(el('copyResult').textContent.includes('test.yaml'),'copy verify')
  await click('restoreCopy')
  check((await blob.text()).startsWith('PK'),'restore zip')
  await click('diag')
  await click('save')
  const report=await blob.text()
  check(report.includes('SHA-256: доступен') && !report.includes('private-sample'),'report')
  check(report.includes('SQLite: доступна') && report.includes('Пакеты и копии'),'SQLite events')
  el('logType').value='restore'
  await click('filter')
  check(el('log').textContent.includes('Восстановление JSON'),'filter')
  await click('exportLog')
  check(JSON.parse(await blob.text()).length===1,'export')
  await click('limitsSave')
  check(el('limitResult').textContent.includes('сохранены'),'settings')
  el('packages').value='Входящие'
  await click('folders')
  check(el('settingStatus').textContent.includes('Настройки сохранены'),'folders')
  el('logType').value=''
  pick('oldLog',new File(['2026-01-03T02:03:04.000Z Ошибка пакета: private-sample'],'old.txt'))
  await click('importEvents')
  check(el('log').textContent.includes('Импорт 0.2.0')&&!el('log').textContent.includes('private-sample'),'legacy log')
  await click('importEvents')
  check(el('filterResult').textContent.includes('событий: 0'),'legacy duplicate')
  await click('clear')
  check(!el('log').textContent,'clear')
  for(const button of document.querySelectorAll('button'))
    check(typeof button.onclick==='function','missing action '+button.id)
  for(const tab of el('nav').children){
    tab.click()
    check(document.querySelectorAll('article:not([hidden])').length===1,'section')
    check(document.documentElement.scrollWidth<=innerWidth,'overflow '+tab.textContent+' '+innerWidth)
  }
  parent.document.title='PASS '+innerWidth+'x'+innerHeight
}
const dir=await mkdtemp(join(tmpdir(),'ha-browser-'))
const backend=spawn(process.argv[3] || 'python',['-B','../tests/browser_backend.py',dir],
  {cwd:new URL('../ha_deploy/',import.meta.url),windowsHide:true,timeout:45000})
const [port]=await once(createInterface({input:backend.stdout}),'line')
const size=process.argv[4]||'1280,800'
assert.match(size,/^\d+,\d+$/)
const [width,height]=size.split(',')
const server=createServer(async(req,res)=>{
  if(req.url==='/'){
    res.setHeader('Content-Type','text/html')
    return res.end('<!doctype html><title>Running</title><iframe width="'+width+'" height="'+height+'" src="/ingress/test/"></iframe>')
  }
  if(!req.url.startsWith('/ingress/test/')) return res.writeHead(404).end()
  req.url=req.url.slice('/ingress/test'.length)
  if(req.url.startsWith('/service/')){
    const chunks=[]
    for await(const chunk of req) chunks.push(chunk)
    const result=await fetch('http://127.0.0.1:'+port+req.url,{method:'POST',
      headers:{'X-HA-Deploy':req.headers['x-ha-deploy']||'','X-Base':req.headers['x-base']||'auto'},body:Buffer.concat(chunks)})
    res.writeHead(result.status).end(Buffer.from(await result.arrayBuffer()))
    return
  }
  const path=req.url.slice(1)||'index.html'
  if(path==='demo.zip') return res.end(await readFile(new URL('../examples/demo-1.0.0.zip',import.meta.url)))
  if(!['panels.js','dashboard.js','index.html','app.js','drive.js','core.js','smoke.js'].includes(path)){
    res.writeHead(404).end()
    return
  }
  res.setHeader('Content-Type',path.endsWith('.js')?'text/javascript':'text/html')
  if(path==='smoke.js') return res.end('('+smoke+')().catch(e=>parent.document.title="FAIL "+e.message)')
  let source=await readFile(new URL('../ha_deploy/'+path,import.meta.url),'utf8')
  if(path==='index.html') source=source.replace('</body>','<script type="module" src="./smoke.js"></script></body>')
  res.end(source)
})
server.listen(0,'127.0.0.1')
await once(server,'listening')
try {
  const child=spawn(process.argv[2],['--headless','--window-size='+(process.argv[4]||'1280,800'),'--disable-background-networking','--no-first-run',
    '--disable-gpu','--user-data-dir='+dir,'--dump-dom','--virtual-time-budget=30000',
    '--no-proxy-server','--host-resolver-rules=MAP ha-ingress.test 127.0.0.1',
    'http://'+(process.argv[5]==='http-lan'?'ha-ingress.test':'127.0.0.1')+':'+server.address().port+'/'],{windowsHide:true,timeout:30000})
  let html=''
  child.stdout.setEncoding('utf8').on('data',x=>html+=x)
  child.stderr.resume()
  await once(child,'close')
  const title=html.match(/<title>(.*?)<\/title>/)?.[1]||'missing title'
  assert.equal(title,'PASS '+width+'x'+height)
  console.log(title)
  if(process.argv[5]==='http-lan') console.log('PASS non-secure origin: catalog, manifest, diagnostics, journal, OAuth form disabled')
  else console.log('PASS legacy log, duplicate import, browser navigation, local ZIP, restore, log filter/export, settings, updates, image, inert JS, archive, version, ZIP, diff, retrieval, rejection, comparison, package, backup, restore, diagnosis, report, clear')
} finally {
  backend.kill()
  await once(backend,'close')
  server.close()
  await rm(dir,{recursive:true,force:true,maxRetries:5})
}
