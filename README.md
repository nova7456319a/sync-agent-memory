# Agent Memory Sync

将已授权的 Agent 会话保存到 Obsidian。以原对话名归档，保留用户和 Agent 两侧可见原文。

当前版本 `v0.1.1`。已有 Obsidian 仓库可直接使用。内置写入器直接保存 Markdown，日常同步时可以关闭 Obsidian。

## 兼容性

| 平台与入口 | 双方原文 | 自动同步 | 删除跟随 | 已验证系统 |
| --- | --- | --- | --- | --- |
| Codex CLI 命令包装器 | 真实回合的用户提问和 Agent 回复均已落盘 | 通过包装器发起的回合完成后自动写入 | 未接入 | Windows · 真实回合及离线演示 |
| WorkBuddy | 真实回合的双方原文均已落盘 | 一次性监听已验证。长期监听暂未提供 | 未接入 | Windows · 隔离仓库 |
| 豆包 Work | 已验证 6 条历史会话按需补录与去重。双方原文待验收 | 新回合自动同步待验证 | 未接入 | Windows · 桌面操作和按需补录 |
| 其他 Agent | 取决于宿主授权会话源 | 有可用事件或无模型增量接口才接入 | 需要可信删除信号 | 按宿主验证 |

同步写入器是普通文件程序。它使用已有文本，运行时无额外模型调用。运行正常的 Agent 回合和初次配置 Skill 仍遵循平台计费。故障记录见 [验收记录](VALIDATION.md)。

## 给 Agent 使用

首次配置、关闭 Obsidian 后的同步条件和真实回合验收步骤见 [使用流程](USAGE.md)。

将 [SKILL.md](SKILL.md) 发给目标 Agent。附一句「按这个 Skill 检查你能否把当前账号会话同步到我指定的 Obsidian 仓库」。每位用户使用自己已授权的仓库和会话源。找不到支持的取数或写入方式时停止自动接入。笔记路径如下。

```text
<仓库>/<Agent>/项目/<项目原名>/<对话原名>.md
<仓库>/<Agent>/Chat/<对话原名>.md
<仓库>/<Agent>/Work/<对话原名>.md
```

## 离线验证

在本目录运行 `python tests/demo.py`。需要 Python 3.9 或以上，无须 Python 第三方依赖、账户或模型调用。演示使用临时仓库和合成数据。

## Codex CLI 接入示例

需要已登录的 Codex CLI、Python 3.9+、已初始化的 Obsidian 测试仓库，以及仓库写权限。测试时建议使用空白仓库和合成消息。下面是 PowerShell 示例，将路径换成自己的。若 `codex` 不在 PATH，用 `--codex "可执行文件绝对路径"`。

```powershell
$vault = "你的 Obsidian 测试仓库绝对路径"
"Reply with MEMORY_SMOKE_OK. Do not use tools." | python -X utf8 tools/codex_run.py --vault $vault --title Host-smoke-test --smoke
```

成功时会生成 `Codex/Work/Host-smoke-test.md`，包含实际提交的用户文本和 CLI 返回的可见回复。一般用法移去 `--smoke`，用 `--workspace` 指定已授权的项目并以 UTF-8 传入提示。包装器只接收通过自己启动的 CLI 回合，每次启动一条新会话。停用时继续用原生 `codex` 命令即可，此示例无需改动全局设置。

该接入使用官方 [Codex CLI JSONL](https://learn.chatgpt.com/docs/non-interactive-mode)。`tools/writer.py` 与 `SKILL.md` 的内置写入器保持一致。

## 正文与删除范围

默认写入用户与 Agent 的可见消息。常见 API 密钥、授权头和私钥格式会被遮盖。其他敏感值仍需在来源适配器处理。自动删除需要可信适配器验证同一账号的会话删除事件，并额外开启写入器的删除入口。当前 CLI 入口只做归档。删除验证通过后，笔记被移至仓库隐藏恢复目录。
