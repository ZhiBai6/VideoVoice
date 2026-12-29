# VideoVoice 视频配音助手

在 Windows x64 上把文案转成视频旁白。VideoVoice 支持 Kokoro、MeloTTS 和 Qwen3-TTS 0.6B / 1.7B，可逐句选择音色、批量配音，并导出 WAV、MP3 和 SRT 字幕。安装模型后可以离线配音。

## 下载与启动

1. 在 [GitHub Releases](https://github.com/ZhiBai6/VideoVoice/releases/latest) 下载 `VideoVoice-版本号-win-x64.zip` 完整本体。GitHub 自动生成的 Source code 压缩包仅供开发使用。
2. 解压到可写目录，双击 `VideoVoice.exe`。首次启动按需下载模型，也可以从本地导入。详见 [使用说明](使用说明.txt)。
3. 写入文案、选择音色并生成配音。使用千问时可通过“一键测速”选择 CPU 或 Vulkan，也可用本人或已获授权的录音创建个人音色。

软件默认通过本仓库的 [签名清单](https://github.com/ZhiBai6/VideoVoice/releases/latest/download/VideoVoice.json) 每天检查更新。新版本经用户点击“一键更新”后下载。软件检查和模型检查可分别关闭。

## 局域网配音

[Windows 1.1.0](https://github.com/ZhiBai6/VideoVoice/releases/tag/v1.1.0) 与 [Android 1.2.0](https://github.com/ZhiBai6/VideoVoice/releases/tag/android-v1.2.0) 支持配对。在电脑安装所需模型后，手机可以直接使用电脑的算力，不需要下载模型。电脑和手机仍可各自离线使用。详见[安卓安装和使用说明](android/README.md)。

1. 电脑打开 VideoVoice，在主窗口点「局域网」。选手机能访问的 IPv4 地址和千问计算设备，点「开启连接」。默认不共享个人音色。需要时在开启前勾选共享，手机只能选用，无法下载电脑音色包。
2. 手机在「计算设备」中点「PC 计算」。扫码配对，或「查找电脑」后输入电脑显示的 8 位校验码、6 位配对码。也可手填地址。配对码三分钟内可用一次。关闭配对窗口后，已配对的手机可继续使用。
3. 手机选择电脑上的「千问 1.7B · 预设音色」或「千问 1.7B · 音色克隆」。克隆需使用对应大小的个人音色。创建音色时仅使用本人或已获授权的录音。
4. 点「生成配音」。电脑按句返回语音，手机自动拼接并将 WAV 和 SRT 存入「作品」，导出 MP3 时在手机编码。断网后仍能播放、导出已完成的作品。点「本机」即可切回手机已安装的模型。

局域网功能在桌面程序内运行，每次启动默认关闭。仅在可信网络使用。TCP 42861 用于 TLS 配对和计算，UDP 42861 用于手动查找。若有防火墙提示，仅允许专用网络。访客 Wi-Fi 或设备隔离可能阻止互访。无需公网端口映射。

PC 计算时，文案和必要的音色特征、原文或新录音会发到已配对的电脑。电脑端使用单独的推理实例，不写入桌面历史或片段缓存。可同时配对多台手机，同一时间仅处理一条计算请求。取消或连接中断时不保存未完成的作品，恢复连接后可从草稿重新生成。关闭连接或退出电脑版会撤销全部配对。

## 本体版与分发助手

源码仓库不包含预编译程序、模型权重或私钥。开发时按下文安装 Python 3.12 环境，并构建原生后端。也可以从官方同版本的完整本体中将 `backends` 下的 `ffmpeg.exe`、`qwen-cpu.exe`、`qwen-vulkan.exe` 放到项目的对应目录。打包请保留 `models/qwen3-tts-0.6b/LICENSE`，并使用新的目标文件名。

```powershell
.build\venv\Scripts\python.exe tools\build.py
.build\venv\Scripts\python.exe tools\portable.py --lite VideoVoice-Windows-x64-Lite.zip
```

模型的初始版本定义在 src/model_install.py。下载和本地导入均核对 SHA-256。src/model_dialog.py 提供首次安装、增装和版本更新入口。已装模型按当前版本的文件结构、大小识别。常规打包自测需要安装所有模型。只在单独的空模型测试目录运行下列自测，会从 GitHub 下载并安装 MeloTTS，写入隔离测试数据并生成一条示例旁白。

```powershell
Start-Process -FilePath .\VideoVoice.exe -ArgumentList '--self-test','--model-check' -Wait -WindowStyle Hidden
```

分发助手独立于配音程序，源码位于 tools/distribute。用 Windows .NET Framework 的 csc.exe 编译，需先生成 .build/VideoVoice.ico。固定清单对应原多引擎版、测速版、克隆版及首个按需下载版。将来新增运行库时优先用新的正式本体 ZIP 作为源。助手不会删除目标电脑上的旧文件，若新版本要求移除旧组件应使用新文件夹全新解压。

## 软件本体更新与发布

默认更新源为 `ZhiBai6/VideoVoice`，由 `src/app_version.py` 中的 `DEFAULT_REPO` 指定。在“软件更新”中可以恢复默认、改用其他公开 GitHub 仓库或 HTTPS 目录，清空并保存即可停用。可在首次启动前把一行地址写到 VideoVoice.exe 旁的 UTF-8 文件 `update-source.txt`。本机已保存的 `data/software-update.json` 优先，包括用户主动清空地址的选择。地址中不可包含凭据和查询参数。清单、ZIP 必须允许匿名 HTTPS 下载，并通过内置公钥校验。

### GitHub Actions 自动发布

[Windows 工作流](https://github.com/ZhiBai6/VideoVoice/actions/workflows/windows.yml) 在推送到 `main`、向 `main` 提交拉取请求或手动运行时执行构建、测试和启动检查。以上操作不会发布版本，也不会读取正式签名密钥。

发布前请确认工作区里的改动已经提交，并选择一个高于最新正式版的三段式版本号。例如，从 1.0.0 升级到 1.0.1 时，在准备发布的提交上运行

```powershell
git push origin main
git tag -a v1.0.1 -m "VideoVoice 1.0.1"
git push origin v1.0.1
```

推送版本标签将触发正式发布。工作流只在云端检出的副本中按标签写入版本号，无需手改 `src/app_version.py`。使用 `v主版本.次版本.修订号`，每段最多五位，不带前导零或预发布后缀。不要重复使用旧标签。

1. 构建任务在 Windows x64 上打包主程序，重新编译更新器和发布助手，运行测试和打包后的启动自检。复用经 SHA-256 校验的 v1.0.0 中的 FFmpeg，请保留该版的完整本体附件。千问 CPU 和 Vulkan 后端由当前版本的 `tools/qwen_worker.cpp` 与校验过的 qwentts.cpp、ggml 源码编译。两个平台共用 `android/prepare.py` 中固定的上游版本和摘要。1.0.0 后端不能用于 1.7B。
2. 签名任务在独立运行器上核验上一个正式版的签名清单，用受限环境 `videovoice-release` 中的 `VIDEOVOICE_SIGNING_KEY` 生成增量包和 RSA/SHA-256 签名清单。只有签名步骤接收密钥。该签名由 VideoVoice 客户端验证，Windows Authenticode 代码签名需另行配置。
3. 发布任务创建草稿，检查完整本体、上一版到新版的增量包、`VideoVoice.json` 和 `SHA256SUMS.txt` 四个附件。远端摘要、标签提交和上个版本均与预期一致后，再将草稿发布为最新正式版。客户端从固定地址获取更新，跳版本时可下载完整本体。

若任务失败，在 Actions 查看失败步骤。网络故障可重新运行任务。若已存在同名草稿，先核对其内容和失败原因，处理未完成的草稿后再重试。工作流不会覆盖同名正式版。已发布版本有问题时，请修复后发布更高版本。

仓库管理员应限制能够推送版本标签和修改工作流的人员。环境的部署规则仅放行 `v*.*.*` 标签，禁用分支访问。保留本机发布密钥和账户恢复资料，切勿提交 `.publisher` 目录、上传到 Release 或保存到 Actions 构建产物。有关权限配置可参阅 [GitHub 环境部署规则](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments)。

### 本机手动发布（备用）

1. 在原发布电脑的原 Windows 账户下工作。备份并保护 `.publisher` 和账户恢复资料。私钥通过 [Windows DPAPI](https://learn.microsoft.com/en-us/dotnet/api/system.security.cryptography.protecteddata?view=netframework-4.8.1) 绑定当前用户，仅复制加密文件无法保证在新账户或重装后恢复。切勿分发该目录，也不要用新密钥覆盖。源码只保留 `tools/app_update/release-public.xml` 作为编译进更新程序的公钥。私钥丢失或更换后需要另行向客户端分发带新公钥的可信本体。
2. 修改 `src/app_version.py` 的三段式数字版本号，须高于旧版。按上面的命令在关闭 VideoVoice 后重新构建并生成一个新的纯本体 ZIP。建议用短路径，避免旧版 .NET 的路径长度限制。构建依赖 .NET Framework 4.8、PowerShell 和本项目的 Python 环境，安装端无需开发环境。
3. 双击根目录的 `VideoVoice-Publisher.exe`。选新版纯本体 ZIP、保存目录和上次签名的 `VideoVoice.json`，填写更新说明并点“生成发布文件”。首版不选旧清单。每次生成独立的 `VideoVoice-版本号` 目录，含签名清单、完整本体 ZIP 和可选的增量 ZIP。助手只在本地生成文件，保存目录中不能已有同名版本文件夹。
4. 先核验生成的清单与软件版本，验证新版本可启动且可正常配音。可在已装模型的开发机运行 `VideoVoice.exe --self-test --local-release "清单完整路径"`。程序在 .build 下建立隔离的自测目录。保留每版签名清单，供下次生成增量包。

### 发布到一个固定地址

- GitHub Releases 使用公开仓库。将版本目录中的文件分别作为同一个正式 Release 的附件上传，发布为最新正式版。清单必须命名为 `VideoVoice.json`。客户端按 [GitHub 的最新发布附件链接规则](https://docs.github.com/en/repositories/releasing-projects-on-github/linking-to-releases) 使用 `https://github.com/owner/repo/releases/latest/download/VideoVoice.json`。无需上传源码、密钥和开发工具。
- 自有 HTTPS 地址可用静态文件目录。先部署两个 ZIP（如有增量），最后替换同目录的清单，避免清单提前生效。清单建议禁用长期缓存。保持原文件名，建议保留上一版本的压缩包一段时间，兼容尚未刷新的客户端。不要把整个版本文件夹再压成一个 ZIP 上传。

### 校验与恢复

- 自动检查默认开启，设置来源后每 24 小时最多自动检查一次。前台会显示版本、说明和体积，点击“一键更新”才会下载。更新工具使用内置公钥核验 RSA/SHA-256 签名，再核对包和目标文件的 SHA-256。版本不匹配或增量包缺失时可改用完整本体，签名错误或文件损坏会终止安装。
- 安装暂存于 `data/software-updates`。退出主程序后，独立进程锁定应用，复查文件，逐项备份并替换，最后通过 `--check-upgrade` 检验启动与版本。失败时尝试恢复并重启。已完成任务会在下次启动清理。意外断电可能留下未完成的任务目录，先保留其中的 backup 和个人数据，再用完整本体修复。
- 只新增或替换签名清单内的程序文件。不会删除已不再使用的旧文件。需要移除旧依赖时应单独规划迁移。软件更新和模型回退互相独立。
- Windows 测试 `tests/test_program_cycle.py` 使用独立临时密钥、自签本地 HTTPS 和替身程序，不读正式私钥、不接触公网。网络版程序和本地发布助手由 `tools/app_update/build.ps1` 一起编译。

## 模型版本管理

- `src/model_sources.py` 读取 [sherpa-onnx 语音模型发布页](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models) 和 [Qwen3-TTS GGUF 仓库](https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/tree/main)。GitHub API 限流时尝试同一发布页的资源列表。千问按清单内的提交标识构造下载地址。只有已支持的文件名、模型系列和量化格式会进入更新列表。
- `src/model_monitor.py` 在后台读取元数据，默认每 24 小时最多自动检查一次。开关、检查时间和最近一次结果随电脑保存在 `data/model-check.json`。可随时手动检查。未取得校验值或来源无法访问时，对应组件不参与更新。
- `src/model_update_ui.py` 分别显示 MeloTTS、Kokoro 和千问的本机与发布源版本。千问按已安装组件的内容生成统一短编号。仓库提交变化而文件未变时不触发下载。
- `src/model_updates.py` 只下载发生变化的压缩包或 GGUF 文件，按内容区分续传缓存。在新的版本目录内准备文件，千问未变组件优先使用同卷硬链接，不能创建时复制。先验证 SHA-256 和必要文件，再由独立进程 `src/model_probe.py` 在 CPU 上静音试合成，失败或取消时不切换。
- `src/model_paths.py` 用 `models/.vv-versions/active.json` 一次性切换整批模型。初始目录不移动。保留各组上一版，离线回退前再次校验文件及试合成。片段缓存包含版本标识，原始版本沿用已有缓存。迁移时需复制完整 models 目录。纯本体包排除所有模型权重、版本目录和用户数据。
- 可执行 `python -m pytest tests/test_model_updates.py` 运行离线测试。执行下列打包自测会检查公开版本源，将设置、结果和截图写入独立的测试目录，不会下载或切换模型。

```powershell
Start-Process -FilePath .\VideoVoice.exe -ArgumentList '--self-test','--updates-check','--updates-only' -Wait -WindowStyle Hidden
```

## 项目结构

- `src/app.py` 管理主窗口、任务、试听、批量配音和导出。
- `src/lan_dialog.py` 和 `src/lan.py` 提供局域网开关、手机配对和独立的手机配音任务。
- `src/engine.py` 负责 TXT / SRT 解析、句子修订、音频拼接、字幕计时和 SQLite。
- `src/engines.py` 隔离三个引擎，管理音色映射、Qwen CPU 和 Vulkan 子进程以及 FFmpeg 采样率转换。
- `src/benchmark.py` 负责千问的同文测速、音频校验和设备选择。
- `src/voices.py` 处理参考音频、个人音色档案和 .vvpack 文件。`src/voice_dialog.py` 提供本机克隆、试听、音色管理与迁移界面。
- `src/microphone.py` 在点击“开始录音”后使用 Qt 的 QAudioSource 读取选中的麦克风，按设备首选格式采样，最多 30 秒。原音在内存中转换为单声道 WAV，只有手动另存时才写入音频文件。回听和录音不依赖模型。
- `tests/test_recording.py` 使用模拟音频输入测试录音、释放设备、重录、回听、另存和异常恢复。设置 VV_MODELS、VV_CLONE_TEST 和对应的 VV_CLONE_TEXT 后可用已获授权的样本运行本机克隆测试，不会打开真实麦克风。
- `src/widgets.py`、`src/dialogs.py` 提供音色选择、波形和编辑窗口。
- `models/kokoro-multi-lang-v1_1` 保存完整精度 ONNX 模型、音色和词典。
- `runtime` 是 PyInstaller 运行库。开发和测试环境在 `.build` 下。
- `data` 和 `exports` 为用户数据，应在备份、升级或迁移时单独保留。

## 开发

在已交付的项目根目录用 PowerShell 运行下列命令。隔离环境已配置好。

```powershell
.build\venv\Scripts\python.exe src\app.py
.build\venv\Scripts\python.exe -m pytest --cov=src --cov-report=term-missing
```

重建应用前先退出 VideoVoice。默认构建会更新根目录的 exe 和 runtime。如需保留旧安装，先用 `tools/link_qwen.ps1 -Destination <新目录>\backends` 构建后端，再用 `tools/build.py --output <新目录>` 在单独目录打包。

```powershell
.build\venv\Scripts\python.exe tools\build.py
```

执行打包自测会在 `.build/verify-*` 生成独立的测试数据、录音、截图和结果，播放器会静音。正常使用无需执行。

```powershell
Start-Process -FilePath .\VideoVoice.exe -ArgumentList '--self-test' -Wait -WindowStyle Hidden
Start-Process -FilePath .\VideoVoice.exe -ArgumentList '--self-test','--speed-check' -Wait -WindowStyle Hidden
```

第二条命令会先点击“一键测速”，验证计时、设备选择和空白历史，再用所选设备继续执行混合配音与导出测试。成绩与窗口截图分别存入本次测试目录下的 result.json 和 speed.png。

## 个人音色与迁移

个人音色使用 [Qwen3-TTS 0.6B Base](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) 和同版 [Q8 GGUF 转换](https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/tree/main)，与预设音色共享 tokenizer。将 `qwen-talker-0.6b-base-Q8_0.gguf` 放入 `models/qwen3-tts-0.6b`。模型 SHA-256 为 `d54dbaf10591421fa764ed630d764efa717ae40cd959bd48c66d4eb1af226426`，大小为 992615488 字节。

通过 FFmpeg 将 3–30 秒的 WAV、MP3 或 FLAC 转换为 24 kHz 单声道浮点 PCM。后端 `--clone` 模式使用 qt_extract_voice_ref 提取音色向量。提供原文时携带 RVQ 码和文字，未提供时只保存音色向量。试听结果在内存中播放。确认保存后写入 data/studio.sqlite 的 personal_voices 表。音色 ID 为 vv- 和特征与原文的内容摘要，重命名不改变 ID。个人音色可与预设音色混用。删除后原片段缓存不能绕过音色存在性检查。

音色包为 UTF-8 JSON，格式为 VideoVoice/Qwen3-TTS-0.6B-Base/1。一个文件包含 1–256 个音色，导入前检查格式、字段、长度、数值范围和特征摘要，整批验证成功后用一次事务写入。文件包含可重建声音的信息和录音原文，未经加密，请妥善保管。请勿将用户音色、录音和工作库打入分发包。

打包版完整自测以下列命令运行，生成单说话人参考录音，使用 MP3 克隆、试听、导出、导入全新数据库后朗读另一句并导出。测试数据与用户目录隔离。

```powershell
Start-Process -FilePath .\VideoVoice.exe -ArgumentList '--self-test','--clone-check' -Wait -WindowStyle Hidden
```

## 千问测速

测速独立启动 CPU 和 Vulkan 子进程，依次测试同一句中文与 Serena 音色。两个后端仅在收到 `--benchmark` 时固定采样种子为 42。用 `time.perf_counter()` 对每次同步请求到收到有效 PCM 的时间计时。各预热一次，随后各三次，按耗时中位数升序选择，精确相等时选择 CPU。测速绕过片段缓存和正常配音的 GPU 回退，超时、异常或无效音频不会计为有效设备成绩。

只有一种方式通过则选择该方式。取消或全部失败保留原选择。成功后的本机选择与最近成绩分别保存在 SQLite config 的 `qwen_device` 和 `speed_result`。手动切换会覆盖选择，恢复旧草稿与历史时优先使用本机选择。测速只影响之后的千问推理，不改动当前作品。

如需另行搭建构建环境，使用 Python 3.12 x64 执行下列命令。模型只需下载一次。下述第一份归档对应 Kokoro，其他组件见下文。

```powershell
py -3.12 -m venv .build\venv
.build\venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

将 [sherpa-onnx 官方模型包](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_1.tar.bz2) 解压到 models 下。此版使用的归档 SHA-256 为
`b78e1ac42b852e839cceaafbe88f66806bf5860992d1d7b9a3f2ad1198427aed`。

## 语音和格式

- [Kokoro v1.1 中文版](https://huggingface.co/hexgrad/Kokoro-82M-v1.1-zh) 通过 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 在 CPU 上运行。音色编号依据 [官方音色表及样例](https://k2-fsa.github.io/sherpa/onnx/tts/all/Chinese-English/kokoro-multi-lang-v1_1.html)。本版提供模型中编号 3 至 102 的中文音色。模型许可保留在 models 目录。
- WAV 为单声道 24 kHz、16 位 PCM。MP3 使用内置的 lameenc 以 128 kbps 编码。Qt Multimedia 负责播放，不依赖 PATH 中的 ffmpeg 命令。
- SRT 为带 BOM 的 UTF-8。开始与结束时间来自同一条 WAV 的采样点，句间留白不计入上一条字幕。SRT 输入仅读取文案。
- 汉字、英文和数字可混排。罕见地名、人名、单位、缩写和多音字建议试听后按句改读音。可在修改前用换行切分长句。
- 界面采用 PySide6。开发依赖见 requirements-dev.txt，随包的第三方元数据及许可可在 runtime 下查看。

## 引擎切换与迁移

产品内部保留原来 3–102 的 Kokoro 音色编号，103 是 MeloTTS，110–118 是 Qwen3-TTS 的命名音色。留空的逐句音色继承全局设置。旧版草稿没有 device 字段时使用 CPU。Kokoro 缓存键不变，其他引擎按模型、音色、文本、速度及实际推理设备区分。指定的音色确定引擎，切换全局不改变逐句指派。

运行版由 VideoVoice.exe、runtime、backends、models 和中文说明构成。模型目录及后端均为随应用提供的资源，日常重建 GUI 无需重新生成它们。`tools/portable.py` 使用明确的文件清单制作压缩包，不收录个人数据。

- [MeloTTS 中文英文模型](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-melo-tts-zh_en.tar.bz2) 解压到 models。原始归档 SHA-256 为 `826530766943389dad1512371db97997f51676922039268178105d79b5db8217`。
- [Qwen3-TTS 0.6B CustomVoice](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice) 使用 [Serveurperso 的 Q8 GGUF 转换](https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/tree/b7ee2e8c7459c3bea99da23e3d178125a7d1713c)。将 `qwen-talker-0.6b-customvoice-Q8_0.gguf` 和 `qwen-tokenizer-12hz-Q8_0.gguf` 放在 `models/qwen3-tts-0.6b` 内。SHA-256 分别为 `4eb38675c736ed6ac72012846ac8d6ef80e5af8bc05726870f0b3a6569588519` 与 `1883beeed99348fc35e23dd225e9082f93f6f8c109330a33d935baa8acdbfd94`。
- 原生桥接程序使用 [qwentts.cpp](https://github.com/ServeurpersoCom/qwentts.cpp/tree/f7e9ad57e01b2fb6a3f55785d683e09a19cc0153) 和对应 ggml 子模块 9b044a1。两份程序独立链接，CPU 版本不加载 Vulkan。子进程使用匿名管道交换 UTF-8 与单声道浮点 PCM，没有网络服务。取消时只关闭该引擎专属的子进程。
- `backends/ffmpeg.exe` 为 imageio-ffmpeg 0.6.0 提供的 [Gyan FFmpeg 7.1](https://www.gyan.dev/ffmpeg/builds/) Windows 构建，GPL v3 或后续版本，[源代码](https://ffmpeg.org/releases/ffmpeg-7.1.tar.xz)。独立进程用于将 MeloTTS 的 44.1 kHz 转为 24 kHz，并对千问配音使用 atempo 调整语速。

## 原生后端构建

项目已在 `.build/qwen` 保留原生源码及独立构建目录。对桥接程序进行修改后可运行 `tools/link_qwen.ps1` 再链接；需要 MinGW-w64 GCC 15 x64。若从全新目录构建，将上述固定版本的 qwentts.cpp 及子模块放入 `.build/qwen/upstream`，使用 CMake 3.31 与 Ninja 编译。命令在 `.build/qwen` 下执行。Windows 的 Vulkan 构建还需要 Vulkan 头文件、SPIRV-Headers 和 glslc，或提供这些工具的 Vulkan SDK。

```powershell
$common = @('-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DGGML_NATIVE=OFF','-DGGML_OPENMP=OFF','-DBUILD_SHARED_LIBS=OFF','-DGGML_AVX2=ON','-DGGML_AVX=ON','-DGGML_FMA=ON','-DGGML_F16C=ON','-DGGML_AVX512=OFF','-DGGML_AVX_VNNI=OFF','-DCMAKE_EXE_LINKER_FLAGS=-static -s')
cmake -S upstream -B cpu @common -DGGML_VULKAN=OFF
cmake --build cpu --target qwen-tts --parallel 6
cmake -S upstream -B gpu @common -DGGML_VULKAN=ON
cmake --build gpu --target qwen-tts --parallel 6
```

在根目录执行 `tools/link_qwen.ps1`。每次只需要修改 Python 界面时执行 tools/build.py 即可。打包自测默认按顺序合成 Kokoro、MeloTTS、千问三句，增加 `--vulkan` 可验证显卡设备和回退情况。
