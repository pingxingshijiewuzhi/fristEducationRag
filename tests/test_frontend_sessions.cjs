const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const SessionStore = require('../static/session-store.js');

function storage() {
    const data = new Map();
    return {getItem: key => data.get(key), setItem: (key, value) => data.set(key, value)};
}

// Run the actual page controller with a small DOM and API adapter, without models/databases.
function page(saved = storage()) {
    class Element {
        constructor() { this.children = []; this.events = {}; this.style = {}; this.value = ''; }
        set innerHTML(value) { this.html = value; this.children = []; }
        get innerHTML() { return this.html || ''; }
        appendChild(child) { this.children.push(child); child.parentNode = this; }
        append(...children) { children.forEach(child => this.appendChild(child)); }
        replaceChildren() { this.children = []; }
        removeChild(child) { this.children = this.children.filter(c => c !== child); child.parentNode = null; }
        setAttribute(key, value) { this[key] = value; }
        addEventListener(key, handler) { this.events[key] = handler; }
    }
    const elements = new Map();
    const events = {};
    const calls = [];
    const histories = {};
    let sequence = 0;
    let fail = false;
    let holdQuery;
    const context = vm.createContext({
        SessionStore, console, marked: {parse: value => value},
        window: {localStorage: saved, confirm: () => true},
        document: {
            getElementById(id) {
                if (!elements.has(id)) elements.set(id, new Element());
                return elements.get(id);
            },
            createElement: () => new Element(),
            addEventListener: (event, handler) => { events[event] = handler; }
        },
        fetch: async (url, options = {}) => {
            calls.push({url, options});
            if (fail) throw new Error('offline');
            let data;
            if (url === '/api/sources') data = {sources: ['ai']};
            else if (url === '/api/create_session') data = {session_id: `session-${++sequence}`};
            else if (url === '/api/query') {
                const request = JSON.parse(options.body);
                if (holdQuery) await holdQuery;
                histories[request.session_id] = [{question: request.query, answer: 'answer'}];
                data = {answer: 'answer', is_streaming: false};
            } else {
                const id = url.split('/').pop();
                if (options.method === 'DELETE') histories[id] = [];
                data = {history: histories[id] || []};
            }
            return {ok: true, json: async () => data};
        }
    });
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../static/chat.js'), 'utf8'), context);
    return {
        start: () => events.DOMContentLoaded(),
        run: code => vm.runInContext(code, context),
        elements, histories, calls, saved,
        offline: () => { fail = true; },
        pauseQuery: promise => { holdQuery = promise; }
    };
}

test('new sessions preserve previous entries; switching and refresh restore selection and messages', async () => {
    const p = page();
    await p.start();
    p.histories['session-1'] = [{question: 'Ubuntu Selenium', answer: 'Install instructions'}];
    await p.run('createNewSession()');
    assert.equal(p.elements.get('historyList').children.length, 2);
    await p.run("switchSession('session-1')");
    assert.equal(p.elements.get('chatHistory').children[0].children[0].innerHTML, 'Ubuntu Selenium');
    assert.equal(p.elements.get('historyList').children[1]['aria-current'], 'true');
    const refreshed = page(p.saved);
    refreshed.histories['session-1'] = p.histories['session-1'];
    await refreshed.start();
    assert.equal(refreshed.run('currentSessionId'), 'session-1');
    assert.equal(refreshed.elements.get('historyList').children.length, 2);
    assert.equal(refreshed.calls.filter(c => c.url === '/api/create_session').length, 0);
});

test('clear affects only selected conversation and preserves all session entries', async () => {
    const p = page();
    await p.start();
    p.histories['session-1'] = [{question: 'keep', answer: 'keep'}];
    await p.run('createNewSession()');
    p.histories['session-2'] = [{question: 'clear', answer: 'clear'}];
    await p.run('clearHistory()');
    assert.equal(p.histories['session-1'].length, 1);
    assert.equal(p.histories['session-2'].length, 0);
    assert.equal(p.elements.get('historyList').children.length, 2);
});

test('API failures preserve registry and active selection', async () => {
    const p = page();
    await p.start();
    await p.run('createNewSession()');
    p.offline();
    await p.run('createNewSession()');
    assert.equal(p.run('currentSessionId'), 'session-2');
    await p.run("switchSession('session-1')");
    assert.equal(p.elements.get('historyList').children.length, 2);
    assert.match(p.elements.get('historyStatus').textContent, /加载失败/);
    await p.run('clearHistory()');
    assert.equal(p.elements.get('historyList').children.length, 2);
});

test('pending answer cannot switch or create sessions, and answer updates original session', async () => {
    const p = page();
    await p.start();
    await p.run('createNewSession()');
    let release;
    p.pauseQuery(new Promise(resolve => { release = resolve; }));
    p.elements.get('chatInput').value = 'My question';
    const sending = p.run('sendMessage()');
    assert.equal(p.elements.get('newSessionBtn').disabled, true);
    await p.run("switchSession('session-1')");
    await p.run('createNewSession()');
    assert.equal(p.run('currentSessionId'), 'session-2');
    release();
    await sending;
    assert.equal(p.elements.get('historyList').children.length, 2);
    assert.equal(p.elements.get('historyList').children[0].children[0].textContent, 'My question');
    assert.equal(p.elements.get('newSessionBtn').disabled, false);
});

test('denied or malformed browser storage does not prevent creating sessions', () => {
    for (const saved of [null, {getItem: () => '{bad json', setItem: () => { throw new Error('quota'); }}]) {
        const store = new SessionStore(saved);
        store.add('session-1');
        store.add('session-2');
        assert.equal(store.sessions.length, 2);
        assert.equal(store.unavailable, true);
    }
});
