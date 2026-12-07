# face-circle · 本地人脸圈选

在本地照片上检测人脸并画框、按从左到右编号，另存为 PNG，保留原图；同时输出逐脸像素坐标与置信度，供后续流程复用。适合合照人数盘点、拍摄质量初筛、打码前的选人定位。

**能力边界**：仅做位置标注，圈线不遮挡人脸；不做打码、匿名化或身份比对。检测结果为「可见人脸数」，遮挡、背身、远距离小脸可能漏检，检测数不等于现场真实人数。

## 安装与权限

在 ToolPlane 插件中心同步包含此版本的仓库来源，将 `face-circle` 添加到工作区，在 Pi Agent 中选用并应用修订，然后新建会话。包通过 `pi.skills` 提供技能，不注册同名工具；Agent 需要已授权的本地命令执行、读输入图及写输出目录权限。

在独立 Python 环境中安装随包 `requirements.txt` 指定的依赖：从插件根目录运行 `python -m pip install -r skills/face-circle/requirements.txt`。安装可能需要联网，应先获授权；离线环境可从已批准的本地依赖源安装。推理读取技能目录下的 `assets/yunet.onnx`，无需联网、凭据、MCP 或配置键。再分发时请保留随包许可与模型署名。

## 使用与结果

向 Agent 提供可读的本地图片和一个尚不存在的 `.png` 输出路径，例如：“把 `input.jpg` 中检测到的人脸圈出，另存为 `circled.png`。” 从插件根目录手动运行等价命令：

```sh
python skills/face-circle/scripts/annotate.py --input "input.jpg" --output "circled.png"
```

成功时 stdout 返回 JSON，含 `ok`、`count`、`faces`（每项含 `id`、`bbox` 像素坐标 `[左,上,宽,高]`、`score` 置信度）、`output`。仅按实际结果报告检测数及输出位置；零检出不代表图中无人。若进程非零退出、结果无效或没有生成新图，不得报告成功。按错误检查输入是否可解码、目标目录是否可写、当前 Python 环境是否装齐依赖，以及模型文件是否完整。不要以猜测填补失败结果。
