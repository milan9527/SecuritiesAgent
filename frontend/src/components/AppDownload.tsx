import { Link } from 'react-router-dom'
import { QRCodeSVG } from 'qrcode.react'
import { Smartphone } from 'lucide-react'
import { isAndroid, isNativeApp } from '../utils/nativeApp'

/** 登录页的 Android 客户端入口: 电脑上显示二维码, Android 手机上显示下载按钮。 */
export default function AppDownload() {
  if (isNativeApp) return null
  if (isAndroid) {
    return (
      <Link to="/download" className="btn-secondary mt-6 flex items-center justify-center gap-2 text-sm">
        <Smartphone className="w-4 h-4 text-accent-gold" /> 下载 Android 客户端
      </Link>
    )
  }
  return (
    <div className="mt-6 p-4 flex items-center gap-4 bg-surface-card border border-surface-border rounded-xl">
      <div className="p-2 bg-white rounded-lg flex-shrink-0">
        <QRCodeSVG value={`${window.location.origin}/download`} size={96} title="Android 客户端下载二维码" />
      </div>
      <div>
        <p className="text-sm font-medium text-white flex items-center gap-1.5">
          <Smartphone className="w-4 h-4 text-accent-gold" /> Android 客户端
        </p>
        <p className="text-xs text-gray-400 mt-1.5 leading-relaxed">手机扫码下载安装，支持 Android 8.0 及以上</p>
      </div>
    </div>
  )
}
