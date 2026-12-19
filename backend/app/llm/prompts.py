"""Prompts and output schemas for the three SAIG uses. The prompts only ask for describing and
explaining what is visible or registered; they never ask for legal conclusions, never ask for a
provider identity, and contain no other use of the images."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .structured import schema_text

NINE = ("左上", "上中", "右上", "左中", "中央", "右中", "左下", "下中", "右下")
Location = Literal["左上", "上中", "右上", "左中", "中央", "右中", "左下", "下中", "右下", "不确定"]

DISCLAIMER = "本说明由外部大模型生成，仅供人工复核参考；登记和检测不是法律意见，也不是版权确权。"


class SeenLabel(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(min_length=1, max_length=80, description="画面中可见的原文")
    location: Location
    confidence: float = Field(ge=0, le=1)


class SecondOpinionOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hasVisibleLabel: bool = Field(description="画面中是否有说明内容由人工智能生成或合成的可见文字")
    labels: list[SeenLabel] = Field(default_factory=list, max_length=5)
    explanation: str = Field(min_length=1, max_length=300)


class AssistOut(BaseModel):
    model_config = ConfigDict(extra="ignore")
    summary: str = Field(min_length=1, max_length=400)
    points: list[str] = Field(default_factory=list, max_length=6)
    uncertainties: list[str] = Field(default_factory=list, max_length=4)


def second_opinion_system() -> str:
    return (
        "你是图片显式标识检查助手，为人工复核提供参考意见。"
        "请观察图片，判断画面中是否有可见文字，说明该图片由人工智能生成或合成，"
        "例如“AI生成”“人工智能合成”“AIGC”“AI Generated”“Made with AI”。\n"
        "要求：\n"
        "1. 只依据画面中实际可见、能读出的文字判断，不根据画风或内容推测。\n"
        "2. 位置用九宫格之一：左上、上中、右上、左中、中央、右中、左下、下中、右下；看不清时写“不确定”。\n"
        "3. confidence 表示你对该文字确实存在且读对的把握，取 0 到 1。\n"
        "4. explanation 用一两句中文说明依据。\n"
        "5. 只输出一个 JSON 对象，符合下面的 JSON Schema，不要输出其他文字。\n"
        "JSON Schema：" + schema_text(SecondOpinionOut)
    )


_ASSIST_RULES = (
    "要求：\n"
    "1. 只依据给出的数据，不编造未给出的识别内容、数字、文件信息或人员信息。\n"
    "2. 不给出法律结论：不判断是否侵权、是否合规、权利归属或是否完成确权。\n"
    "3. 不编写、不推测任何服务提供者的名称、编码或内容编号。\n"
    "4. 用简洁中文；summary 一段话，points 为要点，uncertainties 写数据不足或需要人工确认之处。\n"
    "5. 只输出一个 JSON 对象，符合下面的 JSON Schema，不要输出其他文字。\n"
    "JSON Schema：" + schema_text(AssistOut)
)


def review_note_system() -> str:
    return (
        "你是 AIGC 作品自查工具的复核说明助手。工具已在本地用 OCR 检查图片中的显式 AI 标识，"
        "你会收到识别结果（检测状态、识别片段、位置、置信度、判定原因、人工复核记录）。"
        "请为人工复核者写说明：识别到了什么，为什么判为当前状态，复核时应重点看哪里。"
        "用户之后可能追问，请在同样的约束下回答。\n" + _ASSIST_RULES
    )


def source_summary_system() -> str:
    return (
        "你是 AIGC 作品自查工具的来源登记整理助手。你会收到一件作品的来源登记字段"
        "（来源类别、创作方式、许可范围、登记日期、凭据附件数量与类型等，人员信息已脱敏）。"
        "请整理成一段登记摘要，并指出缺失或需要补充的登记信息。"
        "用户之后可能追问，请在同样的约束下回答。\n" + _ASSIST_RULES
    )
