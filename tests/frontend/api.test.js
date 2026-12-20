import { test } from 'node:test';
import assert from 'node:assert/strict';

// Browser-independent test harness. No real network, sessions or databases.
let invalidated = false;
globalThis.document = {
    documentElement: { dataset: { cloud: 'true' } },
    body: {
        replaceChildren() { invalidated = true; },
        append() {},
    },
    createElement() { return {}; },
};
globalThis.window = { addEventListener() {} };
globalThis.location = { replace() {}, reload() {} };

const session = await import('../../frontend/core/session.js');
const client = await import('../../frontend/core/api.js');
const snapshot = {
    active_space_id: 7,
    spaces: [{ id: 7, kind: 'personal', name: 'Synthetic' }, { id: 8, kind: 'shared', name: 'Shared' }],
};

const response = (body, status = 200) => new Response(JSON.stringify(body), { status });
const init = async () => {
    globalThis.fetch = async (path, options) => {
        assert.equal(options.cache, 'no-store');
        assert.equal(options.credentials, 'same-origin');
        if (path === '/session') return response({ authenticated: true, csrf: 'synthetic-csrf' });
        if (path === '/api/spaces') return response(snapshot);
        assert.fail('Unexpected path: ' + path);
    };
    return session.initializeSession();
};

test('cloud API is fail-closed until a valid server-selected session is loaded', async () => {
    await assert.rejects(client.api('summary'), /Espacio no disponible/);
    globalThis.fetch = async path => path === '/session'
        ? response({ authenticated: true, csrf: 'synthetic-csrf' })
        : response({ active_space_id: 9, spaces: snapshot.spaces });
    await assert.rejects(session.initializeSession(), /Espacio no disponible/);
    assert.equal(session.cloudContext, null);
    await init();
    assert.deepEqual(session.cloudContext, { space: 7, csrf: 'synthetic-csrf', kind: 'personal' });
    assert.ok(Object.isFrozen(session.cloudContext));
});

test('financial request pins space and CSRF, disables cache and releases the pending counter', async () => {
    await init();
    let release;
    globalThis.fetch = (path, options) => {
        assert.equal(path, '/api/summary');
        assert.equal(options.headers.get('X-Space-ID'), '7');
        assert.equal(options.headers.get('X-CSRF-Token'), 'synthetic-csrf');
        assert.equal(options.cache, 'no-store');
        assert.equal(options.credentials, 'same-origin');
        return new Promise(resolve => { release = resolve; });
    };
    const pending = client.api('summary');
    assert.equal(client.cloudPending, 1);
    release(response([{ t: 10 }]));
    assert.deepEqual(await pending, [{ t: 10 }]);
    assert.equal(client.cloudPending, 0);
    globalThis.fetch = async () => { throw Error('Synthetic network error'); };
    await assert.rejects(client.api('summary'), /Synthetic network error/);
    assert.equal(client.cloudPending, 0);
});

test('management requests include the CSRF token without changing the financial context', async () => {
    await init();
    globalThis.fetch = async (path, options) => {
        assert.equal(path, '/api/spaces/members');
        assert.equal(options.headers['X-CSRF-Token'], 'synthetic-csrf');
        assert.equal(options.cache, 'no-store');
        assert.equal(options.credentials, 'same-origin');
        assert.deepEqual(JSON.parse(options.body), { space_id: 7 });
        return response({ role: 'owner' });
    };
    const pending = client.cloudManagementRequest('/api/spaces/members', { space_id: 7 });
    assert.equal(client.cloudManagementPending, 1);
    assert.deepEqual(await pending, { role: 'owner' });
    assert.equal(client.cloudManagementPending, 0);
    assert.equal(session.cloudContext.space, 7);
});

test('space switching blocks new requests and revocation clears the page', async () => {
    await init();
    session.setCloudSwitching(true);
    await assert.rejects(client.api('summary'), /Espacio no disponible/);
    session.setCloudSwitching(false);
    globalThis.fetch = async () => response({ error: 'Forbidden' }, 403);
    await assert.rejects(client.api('summary'), /Acceso no disponible/);
    assert.equal(invalidated, true);
    assert.equal(session.cloudContext, null);
    assert.equal(session.cloudSwitching, true);
    assert.equal(client.cloudPending, 0);
    await assert.rejects(client.api('summary'), /Espacio no disponible/);
});
