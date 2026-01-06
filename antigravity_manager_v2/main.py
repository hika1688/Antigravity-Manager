from __future__ import annotations

import json
import os
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

if __package__ is None:
    import sys

    package_root = Path(__file__).resolve().parent.parent
    if str(package_root) not in sys.path:
        sys.path.insert(0, str(package_root))
    __package__ = "antigravity_manager_v2"

import customtkinter as ctk

from antigravity_manager_v2.data_store import Account, DataStore
from antigravity_manager_v2.db_injector import inject_token
from antigravity_manager_v2.oauth_api import (
    OAuthServer,
    build_auth_url,
    exchange_code_for_token,
    fetch_quota,
    fetch_user_info,
    refresh_access_token,
)
from antigravity_manager_v2.process_utils import (
    find_antigravity_executable,
    launch_antigravity,
    terminate_antigravity,
)


OAUTH_REDIRECT_URI = "http://localhost:10101"


class SettingsDialog(ctk.CTkToplevel):
    def __init__(self, master: ctk.CTk, store: DataStore) -> None:
        super().__init__(master)
        self.title("设置")
        self.geometry("420x320")
        self.store = store
        self.resizable(False, False)
        settings = store.data.settings

        self.use_proxy_var = ctk.BooleanVar(value=settings.get("use_proxy", False))
        self.protocol_var = ctk.StringVar(value=settings.get("proxy_protocol", "socks5"))
        self.host_var = ctk.StringVar(value=settings.get("proxy_host", "127.0.0.1"))
        self.port_var = ctk.StringVar(value=str(settings.get("proxy_port", 10808)))
        self.path_var = ctk.StringVar(value=settings.get("antigravity_path", ""))

        ctk.CTkLabel(self, text="代理设置", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=10)
        proxy_frame = ctk.CTkFrame(self)
        proxy_frame.pack(fill="x", padx=20, pady=5)

        ctk.CTkCheckBox(proxy_frame, text="启用代理", variable=self.use_proxy_var).pack(
            anchor="w", padx=10, pady=5
        )
        ctk.CTkLabel(proxy_frame, text="协议").pack(anchor="w", padx=10)
        ctk.CTkOptionMenu(proxy_frame, values=["http", "socks5"], variable=self.protocol_var).pack(
            fill="x", padx=10
        )
        ctk.CTkLabel(proxy_frame, text="主机").pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkEntry(proxy_frame, textvariable=self.host_var).pack(fill="x", padx=10)
        ctk.CTkLabel(proxy_frame, text="端口").pack(anchor="w", padx=10, pady=(6, 0))
        ctk.CTkEntry(proxy_frame, textvariable=self.port_var).pack(fill="x", padx=10)

        ctk.CTkLabel(self, text="Antigravity 路径").pack(anchor="w", padx=20, pady=(10, 0))
        ctk.CTkEntry(self, textvariable=self.path_var).pack(fill="x", padx=20, pady=(0, 10))

        ctk.CTkButton(self, text="保存", command=self.save).pack(pady=10)

    def save(self) -> None:
        try:
            port = int(self.port_var.get())
        except ValueError:
            messagebox.showerror("错误", "端口必须是数字")
            return
        self.store.update_settings(
            use_proxy=self.use_proxy_var.get(),
            proxy_protocol=self.protocol_var.get(),
            proxy_host=self.host_var.get(),
            proxy_port=port,
            antigravity_path=self.path_var.get(),
        )
        self.destroy()


class AccountCard(ctk.CTkFrame):
    def __init__(
        self,
        master: ctk.CTk,
        account: Account,
        is_active: bool,
        on_switch: callable,
        on_delete: callable,
        on_export: callable,
        on_refresh_quota: callable,
    ) -> None:
        super().__init__(master, fg_color="#1f1f1f")
        self.account = account
        self.on_switch = on_switch
        self.on_delete = on_delete
        self.on_export = on_export
        self.on_refresh_quota = on_refresh_quota

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(10, 4))

        name_text = account.name or "Unknown"
        ctk.CTkLabel(header, text=f"{name_text} · {account.email}", font=ctk.CTkFont(size=14)).pack(
            side="left"
        )
        if is_active:
            ctk.CTkLabel(header, text="Active", text_color="#4ade80").pack(side="right")

        status_frame = ctk.CTkFrame(self, fg_color="transparent")
        status_frame.pack(fill="x", padx=10)
        expiry_text, expiry_color = self._format_expiry(account.expiry)
        ctk.CTkLabel(status_frame, text=expiry_text, text_color=expiry_color).pack(side="left")

        quota_frame = ctk.CTkFrame(self, fg_color="transparent")
        quota_frame.pack(fill="x", padx=10, pady=(6, 0))
        quota_value = account.quota if account.quota is not None else 0
        quota_label = "未查询" if account.quota is None else f"{quota_value}%"
        ctk.CTkLabel(quota_frame, text=f"Quota: {quota_label}").pack(side="left")

        progress = ctk.CTkProgressBar(self, height=8)
        progress.pack(fill="x", padx=10, pady=6)
        progress.set((quota_value or 0) / 100)
        progress.configure(progress_color=self._quota_color(quota_value))

        action_frame = ctk.CTkFrame(self, fg_color="transparent")
        action_frame.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkButton(action_frame, text="Switch", width=90, command=lambda: on_switch(account)).pack(
            side="left", padx=(0, 6)
        )
        ctk.CTkButton(action_frame, text="Export", width=80, command=lambda: on_export(account)).pack(
            side="left", padx=(0, 6)
        )
        ctk.CTkButton(
            action_frame, text="Quota", width=80, command=lambda: on_refresh_quota(account)
        ).pack(side="left")
        ctk.CTkButton(
            action_frame, text="Delete", width=80, fg_color="#ef4444", command=lambda: on_delete(account)
        ).pack(side="right")

    @staticmethod
    def _format_expiry(expiry: int) -> tuple[str, str]:
        if not expiry:
            return "Expiry: 未知", "#fbbf24"
        dt = datetime.fromtimestamp(expiry)
        expired = expiry <= int(time.time())
        color = "#f87171" if expired else "#a3e635"
        return f"Expiry: {dt.strftime('%Y-%m-%d %H:%M:%S')}", color

    @staticmethod
    def _quota_color(quota: int | None) -> str:
        if quota is None:
            return "#64748b"
        if quota >= 60:
            return "#22c55e"
        if quota >= 30:
            return "#facc15"
        return "#ef4444"


class AntigravityManagerApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.title("Antigravity Manager V2")
        self.geometry("880x640")
        self.store = DataStore()

        top_bar = ctk.CTkFrame(self, fg_color="#111111")
        top_bar.pack(fill="x")
        ctk.CTkLabel(
            top_bar, text="Antigravity Manager V2", font=ctk.CTkFont(size=20, weight="bold")
        ).pack(side="left", padx=20, pady=12)
        ctk.CTkButton(top_bar, text="⚙ 设置", width=80, command=self.open_settings).pack(
            side="right", padx=20
        )

        self.scroll_frame = ctk.CTkScrollableFrame(self, fg_color="#0f0f0f")
        self.scroll_frame.pack(fill="both", expand=True, padx=20, pady=10)

        bottom_bar = ctk.CTkFrame(self, fg_color="#111111")
        bottom_bar.pack(fill="x")
        ctk.CTkButton(bottom_bar, text="导入 JSON", command=self.import_json).pack(
            side="left", padx=20, pady=12
        )
        ctk.CTkButton(bottom_bar, text="添加账号", command=self.add_account).pack(
            side="right", padx=20, pady=12
        )

        self.refresh_accounts()

    def open_settings(self) -> None:
        SettingsDialog(self, self.store)

    def refresh_accounts(self) -> None:
        for child in self.scroll_frame.winfo_children():
            child.destroy()

        for account in self.store.data.accounts:
            card = AccountCard(
                self.scroll_frame,
                account=account,
                is_active=account.id == self.store.data.current_account_id,
                on_switch=self.switch_account,
                on_delete=self.delete_account,
                on_export=self.export_account,
                on_refresh_quota=self.refresh_quota,
            )
            card.pack(fill="x", pady=8)

    def add_account(self) -> None:
        dialog = ctk.CTkToplevel(self)
        dialog.title("添加账号")
        dialog.geometry("360x200")
        dialog.resizable(False, False)

        ctk.CTkLabel(dialog, text="选择授权方式", font=ctk.CTkFont(size=16)).pack(pady=10)

        def start_flow(open_browser: bool) -> None:
            dialog.destroy()
            threading.Thread(target=self._oauth_flow, args=(open_browser,), daemon=True).start()

        ctk.CTkButton(dialog, text="复制链接", command=lambda: start_flow(False)).pack(pady=10)
        ctk.CTkButton(dialog, text="打开浏览器", command=lambda: start_flow(True)).pack(pady=10)

    def _oauth_flow(self, open_browser: bool) -> None:
        client_id = os.getenv("ANTIGRAVITY_OAUTH_CLIENT_ID", "")
        client_secret = os.getenv("ANTIGRAVITY_OAUTH_CLIENT_SECRET", "")
        if not client_id or not client_secret:
            self.after(0, lambda: messagebox.showerror("错误", "未配置 OAuth Client ID/Secret 环境变量"))
            return
        proxies = self.store.get_proxy_config()
        auth_url = build_auth_url(client_id, OAUTH_REDIRECT_URI)

        if open_browser:
            webbrowser.open(auth_url)
        else:
            self.clipboard_clear()
            self.clipboard_append(auth_url)
            self.after(0, lambda: messagebox.showinfo("提示", "授权链接已复制到剪贴板"))

        server = OAuthServer(port=10101)
        server.start()
        try:
            code = server.wait_for_code()
            token_data = exchange_code_for_token(
                code, client_id, client_secret, OAUTH_REDIRECT_URI, proxies=proxies
            )
            access_token = token_data.get("access_token", "")
            refresh_token = token_data.get("refresh_token", "")
            expires_in = int(token_data.get("expires_in", 0))
            expiry = int(time.time()) + expires_in
            user_info = fetch_user_info(access_token, proxies=proxies)
            email = user_info.get("email", "")
            name = user_info.get("name", "")
            self.store.add_account(email, refresh_token, access_token, expiry, name)
            self.after(0, self.refresh_accounts)
        except Exception as exc:
            self.after(0, lambda: messagebox.showerror("错误", str(exc)))
        finally:
            server.shutdown()

    def refresh_quota(self, account: Account) -> None:
        threading.Thread(target=self._refresh_quota_worker, args=(account,), daemon=True).start()

    def _refresh_quota_worker(self, account: Account) -> None:
        proxies = self.store.get_proxy_config()
        try:
            quota = fetch_quota(account.access_token, proxies=proxies)
            if quota is None:
                raise RuntimeError("配额接口未配置或返回无效结果")
            self.store.mark_quota(account.id, quota)
            self.after(0, self.refresh_accounts)
        except Exception as exc:
            self.after(0, lambda: messagebox.showerror("错误", str(exc)))

    def switch_account(self, account: Account) -> None:
        threading.Thread(target=self._switch_account_worker, args=(account,), daemon=True).start()

    def _switch_account_worker(self, account: Account) -> None:
        proxies = self.store.get_proxy_config()
        client_id = os.getenv("ANTIGRAVITY_OAUTH_CLIENT_ID", "")
        client_secret = os.getenv("ANTIGRAVITY_OAUTH_CLIENT_SECRET", "")
        if not client_id or not client_secret:
            self.after(0, lambda: messagebox.showerror("错误", "未配置 OAuth Client ID/Secret 环境变量"))
            return
        try:
            token_info = refresh_access_token(
                account.refresh_token, client_id, client_secret, proxies=proxies
            )
            access_token = token_info.get("access_token", "")
            expires_in = int(token_info.get("expires_in", 0))
            expiry = int(time.time()) + expires_in

            self.store.update_account(
                account.id, access_token=access_token, expiry=expiry
            )
            terminate_antigravity()
            inject_token(
                access_token,
                account.refresh_token,
                expiry,
                db_path=None,
            )
            antigravity_path = find_antigravity_executable(
                self.store.data.settings.get("antigravity_path")
            )
            launch_antigravity(antigravity_path)
            self.store.set_current(account.id)
            self.after(0, self.refresh_accounts)
            self.after(0, lambda: messagebox.showinfo("成功", "账号已切换"))
        except Exception as exc:
            self.after(0, lambda: messagebox.showerror("错误", str(exc)))

    def delete_account(self, account: Account) -> None:
        if not messagebox.askyesno("确认", f"确定删除 {account.email} 吗？"):
            return
        self.store.delete_account(account.id)
        self.refresh_accounts()

    def export_account(self, account: Account) -> None:
        path = filedialog.asksaveasfilename(
            title="导出 Token",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        with Path(path).open("w", encoding="utf-8") as handle:
            json.dump(account.to_dict(), handle, ensure_ascii=False, indent=2)
        messagebox.showinfo("成功", "已导出账号信息")

    def import_json(self) -> None:
        path = filedialog.askopenfilename(title="导入 JSON", filetypes=[("JSON", "*.json")])
        if not path:
            return
        with Path(path).open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        accounts = payload if isinstance(payload, list) else [payload]
        for entry in accounts:
            email = entry.get("email")
            refresh_token = entry.get("refresh_token")
            if not email or not refresh_token:
                continue
            self.store.add_account(
                email=email,
                refresh_token=refresh_token,
                access_token=entry.get("access_token", ""),
                expiry=int(entry.get("expiry", 0) or 0),
                name=entry.get("name", ""),
            )
        self.refresh_accounts()


if __name__ == "__main__":
    app = AntigravityManagerApp()
    app.mainloop()
