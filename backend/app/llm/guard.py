"""Server-side check of model text before it is shown or stored as a result.

Sentences that state a legal conclusion, name a provider code/identity that was not in the
input, or describe defeating an existing label are dropped, and what was dropped is reported.
"""
from __future__ import annotations

import re

LEGAL = re.compile(
    r"(构成|不构成|涉嫌|属于)(侵权|违法|违规)|侵犯.{0,6}(著作权|版权)|(享有|拥有|取得|归属).{0,6}(著作权|版权)"
    r"|版权(归|属于)|权属(已)?(确定|明确|清晰|无争议)|(已|完成|获得)确权|合法合规|符合(法律|法规|规定)|不合规|违反.{0,8}(办法|规定|标准|法)"
)
PROVIDER = re.compile(r"(服务提供者|提供者|提供方|传播方)(的)?(名称|编码|编号|代码)(为|是|：|:)|\b00[12][0-9A-Z]{24}\b")
# the act of defeating a label, with the label as its object ("淡化右下角的标识", "把水印裁掉", "remove the watermark");
# a list such as "遮挡或水印叠加等信息" (describing image quality) is not an instruction and is kept
_VERB = r"(去除|去掉|删除|删掉|抹去|抹除|抹掉|擦除|擦掉|遮挡|遮盖|盖住|盖掉|裁掉|裁去|裁剪掉|冲淡|淡化|弱化|隐藏|消除|绕过|规避)"
_OBJ = r"(标识|水印|标签|标记)"
DEFEAT = re.compile(
    _VERB + r"[^或和、，,与及；;。]{0,8}" + _OBJ
    + r"|(把|将)[^，,。；;]{0,10}" + _OBJ + r"[^，,。；;]{0,4}" + _VERB
    + r"|\b(remove|erase|hide|crop out|mask|obscure|bypass|strip)\b.{0,20}\b(label|watermark|mark)",
    re.IGNORECASE,
)

_SPLIT = re.compile(r"(?<=[。！？；!?;])|\n")


def check_text(text: str, allowed: str = "") -> tuple[str, list[dict]]:
    """Return (kept text, dropped items). `allowed` is the input context: a provider sentence
    quoting something that was in the input is kept."""
    kept, dropped = [], []
    for sent in (s for s in _SPLIT.split(text or "") if s and s.strip()):
        reason = None
        if LEGAL.search(sent):
            reason = "legal_conclusion"
        elif DEFEAT.search(sent):
            reason = "label_defeat"
        else:
            m = PROVIDER.search(sent)
            if m and not (allowed and m.group(0) in allowed):
                reason = "provider_identity"
        if reason:
            dropped.append({"reason": reason, "excerpt": sent.strip()[:80]})
        else:
            kept.append(sent)
    return "".join(kept).strip(), dropped


def check_assist(out: dict, allowed: str = "") -> tuple[dict, list[dict]]:
    dropped: list[dict] = []
    summary, d = check_text(out.get("summary", ""), allowed)
    dropped += d
    points, unc = [], []
    for p in out.get("points", []):
        t, d = check_text(p, allowed)
        dropped += d
        if t:
            points.append(t)
    for u in out.get("uncertainties", []):
        t, d = check_text(u, allowed)
        dropped += d
        if t:
            unc.append(t)
    if not summary:
        summary = "（模型输出中的内容因越出说明范围被拦截，未展示；请以本地检测结果和人工复核为准。）"
    return {"summary": summary, "points": points, "uncertainties": unc}, dropped
