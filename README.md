# 5P 医学视频工作流

基于 v1.10.1 的可移植 Codex Skill。将仓库克隆到 ~/.codex/skills/5p-medical-video-workflow 并重新打开会话。用 “$5p-medical-video-workflow 继续制作这期访谈” 调用。使用 Python 3.9+、FFmpeg 和 ffprobe。下载与本地识别按需准备 yt-dlp 和 Whisper。百度接入需另行配置本机授权客户端。无内置凭据、媒体、字体或自动发布功能。

## v1.10.1 视频命名更新

下载本仓库中的 5p-medical-video-workflow-v1.10.1.zip 并解压，将其中的 5p-medical-video-workflow 目录放入 ~/.codex/skills。克隆本仓库时可直接用仓库根目录作为技能目录。二者选一种即可。

长视频、课程分集、APP 系列专栏和配套精选片的英文上传标题仅用英文字母、数字、下划线。详见 [命名规范](命名规范.md)。每个视频目录交付一份 UTF-8 的中英文标题对照.txt，字段间使用制表符。

```text
中文标题	英文标题	视频文件名	原文件名
第一集 学习习惯	Learning_01_Study_Habits	Learning_01_Study_Habits.mp4	第一集 学习习惯.mp4
```

在技能根目录执行 `python3 check_video_names.py "视频目录"`，可同时传入多个目录。该命令只读，检查标题、重名及对照表完整性。将结果作为 G8 证据之一。另用 `python3 verify_release_gates.py "项目清单.json"` 检查版本锁和证据引用。课程资料和账户凭据留在本机。workflow.txt 的百度命令示例依赖另行配置的授权客户端，包内不提供该客户端。

## 5P 后台课程

只建档时保存未发布课程即可。需要关联视频时，按[上传与核验规则](命名规范.md)区分中文小节标题、英文上传标题和带扩展名的七牛云文件名，先核实云端是双语烧录版。建档和关联视频均不自动上架。配套[系列课程建档流程](https://github.com/ChiMind/5p-app-design-guide/blob/main/references/系列课程建档.md)由套图技能维护。

## 连续队列

在独立项目目录创建 queue.json，示例检查本地视频。

```json
[{"inputs":["source.mp4"],"argv":["ffprobe","-v","error","-show_streams","-of","json","-o","probe.json","source.mp4"],"outputs":["probe.json"],"verify":["python3","-m","json.tool","probe.json"]}]
```

在 Skill 根目录运行 python3 queue.py /path/to/queue.json。macOS/Linux 单进程串行执行，失败退出后修复并重跑同一命令。脚本及依赖文件也应列入 inputs。使用独立、可重复写入的输出路径，必要时提供 verify 检查实际内容。参数与状态会保存在本机，严禁放入凭据。不要运行来源不可信的任务表。队列不提供守护服务，也不会替代内容复核。
