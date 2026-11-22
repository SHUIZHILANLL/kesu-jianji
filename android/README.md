# 可溯剪辑 · Android WebView 薄客户端（P9）

端侧**只做**界面交互与文件选择。模型推理、切镜、排片、渲染均在服务端（电脑 / 局域网）。

> 端侧仅承担交互与文件选择，模型推理与渲染均在服务端。

不做：端侧推理、登录、推送、上架应用商店。

## 环境

- Android Studio 或本仓库 Gradle Wrapper
- JDK 17+
- Android SDK（`local.properties` 中 `sdk.dir`）
- 已有 AVD 或真机；验收可用模拟器

## 启动服务端（电脑）

在仓库根目录：

```bash
python -m src.api --host 0.0.0.0 --port 8000
```

必须监听 `0.0.0.0`，否则模拟器 / 真机连不上。

## 模拟器如何指向本机

1. 默认服务地址：`http://10.0.2.2:8000/`  
   （Android 模拟器把 `10.0.2.2` 映射到宿主机 loopback。）
2. 应用顶部地址栏可改；点「打开」。
3. **cleartext**：已启用 `android:usesCleartextTraffic="true"` 与  
   `res/xml/network_security_config.xml`，允许 HTTP 访问开发机。

```bash
# 启动已有 AVD（示例名 sylu）
%ANDROID_HOME%\emulator\emulator.exe -avd sylu

# 安装 debug 包
cd android
.\gradlew.bat :app:installDebug

# 截图
adb exec-out screencap -p > screenshot.png
```

## 真机如何指向本机

1. 电脑与手机同一局域网。
2. 查电脑局域网 IP（如 `192.168.1.23`）。
3. 在应用地址栏填：`http://192.168.1.23:8000/`
4. 若连不上：检查防火墙是否放行 8000；确认服务端 `--host 0.0.0.0`。

## 文件上传

- Web 页「上传所选文件」会触发系统文件选择器（由 WebView `onShowFileChooser` 承接）。
- 大文件失败时弹窗提示「请改用电脑端上传」，应用不崩溃。
- 演示也可用「从清单 ingest」（夹具路径在服务端本机）。

## 构建

```bash
cd android
.\gradlew.bat :app:assembleDebug
# APK: app\build\outputs\apk\debug\app-debug.apk
```

若 wrapper 拉取发行包超时，可用本机已缓存的 Gradle（示例）：

```bat
set ANDROID_HOME=C:\tools\android-sdk
"%USERPROFILE%\.gradle\wrapper\dists\gradle-8.14-all\c2qonpi39x1mddn7hk5gh9iqj\gradle-8.14\bin\gradle.bat" :app:assembleDebug
```

## 产品口径

- 应用名：可溯剪辑
- 人物一律 `PersonA`… 代号；界面无真实校名姓名
- 禁止「逐帧可控」等禁用词
