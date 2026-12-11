import test from 'node:test'
import assert from 'node:assert/strict'
import { createDiscDrag, discPosition } from '../src/js/utils/disc_drag.js'

test('disc drag clamps pointer movement, persists normalized positions and cleans capture on disable', () => {
  const previousObserver = globalThis.ResizeObserver
  let resize
  globalThis.ResizeObserver = class { constructor(fn){resize=fn} observe(){} disconnect(){} }
  const viewport={width:1000,height:700,left:0,top:0},events=new Map(),classes=new Set(),captures=new Set(),saved=[]
  const host={getBoundingClientRect:()=>viewport}
  const element={style:{},classList:{add:name=>classes.add(name),remove:name=>classes.delete(name)},
    getBoundingClientRect(){return {width:200,height:240,left:parseFloat(this.style.left)||0,top:parseFloat(this.style.top)||0}},
    addEventListener:(name,fn)=>events.set(name,fn),removeEventListener:name=>events.delete(name),
    setPointerCapture:id=>captures.add(id),hasPointerCapture:id=>captures.has(id),releasePointerCapture:id=>captures.delete(id),
  }
  const drag=createDiscDrag(host,element,{onPosition:position=>saved.push(position)})
  const event=(x,y,id=1)=>({pointerId:id,clientX:x,clientY:y,button:0,preventDefault(){},stopPropagation(){}})
  try {
    assert.deepEqual(discPosition({x:Infinity,y:0}),{x:.5,y:.5})
    assert.deepEqual(discPosition({x:3,y:-1}),{x:1,y:0})
    events.get('pointerdown')(event(10,10));assert.equal(captures.size,0)
    drag.setEnabled(true);assert.equal(element.style.left,'400px');assert.equal(element.style.top,'230px')
    events.get('pointerdown')(event(450,280));assert.equal(captures.size,1)
    events.get('pointermove')(event(1200,900,2));assert.equal(element.style.left,'400px')
    events.get('pointermove')(event(1200,900));assert.equal(element.style.left,'788px');assert.equal(element.style.top,'448px')
    events.get('pointerup')(event(1200,900));assert.deepEqual(saved.at(-1),{x:1,y:1});assert.equal(captures.size,0)
    let prevented=false;events.get('click')({preventDefault(){prevented=true},stopPropagation(){}});assert.equal(prevented,true)
    viewport.width=500;viewport.height=400;resize();assert.equal(element.style.left,'288px');assert.equal(element.style.top,'148px')
    events.get('keydown')({key:'Home',preventDefault(){},stopPropagation(){}});assert.deepEqual(saved.at(-1),{x:.5,y:.5})
    events.get('pointerdown')(event(180,140));events.get('pointermove')(event(-500,-500));drag.setEnabled(false)
    assert.deepEqual(saved.at(-1),{x:0,y:0});assert.equal(captures.size,0);assert.equal(element.style.left,'')
    assert.equal(classes.has('is-dragging'),false)
    drag.setEnabled(true);assert.equal(element.style.left,'12px')
    drag.destroy();assert.equal(events.size,0)
  } finally {drag.destroy();globalThis.ResizeObserver=previousObserver}
})
