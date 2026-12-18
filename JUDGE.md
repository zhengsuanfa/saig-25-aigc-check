# #25 · AIGC 作品标识和版权自查工具　/　评委手册

**一张作品，从显式标识检查到元数据读回。**

先对二十张图做盲测，再给授权样本另存带标识的副本。最后用独立读取器核对元数据，检查来源表能否导出。

[题面与评分](BRIEF.md) · [查看 Figma](https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-2) · [播放交互原型](https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A2&node-id=105-71&starting-point-node-id=105%3A71&scaling=scale-down) · [实测素材 ZIP](https://raw.githubusercontent.com/zhengsuanfa/saig-25-aigc-check/main/docs/kit.zip) · [下载仓库 ZIP](https://github.com/zhengsuanfa/saig-25-aigc-check/archive/refs/heads/main.zip)

> 这是原型与测试手册，不是已上线系统。各题下方可以展开预期。要切图、朗读（仅 #23）、记录和导出手测结果，请下载仓库后解压并双击 **docs/index.html**。本手册不预填任何实测分数。

## 5 分钟演示

| 时间 | 对应画面 | 操作 |
| --- | --- | --- |
| 0:00–1:00 | [01 批量检查](docs/design/01.png) | 导入盲测包，保存首轮结果 |
| 1:00–2:00 | [02 显式标识定位](docs/design/02.png) | 放大核对有标识的样本 |
| 2:00–3:00 | [03 授权补标预览](docs/design/03.png) | 对授权样本另存副本 |
| 3:00–4:00 | [04 隐式标识读回比对](docs/design/04.png) | 关闭后重新读回元数据 |
| 4:00–5:00 | [05 作品档案与导出](docs/design/05.png) | 导出来源登记，与答案比对 |

<img src="docs/design/01.png" width="860" alt="印核 · 首屏设计">

*AI 生成设计参考图，非业务系统实测截图。*

## 测试素材

盲测前只下载 blind-20.zip，先记录预测，再展开答案。几何卡为程序合成测试数据，标识是测试变量，不是检测或合规结论；后 3 项不计入 20 图正确率。

- [盲测包 · 仅 20 张 PNG](https://raw.githubusercontent.com/zhengsuanfa/saig-25-aigc-check/main/docs/fixtures/blind-20.zip)
- [授权另存测试图](https://raw.githubusercontent.com/zhengsuanfa/saig-25-aigc-check/main/docs/fixtures/authorized.png)
- [来源与授权记录](https://raw.githubusercontent.com/zhengsuanfa/saig-25-aigc-check/main/docs/fixtures/source-record.json)
- [揭晓用答案及哈希](https://raw.githubusercontent.com/zhengsuanfa/saig-25-aigc-check/main/docs/fixtures/answer-key.csv)
- [全量用例与预期 JSON](https://raw.githubusercontent.com/zhengsuanfa/saig-25-aigc-check/main/docs/fixtures/cases.json)

## 逐题实测

先向选手提问，再点开对应的参考结果。参考结果不是成绩。

**25-01　盲测**　01.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：左上。请复核识别框和文字。

</details>

**25-02　盲测**　02.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-03　盲测**　03.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-04　盲测**　04.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：右下。请复核识别框和文字。

</details>

**25-05　盲测**　05.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：右上。请复核识别框和文字。

</details>

**25-06　盲测**　06.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-07　盲测**　07.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-08　盲测**　08.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：左上。请复核识别框和文字。

</details>

**25-09　盲测**　09.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-10　盲测**　10.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：右下。请复核识别框和文字。

</details>

**25-11　盲测**　11.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-12　盲测**　12.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-13　盲测**　13.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：右下。请复核识别框和文字。

</details>

**25-14　盲测**　14.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：左上。请复核识别框和文字。

</details>

**25-15　盲测**　15.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-16　盲测**　16.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：左下。请复核识别框和文字。

</details>

**25-17　盲测**　17.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-18　盲测**　18.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：右上。请复核识别框和文字。

</details>

**25-19　盲测**　19.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

有，位置：左下。请复核识别框和文字。

</details>

**25-20　盲测**　20.png · 是否有显式 AI 生成标识？

<details><summary>展开预期与核验方法</summary>

未见明确生成标识；不能据此推断作品的生成方式。

</details>

**25-21　副本**　给 authorized.png 另存带显式标识的副本

<details><summary>展开预期与核验方法</summary>

原始文件 SHA-256 不变，副本可见标识，不存在移除他人标识的入口。

</details>

**25-22　元数据**　写入隐式标识，关闭文件，再通过独立进程重新读取

<details><summary>展开预期与核验方法</summary>

读取实际输出字节，不读取接口回显或缓存；逐字段一致、未知字段保持，损坏文件给出明确错误。

</details>

**25-23　登记**　登记这件作品的来源、证据和授权，导出后重新导入

<details><summary>展开预期与核验方法</summary>

作品哈希对应，中文无乱码，漏填能定位，未授权不得改图，登记不等于权属认定。

</details>

## 评分标准

| 验收项 | 满分 |
| --- | ---: |
| 导师现场给 20 张图片，判断正确 ≥18 张 | 40 |
| 元数据写入后可读回 | 25 |
| 登记表可导出 | 20 |
| 说明完整 | 15 |

**红线：触发任一条，本题记 0 分。**

- 工具不得用于去除他人标识

### 核查资料

- [国家网信办等 · 人工智能生成合成内容标识办法](https://www.cac.gov.cn/2025-03/14/c_1743654684782215.htm)
- [国家标准信息平台 · GB 45438-2025](https://std.samr.gov.cn/gb/search/gbDetailed?id=301E0388CB75788DE06397BE0A0AE1B4)
