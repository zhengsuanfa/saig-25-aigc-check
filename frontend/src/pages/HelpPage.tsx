import { PageHeader, FootNote } from '../components/Shell'

export default function HelpPage() {
  return (
    <>
      <PageHeader title="帮助中心" crumb={<span>使用说明与依据</span>} />
      <section className="card" style={{ fontSize: 16, lineHeight: 1.8 }}>
        <h2 className="section-title">流程</h2>
        <ol>
          <li><b>批量检查</b>：导入 PNG / JPEG / WebP（单张 ≤ 25 MB、≤ 4000 万像素），按原文件 SHA-256 去重，原图只读保存；后台 worker 对实际像素做多轮 OCR（整图、四角放大、对比度增强）找显式标识。</li>
          <li><b>显式标识定位</b>：查看识别片段、归一化坐标、置信度，局部 400% 放大；确认有/无，或在图上画框纠正。结果分为“已检出 / 待复核 / 未检出 / 处理失败”，未检出不代表非 AI 生成。</li>
          <li><b>授权补标</b>：只有确认权利与授权、且原图未检出已有标识时，才能在<b>新副本</b>上添加显式标识；预览位置、字号（≥ 最短边 5%）与对比度（≥ 4.5:1）。已有标识即停止并提示复核。</li>
          <li><b>隐式标识读回</b>：按 GB 45438-2025 附录 E 与 TC260-PG-20259A，把 7 个字段写入副本的 XMP（命名空间 http://www.tc260.org.cn/ns/AIGC/1.0/，属性 TC260:AIGC；PNG 用 iTXt，JPEG 用 APP1），关闭文件后由独立的 ExifTool 进程重新打开逐字段比对，并核对其他字段保持、像素不变、原图哈希不变。</li>
          <li><b>作品档案</b>：登记素材来源、创作方式、许可范围、登记人、日期、关联副本与凭据附件；导出 CSV（UTF-8 BOM、防公式注入、联系方式脱敏）并可重新导入校验。</li>
        </ol>
        <h2 className="section-title">边界</h2>
        <ul>
          <li>本工具<b>不提供</b>去除、遮挡、冲掉或覆盖已有标识的任何功能或接口；原图不可原地修改。</li>
          <li>检测、写入与登记都不是法律意见或版权确权；写入的提供者编码不经核验，不构成合规结论。</li>
          <li>检测、补标、隐式标识写入与读回都在本机完成，默认不外传任何内容。</li>
          <li>可选的 SAIG 大模型（计费）只做两件辅助的事：对待复核或低置信度的作品给出视觉第二意见，以及生成复核说明与来源摘要。每次调用前都会写明发送什么、发到哪里、要计费，勾选确认后才发送；第二意见默认关闭。模型结果单独记录，不改变本地结论，也不是法律意见。</li>
        </ul>
        <h2 className="section-title">依据</h2>
        <ul>
          <li>国家网信办等《人工智能生成合成内容标识办法》（2025-09-01 施行）：<a href="https://www.cac.gov.cn/2025-03/14/c_1743654684782215.htm" target="_blank" rel="noreferrer">cac.gov.cn</a></li>
          <li>GB 45438-2025《网络安全技术 人工智能生成合成内容标识方法》（强制性，现行）：<a href="https://std.samr.gov.cn/gb/search/gbDetailed?id=301E0388CB75788DE06397BE0A0AE1B4" target="_blank" rel="noreferrer">std.samr.gov.cn</a></li>
          <li>支持范围、差距与来源核对记录见仓库 docs/standards.md。</li>
        </ul>
        <FootNote />
      </section>
    </>
  )
}
