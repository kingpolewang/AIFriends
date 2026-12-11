import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import test from 'node:test'
import {compileScript,parse} from '@vue/compiler-sfc'
import {createRenderer,h,nextTick,reactive} from 'vue'

globalThis.document={activeElement:null}
globalThis.__workspaceH=h
const code=compileScript(parse(readFileSync(new URL('../src/views/friend/FriendIndex.vue',import.meta.url),'utf8')).descriptor,{id:'workspace-test',inlineTemplate:true}).content
  .replace(/from (["'])vue\1/g,`from ${JSON.stringify(import.meta.resolve('vue'))}`)
  .replace(/import \{ useRoute, useRouter \} from [^\n]+/,'const useRoute=()=>globalThis.__workspaceRoute,useRouter=()=>globalThis.__workspaceRouter')
  .replace(/import \{ useMusicStore \} from [^\n]+/,'const useMusicStore=()=>({current:null})')
  .replace(/import ChatField from [^\n]+/,`const ChatField={props:['friend','embedded'],setup(props,{expose}){expose({forgetConversation:id=>globalThis.__forgotten.push(id)});return ()=>globalThis.__workspaceH('section',{'aria-label':'test-chat',friendId:props.friend?.id},props.friend?.character.name || '空会话')}}`)
const Workspace=(await import(`data:text/javascript,${encodeURIComponent(code)}`)).default
const settle=async(ms=5)=>{await new Promise(resolve=>setTimeout(resolve,ms));await nextTick()}

function mount(){
  const root={children:[]}
  const renderer=createRenderer({createElement:tag=>({tag,props:{},style:{},children:[],value:'',addEventListener(){},removeEventListener(){}}),createText:text=>({text}),createComment:text=>({text}),
    setText:(node,text)=>node.text=text,setElementText:(node,text)=>node.text=text,parentNode:node=>node.parent,nextSibling:()=>null,
    patchProp(node,key,old,value){node.props[key]=value;if(key==='value')node.value=value},
    insert(node,parent,anchor){if(node.parent)node.parent.children.splice(node.parent.children.indexOf(node),1);node.parent=parent;const index=anchor?parent.children.indexOf(anchor):-1;if(index<0)parent.children.push(node);else parent.children.splice(index,0,node)},
    remove(node){if(node.parent)node.parent.children.splice(node.parent.children.indexOf(node),1)},
  })
  const app=renderer.createApp(Workspace);app.component('RouterLink',{render(){return h('a',{},this.$slots.default?.())}});app.mount(root)
  const all=(node=root)=>[node,...(node.children||[]).flatMap(all)]
  return {app,all,button:label=>all().find(node=>node.props?.['aria-label']===label),chat:()=>all().find(node=>node.props?.['aria-label']==='test-chat')}
}

test('friend workspace selects conversations inline, protects search composition and keeps an open chat through filtering',async()=>{
  const calls=[]
  globalThis.__forgotten=[];globalThis.__workspaceRoute=reactive({name:'friend-index',params:{},query:{}})
  globalThis.__workspaceRouter={async replace(target){globalThis.__workspaceRoute.query=target.query}}
  const friends=[{id:1,character:{name:'小夏',profile:'温柔的朋友'}},{id:2,character:{name:'阿澄',profile:'喜欢音乐'}}]
  globalThis.__musicApi={async get(url,options){calls.push(options.params.q);return {data:{result:'success',friends:options.params.q?[]:friends,has_more:false}}}}
  const view=mount()
  try {
    await settle();assert.equal(view.chat().props.friendId,1);assert.equal(view.all().some(node=>node.tag==='dialog'),false)
    view.button('与阿澄聊天').props.onClick();await settle();assert.equal(view.chat().props.friendId,2)
    const search=view.all().find(node=>node.props?.['aria-label']==='搜索好友')
    search.props.onCompositionstart();search.props['onUpdate:modelValue']('无匹配');search.props.onInput({isComposing:true});await settle(320)
    assert.equal(calls.length,1)
    search.props.onCompositionend({isComposing:false});await settle(320)
    assert.deepEqual(calls,['','无匹配']);assert.equal(view.chat().props.friendId,2)
  } finally {view.app.unmount()}
})

test('removing the selected friend clears its cached conversation and leaves the chooser available',async()=>{
  globalThis.__forgotten=[];globalThis.__workspaceRoute=reactive({name:'friend-index',params:{},query:{}})
  globalThis.__workspaceRouter={async replace(){}}
  const previousConfirm=globalThis.confirm;globalThis.confirm=()=>true
  globalThis.__musicApi={async get(){return {data:{result:'success',friends:[{id:1,character:{name:'小夏',profile:''}}],has_more:false}}},async post(){return {data:{result:'success'}}}}
  const view=mount()
  try {
    await settle();await view.all().find(node=>node.tag==='button'&&node.text==='移除好友').props.onClick();await settle()
    assert.deepEqual(globalThis.__forgotten,[1]);assert.equal(view.chat().props.friendId,undefined)
    assert.equal(view.button('与小夏聊天'),undefined)
  } finally {view.app.unmount();globalThis.confirm=previousConfirm}
})
