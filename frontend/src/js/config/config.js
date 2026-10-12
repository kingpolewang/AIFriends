// vue: Vite 开发服务器；django: 本机 Django；cloud: 线上服务。
// 只需要修改 platform，api、SSE、音乐资源和 VAD 会统一使用下面的配置。
const platform = 'cloud'
const CONFIG_API = {
    HTTP_URL: '',
    VAD_URL: '',
}

if (platform === 'vue') {
    CONFIG_API.HTTP_URL = 'http://127.0.0.1:8000/'
    CONFIG_API.VAD_URL = 'http://localhost:5173/vad/'
} else if (platform === 'django') {
    CONFIG_API.HTTP_URL = 'http://127.0.0.1:8000/'
    CONFIG_API.VAD_URL = 'http://127.0.0.1:8000/static/frontend/vad/'
} else if (platform === 'cloud') {
    CONFIG_API.HTTP_URL = 'https://kingpole.xyz/'
    CONFIG_API.VAD_URL = 'https://kingpole.xyz/static/frontend/vad/'
}

export default CONFIG_API
