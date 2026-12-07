import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';
import childProcess from 'node:child_process';
import filesystem from 'node:fs/promises';
import {syncBuiltinESMExports} from 'node:module';
import {test, mock} from 'node:test';

test('simulation launches only on POST and shutdown wins over an unfinished launcher', async () => {
  const children = [];
  mock.method(childProcess, 'spawn', (file, args) => {
    const child = new EventEmitter();
    child.stdout = new EventEmitter();
    child.stderr = new EventEmitter();
    child.kill = () => {};
    children.push({file, args, child});
    return child;
  });
  mock.method(filesystem, 'readdir', async () => [{name:'test-map', isDirectory:() => true}]);
  mock.method(filesystem, 'stat', async () => ({isFile:() => true}));
  mock.method(filesystem, 'readFile', async () => { throw Error('No running simulation'); });
  syncBuiltinESMExports();
  const {simulationApi} = await import('../web_viewer/simulation.mjs');
  async function request(method, query='', origin='http://localhost:8767') {
    let code, data;
    await simulationApi({method, headers:{origin}}, {
      writeHead(status) { code = status; },
      end(body) { data = JSON.parse(body); },
    }, new URL('http://localhost:8767/api/simulation' + query), 8767);
    return {code, ...data};
  }
  try {
    assert.equal((await request('GET')).maps[0].id, '../maps/test-map');
    assert.equal(children.length, 0);
    assert.equal((await request('POST', '?map=../maps/test-map&mode=minimal', 'https://elsewhere.test')).code, 403);
    assert.equal(children.length, 0);
    assert.equal((await request('POST', '?map=../maps/test-map&mode=minimal')).code, 202);
    assert.deepEqual(children[0].args.slice(-2), ['../maps/test-map', 'minimal']);
    assert.equal((await request('POST', '?map=../maps/test-map&mode=minimal')).code, 409);
    assert.equal((await request('POST', '?action=stop')).code, 202);
    assert.equal((await request('POST', '?action=drive')).code, 409);
    children[0].child.emit('close', 0);
    assert.equal((await request('GET')).job.state, 'stopping');
    children[1].child.emit('close', 0);
    assert.equal((await request('GET')).job.state, 'stopped');
    assert.equal(children.length, 2);
  } finally {
    mock.restoreAll();
    syncBuiltinESMExports();
  }
});
