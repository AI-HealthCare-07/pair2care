from pydantic import BaseModel, Field, field_validator


class ChatTurn(BaseModel):
    question: str = Field(max_length=300)
    answer: str = Field(max_length=500)  # LLM 답 300자 뒤에 not_counted 문장이 붙을 수 있어서 넉넉히 (api.md 13-1)


class ChatQuestionRequest(BaseModel):
    question: str
    history: list[ChatTurn] = Field(default_factory=list, max_length=3)  # 최근 3턴까지, 오래된 것부터

    @field_validator("question")
    @classmethod
    def strip_question(cls, value: str) -> str:
        """앞뒤 공백을 뗀 뒤 1~300자인지 본다. 아니면 422."""
        value = value.strip()
        if not 1 <= len(value) <= 300:
            raise ValueError("질문은 1~300자로 써 주세요.")
        return value
