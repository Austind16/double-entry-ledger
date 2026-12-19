from pydantic import BaseModel, Field


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    is_system: bool = False


class TransferIn(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: int = Field(gt=0, le=999999999999,description="in paise, e.g. 50000 = Rs 500", strict=True)
    description: str | None = None