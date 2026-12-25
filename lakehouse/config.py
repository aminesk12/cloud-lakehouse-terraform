"""Names shared by every job. The same code runs locally and on AWS."""
import os
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class Lake:
    env: str
    bucket: str

    def table(self, layer: str, name: str) -> str:
        return f"velib_{self.env}_{layer}.{name}"

    @property
    def warehouse(self) -> str:
        return f"s3://{self.bucket}/warehouse"


def lake_from_env() -> Lake:
    return Lake(os.environ["LAKE_ENV"], os.environ["LAKE_BUCKET"])


def utc(text: str) -> datetime:
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
