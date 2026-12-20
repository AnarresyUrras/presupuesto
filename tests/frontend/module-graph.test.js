import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

test('all static event handlers have exactly one binding and module imports resolve', async () => {
    const html = readFileSync(new URL('../../index.html', import.meta.url), 'utf8');
    const markers = [...html.matchAll(/data-handler-[a-z]+="\d+"/g)].map(match => match[0]);
    assert.equal(new Set(markers).size, markers.length);
    const bound = [];
    globalThis.document = {
        documentElement: { dataset: {} },
        addEventListener() {},
        querySelector(selector) {
            assert.ok(markers.includes(selector.slice(1, -1)), selector);
            return { addEventListener() { bound.push(selector.slice(1, -1)); } };
        },
    };
    const { bindEvents } = await import('../../frontend/events.js');
    bindEvents();
    assert.deepEqual(bound.sort(), markers.sort());
    assert.equal(typeof globalThis.api, 'undefined');
    assert.equal(typeof globalThis.tab, 'undefined');
});
