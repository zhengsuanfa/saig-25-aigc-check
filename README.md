# 印核 · AIGC 作品标识和版权自查工具

**SAIG #25　/　T04 文化创意与内容**　·　江岸区墨以文化

[仓库内评委手册](https://github.com/zhengsuanfa/saig-25-aigc-check/blob/main/JUDGE.md)　·　[题目及评分](BRIEF.md)　·　[下载实测材料](https://raw.githubusercontent.com/zhengsuanfa/saig-25-aigc-check/main/docs/kit.zip)　·　[Figma 画布](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-2)　·　[播放原型](https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A2&node-id=105-71&starting-point-node-id=105%3A71&scaling=scale-down)

先对二十张图做盲测，再给授权样本另存带标识的副本。最后用独立读取器核对元数据，检查来源表能否导出。

当前发布的是**设计与评审交接版**。评委页可切图、下载样例、展开参考答案、记录与导出手工实测结果；不连接业务后端，不提供虚构测试成绩。图片为 AI 生成的视觉参考，不是程序截图或史料。Figma 访问沿用原文件权限；没有权限也能查看这五张参考图及交互映射。

## 评委使用

1. 下载仓库、解压并打开 docs/index.html，或阅读上方评委手册，按 01–05 讲解，原型不可用时直接在页面切换图片。
2. 下载材料，用独立运行的待测产品现场操作。展开预期核对，记录通过、未通过或未测，导出本地 JSON。
3. 盲测前只下载 blind-20.zip，先记录预测，再展开答案。几何卡为程序合成测试数据，标识是测试变量，不是检测或合规结论；后 3 项不计入 20 图正确率。

## 设计交接

[画框、尺寸与跳转关系 JSON](figma-map.json) 仅包含本题节点。每行链接为控件、动作、目标；返回或关闭动作可无目标 ID。仅映射设计意图，业务逻辑以题面为准。

| 主画面 | Figma | 操作 |
| --- | --- | --- |
| [01 批量检查](docs/design/01.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-71) | 导入盲测包，保存首轮结果 |
| [02 显式标识定位](docs/design/02.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-72) | 放大核对有标识的样本 |
| [03 授权补标预览](docs/design/03.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-73) | 对授权样本另存副本 |
| [04 隐式标识读回比对](docs/design/04.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-74) | 关闭后重新读回元数据 |
| [05 作品档案与导出](docs/design/05.png) | [定位](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-75) | 导出来源登记，与答案比对 |

## 本地预览和校验

用 Python 3 运行 `python3 tests/verify.py` 校验文件、用例、连线与测试材料；再运行 `python3 -m http.server 8080 --bind 127.0.0.1 --directory docs`，打开 http://127.0.0.1:8080/ 。也可以直接打开 docs/index.html。页面不收集评审数据，记录存在本地浏览器中。

公开仓库请勿提交环境密钥、真实报名记录、私有文档或评委上传的样本。测试样例仅作演示。

## 开发入口

[本题 Claude 独立任务](CLAUDE.md) · [四项目总调度提示词](COORDINATOR.md)
