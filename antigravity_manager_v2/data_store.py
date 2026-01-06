from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List


def _data_dir() -> Path:
    appdata = os.getenv("APPDATA")
    if not appdata:
        return Path.home() / "AntigravityManagerV2"
    return Path(appdata) / "AntigravityManagerV2"


def _data_path() -> Path:
    return _data_dir() / "data.json"


def _default_settings() -> Dict[str, Any]:
    return {
        "use_proxy": False,
        "proxy_protocol": "socks5",
        "proxy_host": "127.0.0.1",
        "proxy_port": 10808,
        "antigravity_path": "",
    }


@dataclass
class Account:
    id: str
    email: str
    refresh_token: str
    access_token: str = ""
    expiry: int = 0
    quota: int | None = None
    name: str = ""

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Account":
        return cls(
            id=data["id"],
            email=data["email"],
            refresh_token=data["refresh_token"],
            access_token=data.get("access_token", ""),
            expiry=int(data.get("expiry", 0) or 0),
            quota=data.get("quota"),
            name=data.get("name", ""),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "email": self.email,
            "refresh_token": self.refresh_token,
            "access_token": self.access_token,
            "expiry": self.expiry,
            "quota": self.quota,
            "name": self.name,
        }


@dataclass
class AppData:
    current_account_id: str | None = None
    settings: Dict[str, Any] = field(default_factory=_default_settings)
    accounts: List[Account] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "current_account_id": self.current_account_id,
            "settings": self.settings,
            "accounts": [account.to_dict() for account in self.accounts],
        }


class DataStore:
    def __init__(self) -> None:
        self.path = _data_path()
        self.data = self._load()

    def _load(self) -> AppData:
        if not self.path.exists():
            return AppData()

        with self.path.open("r", encoding="utf-8") as handle:
            raw = json.load(handle)

        accounts = [Account.from_dict(item) for item in raw.get("accounts", [])]
        settings = raw.get("settings", _default_settings())
        return AppData(
            current_account_id=raw.get("current_account_id"),
            settings=settings,
            accounts=accounts,
        )

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as handle:
            json.dump(self.data.to_dict(), handle, ensure_ascii=False, indent=2)

    def add_account(
        self,
        email: str,
        refresh_token: str,
        access_token: str,
        expiry: int,
        name: str,
    ) -> Account:
        account = Account(
            id=str(uuid.uuid4()),
            email=email,
            refresh_token=refresh_token,
            access_token=access_token,
            expiry=expiry,
            name=name,
        )
        self.data.accounts.append(account)
        if not self.data.current_account_id:
            self.data.current_account_id = account.id
        self.save()
        return account

    def update_account(self, account_id: str, **updates: Any) -> None:
        for account in self.data.accounts:
            if account.id == account_id:
                for key, value in updates.items():
                    if hasattr(account, key):
                        setattr(account, key, value)
                self.save()
                return

    def delete_account(self, account_id: str) -> None:
        self.data.accounts = [a for a in self.data.accounts if a.id != account_id]
        if self.data.current_account_id == account_id:
            self.data.current_account_id = self.data.accounts[0].id if self.data.accounts else None
        self.save()

    def set_current(self, account_id: str) -> None:
        self.data.current_account_id = account_id
        self.save()

    def update_settings(self, **updates: Any) -> None:
        self.data.settings.update(updates)
        self.save()

    def get_proxy_config(self) -> Dict[str, str] | None:
        settings = self.data.settings
        if not settings.get("use_proxy"):
            return None
        protocol = settings.get("proxy_protocol", "socks5")
        host = settings.get("proxy_host", "127.0.0.1")
        port = settings.get("proxy_port", 10808)
        proxy_url = f"{protocol}://{host}:{port}"
        return {"http": proxy_url, "https": proxy_url}

    def mark_expiry(self, account_id: str, expiry: int) -> None:
        self.update_account(account_id, expiry=expiry)

    def mark_quota(self, account_id: str, quota: int | None) -> None:
        self.update_account(account_id, quota=quota)

    def needs_refresh(self, account: Account) -> bool:
        return account.expiry and account.expiry <= int(time.time())
