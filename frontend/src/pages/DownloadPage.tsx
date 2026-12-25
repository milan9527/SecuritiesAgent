import { Link } from 'react-router-dom'
import { Bot, Download } from 'lucide-react'
import { APK_URL, isWeChat } from '../utils/nativeApp'

/** 二维码落地页 (无需登录)。微信内置浏览器会拦截 APK 下载, 需引导用户用系统浏览器打开。 */
export default function DownloadPage() {
  return (
    <div className="min-h-screen flex items-center justify-center p-6 bg-surface-dark">
      <div className="w-full max-w-sm text-center">
        <Bot className="w-14 h-14 text-accent-gold mx-auto" />
        <h1 className="text-2xl font-bold text-white mt-4">证券交易助手</h1>
        <p className="text-gray-400 text-sm mt-2">Android 客户端 · 支持 Android 8.0 及以上</p>

        {isWeChat ? (
          <div className="card mt-8 text-sm text-gray-200 leading-relaxed">
            微信内无法直接下载。请点击右上角 <strong className="text-accent-gold">···</strong>，选择
            <strong className="text-accent-gold">「在浏览器打开」</strong>后下载。
          </div>
        ) : (
          <a href={APK_URL} className="btn-primary mt-8 flex items-center justify-center gap-2 py-3">
            <Download className="w-5 h-5" /> 下载安装包
          </a>
        )}

        <p className="text-xs text-gray-500 mt-6 leading-relaxed">
          下载完成后打开安装包。若系统提示「未知来源」，请允许当前浏览器安装应用。
        </p>
        <Link to="/login" className="inline-block mt-6 text-sm text-primary-400 hover:text-primary-300">返回网页版登录</Link>
      </div>
    </div>
  )
}
