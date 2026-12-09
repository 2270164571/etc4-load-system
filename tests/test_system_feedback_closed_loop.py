"""End-to-end closed-loop tests for User-Side <-> Admin-Side System Feedback, Roadmap & Changelog."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from admin_platform.backend.config import Settings as AdminSettings
from admin_platform.backend.main import create_app as create_admin_app
from exam_workbench.repository import OverlayRepository
from exam_workbench.system_feedback_api import install_system_feedback_apis
from exam_workbench.system_feedback_client import SystemFeedbackClientService
from exam_workbench.transport import SyncConfigStore


def _create_user_feedback_app(data_dir: Path) -> FastAPI:
    repo = OverlayRepository(data_dir)
    config_store = SyncConfigStore(repo.local_config_dir)
    service = SystemFeedbackClientService(repo, config_store)
    app = FastAPI()
    app.state.config_store = config_store
    app.state.system_feedback = service
    install_system_feedback_apis(app, service)
    return app


def _make_png_bytes() -> bytes:
    # Minimal valid 1x1 PNG header bytes
    return (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00"
        b"\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
    )


def test_system_feedback_full_closed_loop(tmp_path: Path):
    admin_data = tmp_path / "admin_data"
    user_data = tmp_path / "user_data"

    admin_cfg = AdminSettings(data_dir=admin_data, enable_backup_scheduler=False)
    admin_app = create_admin_app(admin_cfg)
    admin_client = TestClient(admin_app)

    user_app = _create_user_feedback_app(user_data)
    # Point user sync channel to isolated admin releases & remote_inbox
    user_app.state.config_store.save_sync_settings(
        {
            "mode": "local_dir",
            "releases_dir": str(admin_data / "releases" / "current"),
            "inbox_dir": str(admin_data / "remote_inbox"),
        }
    )
    user_client = TestClient(user_app)

    # 1. User submits a System Bug with screenshot & env containing sensitive path + api_key
    env_payload = {
        "app_version": "2.0.0",
        "os": "Windows 11",
        "path_leak": r"C:\Users\alice\secret\file.txt",
        "api_key": "sk-super-secret-key",
    }
    bug_resp = user_client.post(
        "/api/system-feedback/bugs",
        data={
            "module": "export",
            "severity": "blocker",
            "title": "导出 Word 时卡在 90% 无响应",
            "description": "1. 选择 2025 年 6 月六级第一套\n2. 点击导出 Word\n3. 进度条停在 90% 报错 C:\\Users\\alice\\doc.docx",
            "expected_result": "正常生成并下载 docx 文件",
            "include_env": "true",
            "env_snapshot": json.dumps(env_payload),
        },
        files=[("files", ("err.png", _make_png_bytes(), "image/png"))],
    )
    assert bug_resp.status_code == 200, bug_resp.text
    bug = bug_resp.json()
    assert bug["delivery_status"] == "delivered"
    assert bug["status"] == "pending"
    assert "api_key" not in (bug["env_snapshot"] or {})
    assert "C:\\Users\\alice" not in bug["description"]
    assert "C:\\Users\\alice" not in json.dumps(bug["env_snapshot"])
    assert len(bug["attachments"]) == 1

    # Duplicate submission within 5 minutes should be rejected
    dup_resp = user_client.post(
        "/api/system-feedback/bugs",
        data={
            "module": "export",
            "severity": "blocker",
            "title": "导出 Word 时卡在 90% 无响应",
            "description": "1. 选择 2025 年 6 月六级第一套\n2. 点击导出 Word\n3. 进度条停在 90% 报错 C:\\Users\\alice\\doc.docx",
            "expected_result": "正常生成并下载 docx 文件",
            "include_env": "false",
        },
    )
    assert dup_resp.status_code == 400

    # 2. User submits a Module Improvement Suggestion
    sug_resp = user_client.post(
        "/api/system-feedback/suggestions",
        data={
            "module": "speaklab",
            "category": "feature",
            "priority": "high",
            "title": "口语跟读支持生词本按句复习",
            "pain_point": "跟读长篇演讲时收藏了很多生词，但目前无法回到原句语境里批量复习。",
            "proposal": "在生词本里增加“原句跟读模式”，一键播放并复读对应句子。",
        },
        files=[("files", ("mockup.png", _make_png_bytes(), "image/png"))],
    )
    assert sug_resp.status_code == 200, sug_resp.text
    sug = sug_resp.json()
    assert sug["delivery_status"] == "delivered"

    # 3. Admin sees pending inbox items and pulls idempotently
    summary_before = admin_client.get("/api/system-feedback/summary").json()
    assert summary_before["inbox_pending"]["system_bugs"] == 1
    assert summary_before["inbox_pending"]["system_suggestions"] == 1

    pull_res = admin_client.post("/api/system-feedback/pull").json()
    assert pull_res["pulled_bugs"] == 1
    assert pull_res["pulled_suggestions"] == 1

    # Second pull should skip both
    pull_res2 = admin_client.post("/api/system-feedback/pull").json()
    assert pull_res2["total_pulled"] == 0

    # Verify admin can view pulled bug & attachment
    admin_bugs = admin_client.get("/api/system-feedback/bugs").json()["items"]
    assert len(admin_bugs) == 1
    assert admin_bugs[0]["id"] == bug["id"]
    att_name = admin_bugs[0]["attachments"][0]["rel_path"].split("/")[-1]
    att_resp = admin_client.get(f"/api/system-feedback/attachments/{att_name}")
    assert att_resp.status_code == 200

    # 4. Admin fixes bug & auto-generates published Bug Fix changelog
    fix_resp = admin_client.patch(
        f"/api/system-feedback/bugs/{bug['id']}",
        json={
            "status": "fixed",
            "fixed_version": "v1.3.5",
            "admin_reply": "已定位为大图表段落超时导致，现已优化流式写入。",
            "create_changelog": True,
            "publish_changelog": True,
        },
    )
    assert fix_resp.status_code == 200, fix_resp.text
    assert fix_resp.json()["changelog"]["change_type"] == "bug_fix"

    # 5. Admin adopts suggestion into Roadmap (in_progress)
    adopt_resp = admin_client.post(
        f"/api/system-feedback/suggestions/{sug['id']}/adopt",
        json={
            "module": "speaklab",
            "title": "SpeakLab 新增生词本原句跟读复习",
            "description": "支持从生词本一键跳转原句音频并连续跟读。",
            "status": "in_progress",
            "target_version": "v1.4.0",
            "is_public": True,
        },
    )
    assert adopt_resp.status_code == 200, adopt_resp.text
    roadmap_item = adopt_resp.json()["roadmap"]
    assert adopt_resp.json()["suggestion"]["status"] == "in_progress"

    # 6. Admin publishes snapshots -> User syncs -> Verifies Roadmap, Changelog, My Feedback
    pub_resp = admin_client.post("/api/system-feedback/publish-snapshots")
    assert pub_resp.status_code == 200
    assert pub_resp.json()["counts"] == {"roadmap": 1, "changelog": 1, "feedback_status": 2}

    sync_resp = user_client.post("/api/system-feedback/sync")
    assert sync_resp.status_code == 200
    assert set(sync_resp.json()["synced_domains"]) == {
        "system_roadmap",
        "system_changelog",
        "system_feedback_status",
    }

    user_rm = user_client.get("/api/system-feedback/roadmap").json()
    assert user_rm["total"] == 1
    assert user_rm["items"][0]["related_to_me"] is True
    assert user_rm["items"][0]["status"] == "in_progress"

    user_cl = user_client.get("/api/system-feedback/changelog?change_type=bug_fix").json()
    assert user_cl["total"] == 1
    assert user_cl["items"][0]["related_to_me"] is True
    assert user_cl["items"][0]["version"] == "v1.3.5"

    user_mine = user_client.get("/api/system-feedback/mine").json()["items"]
    by_id = {x["id"]: x for x in user_mine}
    assert by_id[bug["id"]]["status"] == "fixed"
    assert by_id[bug["id"]]["fixed_version"] == "v1.3.5"
    assert "流式写入" in by_id[bug["id"]]["admin_reply"]
    assert by_id[sug["id"]]["status"] == "in_progress"

    # 7. Admin ships the Roadmap item -> archives roadmap, creates improvement changelog, marks suggestion shipped
    ship_resp = admin_client.post(
        f"/api/system-feedback/roadmap/{roadmap_item['id']}/ship",
        json={
            "version": "v1.4.0",
            "release_date": "2026-12-04",
            "publish_changelog": True,
        },
    )
    assert ship_resp.status_code == 200, ship_resp.text
    assert ship_resp.json()["updated_suggestions"] == 1

    # Re-publish snapshots & user sync
    assert admin_client.post("/api/system-feedback/publish-snapshots").status_code == 200
    assert user_client.post("/api/system-feedback/sync").status_code == 200

    # Roadmap should now be empty (shipped archived), changelog has both bug_fix & improvement, suggestion is shipped
    assert user_client.get("/api/system-feedback/roadmap").json()["total"] == 0
    cl_all = user_client.get("/api/system-feedback/changelog").json()["items"]
    assert len(cl_all) == 2
    assert {x["change_type"] for x in cl_all} == {"bug_fix", "improvement"}
    assert all(x["related_to_me"] for x in cl_all)

    mine_after = {x["id"]: x for x in user_client.get("/api/system-feedback/mine").json()["items"]}
    assert mine_after[sug["id"]]["status"] == "shipped"
    assert mine_after[sug["id"]]["shipped_version"] == "v1.4.0"


def test_offline_queue_and_retry(tmp_path: Path):
    admin_data = tmp_path / "admin_data"
    user_data = tmp_path / "user_data"
    admin_cfg = AdminSettings(data_dir=admin_data, enable_backup_scheduler=False)
    create_admin_app(admin_cfg)

    user_app = _create_user_feedback_app(user_data)
    # Simulate unreachable HTTP transport
    user_app.state.config_store.save_sync_settings(
        {
            "mode": "local_http",
            "admin_base_url": "http://127.0.0.1:1",
            "timeout_seconds": 3,
        }
    )
    client = TestClient(user_app)

    resp = client.post(
        "/api/system-feedback/bugs",
        data={
            "module": "library",
            "severity": "minor",
            "title": "离线状态下提交测试工单",
            "description": "验证离线时不会丢失用户输入，而是自动进入本地待同步队列。",
            "include_env": "false",
        },
    )
    assert resp.status_code == 200
    rec = resp.json()
    assert rec["delivery_status"] == "queued"
    assert rec["status"] == "queued"

    # Switch back to valid local_dir and retry
    user_app.state.config_store.save_sync_settings(
        {
            "mode": "local_dir",
            "releases_dir": str(admin_data / "releases" / "current"),
            "inbox_dir": str(admin_data / "remote_inbox"),
        }
    )
    retry_resp = client.post(f"/api/system-feedback/mine/{rec['id']}/retry")
    assert retry_resp.status_code == 200
    assert retry_resp.json()["delivery_status"] == "delivered"
    assert retry_resp.json()["status"] == "pending"
    assert (admin_data / "remote_inbox" / "system_bugs" / f"{rec['id']}.json").is_file()
