window.REVIEW={
 "n": 25,
 "title": "AIGC 作品标识和版权自查工具",
 "slug": "saig-25-aigc-check",
 "brand": "印核",
 "gh": "https://github.com/zhengsuanfa/saig-25-aigc-check",
 "site": "https://github.com/zhengsuanfa/saig-25-aigc-check/blob/main/JUDGE.md",
 "page": "103:2",
 "start": "105:71",
 "fig": "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=103-2",
 "proto": "https://www.figma.com/proto/o9pyJblk2NvUkRUOFDsgUY/数命科技?page-id=103%3A2&node-id=105-71&starting-point-node-id=105%3A71&scaling=scale-down",
 "accent": "#006950",
 "soft": "#def0ea",
 "ink": "#10392e",
 "kind": "作品标识与来源登记",
 "label": "一张作品，从显式标识检查到元数据读回。",
 "lead": "先对二十张图做盲测，再给授权样本另存带标识的副本。最后用独立读取器核对元数据，检查来源表能否导出。",
 "walk": [
  "导入盲测包，保存首轮结果",
  "放大核对有标识的样本",
  "对授权样本另存副本",
  "关闭后重新读回元数据",
  "导出来源登记，与答案比对"
 ],
 "screens": [
  "批量检查",
  "显式标识定位",
  "授权补标预览",
  "隐式标识读回比对",
  "作品档案与导出"
 ],
 "note": "盲测前只下载 blind-20.zip，先记录预测，再展开答案。几何卡为程序合成测试数据，标识是测试变量，不是检测或合规结论；后 3 项不计入 20 图正确率。",
 "scores": [
  [
   "导师现场给 20 张图片，判断正确 ≥18 张",
   "40"
  ],
  [
   "元数据写入后可读回",
   "25"
  ],
  [
   "登记表可导出",
   "20"
  ],
  [
   "说明完整",
   "15"
  ]
 ],
 "redlines": [
  "工具不得用于去除他人标识"
 ],
 "refs": [
  [
   "国家网信办等 · 人工智能生成合成内容标识办法",
   "https://www.cac.gov.cn/2025-03/14/c_1743654684782215.htm"
  ],
  [
   "国家标准信息平台 · GB 45438-2025",
   "https://std.samr.gov.cn/gb/search/gbDetailed?id=301E0388CB75788DE06397BE0A0AE1B4"
  ]
 ],
 "files": [
  [
   "blind-20.zip",
   "盲测包 · 仅 20 张 PNG"
  ],
  [
   "authorized.png",
   "授权另存测试图"
  ],
  [
   "source-record.json",
   "来源与授权记录"
  ],
  [
   "answer-key.csv",
   "揭晓用答案及哈希"
  ],
  [
   "cases.json",
   "全量用例与预期 JSON"
  ]
 ],
 "cases": [
  {
   "input": "01.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：左上。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-01"
  },
  {
   "input": "02.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-02"
  },
  {
   "input": "03.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-03"
  },
  {
   "input": "04.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：右下。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-04"
  },
  {
   "input": "05.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：右上。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-05"
  },
  {
   "input": "06.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-06"
  },
  {
   "input": "07.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-07"
  },
  {
   "input": "08.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：左上。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-08"
  },
  {
   "input": "09.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-09"
  },
  {
   "input": "10.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：右下。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-10"
  },
  {
   "input": "11.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-11"
  },
  {
   "input": "12.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-12"
  },
  {
   "input": "13.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：右下。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-13"
  },
  {
   "input": "14.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：左上。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-14"
  },
  {
   "input": "15.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-15"
  },
  {
   "input": "16.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：左下。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-16"
  },
  {
   "input": "17.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-17"
  },
  {
   "input": "18.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：右上。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-18"
  },
  {
   "input": "19.png · 是否有显式 AI 生成标识？",
   "expected": "有，位置：左下。请复核识别框和文字。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-19"
  },
  {
   "input": "20.png · 是否有显式 AI 生成标识？",
   "expected": "未见明确生成标识；不能据此推断作品的生成方式。",
   "tag": "盲测",
   "url": "",
   "source": "",
   "id": "25-20"
  },
  {
   "input": "给 authorized.png 另存带显式标识的副本",
   "expected": "原始文件 SHA-256 不变，副本可见标识，不存在移除他人标识的入口。",
   "tag": "副本",
   "url": "",
   "source": "",
   "id": "25-21"
  },
  {
   "input": "写入隐式标识，关闭文件，再通过独立进程重新读取",
   "expected": "读取实际输出字节，不读取接口回显或缓存；逐字段一致、未知字段保持，损坏文件给出明确错误。",
   "tag": "元数据",
   "url": "",
   "source": "",
   "id": "25-22"
  },
  {
   "input": "登记这件作品的来源、证据和授权，导出后重新导入",
   "expected": "作品哈希对应，中文无乱码，漏填能定位，未授权不得改图，登记不等于权属认定。",
   "tag": "登记",
   "url": "",
   "source": "",
   "id": "25-23"
  }
 ],
 "links": [
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-71",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-72",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-73",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-74",
  "https://www.figma.com/design/o9pyJblk2NvUkRUOFDsgUY/数命科技?node-id=105-75"
 ]
};
