# 从源码运行 OnToGraPh

[Zion 1.0.0 简介](README.zh-Hans.md) · [English](../QUICKSTART.md) · [Italiano](README.it.md)

请先参阅[签名的 Zion 稳定版安装指南](releases/1.0.0/README.zh-Hans.md#安装与升级)。核验并安装 wheel 后，可在检出目录之外[运行语义契约和排序示例](releases/1.0.0/SDK.zh-Hans.md)以测试已安装的软件包。

准备 Git 和带有 sqlite3 模块的 Python 3.10 或更高版本。Windows 用户可将 python3 替换为 py -3。

```sh
git clone https://github.com/sev7enITA/OntoGraph.git
cd OntoGraph
python3 dev.py doctor
python3 dev.py demo
python3 dev.py studio --port 0
```

doctor 显示 Python、SQLite 版本并检查 Studio 资源。demo 输出两个模拟系统的治理结果。打开 Studio 输出的本机地址进入流程建模器，同一地址的 /governance 提供语义工作区。按 Ctrl+C 停止。克隆后，这些操作可离线运行。

端口被占用时使用 --port 0，并打开终端显示的新地址。遇到数据库锁定时，关闭其他写入进程并检查目录权限。保留数据库和日志文件。开发者可运行 python3 dev.py test。安装 uv 0.13.7 后，使用 python3 dev.py setup 和 python3 dev.py lint 检查代码。参见[贡献指南](../CONTRIBUTING.md)、[接口说明](API.md)和[协议](PROTOCOL.md)。
