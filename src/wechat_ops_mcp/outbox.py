"""Local Outbox store for local_export bundles and direct-mode 40164 IP-whitelist fallback (stdlib only)."""
import json
import os
import re
import secrets
import time

from .paths import now_str

JOB_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")


class OutboxStore:
    def __init__(self, outbox_dir):
        self.outbox_dir = os.path.abspath(os.path.expanduser(outbox_dir))

    def _job_dir(self, account_id, job_id):
        if not JOB_ID_RE.match(job_id):
            raise ValueError(f"非法 job_id: {job_id!r}")
        base = os.path.realpath(self.outbox_dir)
        target = os.path.realpath(os.path.join(self.outbox_dir, account_id, job_id))
        if not target.startswith(base + os.sep):
            raise ValueError("非法 outbox 路径")
        return target

    def save_job(
        self,
        account_id,
        account_name,
        kind,
        status,
        payload,
        images,
        cover=None,
        detected_ip="",
        error_detail="",
    ):
        """Save a complete draft bundle locally so zero tokens/images are ever lost."""
        stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime(time.time() + 8 * 3600))
        job_id = f"{stamp}_{secrets.token_hex(3)}"
        job_dir = self._job_dir(account_id, job_id)
        os.makedirs(job_dir, exist_ok=True)

        image_files = []
        for idx, (raw, ext, _mime) in enumerate(images, 1):
            fn = f"img_{idx}{ext}"
            with open(os.path.join(job_dir, fn), "wb") as f:
                f.write(raw)
            image_files.append(fn)

        cover_file = ""
        if cover is not None:
            raw, ext, _mime = cover
            cover_file = f"cover{ext}"
            with open(os.path.join(job_dir, cover_file), "wb") as f:
                f.write(raw)

        record = {
            "job_id": job_id,
            "account_id": account_id,
            "account_name": account_name,
            "kind": kind,
            "status": status,  # exported | pending_ip | failed | pushed
            "payload": payload,
            "image_files": image_files,
            "cover_file": cover_file,
            "detected_ip": detected_ip,
            "error_detail": error_detail,
            "media_id": "",
            "created_at": now_str(),
            "updated_at": now_str(),
        }
        with open(os.path.join(job_dir, "job.json"), "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2)

        self._write_delivery_md(job_dir, record)
        record["bundle_dir"] = job_dir
        return record

    def _write_delivery_md(self, job_dir, record):
        p = record["payload"]
        title = p.get("title", "")
        body = p.get("content") if record["kind"] == "tietu" else p.get("content_html", "")
        lines = [
            f"# 成品交付包：{title}",
            "",
            f"- **job_id**: `{record['job_id']}`",
            f"- **公众号**: {record['account_name']}（`{record['account_id']}`）",
            f"- **形态**: `{record['kind']}`",
            f"- **状态**: `{record['status']}`",
            f"- **创建时间**: {record['created_at']}（北京时间）",
        ]
        if record.get("detected_ip"):
            lines.append(f"- **被拒出口 IP**: `{record['detected_ip']}`（请加入微信公众平台 IP 白名单后执行 `wechat-ops flush`）")
        if record.get("cover_file"):
            lines.append(f"- **封面图**: `{record['cover_file']}`")
        if record.get("image_files"):
            lines.append(f"- **图片文件**: {', '.join(f'`{fn}`' for fn in record['image_files'])}")
        lines.extend(
            [
                "",
                "## 正文内容",
                "",
                str(body or "").strip(),
                "",
                "## 30 秒发布核对卡",
                "",
                "- [ ] 核对数字、阶段、来源与事实边界",
                "- [ ] 检查封面缩略图可读性与文字无错字",
                "- [ ] 手动补充话题标签标蓝（如贴图）、合集归类与 AI 声明",
                "- [ ] 确认无误后手动发表",
            ]
        )
        with open(os.path.join(job_dir, "DELIVERY.md"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def get_job(self, account_id, job_id):
        job_dir = self._job_dir(account_id, job_id)
        meta_path = os.path.join(job_dir, "job.json")
        if not os.path.isfile(meta_path):
            raise ValueError(f"找不到暂存任务 {account_id}/{job_id}")
        with open(meta_path, encoding="utf-8") as f:
            rec = json.load(f)
        rec["bundle_dir"] = job_dir
        return rec

    def update_job(self, account_id, job_id, **fields):
        job_dir = self._job_dir(account_id, job_id)
        meta_path = os.path.join(job_dir, "job.json")
        with open(meta_path, encoding="utf-8") as f:
            rec = json.load(f)
        rec.update(fields)
        rec["updated_at"] = now_str()
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=2)
        self._write_delivery_md(job_dir, rec)
        rec["bundle_dir"] = job_dir
        return rec

    def list_jobs(self, account_id=None, status=None):
        if not os.path.isdir(self.outbox_dir):
            return []
        accounts = [account_id] if account_id else sorted(os.listdir(self.outbox_dir))
        items = []
        for aid in accounts:
            adir = os.path.join(self.outbox_dir, aid)
            if not os.path.isdir(adir):
                continue
            for jid in sorted(os.listdir(adir)):
                meta_path = os.path.join(adir, jid, "job.json")
                if not os.path.isfile(meta_path):
                    continue
                try:
                    with open(meta_path, encoding="utf-8") as f:
                        rec = json.load(f)
                except Exception:
                    continue
                if status and rec.get("status") != status:
                    continue
                rec["bundle_dir"] = os.path.join(adir, jid)
                items.append(rec)
        return items
