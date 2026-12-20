import {createServer} from 'node:http'
import {readFile,mkdtemp,rm} from 'node:fs/promises'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {spawn} from 'node:child_process'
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
  const sample=new File(['private-sample'],'test.yaml')
  pick('old',sample)
  pick('new',new File(['other'],'new.yaml'))
  await click('compare')
  check(el('result').textContent.includes('private-sample'),'comparison')
  pick('pkg',sample)
  await click('verify')
  check(el('pkgout').textContent.includes('test.yaml'),'verification')
  let blob
  URL.createObjectURL=b=>{blob=b;return 'blob:dummy'}
  HTMLAnchorElement.prototype.click=()=>{}
  await click('backup')
  pick('copy',new File([blob],'test.json'))
  el('pkg').value=''
  await click('restore')
  check(await el('pkg').files[0].text()==='private-sample','restore')
  check(el('downloads').children.length===1,'download')
  await click('diag')
  await click('save')
  const report=await blob.text()
  check(report.includes('SHA-256: true') && !report.includes('private-sample'),'report')
  await click('clear')
  check(!el('log').textContent,'clear')
  document.title='PASS'
}
const server=createServer(async(req,res)=>{
  const path=req.url.slice(1)||'index.html'
  if(!['index.html','app.js','drive.js','core.js','smoke.js'].includes(path)){
    res.writeHead(404).end()
    return
  }
  res.setHeader('Content-Type',path.endsWith('.js')?'text/javascript':'text/html')
  if(path==='smoke.js') return res.end('('+smoke+')().catch(e=>document.title="FAIL "+e.message)')
  let source=await readFile(new URL('../ha_deploy/'+path,import.meta.url),'utf8')
  if(path==='index.html') source=source.replace('</body>','<script type="module" src="./smoke.js"></script></body>')
  res.end(source)
})
server.listen(0,'127.0.0.1')
await once(server,'listening')
const dir=await mkdtemp(join(tmpdir(),'ha-browser-'))
try {
  const child=spawn(process.argv[2],['--headless','--disable-background-networking','--no-first-run',
    '--disable-gpu','--user-data-dir='+dir,'--dump-dom','--virtual-time-budget=8000',
    'http://127.0.0.1:'+server.address().port+'/'],{windowsHide:true,timeout:30000})
  let html=''
  child.stdout.setEncoding('utf8').on('data',x=>html+=x)
  child.stderr.resume()
  await once(child,'close')
  assert.equal(html.match(/<title>(.*?)<\/title>/)?.[1],'PASS')
  console.log('PASS browser comparison, package, backup, restore, diagnosis, report, clear')
} finally {
  server.close()
  await rm(dir,{recursive:true,force:true,maxRetries:5})
}
