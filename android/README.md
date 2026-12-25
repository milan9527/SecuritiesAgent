# Android 客户端

用系统 WebView 打开 https://stockagent.zhangwangshu.com 。页面和功能随网站发布自动更新，只有原生部分（`android/`）改动才需要发新版 APK。支持 Android 8.0（API 26）及以上。

原生部分负责：文件选择与保存、外部链接用系统浏览器打开、断网重试、状态栏与键盘留白。

- 下载页（二维码指向这里）：https://stockagent.zhangwangshu.com/download
- 安装包固定地址：https://stockagent.zhangwangshu.com/android/stockagent.apk

## 发布

1. 在 `release.json` 递增 `versionCode` 和 `versionName`。
2. 在仓库根目录执行（需要 Docker；`asm-exec` 在运行时注入签名密钥，不会显示密钥）：

```sh
S='securities-trading-cc/android-release-signing:SecretString'
export AWS_REGION=us-east-1
ANDROID_KEYSTORE_BASE64="{{resolve:secretsmanager:$S:keystore_base64}}" \
ANDROID_KEY_PASSWORD="{{resolve:secretsmanager:$S:password}}" \
asm-exec -- backend/.venv/bin/python infra/deploy_aws.py android
```

**签名密钥不能丢失或更换**，否则已安装的用户无法覆盖升级，只能卸载重装。密钥在 us-east-1 的 Secrets Manager：`securities-trading-cc/android-release-signing`（PKCS#12，别名 `stockagent`）。证书 SHA-256：`c3abae0546855acfda3f825eb3427a205be4833ec381595e6deefd3f09217aef`。

## 设备测试

`MainActivityTest` 在真机上打开线上登录页，检查页面加载、文件保存和外链跳转，不需要账号。

```sh
gradle :app:connectedReleaseAndroidTest   # 需要设置上述签名环境变量对应的 ANDROID_KEYSTORE 文件
```
