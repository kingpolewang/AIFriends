    import {defineStore} from "pinia";
    import {ref} from "vue";

    export const useUserStore=defineStore('user',()=>{
        const id=ref(null)
        const username=ref('')
        const photo=ref('')
        const profile=ref('')
        const themeStyle=ref(Number(localStorage.getItem('theme-style') || 1))
        const fontFamily=ref(localStorage.getItem('font-family') || 'Noto Sans SC')
        const backgroundImage=ref('')
        const backgroundOpacity=ref(Number(localStorage.getItem('background-opacity') || 30))
        const accessToken=ref(localStorage.getItem('access-token') || '')
        const canConfigureMultiAgent=ref(false)
        const hasPulledUserInfo = ref(false)
        function isLogin(){
            // 缓存令牌恢复后，仍需等待接口返回有效的账号编号。
            return Boolean(accessToken.value && Number.isSafeInteger(id.value) && id.value > 0)
        }
        function setAccessToken(token){
            accessToken.value=token || ''
            if (accessToken.value) localStorage.setItem('access-token', accessToken.value)
            else localStorage.removeItem('access-token')
        }
        function setUserInfo(data){
            const userId = Number(data.user_id)
            id.value = Number.isSafeInteger(userId) && userId > 0 ? userId : null
            username.value=data.username
            photo.value=data.photo
            profile.value=data.profile
            themeStyle.value=Number(data.theme_style || localStorage.getItem('theme-style') || 1)
            localStorage.setItem('theme-style', themeStyle.value)
            const legacyFonts = {
                'Noto Sans': 'Noto Sans SC', '思源黑体': 'Noto Sans SC', 'HarmonyOS Sans SC': 'Noto Sans SC',
                '微软雅黑': 'Noto Sans SC', '宋体': 'Noto Serif SC', '黑体': 'Noto Sans SC',
                '楷体': 'LXGW WenKai', '仿宋': 'Noto Serif SC', '等线': 'Noto Sans SC',
                '阿里巴巴普惠体': 'Noto Sans SC', '霞鹜文楷': 'LXGW WenKai', '站酷快乐体': 'ZCOOL KuaiLe',
                '优设标题黑': 'ZCOOL XiaoWei', '庞门正道标题体': 'ZCOOL XiaoWei',
            }
            fontFamily.value=legacyFonts[data.font_family] || data.font_family || localStorage.getItem('font-family') || 'Noto Sans SC'
            localStorage.setItem('font-family', fontFamily.value)
            backgroundImage.value=data.background_image || ''
            backgroundOpacity.value=Number(data.background_opacity || localStorage.getItem('background-opacity') || 30)
            canConfigureMultiAgent.value=Boolean(data.can_configure_multi_agent)
            localStorage.setItem('background-opacity', backgroundOpacity.value)
        }
        function setThemeStyle(value){
            themeStyle.value = Math.min(6, Math.max(1, Number(value) || 1))
            localStorage.setItem('theme-style', themeStyle.value)
        }
        function setFontFamily(value){
            fontFamily.value = value || 'Noto Sans SC'
            localStorage.setItem('font-family', fontFamily.value)
        }
        function setBackgroundOpacity(value){
            backgroundOpacity.value = Math.min(90, Math.max(10, Number(value) || 30))
            localStorage.setItem('background-opacity', backgroundOpacity.value)
        }
        function logout(){
            id.value=0
            username.value=''
            photo.value=''
            profile.value=''
            themeStyle.value=1
            fontFamily.value='Noto Sans SC'
            backgroundImage.value=''
            backgroundOpacity.value=30
            accessToken.value=''
            localStorage.removeItem('access-token')
            canConfigureMultiAgent.value=false
        }
        function setHasPulledUserInfo(newStatus) {
            hasPulledUserInfo.value = newStatus
        }
        return{
            id,
            username,
            photo,
            profile,
            themeStyle,
            fontFamily,
            backgroundImage,
            backgroundOpacity,
            accessToken,
            isLogin,
            setUserInfo,
            setThemeStyle,
            setFontFamily,
            setBackgroundOpacity,
            setAccessToken,
            logout,
            hasPulledUserInfo,
            setHasPulledUserInfo,
            canConfigureMultiAgent,
        }
    })
