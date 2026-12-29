# VideoVoice 安卓版 1.2.0

这是独立的 Android Studio 工程。安卓端使用 Kotlin、Jetpack Compose、sherpa-onnx 与 qwentts.cpp，单独管理签名、模型、个人音色、草稿与作品。默认在本机计算，可选由同一局域网的 VideoVoice 电脑版配音。APK 不内置模型，构建也不下载模型。

## 安装与首次配音

[下载安卓 1.2.0 签名 APK](https://github.com/ZhiBai6/VideoVoice/releases/download/android-v1.2.0/VideoVoice-1.2.0-android.apk)（[镜像下载](https://gh-proxy.com/https://github.com/ZhiBai6/VideoVoice/releases/download/android-v1.2.0/VideoVoice-1.2.0-android.apk) · [发布页与校验文件](https://github.com/ZhiBai6/VideoVoice/releases/tag/android-v1.2.0)）。

在手机上打开 APK，按系统提示覆盖安装同签名的 1.0.0 至 1.1.3，可保留现有模型、作品、草稿和个人音色。无需重新下载千问模型。支持 Android 8.0（API 26）及以上的 `arm64-v8a` 和 `x86_64` 系统。应用包名为 `com.zhibai.videovoice`。用户操作详见 [使用说明](使用说明.txt)。若使用[电脑版 1.1.0](https://github.com/ZhiBai6/VideoVoice/releases/tag/v1.1.0) 计算，可直接按下方局域网配对步骤操作。

1. 点「选择模型」或「模型管理」，切换到「Kokoro / Melo」「千问 0.6B」或「千问 1.7B」。
2. 在需要的模型上点「下载」并确认，或点「本地导入」。新装模型需点「选用」。同机已有的旧版草稿可恢复之前选用的模型与逐句设置。
3. 使用千问 Base 时先创建个人音色。输入文案或点「填入示例」，点「试听首句」后生成配音。右上角「作品」可找回已完成的音频与文案。

## 使用局域网电脑配音

电脑使用含「局域网」入口的 VideoVoice 1.1.0。在电脑安装需要的模型，选择局域网地址和 CPU 或 Vulkan，再点「开启连接」。电脑端每次启动默认关闭此功能。只需要电脑和手机能互相访问，无需互联网。

1. 手机在「计算设备」点「PC 计算」。优先扫码配对。手动配对时，可点「查找电脑」或输入电脑显示的 IPv4 地址，再输入 8 位校验码及 6 位一次性配对码。配对成功后选择电脑上的模型。
2. 用「千问 1.7B · 音色克隆」时，可选手机已有的 1.7B 个人音色、新建音色，或使用电脑主动共享的音色。新建时，在手机确认授权后，由电脑计算特征并返回手机保存。电脑共享的音色不能从手机删除或下载。
3. 手机选择音色，点「生成配音」。每句完成后自动接收语音，全部完成后 WAV 和 SRT 存入手机「作品」。MP3 按需导出。断开连接不影响播放或导出。切回「本机」时只能使用手机已安装的模型和手机上的音色。
4. 若查找失败，请尝试扫码或手动连接，确认没有启用访客网络隔离，电脑防火墙在专用网络允许 TCP 和 UDP 42861。电脑退出、重新开启连接或手机应用进程结束后需重新配对。应用不在后台自动连接电脑。

仅在可信网络配对。二维码包含完整的临时 TLS 证书指纹。手动配对先核对指纹前 8 位，再固定完整指纹。连接令牌只保存在内存。电脑只接收所需文案和音色特征、原文或创建音色时的录音，计算结果由手机保存。应用不会在断线时自行切到本机或自动重传。

## 应用更新

1. **1.1.0 或更早版本**需先手动覆盖安装一次 1.1.1 或更高版本。请勿卸载旧版。
2. 从 1.1.1 开始，点首页顶部「关于」→「检查应用更新」。仅在点击后联网，检查不会自动下载安装包。
3. 如有新版，点下载按钮。通过 SHA-256、应用包名、版本号和签名检查后，点「保存安装包」。从系统文件管理器打开保存的 APK，按系统提示确认安装。无需卸载原版。

检查只读取 [VideoVoice 发布列表](https://github.com/ZhiBai6/VideoVoice/releases) 中的 `android-v主版本.次版本.修订号` 正式版。GitHub 接口不可用时尝试备用镜像。忽略 Windows 标签、草稿和预发布版。APK 下载依次尝试两个 GitHub 镜像和原站，应用不申请安装权限。

## 可选模型

| 模型 | 适合用途 | 首次传输约需 | 本地导入文件 |
| --- | --- | ---: | --- |
| Kokoro 1.1 INT8 | 55 个女声、45 个男声，较省内存 | 140.3 MiB | [kokoro-int8-multi-lang-v1_1.tar.bz2](https://gh-proxy.com/https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-int8-multi-lang-v1_1.tar.bz2) |
| MeloTTS | 单一女声，中英文混读 | 159.5 MiB | [vits-melo-tts-zh_en.tar.bz2](https://gh-proxy.com/https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-melo-tts-zh_en.tar.bz2) |
| Kokoro 1.1 全精度 | 与 INT8 共用音色编号 3–102 | 347.9 MiB | [kokoro-multi-lang-v1_1.tar.bz2](https://gh-proxy.com/https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_1.tar.bz2) |
| Qwen3-TTS 0.6B CustomVoice Q8 | 9 个预设音色 | 1201.4 MiB | [qwen-talker-0.6b-customvoice-Q8_0.gguf](https://hf-mirror.net/Serveurperso/Qwen3-TTS-GGUF/resolve/b7ee2e8c7459c3bea99da23e3d178125a7d1713c/qwen-talker-0.6b-customvoice-Q8_0.gguf?download=true) 和共享组件 |
| Qwen3-TTS 0.6B Base Q8 | 录音克隆和个人旁白 | 1224.3 MiB | [qwen-talker-0.6b-base-Q8_0.gguf](https://hf-mirror.net/Serveurperso/Qwen3-TTS-GGUF/resolve/b7ee2e8c7459c3bea99da23e3d178125a7d1713c/qwen-talker-0.6b-base-Q8_0.gguf?download=true) 和共享组件 |
| Qwen3-TTS 1.7B CustomVoice Q8 | 9 个预设音色 | 2225.9 MiB | [qwen-talker-1.7b-customvoice-Q8_0.gguf](https://hf-mirror.net/Serveurperso/Qwen3-TTS-GGUF/resolve/b7ee2e8c7459c3bea99da23e3d178125a7d1713c/qwen-talker-1.7b-customvoice-Q8_0.gguf?download=true) 和共享组件 |
| Qwen3-TTS 1.7B Base Q8 | 录音克隆和个人旁白 | 2260.8 MiB | [qwen-talker-1.7b-base-Q8_0.gguf](https://hf-mirror.net/Serveurperso/Qwen3-TTS-GGUF/resolve/b7ee2e8c7459c3bea99da23e3d178125a7d1713c/qwen-talker-1.7b-base-Q8_0.gguf?download=true) 和共享组件 |

共享组件为 [qwen-tokenizer-12hz-Q8_0.gguf](https://hf-mirror.net/Serveurperso/Qwen3-TTS-GGUF/resolve/b7ee2e8c7459c3bea99da23e3d178125a7d1713c/qwen-tokenizer-12hz-Q8_0.gguf?download=true)，大小约 277.7 MiB。四款千问模型共用同一版本的组件，已安装时无需重复下载。两款 1.7B 一起安装约需 4.11 GiB。手机上使用 CPU 推理，建议 0.6B 使用 6 GB 及以上内存，1.7B 使用 8 GB 及以上内存。长文先分段试录，具体耗时取决于处理器、剩余内存和温度。

可在应用内按需下载，也可以通过上表下载所需文件，复制到手机后断网导入。不要解压模型包。系统文档选择器支持一次多选或分次选择。首次导入千问时需要一个主模型与共享组件。应用只接受目录中已有校验信息的受支持模型。导入新版前可手动检查一次更新。

### 下载、更新和移除

- 点「模型管理」→「下载线路」切换，选择会在本机保存。默认「自动」依次尝试镜像 1、镜像 2、原站。也可以只用所选线路。网络中断后可换线点「继续下载」。服务器不支持续传时会重新下载该文件。
- 镜像 1 使用 [GH-Proxy](https://gh-proxy.com/) 和 [HF-Mirror.net](https://hf-mirror.net/)。镜像 2 使用 [GHProxy.net](https://ghproxy.net/) 和 [HF-Mirror.com](https://hf-mirror.com/)。这些是第三方加速服务，可用性取决于运营商和地区。部分线路可能跳转至原站或其文件服务。上表列出镜像 1 的下载地址。
- 「检查模型更新」只获取版本信息。新校验值来自 [sherpa-onnx 发布页](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models) 和 [千问 GGUF 仓库](https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF)。原站不可达时，镜像只能核对应用已知版本。需要确认后才下载或更换模型。1.1.0 的两份旧 Kokoro 压缩包仍可导入。
- 本机模式下，编辑、克隆、合成、播放和导出均可离线使用。手动检查或下载时，仅请求公开版本信息和文件。
- `domain/Model.kt` 记录兼容文件名、版本、字节数、SHA-256 和千问初始版本的提交号。更新仅识别相同系列和格式的新发布文件。下载时限制 HTTPS 主机并核对续传位置。途中取消或断网可保留进度，支持手动清除缓存。
- `models/ModelLibrary.kt` 在私有目录校验、解压和加载模型。非克隆模型还要试合成。克隆模型在安装时验证引擎加载，创建音色时才处理用户授权的录音。就绪后原子切换版本指针。安装失败保留旧版本。移除模型只影响再次生成，不删除作品和个人音色。
- 下载与安装需要足够空间容纳压缩包、展开后的新版本以及当前版本。手动导入时系统「下载」目录会另有一份文件，确认已安装后可自行清理。

### 个人音色与隐私

千问 0.6B 和 1.7B 的「音色克隆」均支持录制或导入 3–30 秒的单人语音。只使用本人或有授权的声音。点击「开始录音」才会请求麦克风权限，进入后台停止录音。导入上限 40 MiB，推荐 16 位 PCM WAV。其他压缩音频由系统解码器处理。可回听和移除参考音频。请为每段参考音确认授权。

0.6B 和 1.7B 的说话人特征分别为 1024 和 2048 维。旧版个人音色仍归 0.6B。若要在 1.7B 使用同一个声音，请用同一段授权录音重新创建。两个版本可使用相同的音色名称，草稿也会分别保留全局与逐句的个人音色选择。两款预设模型可共用音色编号。

- 不填原文时保存说话人特征。准确填写原文时，另存原文和参考语音编码供推理使用。二者都属于敏感的个人数据。原始录音在内存中处理，不保存录音副本，不向模型服务发送录音、文案或音色。
- 音色保存在应用私有的 `noBackupFilesDir/profiles`。删除个人音色会移除对应特征和原文，已有的配音成品仍可播放。外部源文件和已分享的副本需在原位置单独管理。电脑版个人音色存档不能直接导入。
- 应用不申请全盘读写权限，使用系统文档选择器读写指定文件。通过分享面板授予接收方单个文件的临时读取权限。系统备份与设备迁移已禁用。卸载、清除应用数据前请先导出作品。

### 文案、试听和作品

支持输入或导入 TXT、SRT 文件，最多 1 MiB。支持 UTF-8、带字节序标记的 UTF-16 和 GB18030。单次最多 10000 个 UTF-16 代码单元，长句拆分后每句最多 42 个。全局和逐句音色可分别设置。自定义读音只影响朗读。语速为 0.65–1.55 倍，音量为 10%–160%，句间隔为 0–2 秒。

SRT 输入只提取文案，输出使用原文并按音频实际采样点重新计时。WAV 为 24 kHz、单声道、16 位 PCM。MP3 在本机按需编码为 128 kbps。需要精确对齐时推荐 WAV 和 SRT。生成和安装时请保持在前台。

## 构建

### 本机离线重建

从 VideoVoice 根目录运行以下命令，需要 PowerShell 7 和 JDK 17。

```powershell
pwsh -NoProfile -File .\android\build.ps1 -Offline
```

已准备的 SDK、Gradle 缓存、sherpa-onnx AAR 和两种架构的原生库放在 `android/.local/`，离线构建会复用它们。修改原生实现后应先按下节重新编译。调试包在 `app/build/outputs/apk/debug/app-debug.apk`，包名后缀为 `.debug`。未签名的发行包在 `app/build/outputs/apk/release/app-release-unsigned.apk`。

### 在新的开发环境构建

安装 JDK 17、Python 3.10 或更新版本、Android SDK Platform 36、Build Tools 35.0.0、NDK r29、CMake 3.31.6 和 Ninja。设置 `ANDROID_HOME`，如 NDK 不在 SDK 的 `ndk/29.0.14206865` 下，请显式设置 `ANDROID_NDK_HOME`。CMake 与 Ninja 可放在 SDK 的 `cmake/3.31.6/bin` 或 PATH。首次准备原生库和 Gradle 依赖需要网络。

```powershell
Set-Location android
python -B prepare.py
.\gradlew.bat test lintRelease assembleDebug verifyReleaseApk
```

也可从根目录运行 `pwsh -NoProfile -File .\android\build.ps1`。首次用 Android Studio 打开本目录前先运行 `prepare.py`。工程使用 Gradle 8.11.1、Android Gradle Plugin 8.10.1 与 Kotlin 2.1.21。其他系统可在本目录运行 `python3 prepare.py` 和 `sh gradlew test lintRelease assembleDebug verifyReleaseApk`。

准备脚本按固定 SHA-256 校验 [sherpa-onnx 1.13.8 安卓库](https://github.com/k2-fsa/sherpa-onnx/releases/tag/v1.13.8)、[qwentts.cpp](https://github.com/ServeurpersoCom/qwentts.cpp/tree/f7e9ad57e01b2fb6a3f55785d683e09a19cc0153) 和 [ggml](https://github.com/ServeurpersoCom/ggml/tree/9b044a1dabb929ba14444fab3fdff5ddebe067ee)。脚本在 `.local/sources/mobile` 生成单独的 CPU 版本，关闭后端动态搜索。原始源码和电脑端均保持原样。`native/bridge.cpp` 封装 JNI。每次只加载一个引擎，切换模型或空闲转入后台会释放它。

千问的主模型和语音组件直接映射大块只读权重。每句开始前，根据提示长度和生成预算按 256 个位置扩展 KV 缓存，最多 2048 个位置。引擎复用至多 4 个计算线程。Q8 和半精度计算先检查处理器能力、对照原始函数验证结果，条件不满足时沿用通用实现。无原文音色只提取说话人特征，有原文时再计算参考编码。提取完成即释放临时计算缓冲区。

### 签名与升级

本机已创建独立的安卓签名。后续发布需同时递增 `app/build.gradle` 的 `versionCode` 和 `versionName`，更新版本说明，重新构建后在项目根目录执行以下命令。

```powershell
pwsh -NoProfile -File .\android\sign.ps1
```

脚本会检查 16 KiB 对齐、签名并验签，在 `android/dist/` 写入 APK 和 SHA-256 文件。已存在同名文件时会停止。仅在全新的独立发布环境首次创建密钥时使用 `-CreateKey`。

**请妥善备份 `android/.signing/`。** 签名库为 `android.p12`，密码文件 `android.dpapi` 绑定创建它的 Windows 用户。换机或重装系统前应在该用户下安全备份可恢复的密钥及密码。仅复制 DPAPI 密文不能保证跨电脑恢复。应用升级必须沿用相同签名。不要向他人分发签名目录、开发缓存或私有数据。

## 验证

### 1.2.0 局域网

Android 15 x86_64 模拟器未安装语音模型，通过宿主机映射地址连接电脑 CPU。验证了错误证书被拒绝、手动配对、二维码内容解析、1.7B 预设与合成录音克隆、两句配音自动接收、断开后重载 WAV 和 SRT、导出 MP3、切回本机。用签名 APK 从 1.1.3 覆盖升级，恢复三句草稿并完成配音，退出电脑程序后重启手机应用仍可导出。

调试与发行构建、单元测试、Lint 和 APK 校验通过。Lint 针对配对证书校验的自定义 X509TrustManager 提示一项警告。此实现仅用于局域网配对，要求证书有效且指纹与电脑匹配。电脑 CPU 和 Vulkan 已单独验证 1.7B 预设及带原文克隆。未实测实体手机 Wi-Fi 发现和相机扫码。

- `test` 覆盖文案、逐句切换、时间轴、重采样、变速、音色存储、MP3、模型安装和更新、断点续传校验、取消、损坏文件和共享组件清理。使用小型本地测试包验证更新成功和回滚，无需发布远程测试版本。
- `verifyReleaseApk` 检查两种架构的引擎，阻止模型或私有数据误入发行包。可用 Build Tools 的 `apksigner verify --verbose --print-certs` 和 `zipalign -c -P 16 4` 复核签名与对齐。
- 在专用测试设备上执行 `.\gradlew.bat connectedDebugAndroidTest`。设备测试会写入调试应用的草稿与作品。模型测试按已安装的文件启用。要运行完整测试，先安装调试包并导入 Kokoro 量化版及四款千问，再断网执行。也可安装 `assembleDebugAndroidTest` 生成的测试 APK 后使用以下命令。克隆测试的参考音来自千问预设合成，不读取个人录音。

```powershell
adb shell am instrument -w com.zhibai.videovoice.debug.test/androidx.test.runner.AndroidJUnitRunner
```

设备测试默认不联网。若要在专用测试设备上实测镜像，先安装调试包及设备测试包，再运行以下命令。它会从镜像 1 下载并安装指定模型，保留在调试应用内。完整测试需要约 6.57 GiB 流量和至少 8 GiB 可用空间。也可以只传一个模型标识，例如 `melo`，或只传 `qwen-1.7b,clone-1.7b` 测试两款新模型。

```powershell
adb shell am instrument -w -e class com.zhibai.videovoice.MirrorTest -e mirrorModels 'kokoro-int8,melo,kokoro,qwen,clone,qwen-1.7b,clone-1.7b' com.zhibai.videovoice.debug.test/androidx.test.runner.AndroidJUnitRunner
```

### 1.1.3 千问 1.7B 性能对照

在已安装两款 1.7B 模型及共享组件的专用调试设备上，断网执行以下命令。用 `adb logcat -d -s VVBench:I` 查看分段耗时、实时率、采样数、校验值和进程内存。测试固定随机种子为 42，应用日常配音沿用原有采样方式。

```powershell
adb shell am instrument -w -e class com.zhibai.videovoice.QwenPerformanceTest -e qwenBench 1 com.zhibai.videovoice.debug.test/androidx.test.runner.AndroidJUnitRunner
```

同一台 Android 15 x86_64 模拟器，4 核、4096 MiB，优化前后各启动 3 次测试进程，取中位数。使用原有 Q8_0 模型，文案为“你好，世界。”，预设音色为 Vivian。重复合成音频得到 3 秒参考音，用于无原文克隆。下表的合成时间单独计量，排除打开模型和提取音色的时间。

| 项目 | 优化前 | 1.1.3 |
| --- | ---: | ---: |
| 预设模型加载 | 1.267 秒 | 1.015 秒 |
| 预设首次合成 | 13.256 秒 | 13.036 秒 |
| 保持模型加载后再次合成 | 11.285 秒 | 4.886 秒 |
| 无原文音色提取 | 2.488 秒 | 0.326 秒 |
| 克隆首次合成 | 17.278 秒 | 14.004 秒 |
| 全程进程峰值驻留内存（VmHWM） | 3.11 GiB | 2.16 GiB |

六次测试的预设、克隆输出分别为 32,640 和 44,160 个采样，校验值各自一致。首次加载的文件缓存状态会影响耗时。另用 ARM64 指令模拟对比 Q8 和半精度计算各 120 组输入，结果与原实现逐位一致。以上数据仅代表该测试环境，尚未在 ARM64 真机测量。

另一次长文案与音色克隆回归中，进程峰值约 2.81 GiB。该组覆盖无原文及带原文克隆、重复提取、缓存扩容与再次合成。短句峰值不能作为所有文案的内存上限。

调试版和发行版各通过 25 项单元测试，两种构建的 Lint 均无问题。模拟器通过上述 2 项原生回归及 10 项应用测试。签名包通过 APK v2、v3 验签、16 KiB 对齐和无内置模型检查。覆盖安装 1.1.2 后，1.1.3 成功恢复原有 40 字、3 句的示例草稿。

### 1.1.2 验证记录

- 调试版和发行版各通过 25 项 JVM 测试，两个构建的 Lint 均无问题。发行包通过双架构引擎、无模型、签名和 16 KiB 对齐检查。
- Android 15 x86_64 模拟器上，在 1.1.1 中用合成参考音创建 0.6B 个人音色。覆盖安装签名版 1.1.2 后，原草稿、模型和音色仍然可用，成功生成试听。
- 1.7B 预设模型和共享组件在模拟器中通过镜像 1 下载。Base 使用同一镜像分段下载并放入测试缓存，应用核对完整哈希后加载。两款模型同时安装时只保留一份共享组件。
- 断网实测 1.7B 预设合成、特征提取及有原文和无原文两种克隆，均通过音频长度、有限值和非静音检查。另通过 10 项设备测试，覆盖模型目录、草稿保存、应用更新、音频解码和界面操作。模拟器仅分配 2.5 GB 内存，整组 1.7B 合成用时约 15 分钟，未在 ARM64 真机测量速度。

### 1.1.1 验证记录

- Debug 和 Release 各通过 23 项 JVM 测试，Lint 均无报错。更新测试覆盖桌面版过滤、预发布与草稿过滤、数字版本比较、文件大小与校验值、签名和包名校验、系统文件保存。
- Android 15 x86_64 模拟器中，从正式签名的 1.1.0 覆盖升级到 1.1.1，保留原有草稿、作品与使用中的 Kokoro 模型。手动检查能识别新版模型。
- 模拟器通过镜像完整下载五种模型的六个文件，校验并加载成功。Kokoro 量化版中断后在两条镜像间换线续传。千问克隆和预设共用同一份已验证的 tokenizer。镜像结果仅代表测试时的网络，未覆盖所有地区和运营商。

### 1.1.0 验证记录

- Debug、Release 各通过全部 17 项 JVM 测试，两种构建的 Lint 检查通过。签名包通过 APK v2、v3 验签。两种架构共 8 个原生库的 ELF 加载段和 APK 中的存放位置通过 16 KiB 对齐检查。
- Android 15 x86_64 模拟器上通过 6 项设备测试。检查了完整的千问预设合成及有原文、无原文两种克隆。另在空安装上复测了拒绝下载。实际使用模型管理界面完成了手动检查、MeloTTS 断点续传、两种 Kokoro 导入、千问下载中断与 GGUF 本地安装。
- 在同一台设备上用签名包覆盖 1.0.0，断网恢复和播放原有作品。在未授权麦克风的情况下导入 7.3 秒的合成参考音，创建个人音色。重启后用不同文案合成两句配音，系统文件选择器实际导出了 WAV、MP3 和 SRT。移除模型和个人音色后已生成的作品仍可播放。
- Android 8.0 x86_64 模拟器上通过 6 项兼容性测试，涵盖千问 JNI 加载、WAV 和 MP3 参考音频解码、版本解析、作品恢复和取消下载。签名包还验证了本地安装 Kokoro 量化版、断网生成与重启恢复。该设备未测试完整的千问推理。
- 测试参考音是合成语音。未使用真人录音，未连接 ARM64 实体设备，也未验证真实麦克风收音效果。没有在应用中接入远程语音服务。

## 第三方组件

扫码界面使用 ZXing Android Embedded 4.3.0 和 ZXing Core 3.5.3，采用 Apache License 2.0。

点主界面顶部的「关于」可查看开源许可。除上面的原生依赖，还包括 [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh)、[MeloTTS](https://github.com/myshell-ai/MeloTTS)、[Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS)、[ONNX Runtime](https://github.com/microsoft/onnxruntime)、[eSpeak NG](https://github.com/espeak-ng/espeak-ng)、[Jump3r](https://repo.maven.apache.org/maven2/de/sciss/jump3r/1.0.5/)、[Apache Commons Compress](https://commons.apache.org/proper/commons-compress/) 和 [AndroidX](https://android.googlesource.com/platform/frameworks/support/)。
