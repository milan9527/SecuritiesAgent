/** Android 客户端 (WebView) 的识别与文件保存通道, 对应 android/app MainActivity。 */
interface NativeChannel { postMessage: (message: string) => void }

export const isNativeApp = /StockAgentApp\//.test(navigator.userAgent)
export const isAndroid = /Android/i.test(navigator.userAgent)
export const isWeChat = /MicroMessenger/i.test(navigator.userAgent)

export const APK_URL = '/android/stockagent.apk'

/** 保存文件: 浏览器走普通下载; WebView 不支持 blob 下载, 交给系统文件保存界面。 */
export async function saveBlob(blob: Blob, name: string) {
  const native = (window as unknown as { StockAgentNative?: NativeChannel }).StockAgentNative
  if (native) {
    const dataUrl = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(reader.result as string)
      reader.onerror = () => reject(reader.error)
      reader.readAsDataURL(blob)
    })
    native.postMessage(JSON.stringify({ name, base64: dataUrl.slice(dataUrl.indexOf(',') + 1) }))
    return
  }
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a); a.click(); a.remove()
  URL.revokeObjectURL(url)
}
