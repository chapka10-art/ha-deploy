import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

const read = name => readFileSync(new URL('../ha_deploy/'+name,import.meta.url),'utf8')
test('release metadata and minimal add-on options',()=>{
  const yaml=read('config.yaml')
  assert.match(yaml,/^slug: ha_deploy$/m)
  assert.match(yaml,/^version: '0\.3\.0'$/m)
  assert.deepEqual([...yaml.matchAll(/^(\w+):/gm)].map(m=>m[1]).sort(),
    ['name','version','slug','description','arch','startup','boot','ingress','ingress_port','panel_icon'].sort())
  const docker=read('Dockerfile')
  assert.match(docker,/^USER 65534:65534$/m)
  assert.match(docker,/^COPY index.html app.js core.js drive.js \/app\/$/m)
  assert.match(read('index.html'),/connect-src https:\/\/www.googleapis.com;/)
  for(const name of ['app.js','core.js','drive.js'])
    assert.doesNotMatch(read(name),/\/config\/|\/dev\/|supervisor|\/api\/|innerHTML|eval\(/i)
})
