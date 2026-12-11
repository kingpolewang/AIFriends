export const VIDEO_SOURCE_TYPES = [
  {id:'auto',name:'自动识别'}, {id:'page',name:'视频网页（解析公开片源）'}, {id:'native',name:'原生视频（WebM / Ogg / MP4 等）'},
  {id:'hls',name:'HLS（M3U8）'}, {id:'dash',name:'MPEG-DASH（MPD）'},
  {id:'flv',name:'HTTP-FLV'}, {id:'mpegts',name:'HTTP MPEG-TS'},
]
export function videoSourceType(url, selected='auto') {
  if(selected !== 'auto' && VIDEO_SOURCE_TYPES.some(item=>item.id===selected)) return selected
  try {
    const parsed=new URL(url,'https://site.invalid'), path=parsed.pathname.toLowerCase()
    const hint=['format','type','mime','content_type'].map(key=>parsed.searchParams.get(key)||'').join(' ').toLowerCase()
    if(/\.m3u8$/.test(path)||/m3u8|mpegurl|\bhls\b/.test(hint))return 'hls'
    if(/\.mpd$/.test(path)||/dash|\bmpd\b/.test(hint))return 'dash'
    if(/\.flv$/.test(path)||/\bflv\b/.test(hint))return 'flv'
    if(/\.(ts|m2ts)$/.test(path)||/mpegts|mp2t/.test(hint))return 'mpegts'
  } catch {}
  return 'native'
}

const loaders={hls:()=>import('hls.js'),dash:()=>import('dashjs'),flv:()=>import('mpegts.js'),mpegts:()=>import('mpegts.js')}
export function createVideoSourceController({onError=()=>{},load=loaders}={}) {
  let generation=0, cleanup=()=>{}
  function reset() { generation++;cleanup();cleanup=()=>{} }
  async function attach(media,url,selected='auto') {
    reset();const own=generation, type=videoSourceType(url,selected)
    if(!media || !url)return
    const fail=message=>{if(own===generation)onError(message)}
    const native=()=>{
      const error=()=>fail('视频无法播放，请检查视频直链、浏览器编解码支持和链接是否过期')
      media.addEventListener('error',error)
      cleanup=()=>{media.removeEventListener('error',error);media.pause();media.removeAttribute?.('src');media.load()}
      media.src=url;media.load()
    }
    if(type==='native' || (type==='hls' && media.canPlayType?.('application/vnd.apple.mpegurl'))) {native();return}
    try {
      const module=await load[type]()
      if(own!==generation)return
      if(type==='hls') {
        const Hls=module.default || module
        if(!Hls.isSupported())throw new Error('当前浏览器不支持 HLS，请使用支持 MSE 的浏览器或原生 HLS 播放')
        const engine=new Hls({maxBufferLength:30,backBufferLength:30,maxMaxBufferLength:60})
        cleanup=()=>engine.destroy()
        let recovered=false
        engine.on(Hls.Events.ERROR,(_,data)=>{if(!data.fatal)return;if(!recovered && data.type===Hls.ErrorTypes.MEDIA_ERROR){recovered=true;engine.recoverMediaError();return}fail('HLS 加载失败，请检查清单与分片的跨域权限、网络和编解码格式')})
        engine.loadSource(url);engine.attachMedia(media)
      } else if(type==='dash') {
        const dash=module.default || module
        const engine=dash.MediaPlayer().create()
        cleanup=()=>engine.reset()
        engine.on(dash.MediaPlayer.events.ERROR,()=>fail('DASH 加载失败，请检查 MPD / 分片跨域权限及浏览器解码支持'))
        engine.initialize(media,url,false)
      } else {
        const mpegts=module.default || module
        if(!mpegts.isSupported())throw new Error('当前浏览器不支持 FLV / TS 播放，请更换支持 MSE 的浏览器')
        const engine=mpegts.createPlayer({type:type==='flv'?'flv':'mpegts',url,isLive:false},{enableWorker:false,autoCleanupSourceBuffer:true})
        cleanup=()=>engine.destroy()
        engine.on(mpegts.Events.ERROR,()=>fail('FLV / TS 加载失败，请检查直链、跨域权限与视频编码'))
        engine.attachMediaElement(media);engine.load()
      }
    } catch(error) { if(own===generation){cleanup();cleanup=()=>{};fail(error.message || '播放组件加载失败，请刷新页面重试')} }
  }
  return {attach,destroy:reset}
}
