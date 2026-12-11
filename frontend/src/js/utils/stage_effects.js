// Bounded decorative particles. Pointer interaction never changes music playback.
export function createStageEffects(canvas) {
  const context = canvas?.getContext?.('2d')
  if (!context) return { setActive() {}, setInteractive() {}, destroy() {} }
  let frame=0, active=false, interactive=true, destroyed=false, last=0, phase=0, width=1, height=1
  const host=canvas.parentElement, pointer={x:.5,y:.5}, bursts=[]
  const stars=Array.from({length:80},(_,i)=>({x:((i*73+19)%997)/997,y:((i*131+37)%991)/991,size:1.1+i%4*.65}))
  const reduced=window.matchMedia('(prefers-reduced-motion: reduce)')
  let color='#80acff', colorTime=0
  const canDraw=()=>!destroyed && !document.hidden && !reduced.matches && (active || (interactive && bursts.length>0))
  function resize() {
    const rect=host.getBoundingClientRect(), ratio=Math.min(window.devicePixelRatio||1,1.5)
    width=Math.max(1,rect.width);height=Math.max(1,rect.height)
    canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio)
    context.setTransform(ratio,0,0,ratio,0,0)
    color=getComputedStyle(host).getPropertyValue('--ui-primary').trim()||color
  }
  function draw(time) {
    frame=0
    if(!canDraw())return
    if(time-last<33){frame=requestAnimationFrame(draw);return}
    last=time;if(active)phase+=.012
    if(time-colorTime>1000){color=getComputedStyle(host).getPropertyValue('--ui-primary').trim()||color;colorTime=time}
    context.clearRect(0,0,width,height);context.fillStyle=color;context.strokeStyle=color
    for(const star of stars) {
      let x=(star.x*width+Math.sin(phase+star.y*8)*14+pointer.x*18+width)%width
      let y=(star.y*height-phase*(2+star.size)+pointer.y*18+height*100)%height
      const dx=pointer.x*width-x,dy=pointer.y*height-y,distance=Math.hypot(dx,dy)
      if(interactive && distance<90){const pull=.18;x+=dx*pull;y+=dy*pull}
      context.globalAlpha=.2+(Math.sin(phase*2+star.x*20)+1)*.22
      context.beginPath();context.arc(x,y,star.size,0,Math.PI*2);context.fill()
      if(interactive && distance<70){context.globalAlpha=(1-distance/70)*.17;context.beginPath();context.moveTo(x,y);context.lineTo(pointer.x*width,pointer.y*height);context.stroke()}
    }
    context.lineWidth=1
    for(let n=0;n<3;n++) {
      context.globalAlpha=.12-n*.025;context.beginPath()
      for(let x=0;x<=width;x+=14){const y=height*.8+Math.sin(x/170+phase+n)*(22+n*12);if(x===0)context.moveTo(x,y);else context.lineTo(x,y)}
      context.stroke()
    }
    for(let i=bursts.length-1;i>=0;i--) {
      const burst=bursts[i],age=Math.max(0,(time-burst.born)/1200)
      if(age>=1){bursts.splice(i,1);continue}
      const x=burst.x*width,y=burst.y*height
      context.globalAlpha=(1-age)*.65;context.lineWidth=1.3
      context.beginPath();context.arc(x,y,8+age*65,0,Math.PI*2);context.stroke()
      for(let n=0;n<12;n++) {
        const angle=n*Math.PI*2/12,travel=12+age*(35+n%3*12)
        const sx=x+Math.cos(angle)*travel,sy=y+Math.sin(angle)*travel
        context.beginPath()
        context.arc(sx,sy,Math.max(.5,2*(1-age)),0,Math.PI*2);context.fill()
      }
    }
    context.globalAlpha=1
    if(canDraw())frame=requestAnimationFrame(draw)
  }
  function update(){cancelAnimationFrame(frame);frame=0;last=0;if(canDraw())frame=requestAnimationFrame(draw)}
  function locate(event){const rect=host.getBoundingClientRect();pointer.x=Math.max(0,Math.min(1,(event.clientX-rect.left)/Math.max(1,rect.width)));pointer.y=Math.max(0,Math.min(1,(event.clientY-rect.top)/Math.max(1,rect.height)))}
  function paintPointer(){host.style?.setProperty('--stage-pointer-x',`${pointer.x*100}%`);host.style?.setProperty('--stage-pointer-y',`${pointer.y*100}%`);host.style?.setProperty('--stage-tilt-x',`${(.5-pointer.y)*4}deg`);host.style?.setProperty('--stage-tilt-y',`${(pointer.x-.5)*4}deg`)}
  function move(event){if(!interactive||reduced.matches)return;locate(event);paintPointer()}
  function leave(){pointer.x=.5;pointer.y=.5;paintPointer()}
  function click(event){
    if(!interactive||destroyed||reduced.matches||document.hidden||event.target?.closest?.('button,a,input,textarea,select,label,form'))return
    if(event.button!=null && event.button!==0)return
    locate(event);paintPointer();bursts.push({x:pointer.x,y:pointer.y,born:performance.now()});if(bursts.length>4)bursts.shift();if(!frame)update()
  }
  const observer=typeof ResizeObserver==='undefined'?null:new ResizeObserver(resize)
  observer?.observe(host);resize()
  document.addEventListener('visibilitychange',update);reduced.addEventListener('change',update)
  host.addEventListener('pointermove',move,{passive:true});host.addEventListener('pointerleave',leave);host.addEventListener('click',click)
  return {
    setActive(value){active=Boolean(value);update()},
    setInteractive(value){interactive=Boolean(value);if(!interactive){bursts.length=0;leave();context.clearRect(0,0,width,height)}update()},
    destroy(){destroyed=true;cancelAnimationFrame(frame);bursts.length=0;observer?.disconnect();document.removeEventListener('visibilitychange',update);reduced.removeEventListener('change',update);host.removeEventListener('pointermove',move);host.removeEventListener('pointerleave',leave);host.removeEventListener('click',click);leave();context.clearRect(0,0,width,height)},
  }
}
