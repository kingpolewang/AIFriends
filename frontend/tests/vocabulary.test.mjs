import assert from 'node:assert/strict'
import test from 'node:test'
import {readFileSync} from 'node:fs'
import {parse, compileScript} from '@vue/compiler-sfc'
import {createRenderer, h, nextTick} from 'vue'
import {useVocabularyRoom} from '../src/js/utils/vocabulary_room.js'

globalThis.document = {
  hidden: false, activeElement: null,
  documentElement: { classList: { toggle() {}, remove() {} } },
}
const listeners = new Map()
globalThis.window = {
  addEventListener(name, listener) {
    if (!listeners.has(name)) listeners.set(name, new Set())
    listeners.get(name).add(listener)
  },
  removeEventListener(name, listener) { listeners.get(name)?.delete(listener) },
}
function press(key, code = '') {
  const event = {key, code, defaultPrevented: false, preventDefault() { this.defaultPrevented = true }}
  for (const listener of listeners.get('keydown') || []) listener(event)
}
const settle = async () => {await nextTick(); await new Promise(resolve => setTimeout(resolve, 5)); await nextTick()}
function mount(component) {
  const root = {children: []}
  const all=(node=root)=>[node,...(node.children||[]).flatMap(all)]
  function insert(node, parent, anchor) {
    if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1)
    node.parent = parent
    const index = anchor ? parent.children.indexOf(anchor) : -1
    if (index < 0) parent.children.push(node)
    else parent.children.splice(index, 0, node)
  }
  const renderer = createRenderer({createElement: tag => ({tag,tagName:tag.toUpperCase(),props:{},children:[],addEventListener(){},removeEventListener(){},value:'',
    get options(){return all(this).filter(node=>node.tag==='option')},
  }), createText:text=>({text}), createComment:text=>({text}),
    setText:(node,text)=>node.text=text, setElementText:(node,text)=>node.text=text, parentNode:node=>node.parent,
    nextSibling:node=>node.parent?.children[node.parent.children.indexOf(node)+1] || null,
    patchProp(node,key,old,value){node.props[key]=value;if(key==='value')node.value=value},
    insert,
    insertStaticContent(content, parent, anchor) {
      const node = {staticContent: content}
      insert(node, parent, anchor)
      return [node, node]
    },
    remove(node){node.parent?.children.splice(node.parent.children.indexOf(node),1)},
  })
  const app=renderer.createApp(component);app.mount(root)
  const text=node=>[node.text || '',...(node.children || []).map(text)].join('').trim()
  return {app, all, text, button:label=>all().find(node=>node.tag==='button'&&text(node)===label)}
}
function compileView(name) {
  const {descriptor} = parse(readFileSync(new URL(`../src/views/vocabulary/${name}.vue`, import.meta.url), 'utf8'))
  return compileScript(descriptor, {id:name, inlineTemplate:true}).content
    .replace(/from (['"])vue\1/g, `from ${JSON.stringify(import.meta.resolve('vue'))}`)
}
const code=compileView('VocabularyIndex')
  .replace(/import (VocabularyBattle|VocabularyBoss|VocabularySprint) from [^\n]+/g, 'const $1 = {render: () => null}')
  .replace(/import (VocabularyTreasure|VocabularyTrain) from [^\n]+/g, (_, name) =>
    `import ${name} from ${JSON.stringify(`data:text/javascript,${encodeURIComponent(compileView(name))}`)}`)
  .replace(/import \{useMusicStore\} from [^\n]+/,'const useMusicStore=()=>({showDetails:false})')
  .replace(/import \{useRoute, useRouter\} from [^\n]+/,'const useRoute=()=>({query:{}}),useRouter=()=>({async replace(){}})')
const Page=(await import(`data:text/javascript,${encodeURIComponent(code)}`)).default
const gameRoom=(revision=1)=>({id:1,code:'ABCD2345',owner_id:1,name:'词汇小队',mode:'sprint',state:'waiting',rounds:5,seconds:25,game_id:'game-1',round_index:0,revision,review:[],answers:[],players:[{id:1,name:'队长',ready:true,online:true,combo:0,score:0}]})
const question=()=>({cards:[{id:10,term:'validate',part_of_speech:'v.'}],choices:[{id:0,text:'验证；认可'},{id:1,text:'收缩'},{id:2,text:'流动性'},{id:3,text:'干扰'}],deadline:new Date(Date.now()+25000).toISOString(),revealing:false})

test('room synchronization rejects stale polls, retains treasure progress in deltas and stops on unmount',async()=>{
  let game,resolveRead,resolveWrite,writes=0
  const api={get:()=>new Promise(resolve=>resolveRead=resolve),post:()=>{writes++;return new Promise(resolve=>resolveWrite=resolve)}}
  const view=mount({setup(){game=useVocabularyRoom(api);return()=>h('div')}})
  try {
    const create=game.request('/rooms/',{},'post',true);resolveWrite({data:{room:gameRoom()}});await create
    const poll=game.poll();const answer=game.request('/answer/',{})
    await game.request('/answer/',{});assert.equal(writes,2)
    const snapshot = gameRoom(3)
    snapshot.players[0].gems = 5
    resolveWrite({data:{room:{...snapshot,state:'playing',question:question()}}});await answer
    resolveRead({data:{room:gameRoom(2)}});await poll
    assert.equal(game.room.value.revision,3);assert.equal(game.room.value.state,'playing')
    const delta = game.poll()
    resolveRead({data:{room:{unchanged:true, revision:3, players: [{id:1, online:false}]}}});await delta
    assert.equal(game.room.value.players[0].gems,5);assert.equal(game.room.value.players[0].online,false)
    const pending=game.poll();view.app.unmount();resolveRead({data:{room:gameRoom(50)}});await pending
    assert.equal(game.room.value,null)
  } finally {if(game.room.value)view.app.unmount()}
})

test('vocabulary page submits the selected mode and uses server feedback instead of client grading',async()=>{
  const calls=[];let current=gameRoom()
  globalThis.__musicUser={id:1}
  globalThis.__musicApi={async get(url){return {data:url.includes('catalog')?{total:280,stats:{},categories:[]}:url.includes('words')?{words:[],has_more:false}:{rooms:[]}}},
    async post(url,payload){calls.push({url,payload});if(url.endsWith('/control/')) current={...current,revision:2,state:'playing',question:question()};
      else if(url.endsWith('/answers/')) current={...current,revision:3,answers:[{word_id:10,choice_id:0,correct:false,points:0}],review:[{id:10,term:'validate',translation:'服务器返回的释义',hint:'根据语境理解'}]};
      return {data:{room:structuredClone(current)}}}}
  const view=mount(Page)
  try {
    await settle();view.button('单人开练 →').props.onClick();await settle()
    assert.equal(calls[0].payload.is_public,false);assert.equal(calls[0].payload.mode,'sprint')
    assert.ok(view.all().some(node=>node.tag==='h2'&&node.text==='validate'))
    view.all().find(node=>String(node.props?.class).includes('vocab-options')).children.find(node=>node.tag==='button').props.onClick();await settle()
    assert.equal(calls.at(-1).payload.choice_id,0);assert.equal(calls.at(-1).payload.word_id,10)
    assert.ok(view.all().some(node=>node.tag==='p'&&node.text==='服务器返回的释义'))
    assert.equal(view.all().find(node=>String(node.props?.class).includes('vocab-options')).children.find(node=>node.tag==='button').props.disabled,true)
  } finally {view.app.unmount()}
})

test('pairs require an initial English selection and advance the cursor after a marked match',async()=>{
  const calls=[];let current={...gameRoom(),mode:'pairs',seconds:60}
  const cards=[{id:10,term:'validate'},{id:11,term:'grid'},{id:12,term:'relish'},{id:13,term:'scam'}]
  globalThis.__musicUser={id:1}
  globalThis.__musicApi={
    async get(url){return {data:url.includes('catalog')?{total:280,stats:{},categories:[]}:{rooms:[]}}},
    async post(url,payload){
      calls.push({url,payload})
      if(url.endsWith('/control/')) current={...current,revision:2,state:'playing',question:{...question(),cards}}
      if(url.endsWith('/answers/')) current={...current,revision:3,answers:[{word_id:11,choice_id:0,correct:true,points:100}]}
      return {data:{room:structuredClone(current)}}
    },
  }
  const view=mount(Page)
  try {
    await settle();view.all().find(node=>node.tag==='button'&&String(node.props.class).includes('mode-pairs')).props.onClick();await settle()
    view.button('单人开练 →').props.onClick();await settle()
    assert.equal(calls[0].payload.mode,'pairs');assert.equal(calls[0].payload.seconds,60)
    const choice=view.all().find(node=>node.props?.['aria-keyshortcuts']==='1');assert.equal(choice.props.disabled,true)
    press('b'); await settle(); assert.equal(choice.props.disabled,false)
    press('1'); await settle(); assert.equal(calls.at(-1).payload.word_id,11)
    assert.equal(choice.props['data-pair'], 'B')
    assert.equal(choice.props.disabled, true)
    assert.equal(view.all().find(node => node.props?.['aria-keyshortcuts'] === 'A').props['aria-pressed'], true)
    assert.equal(view.all().find(node => node.props?.['aria-keyshortcuts'] === '2').props.disabled, false)
  } finally {view.app.unmount()}
})

test('correct-answer receipt stays visible while the next question is already playable', async () => {
  const receipt = { word_id: 10, choice_id: 0, correct: true, points: 119 }
  let current = { ...gameRoom(), state: 'playing', question: question() }
  globalThis.__musicUser = { id: 1 }
  globalThis.__musicApi = {
    async get(url) { return { data: url.includes('catalog') ? { total: 280, stats: {}, categories: [] } : { rooms: [] } } },
    async post(url) {
      if (url.endsWith('/answers/')) {
        current = { ...current, revision: 2, round_index: 1,
          question: { ...question(), cards: [{ id: 11, term: 'relish', part_of_speech: 'v.' }] } }
        return { data: { room: current, answer: receipt } }
      }
      return { data: { room: current } }
    },
  }
  const view = mount(Page)
  try {
    await settle()
    view.button('单人开练 →').props.onClick()
    await settle()
    press('1')
    await settle()
    assert.ok(view.all().some(node => node.tag === 'h2' && node.text === 'relish'))
    const feedback = view.all().find(node => String(node.props?.class).includes('vocab-previous-answer'))
    assert.ok(view.text(feedback).includes('+119 分'))
    assert.equal(view.all().find(node => node.props?.['aria-keyshortcuts'] === '1').props.disabled, false)
  } finally { view.app.unmount() }
})

test('a live sprint separates the scene and quiz and takes no extra space for rules', async () => {
  const current = { ...gameRoom(), state: 'playing', sprint: { correct: 1, wrong: 0 }, question: question() }
  globalThis.__musicUser = { id: 1 }
  globalThis.__musicApi = {
    async get(url) { return { data: url.includes('catalog') ? { total: 280, stats: {}, categories: [] } : { rooms: [] } } },
    async post() { return { data: { room: current } } },
  }
  const view = mount(Page)
  try {
    await settle()
    view.button('单人开练 →').props.onClick()
    await settle()
    const scene = view.all().find(node => node.props?.['aria-label'] === '渡河画面')
    const quiz = view.all().find(node => node.props?.['aria-label'] === '答题区')
    const rules = view.all().find(node => node.tag === 'details' && String(node.props.class).includes('vocab-game-rules'))
    assert.equal(scene.parent, quiz.parent)
    assert.equal(rules, undefined)
    assert.equal(view.all().filter(node => node.tag === 'header' && String(node.props.class).includes('vocab-room-bar')).length, 1)
    view.button('退出专注').props.onClick()
    await settle()
    assert.ok(view.button('专注模式'))
    assert.ok(view.all().some(node => node.tag === 'h2' && node.text === 'validate'))
  } finally { view.app.unmount() }
})

test('treasure sends one route and answer, then restores a neutral route next round', async () => {
  const calls = []
  const progress = {hp: 5, max_hp: 5, gems: 0, goal: 7, paths: [
    {id:'supply',reward:1,heal:2,damage:1}, {id:'trail',reward:2,heal:0,damage:1}, {id:'deep',reward:3,heal:0,damage:2},
  ]}
  let current = { ...gameRoom(), mode: 'treasure', state: 'playing', question: question(), treasure: progress }
  globalThis.__musicUser = { id: 1 }
  globalThis.__musicApi = {
    async get(url) { return { data: url.includes('catalog') ? { total: 280, stats: {}, categories: [] } : { rooms: [] } } },
    async post(url, payload) {
      calls.push({url, payload})
      if (!url.endsWith('/answers/')) return {data: {room: current}}
      const answer = {word_id: 10, choice_id: payload.choice_id, path: payload.path, correct: payload.round_index === 0, points: payload.round_index === 0 ? 128 : 0}
      current = answer.correct
        ? {...current, revision: 2, round_index: 1, question: question(), treasure: {...progress, gems:3,
          last_move:{round_index:0,path:'deep',correct:true,gems_delta:3,hp_delta:0,rescued:false}}}
        : {...current, revision: 3, question: {...question(), revealing: true}, answers: [answer],
          review: [{id: 10, term: 'validate', translation: '验证；认可', correct_choice_id: 0}]}
      return {data: {room: current, answer}}
    },
  }
  const view = mount(Page)
  const target = id => view.all().find(node => node.props?.['data-treasure-choice'] === id)
  const path = id => view.all().find(node => node.props?.['data-treasure-path'] === id)
  try {
    await settle()
    assert.equal(view.button('星轨射击'), undefined)
    view.button('◇迷雾寻宝').props.onClick()
    await settle()
    view.button('单人开练 →').props.onClick()
    await settle()
    assert.equal(calls[0].payload.mode, 'treasure')
    assert.ok(view.button('退出专注'))
    assert.equal(path('trail').props['aria-pressed'], true)
    press('e'); await settle()
    assert.equal(path('deep').props['aria-pressed'], true)
    assert.equal(calls.length, 1)
    press('2')
    press('2')
    await settle()
    assert.deepEqual(calls.slice(1).map(call => call.payload), [{game_id: 'game-1', round_index: 0, word_id: 10, choice_id: 1, path:'deep'}])
    assert.ok(view.all().some(node => node.text === '找到宝藏 · 宝石 +3'))
    assert.ok(!target(1).props.class.includes('treasure-right'))
    assert.equal(path('trail').props['aria-pressed'], true)
    assert.equal(target(1).props.disabled, false)
    path('supply').props.onClick()
    target(3).props.onClick()
    await settle()
    assert.equal(calls.at(-1).payload.round_index, 1)
    assert.equal(calls.at(-1).payload.choice_id, 3)
    assert.equal(calls.at(-1).payload.path, 'supply')
    assert.ok(target(0).props.class.includes('treasure-right'))
    assert.ok(target(3).props.class.includes('treasure-wrong'))
  } finally { view.app.unmount() }
})

test('train spends a signal on one platform and can answer the next cargo immediately', async () => {
  const calls = []
  let current = {
    ...gameRoom(), mode: 'train', state: 'playing', solo_practice: true, rounds: 3, round_index: 1, question: question(),
    train: {distance: 2, goal: 5, cleared: false, correct: 1, wrong: 0, streak: 1,
      signals: 1, eliminated_choice_id: null, last_move: null},
  }
  globalThis.__musicUser = {id: 1}
  globalThis.__musicApi = {
    async get(url) {
      return {data: url.includes('catalog') ? {total: 280, stats: {}, categories: []} : {rooms: []}}
    },
    async post(url, payload) {
      calls.push({url, payload})
      if (payload.action === 'train_hint') {
        current = {...current, revision: 2, train: {...current.train, signals: 0, eliminated_choice_id: 1}}
      }
      if (url.endsWith('/answers/')) {
        const answer = {word_id: payload.word_id, choice_id: payload.choice_id, correct: true, points: 118}
        const {round_index: round, revision, train} = current
        const finished = round + 1 === current.rounds
        const delta = finished ? 3 : 2
        const nextQuestion = question()
        nextQuestion.cards[0] = {id: 11, term: 'relish', part_of_speech: 'v.'}
        nextQuestion.choices[1] = {id: 1, text: '喜爱'}
        current = {...current, revision: revision + 1, round_index: round + 1, state: finished ? 'finished' : 'playing',
          question: finished ? null : nextQuestion, summary: finished ? {correct: 3, answered: 3} : undefined,
          train: {...train, distance: train.distance + delta, correct: train.correct + 1, streak: train.streak + 1,
            signals: Number(finished), cleared: finished, eliminated_choice_id: null,
            last_move: {round_index: round, correct: true, distance_delta: delta, express: finished}}}
        return {data: {room: current, answer}}
      }
      return {data: {room: current}}
    },
  }
  const view = mount(Page)
  const platforms = () => view.all().filter(node => node.props?.['data-train-choice'] !== undefined)
  const hint = () => view.all().find(node => node.props?.['data-train-hint'] !== undefined)
  const distance = () => Number(view.all().find(node => node.props?.['data-train-distance'] !== undefined).props['data-train-distance'])
  try {
    await settle()
    view.all().find(node => node.tag === 'button' && node.props.class?.includes('mode-train')).props.onClick()
    await settle()
    view.button('单人开练 →').props.onClick()
    await settle()
    assert.equal(calls[0].payload.mode, 'train')
    assert.equal(platforms().length, 4)
    assert.equal(hint().props.disabled, false)
    hint().props.onClick()
    await settle()
    assert.deepEqual(calls[1], {url: '/api/vocabulary/rooms/1/control/',
      payload: {action: 'train_hint', game_id: 'game-1', round_index: 1}})
    assert.deepEqual(platforms().filter(node => node.props.disabled).map(node => Number(node.props['data-train-choice'])), [1])
    press('2'); press('h')
    await settle()
    assert.equal(calls.length, 2)
    press('1'); press('1')
    await settle()
    assert.deepEqual(calls.slice(2), [{url: '/api/vocabulary/rooms/1/answers/',
      payload: {game_id: 'game-1', round_index: 1, word_id: 10, choice_id: 0}}])
    assert.ok(view.all().some(node => node.tag === 'h2' && node.text === 'relish'))
    assert.equal(distance(), 4)
    assert.ok(platforms().every(node => !node.props.disabled))
    press('2')
    await settle()
    assert.deepEqual(calls.at(-1).payload, {game_id: 'game-1', round_index: 2, word_id: 11, choice_id: 1})
    assert.equal(distance(), 7)
    assert.equal(platforms().length, 0)
    assert.equal(hint(), undefined)
    assert.ok(view.button('再来一局'))
    press('2'); press('h')
    assert.equal(calls.length, 4)
  } finally { view.app.unmount() }
})

test('puzzle allows reordering chosen fragments without deleting and re-entering them', async () => {
  const calls = []
  const current = {...gameRoom(), mode: 'puzzle', state: 'playing', seconds: 35,
    question: {...question(), choices: [], puzzle:{size:2, pieces:[{id:0,text:'受益'},{id:2,text:'从中'},{id:1,text:'损失'}]}}}
  globalThis.__musicUser = {id:1}
  globalThis.__musicApi = {
    async get(url) {return {data:url.includes('catalog')?{total:280,stats:{},categories:[]}:{rooms:[]}}},
    async post(url,payload) {calls.push({url,payload}); return {data:{room:current}}},
  }
  const view = mount(Page)
  try {
    await settle()
    view.all().find(node => node.props?.class?.includes('mode-puzzle')).props.onClick()
    await settle()
    view.button('单人开练 →').props.onClick()
    await settle()
    press('1'); press('2'); await settle()
    assert.equal(view.button('左移').props.disabled, false)
    view.button('左移').props.onClick()
    await settle()
    assert.equal(view.button('右移').props.disabled, false)
    view.button('提交释义').props.onClick()
    await settle()
    assert.deepEqual(calls.at(-1).payload.piece_ids, [2, 0])
  } finally {view.app.unmount()}
})
