/* DOM sintético para ejecutar el JS real sin navegador, paquetes, red o escritura. */
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
class Node {
  constructor(tag = '#text', text = '') { this.tagName = tag.toUpperCase(); this.children = []; this.value = ''; this._text = text; this.attributes = {}; this.style = {}; this.events = {}; this.scrollTop = 0; this.scrollHeight = 1000; this.clientHeight = 100; }
  set textContent(t) { this._text = String(t); this.children = []; }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
  append(...items) { items.forEach(c => { c.parent = this; this.children.push(c); }); }
  replaceChildren(...items) { this._text = ''; this.children = []; this.append(...items); }
  replaceWith(node) { const i = this.parent.children.indexOf(this); this.parent.children[i] = node; node.parent = this.parent; }
  cloneNode() { const n = new Node(this.tagName, this._text); this.children.forEach(c => n.append(c.cloneNode())); return n; }
  setAttribute(k, v) { this.attributes[k] = v; }
  addEventListener(k, fn) { this.events[k] = fn; }
  querySelector(tag) { return this.children.find(c => c.tagName.toLowerCase() === tag) || this.children.map(c => c.querySelector(tag)).find(Boolean); }
  get firstElementChild() { return this.children[0]; }
  contains(node) { return this === node || this.children.some(c => c.contains(node)); }
  focus() { this.focused = true; document.activeElement = this; }
  requestSubmit() { this.submitted = true; }
}
const elements = {}, copies = [], requests = [];
const get = id => elements[id] || (elements[id] = new Node('div'));
get('messages').append(new Node('article', 'welcome'));
get('model-menu').hidden = true;
const document = {createElement: tag => new Node(tag), createTextNode: text => new Node('#text', text), getElementById: get};
let result = input.result;
const context = vm.createContext({document, navigator: {clipboard: {writeText: async t => copies.push(t)}},
  setTimeout: () => 1, clearTimeout: () => {}, AbortController,
  matchMedia: () => ({matches: !!input.mobile, addEventListener() {}}),
  fetch: async (url, options) => { requests.push({url, options});
    return {ok: url !== '/demo/session', status: url === '/demo/session' ? 401 : 200, json: async () =>
      url === '/demo/models' ? (input.catalog || {default_model:'qwen3.5:9b',models:['approved:small'],available:true,version:'synthetic'}) : result}; }});
const script = fs.readFileSync(input.path, 'utf8');
(async () => {
  vm.runInContext(script, context);
  await new Promise(resolve => setImmediate(resolve));
  if (input.mode === 'markdown') {
    context.sample = input.text;
    const tree = vm.runInContext('renderSafeMarkdown(sample)', context);
    console.log(JSON.stringify(tree, (k, v) => k === 'parent' || k === 'events' ? undefined : v));
  } else {
    context.result = result;
    if (input.mode === 'keyboard') {
      let prevented = false;
      get('question').events.keydown({key: 'Enter', shiftKey: input.shift, isComposing: input.composing, preventDefault: () => { prevented = true; }});
      console.log(JSON.stringify({prevented, submitted: !!get('question-form').submitted}));
      return;
    }
    if (input.mode === 'model-menu') {
      vm.runInContext('unlock({csrf_token:"synthetic",expires_in:900,user:{username:"Synthetic Student",role:"student"}})', context);
      get('model-toggle').events.click();
      await new Promise(resolve => setImmediate(resolve));
      const items = get('model-options').children;
      get('model-menu').events.keydown({key:'ArrowDown',target:items[0],preventDefault(){}});
      const moved = document.activeElement === items[items.length > 1 ? 1 : 0];
      get('model-menu').events.keydown({key:'Escape',target:items[0],preventDefault(){}});
      console.log(JSON.stringify({moved,closed:get('model-menu').hidden,
        restored:document.activeElement === get('model-toggle'),count:items.length,status:get('model-status').textContent}));
      return;
    }
    if (input.mode === 'settings-models') {
      vm.runInContext('unlock({csrf_token:"synthetic",expires_in:900,user:{username:"Synthetic Student",role:"student"}})', context);
      const count = get('messages').children.length;
      get('question').value = 'Unsent draft';
      get('messages').scrollTop = 321;
      get('model-menu').hidden = true;
      get('model-toggle').events.click();
      await new Promise(resolve => setImmediate(resolve));
      get('model-options').children[1].events.click();
      get('settings-open').events.click();
      const settings = !get('settings-view').hidden && get('chat-content').hidden;
      await new Promise(resolve => setImmediate(resolve));
      get('settings-back').events.click();
      const preserved = get('question').value === 'Unsent draft' && get('messages').scrollTop === 321 &&
        count === get('messages').children.length;
      const chosen = get('model-toggle').textContent;
      get('question').value = 'Synthetic question'; get('ra').value = 'RA4';
      await get('question-form').events.submit({preventDefault(){}});
      console.log(JSON.stringify({settings,preserved,chosen,returned:get('settings-view').hidden,
        requests}));
      return;
    }
    if (input.mode === 'sidebar-controls') {
      const openHidden = get('sidebar-toggle').hidden;
      get('sidebar-close').events.click();
      const foldedVisible = !get('sidebar-toggle').hidden;
      get('sidebar-toggle').events.click();
      console.log(JSON.stringify({openHidden,foldedVisible,openHiddenAgain:get('sidebar-toggle').hidden}));
      return;
    }
    if (input.mode === 'drawer') {
      get('sidebar-toggle').events.click();
      const shown = !get('sidebar-backdrop').hidden;
      get('workspace').events.keydown({key:'Escape',target:get('sidebar-close'),preventDefault(){}});
      const escaped = get('workspace').attributes['data-sidebar'] === 'closed';
      get('sidebar-toggle').events.click();
      get('sidebar-backdrop').events.click();
      console.log(JSON.stringify({shown,escaped,closed:get('sidebar-backdrop').hidden,
        focus:document.activeElement === get('sidebar-toggle')}));
      return;
    }
    if (input.mode === 'menu') {
      get('profile-menu').hidden = true;
      get('profile-toggle').events.click();
      const opened = !get('profile-menu').hidden;
      get('profile-menu').events.keydown({key:'ArrowDown',target:get('profile-open'),preventDefault(){}});
      const arrowFocus = document.activeElement === get('settings-open');
      get('workspace').events.keydown({key:'Escape',target:get('settings-open'),preventDefault(){}});
      console.log(JSON.stringify({opened,arrowFocus,closed:get('profile-menu').hidden,
        restored:document.activeElement === get('profile-toggle')}));
      return;
    }
    if (input.mode === 'navigation') {
      vm.runInContext('unlock({csrf_token:"synthetic",expires_in:900,user:{username:"Synthetic Student"}})', context);
      const before = get('messages').children.length;
      get('sidebar-toggle').events.click();
      const closed = get('workspace').attributes['data-sidebar'];
      get('sidebar-toggle').events.click();
      get('new-chat').events.click();
      get('settings-open').events.click();
      console.log(JSON.stringify({before, after: get('messages').children.length,
        closed, expanded: get('sidebar-toggle').attributes['aria-expanded'],
        teachers: get('teachers').children.map(n => ({disabled:!!n.disabled,text:n.textContent})),
        name:get('user-name').textContent, settingsActive:!get('settings-view').hidden,
        dialogHidden:get('details-panel').hidden, requests}));
      return;
    }
    if (input.mode === 'ask') {
      vm.runInContext('unlock({csrf_token:"synthetic",expires_in:900,user:{username:"Synthetic Student"}})', context);
      get('question').value = input.question;
      get('ra').value = input.ra;
      get('language').value = input.language;
      await get('question-form').events.submit({preventDefault(){}});
      console.log(JSON.stringify({requests, disabled:get('send').disabled,
        text:get('messages').textContent}));
      return;
    }
    get('messages').scrollTop = input.scrollTop || 0;
    vm.runInContext('renderAnswer(result)', context);
    const bubble = get('messages').children.at(-1).children.at(-1);
    const copy = bubble.children.find(n => n.className === 'button copy-answer');
    if (copy) await copy.events.click();
    console.log(JSON.stringify({tree: bubble, scrollTop: get('messages').scrollTop, copies, requests},
      (k, v) => k === 'parent' || k === 'events' ? undefined : v));
  }
})();
